"""Both backends must return the same output shape (the evy output contract)."""

import os

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
import rioxarray  # noqa: F401 — activates .rio accessor
import xarray as xr

from evy import compute_zonal_stats, zonal_stats
from evy.zonal import _gee_date_batches, _to_output_contract
from evy._request import _resolve_backend_provider


@pytest.mark.parametrize(
    "backend, source, provider, expected",
    [
        (None, "modis", None, ("local", "laads")),
        (None, "sentinel2", None, ("gee", "planetary_computer")),
        ("gee", "modis", None, ("gee", "planetary_computer")),
        (None, "modis", "planetary_computer", ("local", "planetary_computer")),
        ("local", "modis", "earthdata", ("local", "earthdata")),
    ],
)
def test_backend_provider_resolution(backend, source, provider, expected):
    assert _resolve_backend_provider(backend, source, provider) == expected


def test_default_modis_dispatch_and_explicit_pc(small_boundaries):
    from unittest.mock import patch

    with (
        patch("evy._zonal_local._zonal_stats_local") as local,
        patch("evy.zonal._ensure_initialized") as gee,
    ):
        zonal_stats(small_boundaries, zone_col="shapeName")
        assert local.call_args.kwargs["provider"] == "laads"
        zonal_stats(
            small_boundaries, zone_col="shapeName", provider="planetary_computer"
        )
        assert local.call_args.kwargs["provider"] == "planetary_computer"
        gee.assert_not_called()


@pytest.mark.parametrize("kwargs", [{"backend": "gee"}, {"source": "sentinel2"}])
def test_gee_selections_still_dispatch_to_gee(small_boundaries, kwargs):
    from unittest.mock import patch

    with patch(
        "evy.zonal._ensure_initialized", side_effect=RuntimeError("GEE selected")
    ) as gee:
        with pytest.raises(RuntimeError, match="GEE selected"):
            zonal_stats(small_boundaries, zone_col="shapeName", **kwargs)
        gee.assert_called_once()


def _synthetic_modis(evi_values):
    """Tiny EVI/QA Dataset in EPSG:3857 covering the small_boundaries boxes."""
    x = np.arange(500, 223_000, 1000.0)
    y = np.arange(111_500, 0, -1000.0)
    time = pd.to_datetime(["2023-01-05", "2023-01-20", "2023-02-10"])
    shape = (len(time), len(y), len(x))
    evi = np.stack([np.full(shape[1:], v, dtype="float32") for v in evi_values])
    ds = xr.Dataset(
        {
            "evi_raw": (("time", "y", "x"), evi),
            "qa": (("time", "y", "x"), np.zeros(shape, dtype="float32")),
        },
        coords={"time": time, "y": y, "x": x},
    )
    return ds.rio.write_crs("EPSG:3857")


@pytest.mark.parametrize("include_geometry", [False, True])
@pytest.mark.parametrize(
    "stats", [["mean", "std"], ["count", "sum", "std", "max", "min", "median", "mean"]]
)
def test_local_output_contract(small_boundaries, include_geometry, stats):
    ds = _synthetic_modis([5000, 3000, 6000])
    out = compute_zonal_stats(
        ds,
        small_boundaries,
        zone_col="shapeName",
        stats=stats,
        include_geometry=include_geometry,
    )
    assert list(out.columns) == ["date", "shapeName", *stats] + (
        ["geometry"] if include_geometry else []
    )
    assert pd.api.types.is_datetime64_any_dtype(out.date)
    assert isinstance(out, gpd.GeoDataFrame) == include_geometry
    # Period-start labels, same as GEE.
    assert sorted(out["date"].unique()) == list(
        pd.to_datetime(["2023-01-01", "2023-02-01"])
    )
    jan = out[out["date"] == "2023-01-01"]
    assert np.allclose(jan["mean"], 0.4)  # median of 0.5 and 0.3
    # Geometry comes back in the input CRS, not the raster CRS.
    if include_geometry:
        assert out.crs == small_boundaries.crs
        assert np.allclose(out.total_bounds, small_boundaries.total_bounds, atol=1e-6)


def test_gee_output_contract_renames_and_drops_extras():
    raw = pd.DataFrame(
        {
            "date": pd.to_datetime(["2023-01-01"]),
            "shapeName": ["a"],
            "shapeISO": ["X-A"],
            "_evy_boundary_id": [0],
            "mean": [0.4],
            "stdDev": [0.1],
        }
    )
    out = _to_output_contract(raw, "shapeName", ["mean", "std"], include_geometry=False)
    assert list(out.columns) == ["date", "shapeName", "mean", "std"]
    assert out["std"].iloc[0] == 0.1
    assert pd.api.types.is_datetime64_any_dtype(out.date)


@pytest.mark.parametrize(
    "kwargs, error",
    [
        ({"freq": "D"}, ValueError),
        ({"stats": "stdDev"}, ValueError),
        ({"backend": "Local"}, ValueError),
        ({"scael": 100}, TypeError),
        ({"backend": "local", "scale": 100}, ValueError),
        ({"backend": "gee", "provider": "earthdata"}, ValueError),
        ({"backend": "gee", "provider": "laads"}, ValueError),
        ({"backend": "local", "provider": "unknown"}, ValueError),
    ],
)
def test_zonal_stats_rejects_bad_args_before_any_work(small_boundaries, kwargs, error):
    # Validation runs before GEE init or downloads, so no network is touched.
    with pytest.raises(error):
        zonal_stats(small_boundaries, zone_col="shapeName", **kwargs)


def test_local_extracts_from_memory_not_lazy_dask(small_boundaries, monkeypatch):
    """Each time step must be computed once before exactextract reads it.

    exactextract reads one window per zone; on a lazy Dask array every read
    repeats the downloads (a 30-zone query took over 51 min instead of 4 min).
    """
    import evy._zonal_local as zl

    seen = []
    original = zl.exact_extract

    def spy(raster, *args, **kwargs):
        seen.append(raster.chunks)
        return original(raster, *args, **kwargs)

    monkeypatch.setattr(zl, "exact_extract", spy)
    ds = _synthetic_modis([5000, 3000, 6000]).chunk({"time": 1})
    compute_zonal_stats(ds, small_boundaries, zone_col="shapeName")
    assert seen and all(chunks is None for chunks in seen)


def test_local_block_size_does_not_change_results(small_boundaries, monkeypatch):
    import evy._zonal_local as zl

    ds = _synthetic_modis([5000, 3000, 6000]).chunk({"time": 1})
    one_block = compute_zonal_stats(ds, small_boundaries, zone_col="shapeName")
    monkeypatch.setattr(zl, "_BLOCK_BYTES", 1)  # forces one time step per block
    many_blocks = compute_zonal_stats(ds, small_boundaries, zone_col="shapeName")
    pd.testing.assert_frame_equal(one_block, many_blocks)
    assert len(one_block) == 2 * len(small_boundaries)


def test_gee_batches_do_not_split_aggregate_periods():
    assert _gee_date_batches("2022-02-10", "2023-03-21", "ME") == [
        ("2022-02-10", "2022-08-01"),
        ("2022-08-01", "2023-02-01"),
        ("2023-02-01", "2023-03-21"),
    ]
    assert _gee_date_batches("2022-02-10", "2024-03-21", "YE") == [
        ("2022-02-10", "2023-01-01"),
        ("2023-01-01", "2024-01-01"),
        ("2024-01-01", "2024-03-21"),
    ]


def test_zonal_forwards_landcover_source(small_boundaries):
    from unittest.mock import patch

    with patch("evy._zonal_local._zonal_stats_local") as local:
        zonal_stats(
            small_boundaries,
            zone_col="shapeName",
            backend="local",
            landcover_source="esri",
            start_date="2023-01-01",
            end_date="2023-12-31",
        )
    assert local.call_args.kwargs["landcover_source"] == "esri"
    with pytest.raises(ValueError, match="requires backend='local'"):
        zonal_stats(
            small_boundaries,
            zone_col="shapeName",
            backend="gee",
            landcover_source="esri",
        )


def test_local_masks_each_observation_before_aggregation(small_boundaries):
    import xarray as xr

    ds = _synthetic_modis([5000, 3000, 6000])
    lc = xr.full_like(ds.evi_raw, 5).rename({"time": "year"}).isel(year=[0])
    lc = lc.assign_coords(year=[2023])
    lc.attrs["crop_class"] = 5
    out = compute_zonal_stats(ds, small_boundaries, zone_col="shapeName", land_cover=lc)
    assert np.allclose(out.loc[out.date == "2023-01-01", "mean"], 0.4)


@pytest.mark.live
@pytest.mark.skipif(os.getenv("EVY_TEST_GEE") != "1", reason="requires Earth Engine")
def test_gee_mixed_reducers_keep_requested_column_order(monkeypatch, small_boundaries):
    import ee
    from evy import authenticate

    authenticate(force=True)
    image = (
        ee.Image.constant(0.4)
        .rename("EVI")
        .set("system:time_start", ee.Date("2023-01-01").millis())
    )
    monkeypatch.setattr(
        "evy.zonal._prepare_gee_collection",
        lambda *args: ee.ImageCollection.fromImages([image]),
    )
    zones = small_boundaries.rename(columns={"shapeName": "geo"}).rename_geometry(
        "shape"
    )
    result = zonal_stats(
        zones,
        zone_col="geo",
        backend="gee",
        freq="Original",
        start_date="2023-01-01",
        end_date="2023-01-01",
        mask_cropland=False,
        stats=["count", "mean"],
        include_geometry=True,
        scale=5000,
    )
    assert list(result.columns) == ["date", "geo", "count", "mean", "geometry"]
    assert set(result.geo) == {"zone_a", "zone_b"}
    assert (result["count"] > 0).all()
    np.testing.assert_allclose(result["mean"], 0.4)
