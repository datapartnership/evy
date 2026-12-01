# Design Decisions

This page documents the methodological choices baked into evy's defaults: which index, which satellite product, which masks, and which aggregations. It is intended to give researchers the justification they need to defend evy's outputs in a paper or report. Each section ends with a citable anchor.

## Why EVI and not NDVI

The Enhanced Vegetation Index (EVI) uses three bands (blue, red, near-infrared) plus a soil-adjustment factor and two atmospheric-resistance coefficients, whereas NDVI uses only red and NIR. The practical consequence is that EVI is less prone to saturation over dense canopies and less sensitive to aerosol contamination over land. For agricultural and vegetation-health monitoring in cloudy or dusty regions, EVI gives a more faithful signal. NDVI is still a reasonable choice for historical comparisons or for sensors that lack a blue band, but evy does not expose NDVI as a primary output.

*Primary source: [Huete et al. (2002), “Overview of the radiometric and biophysical performance of the MODIS vegetation indices”](https://doi.org/10.1016/S0034-4257(02)00096-2).*

## Which MODIS product

evy uses **MOD13Q1** (Terra) and **MYD13Q1** (Aqua): two 16-day, 250 m products offset to provide observations roughly every eight days after Aqua begins in July 2002. Before then, only Terra observations are available. GEE merges both collections; the local Planetary Computer provider reads the combined `modis-13Q1-061` collection, and `provider="earthdata"` searches both NASA products directly.

The NASA loader reads native sinusoidal grid metadata and retains all pixels
intersecting the projected boundary bounding box. Providers can select different
outermost rows or columns, so pixel comparisons should use identical grid cells
and masks. NASA's native HDF4 fill values are converted to NaN before evy's
shared quality filtering and scaling.

The local backend loads one window: the bounding box of all zones together.
For zones far apart, such as districts in different countries, that window
also covers the land between them. Call `zonal_stats` once per region and
join the results with `pd.concat`, as the multi-country recipe does. In a
two-zone Rwanda test, separate windows read about 34 times fewer raster cells
and gave identical statistics.

*Primary source: the [MOD13 User Guide](https://lpdaac.usgs.gov/documents/103/MOD13_User_Guide_V6.pdf).*

## Quality masking

Quality masking differs with the data delivery path. The GEE backend retains good or marginal pixels according to both `SummaryQA` and the VI-quality bits in `DetailedQA`, and removes pixels carrying the snow/ice flag. The local backend uses the MODIS `pixel_reliability` band across providers and retains values 0 (good) and 1 (marginal), masking snow/ice and cloudy pixels. Masking happens before temporal and zonal aggregation.

## Cropland masking is on by default

When ``mask_cropland=True`` (the default), evy restricts the analysis to pixels classified as cropland. The source of the cropland mask depends on the backend:

- **GEE backend:** Dynamic World (Brown et al., 2022), class 4 (crops).
- **Local backend (default):** ESA WorldCover 2021, class 40 (cropland). The default year is fixed rather than selected from catalog order.
- **Local backend (`landcover_source="esri"`):** Esri/Impact Observatory v003 annual maps, 2017–2025, class 5 (crops). Each observation uses its year's mask before temporal aggregation.

These products do not always agree at the pixel level because they are derived from different sensors with different training data. For paper-ready methodology sections, state which backend was used and cite the corresponding source. If you are comparing results across backends, be aware that a portion of any difference will come from the mask rather than the EVI signal itself. Pass ``mask_cropland=False`` to disable the mask and aggregate over all pixels in the zone.

*Primary sources: [Brown et al. (2022), Dynamic World](https://doi.org/10.1038/s41597-022-01307-4) and [ESA WorldCover](https://esa-worldcover.org/).*

## Monthly aggregation is the default frequency

The default temporal frequency for ``zonal_stats`` is monthly (`"ME"`). The output date is the first day of each calendar month despite the pandas-style alias. Monthly summaries align with common agricultural and food-security reporting cycles while smoothing the source composites into a regular series. The requested statistic controls the spatial summary. Temporal aggregation uses pixel-wise medians before the spatial statistic. Use ``freq="Original"`` when you need every source observation for phenology work, ``"QE"`` for quarterly summaries, and ``"YE"`` for annual summaries.

## TIMESAT-style phenology

Use `detect_growing_seasons` on the original-cadence EVI series for one zone
to analyze individual years. Give it observations before and after the
reporting window so it can follow cycles across New Year. It smooths each
continuous run, finds distinct peaks, and measures green-up and green-down
against the trough on each side of the peak. The defaults require a peak
prominence of 0.05 EVI and a 60-day separation between peaks. A gap over 40
days breaks the series.

A cycle must also rise and fall by at least 35% of the series' smoothed EVI
range, as in the MODIS MCD12Q2 product (Gray et al., 2022). A weaker cycle
merges into its neighbours, so a brief mid-season dip does not split one
season in two. MCD12Q2 also requires 0.1 EVI2 per pixel. evy keeps 0.05,
because zone averages flatten the signal.

`eos` with the default `threshold=0.2` marks dormancy, close to MCD12Q2's 15%
level. In five years of Ugandan cropland it fell one to three months after
the FEWS NET harvest window. Use `threshold=0.5` for mid-greendown, which
MCD12Q2 reports as more stable. Neither date is a harvest date.

Two detected cycles in a zone are not proof of two cropping seasons. They may
be different fields with different calendars. Where one-season and two-season
areas meet, run them separately with settings for each (TIMESAT advises the
same). In bimodal Uganda the 35% rule also removed one weak second season.
Lower `min_relative_amplitude` where seasons are weak but known to exist.
Treat these settings as starting points and validate them against the
vegetation and observation cadence of your study.

evy's phenology module implements a lightweight version of the TIMESAT preprocessing-and-extraction pipeline: outlier removal against a rolling median, Savitzky-Golay smoothing, and amplitude-threshold detection of the start, middle, and end of the growing season. `calculate_phenology` first averages observations by calendar month across years. It rotates that monthly cycle to start at its minimum, then smooths and detects the first season after the minimum. It does not select the largest of multiple seasons or estimate separate seasons for each year. The implementation is a Python port of the algorithmic ideas, not a bit-exact reproduction of the TIMESAT software. For papers that require strict TIMESAT reproducibility, use the original Fortran TIMESAT software and cite it directly.

*Primary source: [Jönsson & Eklundh (2004), “TIMESAT — a program for analyzing time-series of satellite sensor data”](https://doi.org/10.1016/j.compag.2004.05.006).*
*Cycle rules and phenometric levels: [Gray, Sulla-Menashe & Friedl (2022), User Guide to Collection 6.1 MODIS Land Cover Dynamics (MCD12Q2)](https://lpdaac.usgs.gov/documents/1417/MCD12Q2_User_Guide_V61.pdf), §2.2–2.3 and §3.2. Uganda calendar: [FEWS NET Uganda seasonal calendar](https://fews.net/east-africa/uganda).*

## Coordinate reference system

`get_boundaries` and `load_boundaries` return WGS 84 geometries in EPSG:4326.
Zonal-statistics calls accept boundaries with a declared CRS and return geometry
in that input CRS when `include_geometry=True`. Local extraction reprojects
boundaries to the raster grid internally, then reprojects returned geometry back.

Earth Engine simplifies boundaries before sending them for computation. The
Web Mercator tolerance is half the requested analysis scale, capped at 100
projected meters. Returned geometries are the input geometries. The applied
tolerance is recorded in the result metadata.

Raster loaders and GeoTIFF exports retain their raster grid and CRS. MODIS uses
its native grid. Native Esri land-cover loading uses the first intersecting
tile's UTM CRS. `evy.CRS` is a convenience constant for EPSG:4326, not a guarantee
that every output uses that CRS.

## Result provenance

Results carry processing metadata under `attrs["evy"]`. Preserve that record
with the output when reporting results. It identifies the provider, mask
selection, temporal aggregation, and processing version. GeoTIFF exports retain
the record as a JSON `evy_provenance` tag. Local MODIS results also record the
selected source IDs and dates. Local zonal tables record the number of source
observation times feeding each period before pixel masking. Results can differ
across backends in masks, coverage, and pixel weighting.
