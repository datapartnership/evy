# Configure data access and caching

Choose a provider before running remote-data examples. The quickstart and
introductory recipes explicitly use Planetary Computer without account setup.

## Select a provider

| Selection | Computation | Credentials | Transfer behavior |
|---|---|---|---|
| MODIS with omitted provider, or `provider="laads"` | Local | Earthdata Login | EVI and QA windows through NASA LAADS OPeNDAP |
| `provider="planetary_computer"` | Local | None | Public STAC discovery and raster window reads |
| `provider="earthdata"` | Local | Earthdata Login | Full NASA HDF tiles, then local window reads |
| `backend="gee"` | Google Earth Engine | GEE credentials and a registered project | Server-side computation and tabular results |

Sentinel-2 uses GEE. The local pipeline supports MODIS Terra and Aqua v061.
Planetary Computer can have different observation availability from NASA.
No provider is silently substituted after a failure.

To select public MODIS access explicitly:

```python
import evy

boundaries = evy.get_boundaries("SMR", admin_level=1)
df = evy.zonal_stats(
    boundaries,
    zone_col="shapeName",
    provider="planetary_computer",
    start_date="2023-01-01",
    end_date="2023-01-31",
)
```

Local providers share quality filtering and EVI scaling. GEE uses a different
quality policy and Dynamic World crop masks. Local crop masks use WorldCover
2021 by default, or annual Esri maps with `landcover_source="esri"`. See the
[methodology](design-decisions.md) before comparing results across backends.

## Configure NASA Earthdata Login

1. Create an account at [Earthdata Login](https://urs.earthdata.nasa.gov/).
2. Save credentials once from Python:

   ```python
   import earthaccess
   earthaccess.login(persist=True)
   ```

evy library calls reuse configured credentials without prompting.
`EARTHDATA_TOKEN`, or `EARTHDATA_USERNAME` and `EARTHDATA_PASSWORD`, take
precedence over `.netrc` credentials.

LAADS requires rasterio/GDAL with the NetCDF driver. It does not require HDF4.
The default call is equivalent to selecting `provider="laads"` explicitly.
Subset reads happen when lazy data is computed, with at most four concurrent
transfers.

For full HDF downloads, install the optional reader:

```bash
pip install 'evy[earthdata]'
```

In a source checkout, use `uv sync --extra earthdata` instead. Then select
`provider="earthdata"` on `load_modis`, `load_evi`, `zonal_stats`, or
`cached_zonal_stats`. This path uses pyhdf independently of GDAL's HDF4 driver.
Allow several hundred MB per tile and observation. Missing tiles download in
batches of at most four transfers.

## Configure Google Earth Engine

1. Register your project for Earth Engine access through
   [Earth Engine](https://code.earthengine.google.com).
2. Acquire credentials in the Python environment where you installed evy:

   ```bash
   earthengine authenticate
   ```

3. Initialize evy with that project's ID:

   ```python
   import evy
   evy.authenticate(project="your-project-id")
   ```

`evy.authenticate` initializes existing credentials. It does not open an
interactive login flow. `GEE_PROJECT` supplies a default project ID, not
credentials. An explicit `project` argument selects the project for that call.
GEE initialization is process-wide. Run concurrent jobs for different projects
in separate processes.

Use `backend="gee"` for server-side MODIS computation. Sentinel-2 selects GEE
when `backend` is omitted. Local provider selection does not apply to GEE.

## Manage caches

Set `EVY_CACHE_DIR` before importing evy to choose a shared cache root.
Otherwise evy uses the platform user-cache directory, such as
`~/Library/Caches/evy` on macOS or `~/.cache/evy` on Linux.

| Subdirectory | Contents | Invalidation |
|---|---|---|
| `boundaries` | GeoBoundaries files | `evy.clear_cache()` or `evy.clear_cache(iso3="KEN")` |
| `zonal` | Parquet statistics | `evy.clear_zonal_cache()` or `recompute=True` on a cached call |
| `laads` | Validated NASA pixel subsets | Remove manually after lazy computations finish |
| `earthdata` | Completed NASA HDF tiles | Remove manually after lazy computations finish |

`clear_zonal_cache` does not remove source pixels or boundary files.
`cache_dir=` on `cached_zonal_stats` and `clear_zonal_cache` overrides the
statistics directory itself.

Statistics keys include resolved request parameters, geometry, CRS, and the
association between each zone identifier and its polygon. Cache hits preserve
the requested statistic-column order. An explicit `cache_key` overrides normal
identity, so reuse it only when the calls intentionally share the same result.

Cached results do not detect upstream data changes. Use `recompute=True` or
clear the statistics cache when you need a fresh result. NASA providers still
perform authentication and discovery when computing new statistics, even when
source files are cached. They are not fully offline providers.

## Size local jobs

Local loading is lazy, but statistics and GeoTIFF export read pixels. Split
large regions and long date ranges to limit downloads and memory use. Temporal
medians require input and intermediate arrays beyond the final output size.
Local extraction batches results, but its batch target is not a peak-memory
limit. GEE is an alternative for server-side processing after its prerequisites
are configured.
