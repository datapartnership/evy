"""Validation is consistent before computation, export, and cache access."""

from unittest.mock import patch

import pytest

from evy import cached_zonal_stats, export_zonal_stats_to_drive, zonal_stats


@pytest.mark.parametrize(
    "zone_col", ["date", "mean", "stdDev", "stdev", "_evy_boundary_id"]
)
def test_reserved_zone_names_are_rejected_before_io(small_boundaries, zone_col):
    boundaries = small_boundaries.rename(columns={"shapeName": zone_col})
    with patch("evy.zonal._execute_request") as execute:
        with pytest.raises(ValueError, match="reserved"):
            zonal_stats(boundaries, zone_col=zone_col)
        execute.assert_not_called()


@pytest.mark.parametrize(
    "kwargs",
    [
        {"start_date": "2023-02-30"},
        {"start_date": "20230101"},
        {"start_date": "2023-01-01T12:00:00"},
        {"start_date": "2023-02-01", "end_date": "2023-01-01"},
        {"stats": []},
        {"stats": ["mean", "mean"]},
        {"backend": "local", "scale": 0},
        {"backend": "gee", "scale": -1},
    ],
)
def test_invalid_requests_do_not_reach_execution(small_boundaries, kwargs):
    with patch("evy.zonal._execute_request") as execute:
        with pytest.raises(ValueError):
            zonal_stats(small_boundaries, zone_col="shapeName", **kwargs)
        execute.assert_not_called()


def test_cache_validates_even_with_explicit_key_hit(tmp_path, small_boundaries):
    with patch("evy.zonal._execute_request") as execute:
        (tmp_path / "pinned.parquet").write_bytes(b"not read")
        with pytest.raises(ValueError, match="stats"):
            cached_zonal_stats(
                small_boundaries,
                zone_col="shapeName",
                stats="unsupported",
                cache_key="pinned",
                cache_dir=tmp_path,
            )
        execute.assert_not_called()


def test_export_has_dedicated_task_api(small_boundaries):
    with patch("evy.zonal._execute_gee", return_value="task-123") as export:
        task = export_zonal_stats_to_drive(
            small_boundaries,
            zone_col="shapeName",
            source="sentinel2",
            stats=["std", "mean"],
            drive_folder="analysis",
        )
    assert task == "task-123"
    request = export.call_args.args[0]
    assert request.backend == "gee"
    assert request.stats == ("std", "mean")
    assert request.scale == 10
    assert export.call_args.kwargs["drive_folder"] == "analysis"


def test_legacy_drive_export_warns_and_retains_task_result(small_boundaries):
    with patch("evy.zonal._execute_gee", return_value="task-123"):
        with pytest.warns(DeprecationWarning, match="export_zonal_stats_to_drive"):
            task = zonal_stats(
                small_boundaries,
                zone_col="shapeName",
                backend="gee",
                export_to_drive=True,
            )
    assert task == "task-123"
