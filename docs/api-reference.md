# API Reference

This page documents evy's public API — the functions and constants exported from the top-level `evy` module. Everything below is reachable as `evy.<name>` without importing submodules.

Symbols beginning with `_` are internal and not part of the public contract. They are intentionally excluded from this reference.

**Default change:** MODIS now uses `backend="local", provider="laads"` when
omitted. Sentinel-2 continues to use GEE. To preserve a previous GEE workflow,
pass `backend="gee"`; to preserve local PC access, pass
`provider="planetary_computer"`. Backend choices use different crop masks as
described below, so changing backends can change masked statistics.

## Backend support

| Backend | Sources | Authentication | Large jobs |
|---|---|---|---|
| `"gee"` | MODIS, Sentinel-2 | Google Earth Engine | `export_zonal_stats_to_drive` |
| `"local"` | MODIS | None with Planetary Computer; Earthdata Login with `provider="laads"` or `"earthdata"` | Split large regions or date ranges |

The GEE backend uses Dynamic World for cropland masking. The local backend defaults to ESA WorldCover and also supports annual Esri/Impact Observatory maps with `landcover_source="esri"`, so masked results are not expected to match pixel-for-pixel.

Provider setup, credential acquisition, download behavior, and cache management
are documented in [data access and caching](data-access.md).

## Output contract

`zonal_stats` and `cached_zonal_stats` return `date`, the requested `zone_col`, and one column per requested statistic, in requested order. `date` is the observation date for `"Original"` or the first day of an aggregated calendar period. When `include_geometry=True`, the result is a GeoDataFrame with geometry in the input boundaries' CRS.

Results retain processing provenance in `attrs["evy"]`. GeoTIFF exports write
that record to a JSON `evy_provenance` tag. On tables the record is a
dictionary. On rasters it is a JSON string, so datasets save to netCDF: read it
with `json.loads(data.attrs["evy"])`.

## Arguments and errors

Dates on local raster loaders and `zonal_stats` are ISO `YYYY-MM-DD` strings;
start and end dates are inclusive. Statistics default to `"mean"`, frequency to
`"ME"`, and cropland masking to `True`. Supported frequencies are `"Original"`,
`"ME"`, `"QE"`, and `"YE"`. Supported statistics are `"mean"`, `"median"`,
`"min"`, `"max"`, `"std"`, `"sum"`, and `"count"`; pass a string or list.
`zone_col` must not collide with reserved output or internal names. These include
`date`, `geometry`, statistic names, `stdDev`, `stdev`, and `_evy_boundary_id`. Rename a conflicting
identifier column before the call. Row order is not guaranteed;
sort by date and zone when comparing results. Missing/masked data can produce
NaN statistics. Counts and sums depend on each backend's pixel weighting.

| Entry point | Result | Errors callers can handle |
|---|---|---|
| `zonal_stats` | DataFrame or GeoDataFrame with `include_geometry=True`; deprecated `export_to_drive=True` returns a GEE task ID | `TypeError` for non-GeoDataFrame boundaries or unknown keywords; `ValueError` for missing zone columns and unsupported options/combinations |
| `export_zonal_stats_to_drive` | GEE task ID string | Request-validation and GEE errors |
| `cached_zonal_stats` | Same tabular schema as `zonal_stats`; no Drive export | Forwarded processing errors; filesystem errors for cache reads/writes |
| `load_modis` | Lazy Dataset with `evi_raw` and `qa`, dimensions `(time, y, x)` and native raster CRS | `NoDataError` for no selected observations, with compatible `EmptyStacResultError` for Planetary Computer; `ValueError` for unknown providers; `RuntimeError` for NASA authentication/download failures |
| `load_evi` | Lazy, quality-filtered and scaled EVI DataArray, dimensions `(time, y, x)` | Loader errors and `ValueError` for unsupported land-cover selection |
| `export_geotiff` | List of written `Path` objects | `TypeError` for non-DataArray input; `ValueError` for missing CRS or invalid dimensions/names; `FileExistsError` instead of overwriting files |

Provider selection is `"laads"`, `"planetary_computer"`, or `"earthdata"`.
Local processing supports MODIS; Sentinel-2 requires GEE. `scale`,
`export_to_drive`, `drive_folder`, and `project` are GEE-only options. NASA or
STAC errors can occur when lazy rasters are computed rather than when loaded.
Upstream network/GDAL errors may propagate; the table is not an exhaustive list
of third-party exceptions.

Local raw EVI is scaled by 0.0001. Local processed EVI excludes values outside
[-0.2, 1.0] and poor-quality pixels. GEE uses the quality policy described in
the [methodology](design-decisions.md#quality-masking). Calendar composites use pixel-wise temporal medians
before spatial statistics. Identical output schemas do not imply identical
coverage, masks, or numerical weighting across providers/backends.

Public API compatibility and the deprecation policy are described in the
[contributor guide](CONTRIBUTING.md#public-api-and-compatibility).

`export_zonal_stats_to_drive` submits a GEE export and always returns a task-ID
string. The legacy `zonal_stats(export_to_drive=True)` form remains available
with a `DeprecationWarning`.

## Boundaries

```{autodoc2-object} evy.boundaries.get_boundaries
```

```{autodoc2-object} evy.boundaries.load_boundaries
```

```{autodoc2-object} evy.boundaries.clear_cache
```

## Collections & Authentication

```{autodoc2-object} evy.collections.list_collections
```

```{autodoc2-object} evy._auth.authenticate
```

```{autodoc2-object} evy._auth.is_authenticated
```

```{autodoc2-object} evy._convert.check_task_status
```

## Zonal Statistics

```{autodoc2-object} evy.zonal.zonal_stats
```

```{autodoc2-object} evy.zonal.export_zonal_stats_to_drive
```

```{autodoc2-object} evy.cache.cached_zonal_stats
```

```{autodoc2-object} evy.cache.clear_zonal_cache
```

```{autodoc2-object} evy.load.load_modis
```

```{autodoc2-object} evy.load.load_landcover
```

```{autodoc2-object} evy._errors.NoDataError
```

```{autodoc2-object} evy._errors.EmptyStacResultError
```

```{autodoc2-object} evy._zonal_local.compute_zonal_stats
```

(raster-loading-and-geotiff-export)=
## Raster loading and GeoTIFF export

The [GeoTIFF export recipe](../notebooks/recipes/geotiff-export.ipynb) contains
EVI, land-cover, and binary crop-mask examples. `load_evi` returns filtered pixels
without zonal or temporal aggregation. Provider prerequisites are described in
[data access and caching](data-access.md).

Esri/Impact Observatory v003 maps cover 2017–2025 and use class 5 for crops.
They are read from the public assets linked by the
[Esri Land Cover Explorer](https://livingatlas.arcgis.com/landcoverexplorer/).
Planetary Computer's `io-lulc-annual-v02` collection currently stops at 2023,
so evy uses Esri's tile index and downloads for this source. Unavailable years
raise an error; evy does not substitute a different year's map.

For zonal statistics, use `landcover_source="esri"` with `backend="local"`
in `zonal_stats` or `cached_zonal_stats`. Annual crop masks are matched to
each observation **before** temporal aggregation. WorldCover remains the
default; GEE continues to use Dynamic World. Cache entries distinguish sources.

Exports preserve CRS, grid, and nodata and never overwrite existing files.
Native Esri rasters use 10 m pixels in the first intersecting tile's UTM CRS;
EVI exports retain the MODIS grid. Rasters cover the boundary **bounding box**,
not a polygon-clipped area. Loading is lazy, but exporting reads pixels;
split large regions and date ranges to keep memory and downloads manageable.

```{autodoc2-object} evy.load.load_evi
```

```{autodoc2-object} evy.export.export_geotiff
```

## Phenology

```{autodoc2-object} evy.phenology.calculate_phenology
```

```{autodoc2-object} evy.phenology.detect_growing_seasons
```

```{autodoc2-object} evy.phenology.extract_phenology
```

```{autodoc2-object} evy.phenology.preprocess_series
```

```{autodoc2-object} evy.phenology.get_growing_season
```

```{autodoc2-object} evy.phenology.filter_growing_season
```

## Visualization

```{autodoc2-object} evy.viz.plot_seasonality
```

```{autodoc2-object} evy.viz.plot_seasonality_by_region
```

```{autodoc2-object} evy.viz.plot_time_series
```

```{autodoc2-object} evy.viz.plot_time_series_by_region
```

```{autodoc2-object} evy.viz.plot_choropleth
```

## Constants

These module-level constants are convenience aliases for common values. They are documented inline here rather than via autodoc2, which does not render string constants cleanly.

| Name | Value | Meaning |
|---|---|---|
| `evy.ORIGINAL` | `"Original"` | No aggregation; one row per source composite |
| `evy.MONTHLY` | `"ME"` | Calendar months (default for `zonal_stats`); `date` is the first day of the month |
| `evy.QUARTERLY` | `"QE"` | Calendar quarters; `date` is the first day of the quarter |
| `evy.YEARLY` | `"YE"` | Calendar years; `date` is 1 January |
| `evy.ANNUAL` | `"YE"` | Alias for `evy.YEARLY` |
| `evy.CRS` | `"EPSG:4326"` | WGS 84 convenience constant; raster outputs retain their native CRS |
