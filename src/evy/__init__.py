"""evy - Vegetation Index Zonal Statistics"""

from evy.zonal import zonal_stats, export_zonal_stats_to_drive
from evy.boundaries import clear_cache, get_boundaries, load_boundaries
from evy.cache import cached_zonal_stats, clear_zonal_cache

from evy.collections import list_collections
from evy._auth import authenticate, is_authenticated
from evy._errors import NoDataError
from evy._convert import check_task_status
from evy.load import EmptyStacResultError, load_modis, load_landcover, load_evi
from evy._zonal_local import compute_zonal_stats
from evy.export import export_geotiff

from evy.phenology import (
    calculate_phenology,
    detect_growing_seasons,
    extract_phenology,
    filter_growing_season,
    get_growing_season,
    preprocess_series,
)

from evy.viz import (
    plot_choropleth,
    plot_seasonality,
    plot_seasonality_by_region,
    plot_time_series,
    plot_time_series_by_region,
)


ORIGINAL = "Original"
MONTHLY = "ME"
QUARTERLY = "QE"
YEARLY = "YE"
ANNUAL = "YE"
CRS = "EPSG:4326"

__all__ = [
    # Main function
    "zonal_stats",
    "export_zonal_stats_to_drive",
    "cached_zonal_stats",
    "load_modis",
    "load_evi",
    "export_geotiff",
    "load_landcover",
    "compute_zonal_stats",
    "EmptyStacResultError",
    "NoDataError",
    # Boundary functions
    "get_boundaries",
    "load_boundaries",
    "clear_cache",
    "clear_zonal_cache",
    # Collections and authentication functions
    "list_collections",
    "authenticate",
    "is_authenticated",
    "check_task_status",
    # Phenology functions
    "calculate_phenology",
    "detect_growing_seasons",
    "extract_phenology",
    "preprocess_series",
    "get_growing_season",
    "filter_growing_season",
    # Visualization functions
    "plot_seasonality",
    "plot_seasonality_by_region",
    "plot_time_series",
    "plot_time_series_by_region",
    "plot_choropleth",
    # Constants
    "ORIGINAL",
    "MONTHLY",
    "QUARTERLY",
    "YEARLY",
    "ANNUAL",
    "CRS",
]
