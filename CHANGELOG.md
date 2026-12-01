# Changelog

## Unreleased

### Added

- Shared validated requests for cached and uncached zonal statistics.
- `detect_growing_seasons` for one row per growing season, including seasons that
  cross New Year. Weak cycles (below 35% of the EVI range) merge into their
  neighbours, following MODIS MCD12Q2.
- `export_zonal_stats_to_drive` for GEE exports with a task-ID result.
- `NoDataError` for empty observation selections across local providers.
- Processing provenance on raster and tabular results, retained in GeoTIFF tags.
  On rasters, `attrs["evy"]` is a JSON string so datasets save to netCDF.
- Data-access and contributor architecture guides.
- NASA LAADS OPeNDAP access for Terra and Aqua MODIS, with lazy spatial subsets
  and a validated disk cache.
- Local distribution checks that install the wheel and source archive into
  separate temporary environments and run the offline test suite.
- `just` commands for setup, linting, formatting, testing, package validation,
  and documentation development.
- Release validation of artifacts, clean installations, and Git tag/version
  agreement before PyPI publication.

### Changed

- WorldCover masking defaults to the fixed 2021 map and records its selection.
- `load_modis` and `load_evi` accept only `YYYY-MM-DD` date strings, as
  `zonal_stats` does. Convert `date` or `Timestamp` values with `.isoformat()`.
- `calculate_phenology(group_col=...)` skips zones with fewer than three observed
  months and logs a warning, instead of failing for every zone.
- Introductory recipes consistently select Planetary Computer without account setup.
- `zonal_stats(export_to_drive=True)` is deprecated in favor of
  `export_zonal_stats_to_drive`.
- MODIS defaults to local LAADS processing and requires Earthdata Login.
  Pass `backend="gee"` for the previous GEE workflow or
  `provider="planetary_computer"` for public STAC access. Sentinel-2 still uses GEE.
- Contributor dependencies now use dependency groups. Replace `evy[test]` in a
  checkout with `uv sync --group test`. Notebook tools are in `--group notebooks`;
  the `docs` and `earthdata` installation extras remain available.
- Releases require version tags such as `v1.2.3` or `v1.2.3rc1`.

### Fixed

- Statistics cache keys distinguish geometry, CRS, and zone-to-polygon assignments.
- Cached output preserves requested statistic-column order.
- Zone columns that collide with output or internal names are rejected before I/O.
- Explicit GEE project changes are honored after initialization.
- Empty Planetary Computer selections fail with a contextual no-data error.
- GEE credential instructions, cache paths, output CRS documentation, and the
  phenology recipe now match the implementation.
- The quickstart no longer requires the contributor-only `attaviz` dependency.
- GEE date batches use the next calendar period boundary directly, preventing
  a day from being dropped with newer pandas timestamp precision behavior.

Historical changes remain available in Git history and GitHub releases.
