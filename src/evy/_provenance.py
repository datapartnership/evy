"""JSON-compatible processing metadata shared by tables and rasters."""

import json
from importlib.metadata import PackageNotFoundError, version


PROCESSING_VERSION = "2"


def provenance(**fields) -> dict:
    """Record the installed package and the scientific processing revision."""
    try:
        package_version = version("evy")
    except PackageNotFoundError:
        package_version = "uninstalled"
    return {
        **fields,
        "processing_version": PROCESSING_VERSION,
        "package_version": package_version,
    }


def read_provenance(obj) -> dict:
    """Read raster provenance, stored as JSON so netCDF can save it."""
    value = obj.attrs.get("evy", "{}")
    return dict(value) if isinstance(value, dict) else json.loads(value)
