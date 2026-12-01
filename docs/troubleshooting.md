# Troubleshooting

This page lists common errors you may hit while using evy, organized by the error message or symptom you see. Each entry has the same three parts: **Symptom**, **Cause**, and **Fix**.

If your issue isn't here, please [open an issue](https://github.com/datapartnership/evy/issues).

---

## "Please authorize access to your Earth Engine account"

**Symptom:** When you call any GEE-backed function, Python raises `ee.EEException: Please authorize access to your Earth Engine account by running: earthengine authenticate`.

**Cause:** The current Python environment has never authenticated with Google Earth Engine, or the stored credentials have expired.

**Fix:** Acquire credentials with `earthengine authenticate`, then initialize
with `evy.authenticate(project="your-project-id")`. Follow the
[GEE setup steps](data-access.md#configure-google-earth-engine).
`GEE_PROJECT` supplies the default project ID. It does not authenticate you.

---

## "Earth Engine API has not been used in project"

**Symptom:** `ee.EEException: Earth Engine API has not been used in project <your-project> before or it is disabled.`

**Cause:** The Google Cloud project you're authenticated to has not been registered for Earth Engine access.

**Fix:** Go to [code.earthengine.google.com](https://code.earthengine.google.com), sign in with the same Google account, and follow the prompt to register your project for Earth Engine. After registration, run `evy.authenticate(project="your-project-id")`.

---

## "Computation timed out" or "User memory limit exceeded"

**Symptom:** `zonal_stats` hangs or raises an `ee.EEException` mentioning computation timeouts or memory limits, typically for multi-year analyses over large countries.

**Cause:** Synchronous GEE queries are subject to memory and time limits. Large analyses exceed those limits and must be run as export tasks instead.

**Fix:** Submit the query with `export_zonal_stats_to_drive`. It returns a task
ID. The results are written to Google Drive when the task finishes.

```python
task_id = evy.export_zonal_stats_to_drive(
    boundaries=gdf,
    zone_col="shapeName",
    start_date="2000-01-01",
    end_date="2024-12-31",
    drive_folder="evy_exports",
)
evy.check_task_status(task_id)
```

---

## "not recognized as a supported file format" (local backend, macOS)

**Symptom:** Opening a NASA MODIS HDF4 file directly with rasterio fails with `rasterio.errors.RasterioIOError: '...hdf' not recognized as a supported file format`.

**Cause:** Many rasterio/GDAL distributions do not include an HDF4 driver.

**Fix:** The default LAADS provider reads NetCDF4 subsets without an HDF4
driver. Alternatively, use Planetary Computer's Cloud-Optimized GeoTIFFs:

```python
evy.zonal_stats(..., backend="local", provider="planetary_computer", source="modis")
```

For direct NASA access, install `evy[earthdata]` and use
`evy.load_modis(..., provider="earthdata")` or
`evy.zonal_stats(..., backend="local", provider="earthdata")`.
This reads downloaded HDF4 files with `pyhdf` independently of GDAL's drivers.
If a pyhdf wheel is unavailable on your platform, follow the
[pyhdf installation instructions](https://fhs.github.io/pyhdf/install.html).
The legacy LP DAAC OPeNDAP service mentioned in older documentation was
[retired by NASA](https://www.earthdata.nasa.gov/data/alerts-outages/modis-version-6-1-opendap-access-lp-daac-retired).
The independent LAADS OPeNDAP service used by `provider="laads"` supports
Terra and Aqua and remains a separate access route.

---

## `earthaccess` login prompts repeatedly

**Symptom:** Direct NASA access reports a login failure or a manual login prompts repeatedly.

**Cause:** Credentials are not persisted to `~/.netrc`.

**Fix:** Follow the [Earthdata Login setup](data-access.md#configure-nasa-earthdata-login)
to persist credentials. Check whether environment credentials override the
saved `.netrc` entry.

---

## Stale GeoBoundaries data

**Symptom:** `get_boundaries` returns the same polygons even after GeoBoundaries has published an updated release.

**Cause:** The boundary cache does not automatically detect a new GeoBoundaries
release. It lives under `EVY_CACHE_DIR/boundaries` or the platform evy cache.

**Fix:**

```python
evy.clear_cache()            # clear all cached countries
evy.clear_cache(iso3="KEN")  # clear a single country
```

See [cache locations and invalidation](data-access.md#manage-caches) for the
current paths. The old working-directory `.evy/boundaries` cache is no longer used.

---

## Stale cached zonal statistics

**Symptom:** `cached_zonal_stats` returns an older result after upstream data or code has changed.

**Cause:** Results are cached by input parameters and boundary content. The cache cannot detect changes in remote datasets or evy's implementation.

**Fix:** Clear the zonal-statistics cache and run the request again:

```python
evy.clear_zonal_cache()
```

Pass `cache_dir=` to either function if you use a custom cache location.

---

## "No boundaries found for <ISO3> ADM<N>"

**Symptom:** `get_boundaries` raises `ValueError: No boundaries found for XYZ ADM2. Check ISO3 code and admin level.`

**Cause:** Either the ISO3 country code is wrong or the requested admin level is not published for that country. GeoBoundaries coverage varies — not every country has ADM2 or ADM3 data.

**Fix:** Verify the ISO3 code against the [ISO 3166-1 alpha-3 list](https://en.wikipedia.org/wiki/ISO_3166-1_alpha-3). If the code is correct, try a lower `admin_level`:

```python
evy.get_boundaries("KEN", admin_level=1)  # provinces, available for most countries
```

---

## Local backend runs out of memory on large regions

**Symptom:** The Python process is killed by the OS, or you see `dask` memory warnings when running `zonal_stats(backend="local", ...)` over a country-sized region.

**Cause:** Local computation reads pixels covering the boundary bounding box.
Large regions and temporal median inputs can exceed available RAM. Extraction
batching does not impose a peak-memory limit.

**Fix:** Pick one of:

- Process smaller admin units in a loop (e.g., iterate over ADM1 polygons instead of passing the whole country at once).
- Shorten the date range and process a few years at a time, concatenating results.
- Switch to the GEE backend, which computes server-side and does not download rasters to your machine.

```python
evy.zonal_stats(..., backend="gee")  # runs on Google's infrastructure
```
