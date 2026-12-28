"""Returns of exchange-traded funds, from closes that include dividends."""
import pandas as pd

SPANS = {"1m": pd.DateOffset(months=1), "1y": pd.DateOffset(years=1), "5y": pd.DateOffset(years=5)}
TABLE = ["1m", "ytd", "1y", "5y"]
NEAR = pd.Timedelta(days=7)  # a start this close to the day asked for is a weekend or a holiday, not a short history


def total(s, span):
    """Return in percent to the latest close, or None when the history does not reach back far enough. `5y` is per year.

    `ytd` covers the year of the latest close, so until a new year's first trading day it is the whole year just ended.
    """
    s = s.dropna()
    if s.empty:
        return None
    last = s.index[-1]
    start = pd.Timestamp(last.year - 1, 12, 31) if span == "ytd" else last - SPANS[span]
    before = s[start - NEAR:start]
    if before.empty:
        return None
    ratio = s.iloc[-1] / before.iloc[-1]
    return (ratio ** (1 / 5 if span == "5y" else 1) - 1) * 100


def ytd_label(last, today):
    return f"{last.year} to date" if last.year == today.year else str(last.year)


def label(span, last, today):
    return {"1m": "1 month", "1y": "1 year", "5y": "5 years"}.get(span) or ytd_label(last, today)


def show(value):
    return "\u2013" if value is None else f"{round(value, 1) + 0:.1f}".replace("-", "\u2212")


def relative(s, benchmark):
    """One price against another: 100 on the first day both have."""
    both = pd.concat([s, benchmark], axis=1, join="inner").dropna()
    ratio = both.iloc[:, 0] / both.iloc[:, 1]
    return ratio / ratio.iloc[0] * 100 if len(ratio) else ratio


def best_and_worst(values):
    """Names of the highest and lowest; values may be missing. None when there are not two to compare."""
    seen = {k: v for k, v in values.items() if v is not None}
    return (max(seen, key=seen.get), min(seen, key=seen.get)) if len(seen) > 1 else None


def inside(name):
    """A fund's name in the middle of a sentence."""
    return f"the {name}" if name.startswith(("S&P", "Nasdaq", "Dow")) else name[0].lower() + name[1:]
