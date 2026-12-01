# evy

[![GitHub Release](https://img.shields.io/github/v/release/datapartnership/evy)](https://github.com/datapartnership/evy/releases)
[![License: MPL 2.0](https://img.shields.io/badge/License-MPL_2.0-brightgreen.svg)](https://opensource.org/licenses/MPL-2.0)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)

**evy** is a Python package for fetching, processing, and analyzing Enhanced Vegetation Index (EVI) data from MODIS satellite imagery. It provides a high-level interface to work with vegetation data, enabling researchers and practitioners to monitor vegetation health, compute phenological metrics, and perform zonal statistics with ease.

> **Note:** This package is a work in progress. Features and APIs may change as development continues.

## Features

- **Easy Data Access**: Fetch MODIS EVI subsets from NASA LAADS, with Planetary Computer and GEE alternatives
- **Zonal Statistics**: Compute statistics (mean, median, max, etc.) for specific geometries
- **Temporal Aggregation**: Aggregate data at various temporal frequencies (monthly, yearly, quarterly)
- **Phenology Analysis**: Extract and visualize vegetation growing seasons and phenological patterns
- **Land Cover Masking**: Filter EVI data by land cover classification (e.g., cropland-only analysis)
- **Visualization**: Built-in plotting functions for time series and phenology

## Installation

Using [uv](https://docs.astral.sh/uv/) (recommended):

```bash
uv pip install git+https://github.com/datapartnership/evy.git
```

Or using pip:

```bash
pip install git+https://github.com/datapartnership/evy.git
```

## Documentation

- [Installation](docs/installation.md)
- [Quickstart](notebooks/quickstart.ipynb)
- [Data access and caching](docs/data-access.md)
- [How-to recipes](notebooks/recipes/monthly-aggregation.ipynb)
- [Concepts and methodology](docs/design-decisions.md)
- [API reference](docs/api-reference.md)
- [Troubleshooting](docs/troubleshooting.md)
- [Contributor architecture](docs/architecture.md)

To build and serve the docs locally, run `just docs` (requires `just`, `uv`,
and Python 3). Use `just docs 8080` for another port. Stop with Ctrl+C;
rerun the command after editing the docs to rebuild them. Local development uses
Python 3.11 through `uv`. See the [contributor guide](docs/CONTRIBUTING.md) for
`just setup`, `just check`, and the release process.

## Start with monthly statistics

The [quickstart](notebooks/quickstart.ipynb) uses Planetary Computer explicitly,
so you can try evy without a NASA or Earth Engine account. MODIS calls that omit
`provider` use NASA LAADS and require Earthdata Login. Sentinel-2 uses GEE.

```python
import evy

boundaries = evy.get_boundaries("SMR", admin_level=1)
df = evy.zonal_stats(
    boundaries,
    zone_col="shapeName",
    provider="planetary_computer",
    start_date="2023-01-01",
    end_date="2023-12-31",
)
evy.plot_time_series_by_region(df)
```

See [data access and caching](docs/data-access.md) for provider selection,
authentication, download behavior, and cache management. Backend choices use
different quality and crop masks, so changing backends can change results.

## Export rasters

Use `load_evi` and `export_geotiff` when you need pixels instead of a table.
The [GeoTIFF recipe](notebooks/recipes/geotiff-export.ipynb) exports EVI,
land-cover classes, and a binary crop mask. Exports preserve the raster grid
and cover the boundaries' bounding box.

## Citation

Cite evy using [CITATION.cff](CITATION.cff).

## License

This project uses the [Mozilla Public License 2.0](LICENSE).
