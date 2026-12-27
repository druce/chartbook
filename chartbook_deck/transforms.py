"""Growth and averages by calendar date. A missing period stays missing; nothing is filled in."""
import numpy as np
import pandas as pd

STEP = dict(M="MS", Q="QS", A="YS")
MONTHS = dict(M=1, Q=3, A=12)


def regular(s, freq):
    """Every period from first to last, blank where the source has none. Daily and weekly data have no fixed calendar."""
    return s.reindex(pd.date_range(s.index[0], s.index[-1], freq=STEP[freq])) if freq in STEP else s


def before(s, freq, months):
    """The value `months` earlier for each date. Daily and weekly data use the last value up to a week older."""
    s = regular(s, freq)
    then = s.index - pd.DateOffset(months=months)
    if freq in STEP:
        return pd.Series(s.reindex(then).to_numpy(), index=s.index)
    return pd.Series(s.dropna().reindex(then, method="ffill", tolerance=pd.Timedelta(days=7)).to_numpy(), index=s.index)


def growth(s, freq, months):
    return regular(s, freq) / before(s, freq, months) * 100 - 100


def annualized(s, freq, months):
    return ((regular(s, freq) / before(s, freq, months)) ** (12 / months) - 1) * 100


def diff(s, freq):
    """Change from the previous period."""
    return regular(s, freq) - before(s, freq, MONTHS[freq])


def to_monthly(s):
    """Average of each month. A latest month with reports still to come is left out."""
    spacing = np.median(np.diff(s.index.to_numpy()).astype("timedelta64[D]").astype(int)) if len(s) > 1 else 31
    if spacing > 27:
        return s
    s = s.dropna()
    monthly = s.resample("MS").mean()
    following = s.index[-1] + (pd.offsets.BDay() if spacing < 5 else pd.Timedelta(days=int(spacing)))
    return monthly if following.month != s.index[-1].month else monthly[:-1]


def rolling_sum(s, n):
    return regular(s, "M").rolling(n, min_periods=n).sum()


def rolling_mean(s, n):
    return regular(s, "M").rolling(n, min_periods=n).mean()
