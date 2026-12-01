# Installation

## Install the package

Using [uv](https://docs.astral.sh/uv/):

```bash
uv pip install git+https://github.com/datapartnership/evy.git
```

Or using pip:

```bash
pip install git+https://github.com/datapartnership/evy.git
```

## Choose your first workflow

For a first result without an account, follow the
[quickstart](../notebooks/quickstart.ipynb). It explicitly selects
`provider="planetary_computer"`.

MODIS calls that omit `provider` use NASA LAADS and require Earthdata Login.
Sentinel-2 uses Google Earth Engine. Follow [data access and caching](data-access.md)
to configure NASA or GEE, select another provider, or install the optional
full-HDF reader.

## Verify the import

Run this in Python:

```python
import evy
evy.list_collections()
```

The result is a table describing available collections. This checks the package
import, not your credentials, network access, or GDAL drivers. Run a small query
with your chosen provider to check those prerequisites.

The documentation site displays notebook source and saved outputs without
executing remote-data calls. Run the notebooks locally to reproduce their
results. Contributor notebook tools and documentation commands are described
in the [contributor guide](CONTRIBUTING.md).
