"""Tests for boundaries cache-dir behavior and helpers."""

from pathlib import Path
from unittest.mock import Mock

import geopandas as gpd
import pytest
from shapely.geometry import Polygon


from evy.boundaries import _ensure_crs, _resolve_cache_dir


def test_resolve_cache_dir_uses_env_override(monkeypatch, tmp_path):
    monkeypatch.setenv("EVY_CACHE_DIR", str(tmp_path / "custom_cache"))
    resolved = _resolve_cache_dir()
    assert resolved == tmp_path / "custom_cache" / "boundaries"


def test_resolve_cache_dir_defaults_to_platformdirs(monkeypatch):
    monkeypatch.delenv("EVY_CACHE_DIR", raising=False)
    resolved = _resolve_cache_dir()
    # Whatever platformdirs returns, it should NOT be inside the current cwd
    # (that was the old footgun).
    cwd = Path.cwd().resolve()
    assert not str(resolved.resolve()).startswith(str(cwd))
    assert resolved.name == "boundaries"
    assert resolved.parent.name == "evy"


def test_get_boundaries_returns_independent_copies(monkeypatch, small_boundaries):
    import evy.boundaries as b

    monkeypatch.setitem(b._MEMORY_CACHE, "TST_ADM1_gbOpen", small_boundaries)
    first = b.get_boundaries("TST")
    first["extra"] = 1
    assert "extra" not in b.get_boundaries("TST").columns


def test_ensure_crs_assigns_when_missing():
    import geopandas as gpd
    from shapely.geometry import box

    gdf = gpd.GeoDataFrame({"geometry": [box(0, 0, 1, 1)]}, crs=None)
    out = _ensure_crs(gdf)
    assert str(out.crs) == "EPSG:4326"


def test_ensure_crs_reprojects_when_different():
    import geopandas as gpd
    from shapely.geometry import box

    gdf = gpd.GeoDataFrame({"geometry": [box(0, 0, 1, 1)]}, crs="EPSG:3857")
    out = _ensure_crs(gdf)
    assert str(out.crs) == "EPSG:4326"
    # Reprojected geometry should no longer be the original 0..1 box.
    minx, miny, maxx, maxy = out.total_bounds
    assert maxx != 1.0 or maxy != 1.0


def test_boundary_cache_keeps_previous_file_when_refresh_fails(
    monkeypatch, tmp_path, small_boundaries
):
    import evy.boundaries as b

    monkeypatch.setattr(b, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(b, "_MEMORY_CACHE", {})
    cached = tmp_path / "TST_ADM1_gbOpen.geojson"
    small_boundaries.to_file(cached, driver="GeoJSON")
    original = cached.read_bytes()
    response = Mock()
    response.json.return_value = {"gjDownloadURL": "unused"}
    response.content = b"{}"
    monkeypatch.setattr(b.requests, "get", lambda *args, **kwargs: response)
    # Reading a URL directly would use urllib, which geoBoundaries rejects.
    monkeypatch.setattr(
        b.gpd,
        "read_file",
        lambda source: None if isinstance(source, str) else small_boundaries,
    )

    def fail_write(self, path, **kwargs):
        path.write_text("partial write")
        raise OSError("disk write failed")

    monkeypatch.setattr(gpd.GeoDataFrame, "to_file", fail_write)
    with pytest.raises(OSError, match="disk write failed"):
        b.get_boundaries("TST", use_cache=False)
    assert cached.read_bytes() == original
    assert list(tmp_path.iterdir()) == [cached]


def test_gee_simplification_can_retain_detail_at_finer_scale(monkeypatch):
    import geemap
    from evy.boundaries import _gdf_to_ee_feature_collection

    boundary = Polygon(
        [(0, 0), (100, 0), (100, 100), (70, 100), (50, 55), (30, 100), (0, 100)]
    )
    gdf = gpd.GeoDataFrame({"zone": ["a"]}, geometry=[boundary], crs=3857)
    monkeypatch.setattr(geemap, "geopandas_to_ee", lambda frame: frame)
    fine = _gdf_to_ee_feature_collection(gdf, tolerance=5).to_crs(3857)
    coarse = _gdf_to_ee_feature_collection(gdf, tolerance=100).to_crs(3857)
    assert fine.geometry.iloc[0].equals_exact(boundary, tolerance=1e-8)
    assert len(coarse.geometry.iloc[0].exterior.coords) < len(boundary.exterior.coords)
