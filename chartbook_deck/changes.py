"""What moved since the last review, and the sentences computed from the data."""
import json
import re
import shutil
from dataclasses import dataclass
from datetime import date

import numpy as np
import pandas as pd

from .transforms import MONTHS, STEP

KEEP_YEARS = 5  # history kept in each snapshot; enough for growth rates and revisions
SPANS = {"3m": (3, "in three months"), "1y": (12, "in a year")}
QUARTERS = {1: "first", 2: "second", 3: "third", 4: "fourth"}


@dataclass
class Baseline:
    values: dict[str, pd.Series]
    asof: date
    first_run: bool


@dataclass
class Move:
    id: str
    before: float
    after: float
    score: float


@dataclass
class Revision:
    id: str
    date: date
    before: float
    after: float


def _single(results):
    return {k: r.data for k, r in results.items() if isinstance(r.data, pd.Series)}


def save_snapshot(results, dir, today, skip=()):
    """`skip` names series whose history is rewritten without being revised, such as dividend-adjusted prices."""
    dir.mkdir(parents=True, exist_ok=True)
    since = pd.Timestamp(today) - pd.DateOffset(years=KEEP_YEARS)
    rows = [pd.DataFrame(dict(id=k, date=s.index, value=s.to_numpy())) for k, s in ((k, s[s.index >= since].dropna()) for k, s in _single(results).items() if k not in skip)]
    path = dir / f"{today.isoformat()}.csv.gz"
    pd.concat(rows or [pd.DataFrame(columns=["id", "date", "value"])]).to_csv(path, index=False)
    return path


def mark_reviewed(dir):
    """Make the newest snapshot the comparison point. It is copied, so refreshing again today cannot change it."""
    found = sorted(dir.glob("????-??-??.csv.gz"))
    if not found:
        raise FileNotFoundError(f"no snapshot in {dir}; run the refresh first")
    day = found[-1].name[:10]
    shutil.copyfile(found[-1], dir / "reviewed.csv.gz")
    (dir / "reviewed.json").write_text(json.dumps(dict(date=day)))
    return date.fromisoformat(day)


def baseline(dir, results, today):
    marker = dir / "reviewed.json"
    if marker.exists():
        frame = pd.read_csv(dir / "reviewed.csv.gz", parse_dates=["date"])
        values = {k: g.set_index("date")["value"] for k, g in frame.groupby("id")}
        return Baseline(values, date.fromisoformat(json.loads(marker.read_text())["date"]), False)
    cut = pd.Timestamp(today) - pd.DateOffset(months=3)
    # a month or quarter is dated by its first day, so count it only once it had ended
    ended = {k: s.index + pd.DateOffset(months=MONTHS.get(results[k].freq, 0)) <= cut for k, s in _single(results).items()}
    return Baseline({k: s[ended[k]] for k, s in _single(results).items()}, cut.date(), True)


def _typical(s, steps):
    """Standard deviation of changes over `steps` observations in the past 10 years, leaving out 2020-21."""
    s = s[s.index >= s.index[-1] - pd.DateOffset(years=10)]
    covid = pd.Series((s.index.year == 2020) | (s.index.year == 2021), index=s.index)
    changes = s.diff(steps)[~(covid | covid.shift(steps, fill_value=False))].dropna()
    return changes.std() if len(changes) >= 12 else np.nan


def rank(now, base, n=8, relative=()):
    """Largest moves for their size. Series in `relative` (prices, dollar amounts) are judged by percent, not points."""
    moves = []
    for id, s in now.items():
        s, old = s.dropna(), base.values.get(id, pd.Series(dtype=float)).dropna()
        if s.empty or old.empty or s.index[-1] <= old.index[-1]:
            continue
        scale = np.log if id in relative and s.min() > 0 and old.iloc[-1] > 0 else (lambda v: v)
        normal = _typical(scale(s), int((s.index > old.index[-1]).sum()))
        change = scale(s.iloc[-1]) - scale(old.iloc[-1])
        if normal > 1e-9 and change:
            moves.append(Move(id, old.iloc[-1], s.iloc[-1], abs(change) / normal))
    return sorted(moves, key=lambda m: -m.score)[:n]


def revisions(now, base):
    """The most recent already-published value that changed, for each series."""
    found = []
    for id, s in now.items():
        both = pd.concat([s, base.values.get(id, pd.Series(dtype=float))], axis=1, join="inner").dropna()
        changed = both[~np.isclose(both.iloc[:, 0], both.iloc[:, 1], rtol=1e-9)]
        if len(changed):
            after, before = changed.iloc[-1]
            found.append(Revision(id, changed.index[-1].date(), before, after))
    return found


def number(value, fmt):
    text = format(value, fmt)
    if not text.strip("-0.,"):
        text = text.lstrip("-")  # never "-0.0"
    return text.replace("-", "\u2212")


def value_before(s, freq, months):
    """Value `months` before the newest one, or None if that period is missing."""
    seen = s.dropna()
    then = seen.index[-1] - pd.DateOffset(months=months)
    if freq in STEP:
        return seen.get(then)
    near = seen[then - pd.Timedelta(days=7):then]
    return near.iloc[-1] if len(near) else None


def _when(day, freq):
    if freq == "A":
        return str(day.year)
    if freq == "Q":
        return f"the {QUARTERS[day.quarter]} quarter"
    return f"{day:%B %Y}" if freq == "M" else f"{day:%B} {day.day}"


def _fact(field, arg, line, lines):
    s, freq, fmt = line
    seen = s.dropna()
    last = seen.iloc[-1]
    shown = lambda v: float(format(v, fmt).replace(",", ""))
    if field == "last":
        return number(last, fmt)
    if field == "size":
        return number(abs(last), fmt)
    if field == "when":
        return _when(seen.index[-1], freq)
    if field == "rose":
        return "fell" if shown(last) < 0 else "rose"
    if field == "added":
        return "subtracted" if shown(last) < 0 else "added"
    if field == "to":  # goes with added
        return "from" if shown(last) < 0 else "to"
    if field == "vs":
        other = shown(lines[arg][0].dropna().iloc[-1]) if arg in lines else float(arg)
        return "level with" if shown(last) == other else "above" if shown(last) > other else "below"
    if field == "ago":
        then = value_before(s, freq, SPANS[arg][0])
        return "" if then is None else number(then, fmt)
    if field in ("move", "pct"):
        months, words = SPANS[arg or "3m"]
        then = value_before(s, freq, months)
        if then is None:
            return ""
        # from the rounded values, so the sentence agrees with the numbers beside it
        change = shown(last) - shown(then) if field == "move" else round((last / then - 1) * 100, 1)
        size = format(abs(change), fmt if field == "move" else ",.1f")
        if not size.strip("0.,"):
            return f"unchanged {words}"
        return f"{'up' if change > 0 else 'down'} {size}{' points' if field == 'move' else '%'} {words}"
    raise ValueError(field)


def takeaway(template, s, freq="M", fmt=",.1f", first=None):
    """Fill a sentence from the data. `{last}` reads the main line (`first`), `{Name.last}` a named one.

    Fields: last, size (no sign), when, rose, added, to, move, pct and ago (with :3m or :1y), vs:number or vs:line name.
    """
    lines = s if isinstance(s, dict) else {"": (s, freq, fmt)}
    main = next(iter(lines), "") if first is None else first

    def fill(match):
        lead, name, field, arg = match.groups()
        try:
            text = _fact(field, arg, lines[name or main], lines)
        except (ValueError, KeyError) as e:
            raise ValueError(f"cannot fill {match.group().strip(', ')} in {template!r}: {e}") from None
        return lead + text if text else ""

    return re.sub(r"(,? ?)\{(?:([^{}.:]+)\.)?(\w+)(?::([^{}]+))?\}", fill, template)


def sentence(template, lines, first=None):
    """A takeaway from the clauses, separated by "; ", that can be filled. None if none can."""
    said = []
    for clause in template.split("; "):
        try:
            said.append(takeaway(clause, lines, first=first))
        except ValueError:
            continue  # its series is missing; the rest still holds
    text = re.sub(r"(?<![\d.,])0,000", "0", "; ".join(said))  # a figure in thousands that is nil
    return text[0].upper() + text[1:] if text else None
