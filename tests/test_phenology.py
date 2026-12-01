"""Tests for season detection, including seasons that cross the new year."""

import numpy as np
import pandas as pd
import pytest

from evy.phenology import (
    calculate_phenology,
    detect_growing_seasons,
    extract_phenology,
    filter_growing_season,
    get_growing_season,
)


def _seasonal(peak_month: int) -> pd.DataFrame:
    dates = pd.date_range("2021-01-01", "2023-12-31", freq="MS")
    evi = 0.25 + 0.2 * np.cos(2 * np.pi * (dates.month - peak_month) / 12)
    return pd.DataFrame({"date": dates, "mean": evi})


def test_season_within_one_year():
    sos, eos = get_growing_season(_seasonal(peak_month=5))
    assert sos < 5 < eos
    assert calculate_phenology(_seasonal(peak_month=5))["mos"].iloc[0] == 5


def test_season_crossing_new_year():
    ph = calculate_phenology(_seasonal(peak_month=1))
    sos, mos, eos = ph[["sos", "mos", "eos"]].iloc[0]
    # A pure cosine stays above the 20% threshold for +/-4 months around the
    # peak, so the season is Sep..May and EOS is the first month below: Jun.
    assert (sos, mos, eos) == (9, 1, 6)
    assert list(ph["month"]) == list(range(1, 13))  # output back in month order


def test_get_growing_season_raises_on_flat_series():
    dates = pd.date_range("2021-01-01", "2021-12-31", freq="MS")
    flat = pd.DataFrame({"date": dates, "mean": 0.3})
    with pytest.raises(ValueError, match="growing season"):
        get_growing_season(flat)


def test_filter_growing_season_wraps_and_labels_start_year():
    df = pd.DataFrame(
        {
            "date": pd.to_datetime(
                ["2022-09-15", "2022-11-01", "2023-02-01", "2023-05-01"]
            )
        }
    )
    out = filter_growing_season(df, start_month=10, end_month=3)
    assert list(out["date"].dt.month) == [11, 2]
    assert list(out["year"]) == [2022, 2022]


def test_filter_growing_season_empty_when_no_match():
    df = pd.DataFrame({"date": pd.to_datetime(["2022-07-01"])})
    assert filter_growing_season(df, start_month=1, end_month=3).empty


def test_first_season_uses_its_own_peak():
    result = extract_phenology(
        np.array([0, 0.5, 0.3, 0.05, 0.8, 1.0, 0.05]), np.arange(1, 8)
    )
    assert (result["sos"], result["mos"], result["eos"]) == (2, 2, 4)


@pytest.mark.parametrize("values", [[np.nan] * 12, [0.1, 0.3]])
def test_climatology_requires_enough_observed_months(values):
    frame = pd.DataFrame(
        {
            "date": pd.date_range("2023-01-01", periods=len(values), freq="MS"),
            "mean": values,
        }
    )
    with pytest.raises(ValueError, match="three observed months"):
        calculate_phenology(frame)


def test_dated_detection_returns_two_seasons_including_new_year():
    dates = pd.date_range("2022-11-01", periods=35, freq="8D")
    i = np.arange(len(dates))
    values = (
        0.15
        + 0.3 * np.exp(-(((i - 8) / 3) ** 2))
        + 0.6 * np.exp(-(((i - 23) / 3) ** 2))
    )
    data = pd.DataFrame({"date": dates, "mean": values})
    seasons = detect_growing_seasons(data)
    assert seasons.mos.tolist() == [dates[8], dates[23]]
    assert seasons.sos.iloc[0].year == 2022
    assert seasons.eos.iloc[0].year == 2023
    assert (seasons.sos < seasons.mos).all()
    assert (seasons.mos < seasons.eos).all()
    assert detect_growing_seasons(data.iloc[:2]).empty


def test_climatology_never_dates_a_season_in_an_empty_month():
    frame = pd.DataFrame(
        {
            "date": pd.date_range("2023-01-01", periods=6, freq="MS"),
            "mean": [0.2, 0.3, 0.6, 0.7, 0.4, 0.2],
        }
    )
    result = calculate_phenology(frame)
    observed = set(range(1, 7))
    for key in ("sos", "mos", "eos"):
        assert result[key].iloc[0] is None or result[key].iloc[0] in observed
    assert result.loc[result.month > 6, "smoothed"].isna().all()


def test_dated_detection_skips_cycle_cut_off_by_series_start():
    dates = pd.date_range("2023-01-01", periods=40, freq="8D")
    i = np.arange(len(dates))
    values = (
        0.15
        + 0.5 * np.exp(-(((i - 3) / 3) ** 2))
        + 0.5 * np.exp(-(((i - 22) / 3) ** 2))
    )
    seasons = detect_growing_seasons(pd.DataFrame({"date": dates, "mean": values}))
    assert seasons.mos.tolist() == [dates[22]]


def test_climatology_skips_only_the_sparse_zone():
    dates = pd.date_range("2023-01-01", periods=12, freq="MS")
    full = pd.DataFrame(
        {"date": dates, "mean": np.sin(np.arange(12) / 2) + 1, "zone": "full"}
    )
    sparse = pd.DataFrame({"date": dates[:2], "mean": [0.1, 0.3], "zone": "sparse"})
    result = calculate_phenology(pd.concat([full, sparse]), group_col="zone")
    assert set(result.zone) == {"full"}


def test_dated_detection_merges_a_mid_season_dip_into_one_season():
    # One season whose canopy dips briefly, as in Karamoja in 2021.
    dates = pd.date_range("2021-01-01", periods=60, freq="8D")
    i = np.arange(len(dates))
    values = (
        0.15
        + 0.08 * np.exp(-(((i - 18) / 2.5) ** 2))
        + 0.4 * np.exp(-(((i - 29) / 4) ** 2))
    )
    seasons = detect_growing_seasons(pd.DataFrame({"date": dates, "mean": values}))
    assert seasons.mos.tolist() == [dates[29]]


def test_climatology_groups_report_bad_arguments_and_all_sparse_zones():
    dates = pd.date_range("2023-01-01", periods=12, freq="MS")
    frame = pd.DataFrame(
        {"date": dates, "mean": np.sin(np.arange(12) / 2) + 1, "zone": "a"}
    )
    with pytest.raises(ValueError, match="polyorder"):
        calculate_phenology(frame, group_col="zone", window_length=4, polyorder=5)
    with pytest.raises(ValueError, match="No zone"):
        calculate_phenology(frame.iloc[:2], group_col="zone")


def test_dated_detection_does_not_end_a_season_on_a_shoulder_before_the_edge():
    dates = pd.date_range("2023-01-01", periods=46, freq="8D")
    i = np.arange(len(dates))
    # The decline pauses on a small bump, then continues to the last sample,
    # so the season's true end is cut off.
    values = np.interp(
        i, [0, 5, 15, 24, 28, 32, 45], [0.15, 0.15, 0.6, 0.48, 0.42, 0.5, 0.2]
    )
    assert detect_growing_seasons(pd.DataFrame({"date": dates, "mean": values})).empty
