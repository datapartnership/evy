"""Validated zonal requests shared by execution and caching."""

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

import geopandas as gpd
import numpy as np

STATS = ("mean", "median", "min", "max", "std", "sum", "count")
FREQS = ("Original", "ME", "QE", "YE")
PROVIDERS = ("planetary_computer", "earthdata", "laads")
_RESERVED_COLUMNS = {*STATS, "date", "geometry", "stdDev", "stdev", "_evy_boundary_id"}


@dataclass(frozen=True)
class ZonalRequest:
    boundaries: gpd.GeoDataFrame
    zone_col: str
    backend: Literal["local", "gee"]
    source: Literal["modis", "sentinel2"]
    provider: str
    start_date: str
    end_date: str
    freq: str
    stats: tuple[str, ...]
    include_geometry: bool
    mask_cropland: bool
    landcover_source: str
    scale: int | None
    project: str | None


def validate_zones(boundaries: gpd.GeoDataFrame, zone_col: str) -> None:
    """Require nonempty georeferenced zones and a safe identifier column."""
    if not isinstance(boundaries, gpd.GeoDataFrame):
        raise TypeError("boundaries must be a GeoDataFrame")
    if zone_col not in boundaries.columns:
        raise ValueError(f"zone_col={zone_col!r} not found in boundaries")
    if zone_col in _RESERVED_COLUMNS or zone_col == boundaries.geometry.name:
        raise ValueError(
            f"zone_col={zone_col!r} is reserved for output or internal columns"
        )
    if boundaries.crs is None:
        raise ValueError("boundaries must have a CRS")
    if boundaries.empty or not np.isfinite(boundaries.total_bounds).all():
        raise ValueError("boundaries must have finite, non-empty bounds")
    if boundaries.geometry.isna().any() or boundaries.geometry.is_empty.any():
        raise ValueError("boundaries must not contain missing or empty geometries")


def normalize_stats(stats: str | list[str] | tuple[str, ...]) -> tuple[str, ...]:
    """Validate supported statistics and preserve their requested order."""
    values = (stats,) if isinstance(stats, str) else tuple(stats)
    if not values or any(s not in STATS for s in values):
        raise ValueError(f"stats must contain supported statistics: {list(STATS)}")
    if len(set(values)) != len(values):
        raise ValueError("stats must not contain duplicate statistics")
    return values


def _default_dates(start_date: str | None, end_date: str | None) -> tuple[str, str]:
    today = date.today()
    return (
        (today - timedelta(days=365)).isoformat() if start_date is None else start_date,
        today.isoformat() if end_date is None else end_date,
    )


def validate_dates(start_date: str, end_date: str) -> None:
    """Require inclusive ISO calendar dates in chronological order."""
    parsed = []
    for name, value in (("start_date", start_date), ("end_date", end_date)):
        try:
            result = date.fromisoformat(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{name} must be an ISO date (YYYY-MM-DD)") from exc
        if result.isoformat() != value:
            raise ValueError(f"{name} must be an ISO date (YYYY-MM-DD)")
        parsed.append(result)
    if parsed[0] > parsed[1]:
        raise ValueError("start_date must be less than or equal to end_date")


def _resolve_backend_provider(backend, source, provider):
    if backend is None:
        backend = "local" if source == "modis" else "gee"
    if backend not in ("local", "gee"):
        raise ValueError(f"Unknown backend: {backend!r}. Available: 'gee', 'local'")
    if provider is None:
        provider = "laads" if backend == "local" else "planetary_computer"
    if provider not in PROVIDERS:
        raise ValueError(
            f"Unknown provider: {provider!r}. Available: {list(PROVIDERS)}"
        )
    if backend == "gee" and provider != "planetary_computer":
        raise ValueError(f"provider={provider!r} requires backend='local'")
    return backend, provider


def normalize_request(
    boundaries: gpd.GeoDataFrame,
    *,
    zone_col: str,
    backend: Literal["gee", "local"] | None = None,
    source: Literal["modis", "sentinel2"] = "modis",
    start_date: str | None = None,
    end_date: str | None = None,
    freq: str = "ME",
    stats: str | list[str] = "mean",
    include_geometry: bool = False,
    mask_cropland: bool = True,
    landcover_source: str = "worldcover",
    provider: str | None = None,
    scale: int | None = None,
    project: str | None = None,
) -> ZonalRequest:
    """Resolve defaults and validate all request options before I/O."""
    validate_zones(boundaries, zone_col)
    if source not in ("modis", "sentinel2"):
        raise ValueError(f"Unknown source: {source!r}. Available: 'modis', 'sentinel2'")
    backend, provider = _resolve_backend_provider(backend, source, provider)
    if freq not in FREQS:
        raise ValueError(f"Unknown freq: {freq!r}. Available: {list(FREQS)}")
    normalized_stats = normalize_stats(stats)
    start_date, end_date = _default_dates(start_date, end_date)
    validate_dates(start_date, end_date)
    if landcover_source not in ("worldcover", "esri"):
        raise ValueError("landcover_source must be 'worldcover' or 'esri'")
    if backend == "local":
        if source != "modis":
            raise ValueError(
                "Local backend only supports MODIS; use backend='gee' for Sentinel-2"
            )
        if scale is not None or project is not None:
            raise ValueError("scale and project are only supported with backend='gee'")
    elif landcover_source != "worldcover":
        raise ValueError("landcover_source='esri' requires backend='local'")
    if scale is not None and (
        not isinstance(scale, int) or isinstance(scale, bool) or scale <= 0
    ):
        raise ValueError("scale must be a positive integer")
    if backend == "gee" and scale is None:
        scale = 250 if source == "modis" else 10
    return ZonalRequest(
        boundaries,
        zone_col,
        backend,
        source,
        provider,
        start_date,
        end_date,
        freq,
        normalized_stats,
        include_geometry,
        mask_cropland,
        landcover_source,
        scale,
        project,
    )
