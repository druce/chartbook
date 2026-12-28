import numpy as np
import pandas as pd
import pytest

from chartbook_deck.transforms import annualized, diff, growth, regular, rolling_mean, rolling_sum, to_monthly


def monthly(values, end="2026-11-01"):
    return pd.Series([float(v) for v in values], index=pd.date_range(end=end, periods=len(values), freq="MS"))


def cpi_with_missing(month):
    s = monthly(np.linspace(310, 337, 36))
    s["2025-11-01"], s["2026-11-01"] = 325.063, 337.196
    s[month + "-01"] = np.nan
    return s


@pytest.mark.parametrize("drop", [False, True])  # a missing month can be a blank row or no row
def test_growth_across_october_2025_gap(drop):
    s = cpi_with_missing("2025-10")
    g = growth(s.dropna() if drop else s, "M", 12)
    assert np.isnan(g["2025-10-01"]) and np.isnan(g["2026-10-01"])
    assert g["2026-11-01"] == pytest.approx(3.73, abs=0.01)


def test_change_after_a_gap_is_unknown():
    d = diff(monthly([1, 2, np.nan, 7, 9]).dropna(), "M")
    assert np.isnan(d["2026-10-01"]) and np.isnan(d["2026-09-01"]) and d["2026-11-01"] == 2


def test_annualized_rate_compounds():
    s = monthly([100, 101, 102, 103])
    assert annualized(s, "M", 3).iloc[-1] == pytest.approx((1.03**4 - 1) * 100)


def test_quarterly_growth_over_a_year():
    s = pd.Series([100.0, 101, 102, 103, 110], index=pd.date_range("2025-07-01", periods=5, freq="QS"))
    assert growth(s, "Q", 12).iloc[-1] == pytest.approx(10)


def test_daily_growth_uses_the_last_trading_day_a_year_ago():
    s = pd.Series([100.0, 90, 120], index=pd.to_datetime(["2025-12-19", "2025-12-22", "2026-12-21"]))
    assert growth(s, "D", 12).iloc[-1] == pytest.approx(20)  # 2025-12-21 was a Sunday, so Friday counts


def test_daily_growth_never_reaches_across_a_long_hole():
    s = pd.Series([100.0, 120], index=pd.to_datetime(["2025-10-01", "2026-12-21"]))
    assert np.isnan(growth(s, "D", 12).iloc[-1])


@pytest.fixture
def weekly():
    days = pd.date_range("2026-09-02", "2026-12-09", freq="W-WED")
    return pd.Series(np.arange(len(days), dtype=float), index=days)


def test_weekly_becomes_one_value_per_month(weekly):
    m = to_monthly(weekly)
    assert m.index.is_unique and m["2026-11-01"] == weekly["2026-11"].mean()


def test_partial_latest_month_is_dropped(weekly):
    assert to_monthly(weekly).index[-1] == pd.Timestamp("2026-11-01")


def test_complete_latest_month_is_kept(weekly):
    assert to_monthly(weekly[:"2026-11-25"]).index[-1] == pd.Timestamp("2026-11-01")  # the next report is in December


def test_daily_month_ending_on_a_holiday_is_complete():
    days = pd.bdate_range("2026-09-01", "2026-10-30")  # Oct 31 is a Saturday
    assert to_monthly(pd.Series(1.0, index=days)).index[-1] == pd.Timestamp("2026-10-01")


def test_monthly_data_passes_through():
    s = monthly([1, np.nan, 3])
    pd.testing.assert_series_equal(to_monthly(s), s, check_freq=False)


def test_rolling_sum_needs_every_month():
    s = monthly(range(24))
    assert rolling_sum(s, 12).iloc[-1] == sum(range(12, 24))
    s.iloc[-5] = np.nan
    assert np.isnan(rolling_sum(s, 12).iloc[-1])
    assert np.isnan(rolling_sum(s.dropna(), 12).iloc[-1])


def test_rolling_mean_needs_every_month():
    assert rolling_mean(monthly([1, 2, 3, 4]), 3).iloc[-1] == 3
    assert np.isnan(rolling_mean(monthly([1, 2, np.nan, 4]), 3).iloc[-1])


def test_regular_shows_missing_periods():
    s = monthly([1, 2, 3, 4]).drop(pd.Timestamp("2026-10-01"))
    r = regular(s, "M")
    assert len(r) == 4 and np.isnan(r["2026-10-01"])
    q = pd.Series([1.0, 3], index=pd.to_datetime(["2026-01-01", "2026-07-01"]))
    assert np.isnan(regular(q, "Q")["2026-04-01"])
    assert len(regular(pd.Series([1.0, 2], index=pd.to_datetime(["2026-12-18", "2026-12-21"])), "D")) == 2  # weekends are not gaps
