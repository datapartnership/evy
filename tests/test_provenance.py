"""Scientific metadata and provider contracts without remote services."""

import json
from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd
import pytest
import rasterio
import xarray as xr

from evy import (
    cached_zonal_stats,
    compute_zonal_stats,
    export_geotiff,
    load_evi,
    load_landcover,
    load_modis,
    zonal_stats,
)
from evy._errors import NoDataError, EmptyStacResultError
from evy._process import prepare_evi


def _raw():
    values = np.full((1, 2, 2), 5000.0)
    return xr.Dataset(
        {
            "evi_raw": (("time", "y", "x"), values),
            "qa": (("time", "y", "x"), np.zeros_like(values)),
        },
        coords={
            "time": pd.to_datetime(["2023-01-01"]),
            "x": [0.5, 1.5],
            "y": [1.5, 0.5],
        },
    ).rio.write_crs(4326)


def test_pc_overlapping_composite_raises_shared_no_data_error(
    small_boundaries, fake_stac_item
):
    raw = _raw().rename(
        {"evi_raw": "250m_16_days_EVI", "qa": "250m_16_days_pixel_reliability"}
    )
    with (
        patch("evy.load._stac_search", return_value=[fake_stac_item]),
        patch("evy.load.odc_stac.load", return_value=raw),
    ):
        with pytest.raises(NoDataError, match="2023-01-02/2023-01-03"):
            load_modis(
                small_boundaries,
                "2023-01-02",
                "2023-01-03",
                provider="planetary_computer",
            )
    assert issubclass(EmptyStacResultError, RuntimeError)


def test_loader_processing_and_geotiff_retain_provenance(
    small_boundaries, tmp_path, fake_stac_item
):
    raw = _raw().rename(
        {"evi_raw": "250m_16_days_EVI", "qa": "250m_16_days_pixel_reliability"}
    )
    with (
        patch("evy.load._stac_search", return_value=[fake_stac_item]),
        patch("evy.load.odc_stac.load", return_value=raw),
    ):
        data = load_evi(
            small_boundaries,
            "2023-01-01",
            "2023-01-31",
            provider="planetary_computer",
            mask_cropland=False,
        )
    metadata = json.loads(data.attrs["evy"])
    data.to_netcdf(tmp_path / "evi.nc")  # netCDF rejects dict attributes
    assert metadata["provider"] == "planetary_computer"
    assert metadata["source_items"] == [{"id": fake_stac_item.id, "date": "2023-01-01"}]
    assert metadata["observation_dates"] == ["2023-01-01"]
    assert metadata["scale_factor"] == 0.0001
    assert metadata["mask_cropland"] is False
    assert metadata["temporal_aggregation"] == "none"
    path = export_geotiff(data, tmp_path)[0]
    with rasterio.open(path) as raster:
        assert json.loads(raster.tags()["evy_provenance"]) == metadata


def test_worldcover_default_year_is_explicit_and_recorded(small_boundaries):
    raw = _raw()
    layer = xr.full_like(raw.evi_raw, 40).to_dataset(name="map")
    with (
        patch("evy.load._stac_search", return_value=[object()]) as search,
        patch("evy.load.odc_stac.load", return_value=layer),
    ):
        cover = load_landcover(small_boundaries, raw)
    assert search.call_args.args[2] == "2021-01-01/2021-12-31"
    assert json.loads(cover.attrs["evy"])["landcover_years"] == [2021]
    data = prepare_evi(raw, cover)
    metadata = json.loads(data.attrs["evy"])
    assert metadata["landcover_source"] == "worldcover"
    assert metadata["landcover_years"] == [2021]


def test_low_level_result_has_method_metadata(small_boundaries):
    output = compute_zonal_stats(
        _raw(), small_boundaries, zone_col="shapeName", stats=["mean", "count"]
    )
    assert output.attrs["evy"]["temporal_aggregation"] == "median"
    assert output.attrs["evy"]["spatial_statistics"] == ["mean", "count"]
    assert output.attrs["evy"]["quality_policy"] == "pixel_reliability <= 1"


def test_low_level_rejects_empty_observations(small_boundaries):
    with pytest.raises(NoDataError, match="No observations"):
        compute_zonal_stats(
            _raw().isel(time=[]), small_boundaries, zone_col="shapeName"
        )


@pytest.mark.parametrize("include_geometry", [False, True])
def test_real_statistics_cache_retains_provenance_and_column_order(
    small_boundaries, tmp_path, include_geometry, fake_stac_item
):
    raw = _raw().rename(
        {"evi_raw": "250m_16_days_EVI", "qa": "250m_16_days_pixel_reliability"}
    )
    options = dict(
        zone_col="shapeName",
        provider="planetary_computer",
        start_date="2023-01-01",
        end_date="2023-01-31",
        mask_cropland=False,
        include_geometry=include_geometry,
        cache_dir=tmp_path,
    )
    with (
        patch("evy.load._stac_search", return_value=[fake_stac_item]) as search,
        patch("evy.load.odc_stac.load", return_value=raw),
    ):
        first = cached_zonal_stats(small_boundaries, stats=["mean", "std"], **options)
        second = cached_zonal_stats(small_boundaries, stats=["std", "mean"], **options)
    assert search.call_count == 1
    assert list(second.columns) == ["date", "shapeName", "std", "mean"] + (
        ["geometry"] if include_geometry else []
    )
    assert second.attrs["evy"] == {
        **first.attrs["evy"],
        "spatial_statistics": ["std", "mean"],
    }
    assert second.attrs["evy"]["provider"] == "planetary_computer"
    assert second.attrs["evy"]["observations_by_period"] == {"2023-01-01": 1}


@pytest.mark.parametrize("zone_col", ["shapeName", "geo"])
def test_gee_geometry_uses_execution_ids_and_retains_provenance(
    small_boundaries, zone_col
):
    boundaries = small_boundaries.assign(_evy_boundary_id=[100, 200]).rename_geometry(
        "shape"
    )
    boundaries = boundaries.rename(columns={"shapeName": zone_col})
    remote_zone_col = "_evy_zone" if zone_col == "geo" else zone_col
    raw_result = pd.DataFrame(
        {
            "date": pd.to_datetime(["2023-01-01"] * 2),
            remote_zone_col: ["zone_a", "zone_b"],
            "_evy_boundary_id": [0, 1],
            "mean": [0.5, 0.3],
        }
    )
    with (
        patch("evy.zonal._ensure_initialized"),
        patch("evy.zonal._gdf_to_ee_feature_collection", return_value=MagicMock()),
        patch("evy.zonal._build_reducer"),
        patch("evy.zonal._prepare_gee_collection"),
        patch("evy.zonal._compute_zonal_stats"),
        patch("evy.zonal.fc_to_dataframe", return_value=raw_result),
    ):
        result = zonal_stats(
            boundaries,
            zone_col=zone_col,
            backend="gee",
            start_date="2023-01-01",
            end_date="2023-01-31",
            include_geometry=True,
        )
    assert result.geometry.equals(boundaries.geometry)
    assert result[zone_col].tolist() == ["zone_a", "zone_b"]
    assert result.attrs["evy"]["provider"] == "gee"
    assert result.attrs["evy"]["landcover_source"] == "dynamic_world"
    assert boundaries["_evy_boundary_id"].tolist() == [100, 200]


@pytest.mark.parametrize("zone_col", ["mean", "date", "stdev"])
def test_low_level_rejects_reserved_zone_columns(small_boundaries, zone_col):
    boundaries = small_boundaries.rename(columns={"shapeName": zone_col})
    with pytest.raises(ValueError, match="reserved"):
        compute_zonal_stats(_raw(), boundaries, zone_col=zone_col)


def test_dict_provenance_from_older_rasters_is_still_read(tmp_path):
    from evy._provenance import read_provenance

    layer = _raw().evi_raw.isel(time=0, drop=True) / 10000
    layer.attrs["evy"] = {"provider": "user"}
    assert read_provenance(layer) == {"provider": "user"}
    path = export_geotiff(layer, tmp_path)[0]
    with rasterio.open(path) as raster:
        assert json.loads(raster.tags()["evy_provenance"]) == {"provider": "user"}
