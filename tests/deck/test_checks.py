from datetime import date

import numpy as np
import pandas as pd
import pytest

from chartbook_deck.checks import check
from chartbook_deck.sources import Result

TODAY = date(2026, 12, 26)
STEP = dict(D="B", W="W", M="MS", Q="QS", A="YS")


def result(freq, last, n=40, **kw):
    index = pd.date_range(end=last, periods=n, freq=STEP[freq])
    return Result(pd.Series(np.arange(n, dtype=float), index=index), freq, TODAY, **kw)


@pytest.mark.parametrize("freq,last,status", [
    ("Q", "2023-07-01", "stale"), ("M", "2024-01-01", "stale"),
    ("Q", "2026-07-01", "ok"), ("M", "2026-09-01", "ok"),
    ("D", "2026-12-18", "ok"), ("A", "2025-01-01", "ok")])
def test_stale_limits(freq, last, status):
    h = check(result(freq, last), TODAY)
    assert h.status == status and h.last == date.fromisoformat(last)


def test_trailing_blanks_do_not_look_current():
    r = result("M", "2026-11-01")
    r.data.iloc[-12:] = np.nan
    h = check(r, TODAY)
    assert h.status == "stale" and h.last == date(2025, 11, 1)


def test_a_series_can_have_its_own_limit():
    r = result("Q", "2026-04-01")
    assert check(r, TODAY).status == "stale" and check(r, TODAY, max_age=330).status == "ok"


def test_duplicate_dates_are_broken():
    r = result("M", "2026-11-01")
    r.data = pd.concat([r.data, r.data[-1:]])
    assert check(r, TODAY).status == "broken"


def test_very_short_history_is_broken():
    assert check(result("M", "2026-11-01", n=5), TODAY).status == "broken"


def test_projections_are_few_and_in_the_future():
    assert check(result("A", "2029-01-01", n=4), TODAY).status == "ok"


def test_unavailable_when_there_is_no_data():
    h = check(Result(None, error="ConnectionError: down"), TODAY)
    assert h.status == "unavailable" and h.last is None and "down" in h.message


def test_saved_copy_is_reported_with_its_date():
    r = result("M", "2026-11-01", error="ConnectionError: down", from_cache=True)
    r.fetched = date(2026, 12, 1)
    h = check(r, TODAY)
    assert h.status == "ok" and "Dec 1, 2026" in h.message and "down" in h.message


def test_tables_are_checked_too():
    r = result("D", "2026-12-24")
    r.data = r.data.to_frame("10 Yr")
    assert check(r, TODAY).status == "ok"
