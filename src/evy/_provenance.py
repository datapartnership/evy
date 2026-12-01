"""JSON-compatible processing metadata shared by tables and rasters."""

from importlib.metadata import PackageNotFoundError, version


PROCESSING_VERSION = "1"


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
