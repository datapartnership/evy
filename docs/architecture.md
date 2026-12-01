# Architecture

This guide explains how a request becomes a raster or a statistics table. It is
for contributors changing providers, processing methods, or public contracts.
The [methodology guide](design-decisions.md) explains the scientific choices.

## Request ownership

`zonal_stats` and `cached_zonal_stats` share the frozen internal `ZonalRequest`
model in `_request.py`. Request construction resolves dates, backend, and
provider defaults and validates the supported combinations. Validation happens
before remote I/O or a statistics-cache lookup, so a cache hit does not bypass
the public argument contract.

Zone identifiers occupy the same output schema as dates and statistics.
Reserved names are rejected before execution instead of being overwritten.
The request also preserves statistic order, while cache identity can treat
that order as irrelevant to the numerical computation.

The shared executor in `zonal.py` dispatches the resolved request to local or
GEE computation. New options belong at the request boundary when they affect
both cached and uncached behavior. Provider-specific I/O stays in the provider
adapter.

## Local data flow

The public local workflow has two entry points. `load_evi` returns processed
pixels. `zonal_stats` returns statistics computed from those pixels.

```text
load_modis
    -> Dataset with evi_raw and qa, dimensions (time, y, x)
prepare_evi
    -> quality-filtered, scaled, optionally crop-masked DataArray
aggregate_temporal
    -> per-pixel calendar-period median, or original observations
_extract_zonal
    -> statistics for each zone and time step
_normalize_output
    -> date, zone identifier, requested statistics, optional geometry
```

`load.py` selects the provider. `_laads.py` reads NASA OPeNDAP windows.
`_earthdata.py` discovers NASA granules and implements full-HDF downloads.
Planetary Computer discovery and odc-stac loading live in `load.py`.
Adapters normalize raw data to the same xarray shape so `_process.py` can remain
pure transformations without provider I/O.

Local providers select composites by their start date inside the inclusive
request range. An overlapping source item is not sufficient if its start is
outside that range. No selected observations raises `NoDataError` rather than
returning an unusable empty time axis. `EmptyStacResultError` is the compatible
Planetary Computer subclass.

Land-cover rasters align to the EVI grid before masking. WorldCover defaults
to the fixed 2021 map. Annual Esri maps are selected by each observation's year.
The crop mask is applied before temporal aggregation.

`_zonal_local.py` computes blocks before passing raster slices to exactextract.
This avoids repeating lazy downloads for each zone. The block estimate includes
raw EVI, QA, and processed inputs to the temporal median. Library buffers and
periods too large for one block can raise peak memory. The [data-access guide](data-access.md#size-local-jobs)
explains how callers can split work.

## GEE execution

The GEE path builds remote image collections, masks observations, computes
calendar composites, and reduces them over zones. It batches dates without
splitting aggregation periods and fetches zones in groups. `_convert.py`
converts the remote features into a DataFrame. Output normalization maps reducer
names, drops internal fields, and restores geometry in the input CRS.

GEE authentication is process-wide. `_auth.py` tracks the selected project,
not just whether initialization has happened. Credential acquisition is a
separate user action described in the [GEE setup guide](data-access.md#configure-google-earth-engine).
Concurrent work using different projects belongs in separate processes.

`export_zonal_stats_to_drive` submits a GEE export and returns a task-ID string.
The old `zonal_stats(export_to_drive=True)` form is a deprecated compatibility
path. Keep asynchronous export separate from tabular result consumption.

## Cache ownership

`cache.py` owns the statistics-cache wrapper and cache-root resolution.
`boundaries.py` owns downloaded boundary files. Provider adapters own their
source-pixel caches. Clearing statistics does not remove boundary or pixel data.

Statistics keys include the normalized request and the input geometry, CRS,
and zone-to-geometry association. Changes to polygon shape therefore invalidate
the result even when total extent and zone labels remain unchanged. Cache hits
are projected into the requested column order before returning.

A cache entry does not prove that a remote dataset has remained unchanged.
Callers can force recomputation. Processing-schema changes invalidate normal
statistics keys. Explicit user keys deliberately override automatic identity.

## Results and provenance

Tabular output is a pandas DataFrame or a GeoDataFrame when geometry is
requested. Geometry uses the input boundaries' CRS. Raster output retains its
native raster CRS and grid. Matching schemas across backends do not guarantee
matching quality masks, land cover, coverage, or pixel weighting.

Processing metadata lives in `attrs["evy"]` on raster and tabular outputs.
It records the provider, quality and crop-mask choices, temporal aggregation,
and processing version. GeoTIFF export stores the record in the JSON
`evy_provenance` tag. Preserve that metadata with research results and record
any custom transformations that follow evy processing.

## Change the appropriate boundary

When adding a provider, return the existing raw xarray contract and use the
shared empty-observation policy. Keep authentication, retries, and downloads
inside the adapter. Exercise the adapter with small fixtures or mocked service
boundaries, then check its result through the shared processing pipeline.

When changing a scientific method, update processing provenance, cache
invalidation, methodology, and numerical tests together. Test masks and temporal
aggregation before zonal extraction so failures identify the affected stage.

When adding public options, update request validation, both cached and uncached
paths, output normalization, and the API reference. Preserve compatibility as
described in the [contributor guide](CONTRIBUTING.md#public-api-and-compatibility).
