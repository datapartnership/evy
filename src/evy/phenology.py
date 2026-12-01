"""Phenology extraction functions for vegetation time series."""

import logging

import numpy as np
import pandas as pd
import geopandas as gpd

from scipy.signal import find_peaks, savgol_filter

logger = logging.getLogger(__name__)


class _TooFewMonths(ValueError):
    """A zone has too few observed months to detect a season."""


def preprocess_series(
    series: pd.Series,
    window_length: int = 5,
    polyorder: int = 2,
    outlier_std_multiplier: float = 2.0,
) -> np.ndarray:
    """
    TIMESAT-style preprocessing for vegetation index time series.

    Applies three sequential steps in the TIMESAT tradition:

    1. Outlier removal — values that deviate from the rolling median by
       more than ``outlier_std_multiplier`` times the series standard
       deviation are masked and then interpolated.
    2. Linear interpolation to fill remaining gaps in both directions.
    3. Savitzky-Golay smoothing of the filled series.

    The implementation is a lightweight Python port of the preprocessing
    stage of the original TIMESAT software (Jönsson & Eklundh 2004), not
    a bit-exact reproduction.

    Parameters
    ----------
    series : pd.Series
        Time series of vegetation index values. Missing values (NaN) are
        allowed and will be interpolated.
    window_length : int, default 5
        Window length for the Savitzky-Golay filter. Must be odd; if an
        even value is passed, it is decremented internally to the next odd
        number. Clamped to at least 3.
    polyorder : int, default 2
        Polynomial order for the Savitzky-Golay filter. Must be less than
        ``window_length``.
    outlier_std_multiplier : float, default 2.0
        Threshold (in standard deviations) above which a value is treated
        as an outlier and masked.

    Returns
    -------
    np.ndarray
        Smoothed values as a float array, same length as the input series.
    """
    if series.notna().sum() < 3:
        raise ValueError("At least three observations are needed to smooth a season")
    series = series.copy()

    # Step 1
    series = series.interpolate(limit_direction="both")
    median = series.rolling(window=window_length, center=True).median()
    std_dev = series.std()
    series = series.mask((series - median).abs() > outlier_std_multiplier * std_dev)

    # Step 2
    series = series.interpolate(limit_direction="both")

    # Step 3
    wl = min(window_length, len(series))
    if wl % 2 == 0:
        wl -= 1
    if wl < 3:
        wl = 3

    smoothed = savgol_filter(series.values, window_length=wl, polyorder=polyorder)

    return smoothed


def extract_phenology(
    smoothed: np.ndarray,
    dates: np.ndarray | pd.Index,
    threshold: float = 0.2,
) -> dict:
    """
    Extract phenology metrics (SOS, MOS, EOS) from smoothed time series.

    Uses the seasonal amplitude method to identify phenological stages.
    The threshold determines the proportion of amplitude above minimum
    that marks the start and end of the growing season.

    Parameters
    ----------
    smoothed:
        Smoothed vegetation index values
    dates:
        Corresponding dates or indices
    threshold:
        Proportion of amplitude (0-1) above minimum to mark SOS/EOS.
        Lower values detect season earlier/later.

    Returns
    -------
    dict
        Dictionary with keys:
        - 'sos': Start of season date/index (or None)
        - 'mos': Middle/max of season date/index (or None)
        - 'eos': End of season date/index (or None)
        - 'max_value': Maximum vegetation index value
        - 'min_value': Minimum vegetation index value
        - 'amplitude': Seasonal amplitude (max - min)
    """
    max_val = smoothed.max()
    min_val = smoothed.min()
    amplitude = max_val - min_val

    sos = None
    eos = None
    mos = None

    threshold_value = min_val + threshold * amplitude

    # A flat series has no season; skip detection so float noise from the
    # smoothing step cannot create a fake SOS.
    start = None
    if not np.isclose(amplitude, 0.0):
        for i in range(1, len(smoothed)):
            if start is None and smoothed[i] > threshold_value:
                start = i
                sos = dates[i]
            elif start is not None and smoothed[i] < threshold_value:
                eos = dates[i]
                break
        if start is not None:
            end = i if eos is not None else len(smoothed)
            mos = dates[start + int(np.argmax(smoothed[start:end]))]

    return {
        "sos": sos,
        "mos": mos,
        "eos": eos,
        "max_value": float(max_val),
        "min_value": float(min_val),
        "amplitude": float(amplitude),
    }


def calculate_phenology(
    df: pd.DataFrame | gpd.GeoDataFrame,
    value_col: str = "mean",
    date_col: str = "date",
    group_col: str | None = None,
    threshold: float = 0.2,
    window_length: int = 5,
    polyorder: int = 2,
) -> pd.DataFrame:
    """
    Calculate phenology metrics from zonal statistics DataFrame.

    Aggregates data by calendar month (averaging across years), applies
    preprocessing, and extracts SOS, MOS, and EOS for each group (if
    specified).

    The 12-month cycle is treated as circular: detection starts from the
    lowest month, so a season that crosses the new year (e.g. October to
    March) is found as one season. In that case ``sos`` is greater than
    ``eos`` (e.g. ``sos=10``, ``eos=4``). With two seasons per year, the
    first season after the lowest month is returned.

    Parameters
    ----------
    df:
        DataFrame with zonal statistics output from evy.zonal_stats()
    value_col:
        Column name containing vegetation index values
    date_col:
        Column name containing dates
    group_col:
        Column name to group by (e.g., 'shapeName' for regional analysis).
        If None, calculates phenology for entire dataset.
    threshold:
        Amplitude threshold for SOS/EOS detection
    window_length:
        Savitzky-Golay filter window length
    polyorder:
        Savitzky-Golay filter polynomial order

    Returns
    -------
    pd.DataFrame
        DataFrame with columns:
        - 'month': Month number (1-12)
        - 'value': Mean vegetation index for that month
        - 'smoothed': Smoothed value
        - 'sos': Start of season month
        - 'mos': Middle of season month (month of peak smoothed value)
        - 'eos': End of season month (may be less than 'sos' if the
          season crosses the new year)
        - Plus group_col if specified
    """
    df = df.copy()
    if not pd.api.types.is_datetime64_any_dtype(df[date_col]):
        df[date_col] = pd.to_datetime(df[date_col])

    def _calculate_for_group(group_df: pd.DataFrame) -> pd.DataFrame:
        """Calculate phenology for a single group."""
        monthly = (
            group_df.assign(month=group_df[date_col].dt.month)
            .groupby("month")
            .agg(value=(value_col, "mean"))
            .reindex(range(1, 13))
            .reset_index()
        )
        if monthly["value"].notna().sum() < 3:
            raise _TooFewMonths(
                "At least three observed months are needed to detect a season"
            )

        # Rotate the cycle to start at the lowest month, so a season that
        # crosses the new year is one contiguous run instead of two pieces.
        start = monthly["value"].idxmin()
        rotated = pd.concat([monthly.iloc[start:], monthly.iloc[:start]])

        smoothed = preprocess_series(
            rotated["value"].reset_index(drop=True),
            window_length=window_length,
            polyorder=polyorder,
        )

        phenology = extract_phenology(
            smoothed,
            rotated["month"].values,
            threshold=threshold,
        )

        # Interpolated months fill the smoother's window but are not evidence:
        # hide their smoothed values and never report them as season dates.
        observed = rotated["value"].notna().to_numpy()
        result = rotated.assign(
            smoothed=np.where(observed, np.round(smoothed, 4), np.nan),
            **{
                key: phenology[key]
                if phenology[key] in set(rotated["month"][observed])
                else None
                for key in ("sos", "mos", "eos")
            },
        )

        return result.sort_values("month").reset_index(drop=True)

    if group_col is None:
        return _calculate_for_group(df)
    else:
        results = []
        for group_name, group_df in df.groupby(group_col):
            try:
                group_result = _calculate_for_group(group_df)
            except _TooFewMonths as exc:
                logger.warning("Skipping %s=%r: %s", group_col, group_name, exc)
                continue
            group_result[group_col] = group_name
            results.append(group_result)
        if not results:
            raise ValueError("No zone has at least three observed months")
        return pd.concat(results, ignore_index=True)


def get_growing_season(
    df: pd.DataFrame,
    value_col: str = "mean",
    date_col: str = "date",
    threshold: float = 0.2,
) -> tuple[int, int]:
    """
    Determine the growing season months from time series data.

    A convenience function that returns the start and end months
    of the primary growing season.

    Parameters
    ----------
    df:
        DataFrame with vegetation index time series
    value_col:
        Column with vegetation index values
    date_col:
        Column with dates
    threshold:
        Amplitude threshold for season detection

    Returns
    -------
    tuple[int, int]
        (start_month, end_month) as integers 1-12. If the season crosses
        the new year, start_month is greater than end_month (e.g. (10, 4)).

    Raises
    ------
    ValueError
        If no season can be detected (no clear rise above and fall below
        the threshold).
    """
    phenology = calculate_phenology(
        df,
        value_col=value_col,
        date_col=date_col,
        threshold=threshold,
    )

    sos = phenology["sos"].iloc[0]
    eos = phenology["eos"].iloc[0]

    if pd.isna(sos) or pd.isna(eos):
        raise ValueError(
            "Could not detect a growing season: the series has no clear rise "
            "above and fall below the threshold, or a crossing falls in a "
            "month with no observations. Choose the months yourself "
            "and pass them to filter_growing_season()."
        )

    return (int(sos), int(eos))


def filter_growing_season(
    df: pd.DataFrame,
    *,
    start_month: int,
    end_month: int,
    date_col: str = "date",
) -> pd.DataFrame:
    """
    Filter DataFrame to include only growing season data.

    Parameters
    ----------
    df:
        DataFrame with time series data
    start_month:
        First month of the growing season (1-12)
    end_month:
        Last month of the growing season (1-12), inclusive. If less than
        ``start_month``, the season crosses the new year (e.g. 10 to 3 is
        October to March).
    date_col:
        Column name containing dates

    Returns
    -------
    pd.DataFrame
        Rows inside the season, with a ``year`` column. ``year`` is the
        year in which the season *starts*, so October 2022 to March 2023
        is labelled 2022. Empty if no rows fall inside the season.
    """
    for name, month in (("start_month", start_month), ("end_month", end_month)):
        if month not in range(1, 13):
            raise ValueError(f"{name} must be 1-12, got {month}")

    df = df.copy()
    if not pd.api.types.is_datetime64_any_dtype(df[date_col]):
        df[date_col] = pd.to_datetime(df[date_col])

    month = df[date_col].dt.month
    year = df[date_col].dt.year
    if start_month <= end_month:
        in_season = month.between(start_month, end_month)
    else:
        in_season = (month >= start_month) | (month <= end_month)
        # Jan..end_month belong to the season that started the year before.
        year = year - (month <= end_month)

    result = df[in_season].assign(year=year[in_season]).reset_index(drop=True)
    if result.empty:
        logger.warning("No data found in growing season range")
    return result


def detect_growing_seasons(
    df: pd.DataFrame,
    *,
    value_col: str = "mean",
    date_col: str = "date",
    threshold: float = 0.2,
    min_prominence: float = 0.05,
    min_relative_amplitude: float = 0.35,
    min_separation_days: int = 60,
    max_gap_days: int = 40,
) -> pd.DataFrame:
    """Detect individual seasons in one zone's dated EVI observations.

    Supply original-cadence data, including observations beyond both ends of
    the reporting window. Each row contains green-up, peak, and green-down
    dates at the input cadence. The amplitude is the smaller of the EVI
    rise from the left trough and the fall to the right trough.
    Long gaps break the series. Incomplete or weak cycles yield no row.

    Parameters
    ----------
    df : pd.DataFrame
        Observations for one zone.
    value_col, date_col : str
        Columns holding the EVI values and their dates.
    threshold : float
        Fraction of each cycle's rise (or fall) that marks green-up
        (or green-down), between 0 and 1. The default 0.2 is near MCD12Q2's
        15% greenup and dormancy: ``eos`` marks dormancy, usually after
        harvest. Use 0.5 for mid-greenup and mid-greendown, which MCD12Q2
        reports as more stable.
    min_prominence : float
        Smallest EVI rise and fall that counts as a season.
    min_relative_amplitude : float
        Smallest rise and fall as a fraction of the series' smoothed EVI
        range, between 0 and 1. A weaker cycle merges into its neighbours.
        The default 0.35 follows MODIS MCD12Q2 (Gray et al., 2022).
    min_separation_days : int
        Smallest gap between two season peaks.
    max_gap_days : int
        Longer gaps between observations split the series.

    Returns
    -------
    pd.DataFrame
        One row per season with columns ``sos``, ``mos``, ``eos`` and
        ``amplitude``.

    Raises
    ------
    ValueError
        If a parameter is outside its valid range.
    """
    if not 0 < threshold < 1 or not np.isfinite(min_prominence) or min_prominence <= 0:
        raise ValueError("Require 0 < threshold < 1 and positive min_prominence")
    if not 0 <= min_relative_amplitude < 1:
        raise ValueError("Require 0 <= min_relative_amplitude < 1")
    if not 0 < min_separation_days or not 0 < max_gap_days:
        raise ValueError("Separation and gap limits must be positive")
    values = pd.to_numeric(df[value_col])
    series = (
        values.where(np.isfinite(values))
        .groupby(pd.to_datetime(df[date_col]))
        .mean()
        .dropna()
        .sort_index()
    )
    dates = series.index
    gaps = dates.to_series().diff().gt(pd.Timedelta(days=max_gap_days)).cumsum()
    records = []
    for _, run in series.groupby(gaps):
        if len(run) < 5:
            continue
        smoothed = preprocess_series(run)
        peaks, properties = find_peaks(smoothed, prominence=min_prominence)
        selected = []
        for idx in np.argsort(-properties["prominences"], kind="stable"):
            peak = peaks[idx]
            if all(
                abs(run.index[peak] - run.index[other])
                >= pd.Timedelta(days=min_separation_days)
                for other in selected
            ):
                selected.append(peak)
        selected.sort()
        floor = max(min_prominence, min_relative_amplitude * np.ptp(smoothed))
        last = len(run) - 1
        while True:
            edges = [0, *selected, len(run) - 1]
            troughs = [
                left + int(np.argmin(smoothed[left : right + 1]))
                for left, right in zip(edges, edges[1:])
            ]
            cycles = list(zip(troughs, selected, troughs[1:]))
            # A trough on the run's edge may be cut off, so judge only the
            # interior side of an edge cycle. Edge cycles are not reported.
            amplitude = {
                peak: min(
                    smoothed[peak] - smoothed[left] if left > 0 else np.inf,
                    smoothed[peak] - smoothed[right] if right < last else np.inf,
                )
                for left, peak, right in cycles
            }
            # Drop the weakest cycle below the floor and re-split, so its
            # neighbours absorb it, as MCD12Q2 does.
            weak = [peak for peak in amplitude if amplitude[peak] < floor]
            if not weak:
                break
            selected.remove(min(weak, key=amplitude.get))
        for left, peak, right in cycles:
            if left == 0 or right == last:
                continue
            rise = smoothed[peak] - smoothed[left]
            fall = smoothed[peak] - smoothed[right]
            start = (
                left
                + np.flatnonzero(
                    smoothed[left : peak + 1] >= smoothed[left] + threshold * rise
                )[0]
            )
            end = (
                peak
                + np.flatnonzero(
                    smoothed[peak : right + 1] <= smoothed[right] + threshold * fall
                )[0]
            )
            records.append(
                (run.index[start], run.index[peak], run.index[end], amplitude[peak])
            )
    return pd.DataFrame(records, columns=["sos", "mos", "eos", "amplitude"])
