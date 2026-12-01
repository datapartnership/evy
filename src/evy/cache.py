"""Disk-cached wrapper around :func:`evy.zonal_stats` for fast recipe iteration.

The function :func:`cached_zonal_stats` is a drop-in replacement for
:func:`evy.zonal_stats` that stores results as parquet on disk, keyed by a
hash of the call arguments. Repeated calls with identical inputs skip the
STAC/GEE round trip and return in milliseconds.
"""

import hashlib
import json
import logging
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Literal, Union

import geopandas as gpd
import pandas as pd
import pyarrow.parquet as pq
from platformdirs import user_cache_dir

from evy._request import normalize_request
from evy._provenance import PROCESSING_VERSION


logger = logging.getLogger(__name__)


def _cache_base() -> Path:
    """Root of all evy caches.

    Honors the ``EVY_CACHE_DIR`` environment variable when set (useful for
    tests and CI). Otherwise uses the platform-native user cache directory
    (``~/Library/Caches/evy`` on macOS, ``~/.cache/evy`` on Linux).
    """
    override = os.environ.get("EVY_CACHE_DIR")
    return Path(override) if override else Path(user_cache_dir("evy"))


def _resolve_cache_dir() -> Path:
    """Resolve the zonal-stats cache directory."""
    return _cache_base() / "zonal"


def _hash_boundaries(boundaries: gpd.GeoDataFrame, zone_col: str) -> str:
    """Fingerprint ordered geometry, associated typed identifiers, and CRS."""
    payload = {
        "crs": boundaries.crs.to_wkt() if boundaries.crs else None,
        "zone_dtype": str(boundaries[zone_col].dtype),
        "zones": [
            (
                type(value).__module__,
                type(value).__qualname__,
                repr(value),
                geometry.wkb_hex,
            )
            for value, geometry in zip(boundaries[zone_col], boundaries.geometry)
        ],
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()[:16]


_SCHEMA_VERSION = 4


def _make_cache_key(
    *,
    boundaries: gpd.GeoDataFrame,
    zone_col: str,
    backend: str,
    source: str,
    start_date: str | None,
    end_date: str | None,
    freq: str,
    stats: str | list[str],
    mask_cropland: bool,
    include_geometry: bool,
    user_key: str | None,
    extra: dict | None = None,
) -> str:
    if user_key is not None:
        return user_key
    stats_norm = sorted([stats] if isinstance(stats, str) else list(stats))
    payload = {
        "schema": _SCHEMA_VERSION,
        "processing_version": PROCESSING_VERSION,
        "extra": extra or {},
        "boundaries": _hash_boundaries(boundaries, zone_col),
        "zone_col": zone_col,
        "backend": backend,
        "source": source,
        "start_date": start_date,
        "end_date": end_date,
        "freq": freq,
        "stats": stats_norm,
        "mask_cropland": mask_cropland,
        "include_geometry": include_geometry,
    }
    serialized = json.dumps(payload, sort_keys=True, default=str)
    return hashlib.sha256(serialized.encode()).hexdigest()[:24]


def cached_zonal_stats(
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
    cache_key: str | None = None,
    cache_dir: Union[str, Path, None] = None,
    recompute: bool = False,
    scale: int | None = None,
    project: str | None = None,
) -> pd.DataFrame | gpd.GeoDataFrame:
    """Disk-cached wrapper around :func:`evy.zonal_stats`.

    Validates requests before cache lookup. On a miss, computes and writes a
    parquet file. On a hit, projects the cached columns into requested order,
    skipping the expensive STAC/GEE round trip.

    Parameters
    ----------
    boundaries, zone_col, backend, source, start_date, end_date, freq, stats, include_geometry, mask_cropland, landcover_source, provider, scale, project
        Forwarded to :func:`evy.zonal_stats` on cache miss. The cache key is
        derived from these arguments, so changing any of them produces a
        different cache file (``project`` is not part of the key, because
        it does not change the result). Drive export is not supported; use
        :func:`evy.export_zonal_stats_to_drive` for that.
    cache_key : str, optional
        Explicit cache key, used verbatim instead of the hash of call
        arguments. Useful when you want to share an entry across slightly
        different invocations or pin a known-good result.
    cache_dir : str or Path, optional
        Override the cache directory. Defaults to the ``EVY_CACHE_DIR``
        environment variable, or the platform user cache directory (e.g.
        ``~/Library/Caches/evy/zonal`` on macOS, ``~/.cache/evy/zonal`` on
        Linux).
    recompute : bool
        Force recomputation, ignoring any cache hit. The fresh result is
        written back to the cache.

    Returns
    -------
    pd.DataFrame or gpd.GeoDataFrame
        Same shape as :func:`evy.zonal_stats`. Returns a
        :class:`~geopandas.GeoDataFrame` iff ``include_geometry=True``.

    Examples
    --------
    >>> import evy
    >>> gdf = evy.get_boundaries('RWA', admin_level=1)
    >>> df = evy.cached_zonal_stats(gdf, zone_col='shapeName', backend='local',
    ...                             start_date='2023-01-01', end_date='2023-12-31')
    >>> df2 = evy.cached_zonal_stats(gdf, zone_col='shapeName', backend='local',
    ...                              start_date='2023-01-01', end_date='2023-12-31')
    # First call: ~minutes. Second call: cache hit, ~milliseconds.
    """
    from evy.zonal import _execute_request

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
    if cache_dir is None:
        cache_dir = _resolve_cache_dir()
    cache_dir = Path(cache_dir)

    key = _make_cache_key(
        boundaries=boundaries,
        zone_col=zone_col,
        backend=request.backend,
        source=request.source,
        start_date=request.start_date,
        end_date=request.end_date,
        freq=request.freq,
        stats=list(request.stats),
        mask_cropland=request.mask_cropland,
        include_geometry=request.include_geometry,
        user_key=cache_key,
        extra={
            "scale": request.scale,
            "landcover_source": request.landcover_source,
            "provider": request.provider,
        },
    )
    cache_file = cache_dir / f"{key}.parquet"

    if cache_file.exists() and not recompute:
        logger.info("cached_zonal_stats: cache hit (%s)", cache_file)
        result = (
            gpd.read_parquet(cache_file)
            if include_geometry
            else pd.read_parquet(cache_file)
        )
        metadata = pq.read_metadata(cache_file).metadata or {}
        if b"evy_provenance" in metadata:
            result.attrs["evy"] = json.loads(metadata[b"evy_provenance"])
            if "spatial_statistics" in result.attrs["evy"]:
                result.attrs["evy"]["spatial_statistics"] = list(request.stats)
        columns = ["date", zone_col, *request.stats]
        if include_geometry:
            columns.append("geometry")
        return result[columns]

    logger.info("cached_zonal_stats: cache miss, computing (%s)", cache_file.name)
    result = _execute_request(request)
    cache_dir.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=cache_dir, suffix=".parquet", delete=False) as staging:
        temporary = Path(staging.name)
    try:
        result.to_parquet(temporary)
        if "evy" in result.attrs:
            table = pq.read_table(temporary)
            metadata = dict(table.schema.metadata or {})
            metadata[b"evy_provenance"] = json.dumps(result.attrs["evy"]).encode()
            pq.write_table(table.replace_schema_metadata(metadata), temporary)
        temporary.replace(cache_file)
    finally:
        temporary.unlink(missing_ok=True)
    logger.info("cached_zonal_stats: wrote %s", cache_file)
    return result


def clear_zonal_cache(cache_dir: Union[str, Path, None] = None) -> int:
    """Remove all cached zonal-stats parquet files.

    Parameters
    ----------
    cache_dir : str or Path, optional
        Override the cache directory. Defaults to the same location used by
        :func:`cached_zonal_stats`.

    Returns
    -------
    int
        Number of files removed.
    """
    if cache_dir is None:
        cache_dir = _resolve_cache_dir()
    cache_dir = Path(cache_dir)
    if not cache_dir.exists():
        return 0
    files = list(cache_dir.glob("*.parquet"))
    for f in files:
        f.unlink()
    logger.info("Removed %d cached zonal-stats files from %s", len(files), cache_dir)
    return len(files)
