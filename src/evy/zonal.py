"""Core zonal statistics functionality."""

from functools import reduce
import logging
import warnings
from typing import Literal

import ee
import geopandas as gpd
import pandas as pd

from evy._auth import _ensure_initialized
from evy._convert import fc_to_dataframe
from evy._request import ZonalRequest, normalize_request
from evy._provenance import provenance
from evy.boundaries import _gdf_to_ee_feature_collection
from evy.collections import (
    _load_modis_collection,
    _load_sentinel2_collection,
    apply_cropland_mask,
)

logger = logging.getLogger(__name__)

# evy stat name -> GEE reducer output name (only where they differ).
_GEE_STAT_NAMES = {"std": "stdDev"}
# pandas period alias and length in months, for calendar-aligned GEE composites.
_GEE_PERIODS = {"ME": ("M", 1), "QE": ("Q", 3), "YE": ("Y", 12)}
_GEE_BATCH_MONTHS = 6
_GEE_ZONE_BATCH_SIZE = 50


def zonal_stats(
    boundaries: gpd.GeoDataFrame,
    *,
    zone_col: str,
    backend: Literal["gee", "local"] | None = None,
    source: Literal["modis", "sentinel2"] = "modis",
    start_date: str | None = None,
    end_date: str | None = None,
    freq: str = "ME",
    stats: str | list[str] = "mean",
    include_geometry: bool = False,
    mask_cropland: bool = True,
    landcover_source: str = "worldcover",
    provider: str | None = None,
    scale: int | None = None,
    export_to_drive: bool = False,
    drive_folder: str | None = None,
    project: str | None = None,
) -> pd.DataFrame | gpd.GeoDataFrame | str:
    """
    Compute EVI zonal statistics over administrative boundaries.

    Parameters
    ----------
    boundaries:
        Zone boundaries for aggregation as a :class:`~geopandas.GeoDataFrame`.
        Use :func:`evy.get_boundaries` to fetch from GeoBoundaries, or
        :func:`evy.load_boundaries` to read a local file.
    zone_col:
        Name of the column in ``boundaries`` that identifies each zone. This
        column is passed through to the output unchanged. For GeoBoundaries
        data the conventional value is ``"shapeName"``.
    backend:
        Computation backend. If omitted, MODIS uses local LAADS and
        Sentinel-2 uses GEE. Explicit selections are honored:
        - 'gee': Google Earth Engine (server-side, requires authentication)
        - 'local': Local computation via Planetary Computer (no auth) or NASA Earthdata
    source:
        Satellite data source:
        - 'modis': MODIS Terra + Aqua (250m, 16-day, from 2000)
        - 'sentinel2': Sentinel-2 MSI (10m, 5-day, from 2017)
    start_date:
        Start date as ISO string (e.g., '2020-01-01').
        Default: 1 year before today
    end_date:
        End date as ISO string (e.g., '2024-12-31').
        Default: today
    freq:
        Temporal aggregation frequency. Each period is a calendar period,
        labelled by its start date in the output ``date`` column:
        - 'Original': Original data (composites from source satellites)
        - 'ME': Monthly
        - 'QE': Quarterly
        - 'YE': Yearly
    stats:
        Statistics to compute. Options:
        - 'mean': Mean value (default)
        - 'median': Median value
        - 'min': Minimum value
        - 'max': Maximum value
        - 'std': Standard deviation
        - 'sum': Sum of values
        - 'count': Pixel count
    include_geometry:
        If True, return GeoDataFrame with geometry column.
        If False, return pandas DataFrame.
    mask_cropland:
        If False, do not mask non-cropland areas. GEE uses Dynamic World;
        local uses the selected landcover_source.
    landcover_source:
        Local only: 'worldcover' (default, static class 40) or 'esri'
        (annual 2017–2025 maps, class 5). GEE always uses Dynamic World.
    provider:
        Local MODIS provider: 'laads' (default, NASA OPeNDAP subsets),
        'planetary_computer', or 'earthdata' (full HDF downloads). NASA
        providers require Earthdata Login. Full HDF downloads additionally
        require ``evy[earthdata]``. Explicit GEE calls need no provider argument.
        Land cover still comes from Planetary Computer.
    scale:
        GEE only. Resolution in meters. Default depends on source:
        - MODIS: 250m (native resolution)
        - Sentinel-2: 10m (native resolution)
    export_to_drive:
        GEE only. If True, export results to Google Drive instead of
        returning them. Deprecated; use :func:`export_zonal_stats_to_drive`.
    drive_folder:
        GEE only. Google Drive folder name for exports. Default: 'evy_exports'.
    project:
        GEE only. Google Earth Engine project ID. If None, uses the default
        or the GEE_PROJECT environment variable.

    Returns
    -------
    pd.DataFrame or gpd.GeoDataFrame or str
        If export_to_drive=False: Zonal statistics with columns (identical
        for both backends):
        - 'date': Start of the period (or observation date for 'Original')
        - ``zone_col``: Zone identifier (the user's original column name)
        - 'mean', 'std', etc.: One column per requested statistic
        - 'geometry': Only if include_geometry=True, in the CRS of
          ``boundaries``

        If export_to_drive=True: Task ID string for the export task

    Raises
    ------
    TypeError
        If boundaries is not a GeoDataFrame, or an unknown keyword is passed.
    ValueError
        If zone_col is absent, or a backend, provider, source, frequency,
        statistic, or backend-specific option is unsupported. Loader and
        upstream service errors propagate, including during lazy computation.
    """
    request = normalize_request(
        boundaries,
        zone_col=zone_col,
        backend=backend,
        source=source,
        start_date=start_date,
        end_date=end_date,
        freq=freq,
        stats=stats,
        include_geometry=include_geometry,
        mask_cropland=mask_cropland,
        landcover_source=landcover_source,
        provider=provider,
        scale=scale,
        project=project,
    )
    if request.backend == "local" and (export_to_drive or drive_folder is not None):
        raise ValueError("Drive export requires backend='gee'")
    if export_to_drive:
        warnings.warn(
            "zonal_stats(export_to_drive=True) is deprecated; use "
            "export_zonal_stats_to_drive() instead.",
            DeprecationWarning,
            stacklevel=2,
        )
        return _execute_gee(request, drive_folder=drive_folder or "evy_exports")
    return _execute_request(request)


def export_zonal_stats_to_drive(
    boundaries: gpd.GeoDataFrame,
    *,
    zone_col: str,
    source: Literal["modis", "sentinel2"] = "modis",
    start_date: str | None = None,
    end_date: str | None = None,
    freq: str = "ME",
    stats: str | list[str] = "mean",
    mask_cropland: bool = True,
    scale: int | None = None,
    drive_folder: str = "evy_exports",
    project: str | None = None,
) -> str:
    """Export GEE zonal statistics to Drive and return its asynchronous task ID.

    Parameters
    ----------
    boundaries : geopandas.GeoDataFrame
        Georeferenced zone polygons.
    zone_col : str
        Zone identifier, excluding reserved output names.
    source : str
        ``"modis"`` or ``"sentinel2"``.
    start_date, end_date : str, optional
        Inclusive ISO calendar dates. Defaults to the past year through today.
    freq : str
        ``"Original"``, ``"ME"``, ``"QE"``, or ``"YE"``.
    stats : str or list of str
        Supported statistics in their requested output order.
    mask_cropland : bool
        Restrict to Dynamic World cropland before temporal aggregation.
    scale : int, optional
        GEE pixel resolution in meters. Defaults to 250 for MODIS or 10 for Sentinel-2.
    drive_folder : str
        Destination folder in Google Drive.
    project : str, optional
        GEE project used for execution.

    Returns
    -------
    str
        Task ID accepted by :func:`evy.check_task_status`.

    Raises
    ------
    ValueError
        If request options are invalid.
    RuntimeError
        If GEE initialization fails.
    """
    if not isinstance(drive_folder, str) or not drive_folder:
        raise ValueError("drive_folder must be a non-empty string")
    request = normalize_request(
        boundaries,
        zone_col=zone_col,
        backend="gee",
        source=source,
        start_date=start_date,
        end_date=end_date,
        freq=freq,
        stats=stats,
        mask_cropland=mask_cropland,
        scale=scale,
        project=project,
    )
    return _execute_gee(request, drive_folder=drive_folder)


def _execute_request(request: ZonalRequest) -> pd.DataFrame | gpd.GeoDataFrame:
    if request.backend == "local":
        from evy._zonal_local import _zonal_stats_local

        return _zonal_stats_local(
            boundaries=request.boundaries,
            zone_col=request.zone_col,
            start_date=request.start_date,
            end_date=request.end_date,
            freq=request.freq,
            stats=list(request.stats),
            include_geometry=request.include_geometry,
            mask_cropland=request.mask_cropland,
            landcover_source=request.landcover_source,
            provider=request.provider,
        )
    return _execute_gee(request)


def _execute_gee(request: ZonalRequest, *, drive_folder: str | None = None):
    boundaries = request.boundaries
    zone_col = request.zone_col
    source = request.source
    start_date, end_date = request.start_date, request.end_date
    freq, stats = request.freq, list(request.stats)
    mask_cropland = request.mask_cropland
    include_geometry = request.include_geometry
    scale, project = request.scale, request.project
    _ensure_initialized(project)

    logger.info(
        f"Computing zonal stats for EVI from {source.upper()} "
        f"({start_date} to {end_date})"
    )

    remote_zone_col = "_evy_zone" if zone_col == "geo" else zone_col
    boundaries_with_id = boundaries[[zone_col, boundaries.geometry.name]].copy()
    if boundaries_with_id.geometry.name != "geometry":
        boundaries_with_id = boundaries_with_id.rename_geometry("geometry")
    boundaries_with_id["_evy_boundary_id"] = range(len(boundaries_with_id))
    remote_boundaries = boundaries_with_id.rename(columns={zone_col: remote_zone_col})
    tolerance = min(scale / 2, 100)
    features = _gdf_to_ee_feature_collection(remote_boundaries, tolerance=tolerance)
    region = features.geometry()

    # GEE end dates are exclusive; add one day so end_date is included,
    # matching the local backend's inclusive STAC search.
    ee_end = (pd.Timestamp(end_date) + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    reducer = _build_reducer(stats)

    if drive_folder is not None:
        ic = _prepare_gee_collection(
            source, start_date, ee_end, region, mask_cropland, freq
        )
        fc = _compute_zonal_stats(ic, features, reducer, scale)
        filename = _generate_export_filename(source, start_date, end_date)
        from evy._convert import export_to_drive as _export

        # Apply the output contract server-side, so the file on Drive has the
        # same columns as the returned DataFrame.
        cols = ["date", zone_col, *stats]
        gee_cols = [
            "date",
            remote_zone_col,
            *(_GEE_STAT_NAMES.get(s, s) for s in stats),
        ]
        fc = fc.select(gee_cols, cols, False)
        return _export(fc, filename, drive_folder or "evy_exports", selectors=cols)

    frames = []
    for batch_start, batch_end in _gee_date_batches(start_date, ee_end, freq):
        ic = _prepare_gee_collection(
            source, batch_start, batch_end, region, mask_cropland, freq
        )
        for offset in range(0, len(remote_boundaries), _GEE_ZONE_BATCH_SIZE):
            zone_batch = remote_boundaries.iloc[offset : offset + _GEE_ZONE_BATCH_SIZE]
            logger.info(
                "Fetching Earth Engine batch %s to %s, zones %d-%d",
                batch_start,
                batch_end,
                offset + 1,
                offset + len(zone_batch),
            )
            batch_features = _gdf_to_ee_feature_collection(
                zone_batch, tolerance=tolerance
            )
            frames.append(
                fc_to_dataframe(
                    _compute_zonal_stats(ic, batch_features, reducer, scale)
                )
            )
    df = pd.concat(frames, ignore_index=True).rename(
        columns={remote_zone_col: zone_col}
    )
    if include_geometry:
        df = _join_geometries(df, boundaries_with_id)
    result = _to_output_contract(df, zone_col, stats, include_geometry)
    result.attrs["evy"] = provenance(
        backend="gee",
        provider="gee",
        source=source,
        start_date=start_date,
        end_date=end_date,
        quality_policy=(
            "SummaryQA <= 1; DetailedQA VI quality <= 1; no snow/ice"
            if source == "modis"
            else "SCL excludes 3, 7, 8, 9, 10; scene cloud percentage < 50"
        ),
        mask_cropland=mask_cropland,
        landcover_source="dynamic_world" if mask_cropland else None,
        landcover_policy="annual mode; years before 2015 use 2015"
        if mask_cropland
        else None,
        crop_class=4 if mask_cropland else None,
        temporal_aggregation="none" if freq == "Original" else "median",
        frequency=freq,
        spatial_statistics=stats,
        spatial_weighting="Earth Engine reduceRegions reducer weighting",
        scale=scale,
        boundary_simplification_projected_m=tolerance,
        zone_col=zone_col,
        geometry_crs=str(boundaries.crs),
    )
    return result


def _to_output_contract(
    df: pd.DataFrame, zone_col: str, stats: list[str], include_geometry: bool
) -> pd.DataFrame | gpd.GeoDataFrame:
    """Keep only contract columns from GEE output, in a fixed order.

    GEE names the standard deviation ``stdDev`` and passes every boundary
    attribute through; both are normalized here to match the local backend.
    """
    df = df.rename(columns={v: k for k, v in _GEE_STAT_NAMES.items()})
    cols = ["date", zone_col, *stats] + (["geometry"] if include_geometry else [])
    return df.reindex(columns=cols)


def _join_geometries(df: pd.DataFrame, gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """
    Join geometries back from original boundaries after server-side computation.

    Since geometries are stripped server-side to avoid payload limits,
    we use the _evy_boundary_id to join them back client-side when needed.

    Parameters
    ----------
    df : pd.DataFrame
        DataFrame with zonal statistics (no geometry)
    gdf : gpd.GeoDataFrame
        Original boundaries with geometry

    Returns
    -------
    gpd.GeoDataFrame
        DataFrame with geometry column joined from original boundaries
    """
    join_key = "_evy_boundary_id"

    if df.empty:
        return gpd.GeoDataFrame(df, geometry=gpd.GeoSeries(crs=gdf.crs))
    if join_key not in df.columns:
        raise RuntimeError("Earth Engine results are missing boundary identifiers")

    if join_key not in gdf.columns:
        # Add boundary ID to the original GeoDataFrame
        gdf = gdf.copy()
        gdf[join_key] = range(len(gdf))

    # Create geometry lookup from original boundaries
    geom_lookup = gdf.set_index(join_key).geometry

    # Join geometries using the boundary ID
    return gpd.GeoDataFrame(
        df,
        geometry=df[join_key].map(geom_lookup),
        crs=gdf.crs,
    )


def _build_reducer(stats: list[str]):
    """Build combined reducer for multiple statistics."""
    reducer_map = {
        "mean": ee.Reducer.mean(),
        "median": ee.Reducer.median(),
        "min": ee.Reducer.min(),
        "max": ee.Reducer.max(),
        "std": ee.Reducer.stdDev(),
        "sum": ee.Reducer.sum(),
        "count": ee.Reducer.count(),
    }

    unweighted = {"min", "max", "count"}
    ordered = sorted(stats, key=lambda name: name in unweighted)
    selected_reducers = [reducer_map[s] for s in ordered]
    return reduce(lambda a, b: a.combine(b, sharedInputs=True), selected_reducers)


def _compute_zonal_stats(ic, features, reducer, scale: int):
    """
    Compute zonal statistics for each image in the collection.

    Maps over images, reduces per zone, flattens results.
    Geometries are stripped server-side to avoid exceeding GEE's 10MB payload limit.
    """

    def reduce_image(image):
        date = image.date().format("YYYY-MM-dd")

        stats = image.reduceRegions(
            collection=features,
            reducer=reducer,
            scale=scale,
        )

        # Strip geometries server-side to reduce payload size
        # Geometries are only needed for reduction, not in the output
        # They can be joined back client-side using _evy_boundary_id
        def strip_geometry(feature):
            return ee.Feature(None, feature.toDictionary()).set("date", date)

        return stats.map(strip_geometry)

    all_stats = ic.map(reduce_image)
    return all_stats.flatten()


def _prepare_gee_collection(source, start_date, end_date, region, mask_cropland, freq):
    """Load and process one independent Earth Engine date batch."""
    ic = (
        _load_modis_collection(start_date, end_date, region)
        if source == "modis"
        else _load_sentinel2_collection(start_date, end_date, region)
    )
    if mask_cropland:
        ic = apply_cropland_mask(ic, region)
    if freq != "Original":
        ic = _aggregate_temporal(ic, start_date, end_date, freq)
    return ic


def _gee_date_batches(start_date: str, end_date: str, freq: str):
    """Split an exclusive GEE date range without splitting aggregate periods."""
    start = pd.Timestamp(start_date)
    end = pd.Timestamp(end_date)

    if freq == "Original":
        batches = []
        while start < end:
            batch_end = min(start + pd.DateOffset(months=_GEE_BATCH_MONTHS), end)
            batches.append((start.strftime("%Y-%m-%d"), batch_end.strftime("%Y-%m-%d")))
            start = batch_end
        return batches

    period, period_months = _GEE_PERIODS[freq]
    periods = pd.period_range(start, end - pd.Timedelta(days=1), freq=period)
    periods_per_batch = max(1, _GEE_BATCH_MONTHS // period_months)
    batches = []
    for offset in range(0, len(periods), periods_per_batch):
        group = periods[offset : offset + periods_per_batch]
        batch_start = max(start, group[0].start_time)
        # Use the next period boundary directly, avoiding timestamp-resolution rounding.
        batch_end = min(end, (group[-1] + 1).start_time)
        batches.append(
            (batch_start.strftime("%Y-%m-%d"), batch_end.strftime("%Y-%m-%d"))
        )
    return batches


def _aggregate_temporal(ic, start_date: str, end_date: str, freq: str):
    """
    Aggregate ImageCollection into calendar-period median composites.

    Periods are calendar months, quarters, or years (not offsets from
    ``start_date``), and each composite is stamped with its period start.
    This matches the local backend's ``MS``/``QS``/``YS`` resampling.
    """
    period, months = _GEE_PERIODS[freq]
    # end_date is exclusive here (caller already added one day).
    last_day = pd.Timestamp(end_date) - pd.Timedelta(days=1)
    period_starts = [
        p.start_time.strftime("%Y-%m-%d")
        for p in pd.period_range(start_date, last_day, freq=period)
    ]

    def composite(period_start):
        start = ee.Date(period_start)
        filtered = ic.filterDate(start, start.advance(months, "month"))
        return filtered.median().set("system:time_start", start.millis())

    return ee.ImageCollection.fromImages(ee.List(period_starts).map(composite))


def _generate_export_filename(source: str, start_date: str, end_date: str) -> str:
    """Generate a descriptive filename for exports."""
    start_short = start_date.replace("-", "")[:6]
    end_short = end_date.replace("-", "")[:6]

    return f"evi_{source}_zonal_stats_{start_short}_{end_short}"
