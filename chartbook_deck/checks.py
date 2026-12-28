"""Is a series current and whole enough to show?"""
from dataclasses import dataclass
from datetime import date

import pandas as pd

# days from the date of the newest observation, which for slow data is the start of its period
LIMITS = dict(D=14, W=28, M=130, Q=230, A=800)
SHORTEST = 12


@dataclass
class Health:
    status: str  # ok | stale | broken | unavailable
    last: date | None
    message: str


def day_name(d):
    return f"{d:%b} {d.day}, {d.year}"


def check(result, today, max_age=None):
    if result.data is None:
        return Health("unavailable", None, result.error or "no data")
    seen = result.data.dropna(how="all") if isinstance(result.data, pd.DataFrame) else result.data.dropna()
    last = seen.index[-1].date()
    saved = [f"saved copy from {day_name(result.fetched)}; {result.error}"] if result.from_cache else []
    if not result.data.index.is_unique:
        return Health("broken", last, "; ".join(["duplicate dates", *saved]))
    if len(seen) < SHORTEST and last <= today:
        return Health("broken", last, "; ".join([f"only {len(seen)} values", *saved]))
    age, limit = (today - last).days, max_age or LIMITS[result.freq]
    if age > limit:
        return Health("stale", last, "; ".join([f"newest value is {age} days old, limit {limit}", *saved]))
    return Health("ok", last, "; ".join(saved))
