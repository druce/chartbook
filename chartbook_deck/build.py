"""Refresh the data and build the whole deck. The notebook calls run()."""
import os
import time
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path

import pandas as pd
from dotenv import dotenv_values

from . import changes, charts, checks, commentary, config, page, returns, sources
from .commentary import Commentary
from .transforms import annualized, before, diff, growth, regular, rolling_mean, rolling_sum, to_monthly

START = "1990-01-01"
KEYS = ("FRED_API_KEY", "FMP_API_KEY")
MISSING = ": data unavailable"
SUMMARY = "indicators"  # the opening slide
SUMMARY_SLIDES = ["recession-watch", "real-spending", "long-rates", "stocks"]  # behind its bullets when Claude does not write them
CURVE_TENORS = ["1 Mo", "2 Mo", "3 Mo", "6 Mo", "1 Yr", "2 Yr", "3 Yr", "5 Yr", "7 Yr", "10 Yr", "20 Yr", "30 Yr"]

TRANSFORMS = {
    "level": lambda s, f: (regular(s, f), f),
    "yoy": lambda s, f: (growth(s, f, 12), f),
    "ann3": lambda s, f: (annualized(s, f, 3), f),
    "diff": lambda s, f: (diff(s, f), f),
    "diff_avg3": lambda s, f: (rolling_mean(diff(s, f), 3), f),
    "avg3": lambda s, f: (rolling_mean(s, 3), f),
    "sum12": lambda s, f: (rolling_sum(s, 12), f),
    "monthly": lambda s, f: (to_monthly(s), "M"),
    "monthly_yoy": lambda s, f: (growth(to_monthly(s), "M", 12), "M"),
    "year_end": lambda s, f: (s.set_axis(s.index + pd.offsets.YearEnd(0)), f),
}


# how a transformed series is named on the "what changed" slide
HOW_NAMES = {"yoy": "one-year change", "ann3": "3-month pace", "diff": "monthly change", "diff_avg3": "3-month average change",
             "avg3": "3-month average", "contrib12": "contribution to one-year change", "sum12": "12-month total", "monthly_yoy": "one-year change"}


@dataclass
class Report:
    html: Path
    health: pd.DataFrame
    seconds: float
    images_error: str | None = None


def load_keys(root):
    found = dotenv_values(root / ".env")
    return {k: v for k in KEYS if (v := found.get(k) or os.environ.get(k))}


def _same_periods(other, s, freq):
    """Another series on the dates of `s`; blank where it has no value for the same period."""
    return (to_monthly(other) if freq == "M" else other).reindex(s.index)


def make_line(spec, results):
    """(values, frequency, untransformed values), or None when a series it needs is unavailable."""
    got = [results[id] for id in [*spec.drawn_from(), *([spec.after] if spec.after else [])]]
    if any(r.data is None for r in got):
        return None
    raw, freq = got[0].data, got[0].freq
    if not raw.notna().any():
        return None
    base = returns.relative(raw, results[spec.against].data) if spec.against else raw
    if spec.less:
        base = base - _same_periods(results[spec.less].data, base, freq)
    if spec.over:
        base = base / _same_periods(results[spec.over].data, base, freq) * 100
    if not base.notna().any():
        return None
    if spec.how == "contrib12":
        s = (regular(base, freq) - before(base, freq, 12)) / before(results[spec.of].data, freq, 12).reindex(regular(base, freq).index) * 100
    else:
        s, freq = TRANSFORMS[spec.how](base, freq)
    if spec.after:
        s = s[s.index > results[spec.after].data.dropna().index[-1]]
    s = s * spec.scale
    return (s, freq, raw) if s.notna().any() else None


def source_text(specs):
    groups = {}
    for s in specs:
        names = groups.setdefault(" via FRED" if s.source == "fred" else "", [])
        if s.publisher not in names:
            names.append(s.publisher)
    return "; ".join(", ".join(names) + suffix for suffix, names in groups.items())


def _day(s, freq):
    last = s.dropna().index[-1]
    return checks.day_name(last) if freq in "DW" else charts.date_label(last, pd.date_range(last, periods=3, freq={"M": "MS", "Q": "QS", "A": "YS"}[freq]))


def asof_text(lines):
    """The newest date shown; line by line when the lines end at different times."""
    days = {}
    for name, (s, freq, *_) in lines.items():
        days.setdefault(_day(s, freq), []).append(name)
    return next(iter(days)) if len(days) == 1 else ", ".join(f"{day} ({', '.join(names)})" for day, names in days.items())


def _gap_note(lines, start, said="No {} value was published."):
    """Recent periods without a value, which leave a break in the line."""
    missing = set()
    for s, _, raw in lines.values():
        freq = {1: "M", 3: "Q"}.get(round(charts._spacing(raw.index) / 30.4)) if isinstance(raw, pd.Series) else None
        if freq:
            seen = regular(raw.dropna(), freq)
            missing |= {charts.date_label(d, seen.index) for d in seen.index[seen.isna()] if d >= seen.index[-1] - pd.DateOffset(years=3) and d >= start}
    return said.format(" or ".join(sorted(missing))) if 0 < len(missing) <= 3 else None


def _yield_curve(chart, cfg, results, today):
    """Yields by maturity on the latest day and three earlier ones."""
    frame = results["TREASURY_CURVE"].data
    frame = frame[[t for t in CURVE_TENORS if t in frame]].dropna(how="all")
    last = frame.index[-1]
    curves = {}
    for name, day in (("Latest", last), ("1 week ago", last - pd.DateOffset(weeks=1)), ("3 months ago", last - pd.DateOffset(months=3)), ("1 year ago", last - pd.DateOffset(years=1))):
        near = frame[day - pd.Timedelta(days=7):day]
        if len(near):
            curves[name] = near.iloc[-1].dropna()
    panel = charts.Panel(curves, "curve", chart.units, fmt=chart.fmt)
    facts = {t: (frame[t], "D", frame[t]) for t in frame}
    return panel, facts, checks.day_name(last)


def _ranked_returns(chart, cfg, results, today):
    """Returns over one span, one bar for each fund that has data."""
    have = {name: results[v.series].data.dropna() for name, v in chart.lines.items() if results[v.series].data is not None}
    values = {name: value for name, s in have.items() if (value := returns.total(s, chart.span)) is not None}
    if not values:
        return None, {}, ""
    last = max(s.index[-1] for s in have.values())
    return charts.Panel({"Return": pd.Series(values)}, "ranked", chart.units, fmt=chart.fmt), {n: (have[n], "D", have[n]) for n in values}, checks.day_name(last)


CUSTOM = {"yield_curve": _yield_curve, "ranked_returns": _ranked_returns}
PARTIAL = {"ranked_returns"}  # builders that can leave out a missing series


def _problems(ids, cfg, results, today):
    """What a reader must know about these series before trusting them: (chart tag, slide text)."""
    found = []
    for id in ids:
        health, title, result = checks.check(results[id], today, cfg.series[id].params.get("max_age")), cfg.series[id].title, results[id]
        if health.status == "stale":
            found.append(("Stale", f"Stale: {title}, last value {_day(result.data, result.freq)}"))
        elif health.status == "broken":
            found.append(("Check data", f"Check data: {title}, {health.message}"))
        elif result.from_cache:
            found.append(("Saved copy", f"Saved copy from {checks.day_name(result.fetched)}: {title}"))
    return found


def _between(s):
    """Drop blanks before the first value and after the last; blanks inside stay."""
    return s[s.first_valid_index():s.last_valid_index()] if s.notna().any() else s[:0]


def make_chart(chart, cfg, results, today):
    """(figure, lines by name, problems). A line that is missing is named; a chart with no lines says so."""
    specs = config.chart_lines(chart)
    ids = list(dict.fromkeys(id for v in specs.values() for id in v.drawn_from()))
    source = source_text([cfg.series[i] for i in ids])
    if chart.custom:
        ready = chart.custom in PARTIAL or all(results[i].data is not None for i in ids)
        panel, lines, asof = CUSTOM[chart.custom](chart, cfg, results, today) if ready else (None, {}, "")
    else:
        lines = {name: line for name, v in specs.items() if (line := make_line(v, results))}
        if chart.kind == "ranked" and lines:  # bars compare one period, so a line without a value for the newest is left out
            newest = max(s.last_valid_index() for s, *_ in lines.values())
            lines = {n: line for n, line in lines.items() if line[0].last_valid_index() == newest}
    gone = [n for n in specs if n not in lines] if chart.custom in PARTIAL else [] if chart.custom else [n for n in specs if n not in lines and not (specs[n].after and results[specs[n].series].data is not None)]
    problems = _problems(ids, cfg, results, today) + [(f"{n} unavailable",) * 2 for n in gone]
    if not lines or (chart.kind == "stacked" and gone):
        return charts.unavailable(chart.title, chart.units, source), lines or {}, problems
    if chart.custom:
        name = chart.title.replace("{ytd}", returns.ytd_label(max(s.index[-1] for s, *_ in lines.values()), today))
        return charts.build(name, panel, source, asof, tag=problems[0][0] if problems else None, note=chart.note), lines, problems

    if chart.kind == "ranked":
        panel = charts.Panel({chart.title: pd.Series({n: s.dropna().iloc[-1] for n, (s, *_) in lines.items()})}, "ranked", chart.units, fmt=chart.fmt)
        return charts.build(chart.title, panel, source, asof_text(lines), tag=problems[0][0] if problems else None, note=chart.note), lines, problems

    start = pd.Timestamp(START)
    if chart.years:
        start = pd.Timestamp(today) - pd.DateOffset(years=chart.years)
    shown = {name: _between(s[start:]) for name, (s, *_) in lines.items()}
    shown = {name: s for name, s in shown.items() if len(s)}
    if not shown:  # a saved copy older than the chart's window
        return charts.unavailable(chart.title, chart.units, source), {}, problems
    total = shown.pop(chart.total_name, None) if chart.total else None
    panel = charts.Panel(shown, chart.kind, chart.units, total=total, fmt=chart.fmt, y_range=tuple(chart.y_range) if chart.y_range else None,
                         total_name=chart.total_name, log=chart.log, dashed=tuple(chart.dashed))
    for name in panel.dashed:  # a projection's last value belongs to a year far from "now"
        if name in shown:
            panel.series = {f"{n}, {s.index[-1].year}" if n == name else n: s for n, s in panel.series.items()}
            panel.dashed = tuple(f"{n}, {shown[n].index[-1].year}" if n == name else n for n in panel.dashed)
    calendar = {n: v for n, v in lines.items() if cfg.series[specs[n].series].source == "fmp_calendar"}  # it lacks values that were published
    gaps = [_gap_note({n: v for n, v in lines.items() if n not in calendar}, start), _gap_note(calendar, start, "FMP has no {} value.")]
    note = " ".join(filter(None, [chart.note, *gaps])) or None
    dated = {n: v for n, v in lines.items() if n not in chart.dashed}
    recessions = results["USREC"].data
    fig = charts.build(chart.title, panel, source, asof_text(dated), recessions, tag=problems[0][0] if problems else None, note=note)
    return fig, lines, problems


def make_slide(spec, cfg, results, today):
    figures, lines, problems = [], {}, []
    for chart in spec.charts:
        fig, found, bad = make_chart(chart, cfg, results, today)
        figures.append(fig)
        problems += [b for b in bad if b not in problems]
        lines = {**{n: (s, f, config.chart_lines(chart)[n].fmt or chart.fmt if n in config.chart_lines(chart) else chart.fmt) for n, (s, f, _) in found.items()}, **lines}
    if spec.charts and len(spec.charts) > 1:  # the first chart's first line leads
        order = [n for c in spec.charts for n in config.chart_lines(c) if n in lines]
        lines = {n: lines[n] for n in dict.fromkeys([*order, *lines])}
    problems += [b for b in _problems(dict.fromkeys(id for v in spec.facts.values() for id in v.drawn_from()), cfg, results, today) if b not in problems]
    for name, v in spec.facts.items():
        if line := make_line(v, results):
            lines[name] = (line[0], line[1], v.fmt or ",.1f")

    first = next(iter(spec.charts[0].lines)) if spec.charts else None

    def say(template, otherwise):
        return changes.sentence(template, lines, None if spec.charts and spec.charts[0].custom else first) or otherwise if "{" in template else template

    stats = spec.stats
    if stats is None and len(spec.charts) == 1 and lines:
        unit = _unit(spec.charts[0].units)
        name = next(iter(spec.charts[0].lines))
        stats = [[f"{name}, latest" if len(spec.charts[0].lines) > 1 else "Latest", f"{{{name}.last}}{unit}"],
                 ["3 months earlier", f"{{{name}.ago:3m}}{unit}"], ["1 year earlier", f"{{{name}.ago:1y}}{unit}"]]
    filled = [(say(label, label), say(value, "")) for label, value in stats or []]
    template = spec.takeaway
    if spec.charts and spec.charts[0].kind == "ranked":  # {most} and {least} name the longest and shortest bars
        values = {n: lines[n][0].dropna().iloc[-1] for n in spec.charts[0].lines if n in lines}
        if values:
            for word, name in (("most", max(values, key=values.get)), ("least", min(values, key=values.get))):
                template = template.replace(f"{{{word}}}", returns.inside(name)).replace(f"{{{word}.", f"{{{name}.")
    headline = say(template, f"{spec.title}{MISSING}")
    if spec.charts and spec.charts[0].custom == "ranked_returns":
        headline = _ranked_sentence(spec.charts[0], results, today) or f"{spec.title}{MISSING}"
    return page.Slide(spec.id, spec.section, spec.title, headline,
                      [(a, b) for a, b in filled if b.strip("%")], figures, tag_text(problems), problems=problems,
                      lead_missing=bool(spec.charts) and not spec.charts[0].custom and first not in lines)


def _inside(title):
    """A title in the middle of a phrase; GDP and other initials stay as they are."""
    return title if title[1:2].isupper() else title[0].lower() + title[1:]


def _capital(text):
    return text[:1].upper() + text[1:]


def make_returns(spec, cfg, results, today):
    """The table of fund returns."""
    ids = [id for rows in spec.groups.values() for id in rows.values()]
    have = {id: results[id].data.dropna() for id in ids if results[id].data is not None}
    names = {id: name for rows in spec.groups.values() for name, id in rows.items()}
    problems = _problems(have, cfg, results, today) + [(f"{names[id]} unavailable",) * 2 for id in ids if id not in have]
    if not have:
        return page.Slide(spec.id, spec.section, spec.title, f"{spec.title}{MISSING}", tag=tag_text(problems), problems=problems, lead_missing=True)
    last = max(s.index[-1] for s in have.values())
    values = {id: [returns.total(have[id], span) if id in have else None for span in returns.TABLE] for id in ids}
    year = {names[id]: v[returns.TABLE.index("1y")] for id, v in values.items()}
    lead, said = next(iter(year)), []
    if year[lead] is not None:
        said.append(f"{returns.inside(lead)} returned {returns.show(year[lead])}% in a year")
    if ends := returns.best_and_worst(year):
        said.append(f"{returns.inside(ends[0])} returned the most, {returns.show(year[ends[0]])}%, and {returns.inside(ends[1])} the least, {returns.show(year[ends[1]])}%")
    table = dict(columns=[returns.label(span, last, today) for span in returns.TABLE],
                 groups=[(group, [(name, cfg.series[id].params["ticker"], [returns.show(v) for v in values[id]]) for name, id in rows.items()]) for group, rows in spec.groups.items()],
                 note=f"Percent. Returns include dividends; 5 years is the average per year. Source: {source_text([cfg.series[i] for i in ids])}. Data to {checks.day_name(last)}.")
    return page.Slide(spec.id, spec.section, spec.title, _capital("; ".join(said)) or f"{spec.title}{MISSING}", table=table, kind="returns", tag=tag_text(problems), problems=problems)


def _ranked_sentence(chart, results, today):
    """Who leads and who trails on a chart of ranked returns."""
    _, lines, _ = _ranked_returns(chart, None, results, today)
    values = {name: returns.total(s, chart.span) for name, (s, *_) in lines.items()}
    if not (ends := returns.best_and_worst(values)):
        return None
    period = returns.label(chart.span, max(s.index[-1] for s, *_ in lines.values()), today)
    return f"{ends[0]} leads the sectors at {returns.show(values[ends[0]])}% ({period}); {returns.inside(ends[1])} trails at {returns.show(values[ends[1]])}%"


def tag_text(problems):
    return "; ".join(text for _, text in problems[:2]) + (f"; {len(problems) - 2} more" if len(problems) > 2 else "") or None


def computed_commentary(section, slides, downloaded):
    """The first slide's sentence as the headline and the next four as bullets."""
    lead, *others = slides
    said = [s for s in others if not s.takeaway.endswith(MISSING)]
    return Commentary(f"{lead.title}{MISSING}" if lead.lead_missing else lead.takeaway, [(s.takeaway, s.id) for s in said[:4]], "computed", checks.day_name(downloaded))


def title_page(section, slides, text):
    """A section's first page: its text, three of its charts, and links to its slides."""
    by_id = {s.id: s for s in slides}
    picks = [(by_id[id], int(n)) for id, n in (c.split("/") for c in section.charts)]
    problems = list(dict.fromkeys(p for s in [slides[0], *(s for s, _ in picks)] for p in s.problems))
    return page.Slide(f"section-{section.id}", section.id, section.name, text.headline, figures=[s.figures[n - 1] for s, n in picks],
                      images=[f"{s.id}-{n}" for s, n in picks], tag=tag_text(problems), problems=problems,
                      kind="title", text=text, links=[(s.title, s.id) for s in slides])


def arrange(cfg, slides, texts):
    """The deck in reading order: opening, contents, then each section behind its title page."""
    opening = [s for s in slides if s.section == config.OVERVIEW]
    contents = page.Slide("contents", config.OVERVIEW, "Contents", "Contents", kind="contents")
    contents.table = dict(rows=[(s.name, s.about, f"section-{s.id}") for s in cfg.sections])
    for s in opening:
        if s.id == SUMMARY:
            s.kind, s.text = "title", texts[config.OVERVIEW]
            s.links = [(o.title, o.id) for o in [*opening, contents] if o is not s]
    deck = [*opening, contents]
    for section in cfg.sections:
        mine = [s for s in slides if s.section == section.id]
        deck += [title_page(section, mine, texts[section.id]), *mine]
    return deck


@dataclass
class Measure:
    name: str
    section: str
    slide: str
    line: config.LineSpec
    fmt: str
    unit: str
    relative: bool  # a price or an amount, whose moves are judged in percent

    def show(self, value):
        return changes.number(value, self.fmt) + spelled(self.unit, self.fmt)


def _unit(units, spell_out=False):
    """What to write after a number: %, or its magnitude where the units line is not beside it."""
    if "percent" in units and "percentage points" not in units:
        return "%"
    sizes = {"thousands": ",000", "millions": " million", "billions": " billion", "trillions": " trillion"}
    return next((word for key, word in sizes.items() if key in units), "") if spell_out else ""


def spelled(unit, fmt):
    """6 thousand is written 6,000, but 87.5 thousand stays in words."""
    return " thousand" if unit == ",000" and not fmt.endswith(".0f") else unit


def rewritten(cfg, id):
    """Dividend-adjusted prices: their old values change at every dividend, and are not prices anyone paid."""
    return bool(cfg.series[id].params.get("adjusted"))


def measures(cfg):
    """One entry per series drawn on a slide, linked to the slide about it rather than to the overview."""
    found = {}
    names = {s.id: s.name for s in cfg.sections} | {config.OVERVIEW: "Overview"}
    for slide in sorted(cfg.slides, key=lambda s: s.section == config.OVERVIEW):
        for chart in slide.charts:
            for v in config.chart_lines(chart).values():
                if chart.custom or v.after or rewritten(cfg, v.series) or v.how == "year_end" or v.series in found:
                    continue
                name = (cfg.series[v.series].title + (f" less {_inside(cfg.series[v.less].title)}" if v.less else "")
                        + (f", percent of {_inside(cfg.series[v.over].title)}" if v.over else "") + (f", {HOW_NAMES[v.how]}" if v.how in HOW_NAMES else ""))
                found[v.series] = Measure(name, names[slide.section], slide.id, v, v.fmt or chart.fmt, _unit(chart.units, spell_out=True), v.how == "level" and "percent" not in chart.units)
    return found


def _whole_months(s, freq):
    """A snapshot starts mid-month, and the average of part of a month would look like a revision."""
    return s if s is None or s.empty or freq not in ("D", "W") else s[s.index >= s.index[0] + pd.offsets.MonthBegin()]


def make_changes(spec, cfg, results, base):
    """Slide 2: the largest moves since the last review, what has new data, and what was revised."""
    old = {id: sources.Result(_whole_months(base.values.get(id), r.freq), r.freq) for id, r in results.items()}
    known, now, then = measures(cfg), {}, {}
    for id, m in known.items():
        new_line, old_line = make_line(m.line, results), make_line(m.line, old)
        if new_line and old_line:
            digits = int(m.fmt[-2])  # judge changes by the digits shown
            now[id], then[id] = new_line[0].round(digits), old_line[0].round(digits)
    base = changes.Baseline(then, base.asof, base.first_run)
    fresh = [id for id in now if now[id].last_valid_index() > then[id].last_valid_index()]
    moves = [dict(name=known[m.id].name, slide=known[m.id].slide, before=known[m.id].show(m.before), after=known[m.id].show(m.after), size=f"{m.score:.1f}")
             for m in changes.rank(now, base, relative={id for id in now if known[id].relative})]
    revised = [] if base.first_run else [f"{known[r.id].name}, {_day(now[r.id][:pd.Timestamp(r.date)], make_line(known[r.id].line, results)[1])}: {known[r.id].show(r.before)} to {known[r.id].show(r.after)}"
                                         for r in changes.revisions(now, base)]
    day = f"{base.asof:%B} {base.asof.day}, {base.asof.year}"
    if not fresh and not base.first_run:
        headline = "No new data since your last review"
    elif moves:
        headline = f"Largest move: {moves[0]['name']}, from {moves[0]['before']} to {moves[0]['after']}"
    else:
        headline = "New data, but no change to report"
    sections = {}
    for id, m in known.items():
        if id in now:
            have = sections.setdefault(m.section, [0, 0])
            have[0] += id in fresh
            have[1] += 1
    return page.Slide(spec.id, spec.section, spec.title, headline, table=dict(
        since=f"First run: compared with data through {base.asof:%B %Y}." if base.first_run else f"Since your review on {day}.",
        moves=moves, fresh=len(fresh), total=len(now), sections=[(k, a, b) for k, (a, b) in sections.items()], revised=revised[:8], more=max(0, len(revised) - 8)), kind="changes")


def health_table(cfg, results, today):
    rows = []
    for id, s in cfg.series.items():
        h = checks.check(results[id], today, s.params.get("max_age"))
        rows.append(dict(series=id, title=s.title, status=h.status, newest=h.last, message=h.message))
    frame = pd.DataFrame(rows)
    urgency = frame["status"].map(dict(unavailable=0, broken=1, stale=2, ok=4)).where((frame["status"] != "ok") | (frame["message"] == ""), 3)
    return frame.loc[urgency.sort_values(kind="stable").index].reset_index(drop=True)


def _page(cfg, slides, written, downloaded, today):
    """The finished page: Claude's text where there is some, and otherwise sentences computed from the data."""
    by_id = {s.id: s for s in slides}
    texts = {s.id: computed_commentary(s, [x for x in slides if x.section == s.id], downloaded) for s in cfg.sections}
    leads = {s.id: next(x for x in slides if x.section == s.id) for s in cfg.sections}
    if SUMMARY in by_id:
        texts[config.OVERVIEW] = computed_commentary(None, [by_id[i] for i in [SUMMARY, *SUMMARY_SLIDES] if i in by_id], downloaded)
        leads[config.OVERVIEW] = by_id[SUMMARY]
    # without its main series a section keeps the computed text, which says so
    texts |= {id: replace(t, asof=checks.day_name(downloaded)) for id, t in written.items() if id in texts and not leads[id].lead_missing}
    deck = arrange(cfg, slides, texts)
    return page.render(deck, today, {config.OVERVIEW: ("Overview", "Overview")} | {s.id: (s.name, s.short) for s in cfg.sections})


def run(root, today=None, images=True, force=False, rewrite=False, write=True):
    """`rewrite` asks Claude for new text even if the facts have not changed; `write=False` never asks."""
    began, root, today = time.monotonic(), Path(root), today or date.today()
    cfg, keys = config.load(root / "deck.yaml"), load_keys(root)
    if missing := config.undeclared(cfg):
        raise ValueError(f"deck.yaml uses series it does not declare: {', '.join(sorted(missing))}")
    results = sources.fetch_all(cfg.series, root / "data" / "cache", keys, today=today, force=force)
    base = changes.baseline(root / "data" / "snapshots", results, today)
    downloaded = max((r.fetched for r in results.values() if r.fetched), default=today)
    editions = {"chartbook.html": cfg, "public.html": config.public(cfg)}
    make = lambda s, c: make_changes(s, c, results, base) if s.id == "changes" else make_returns(s, c, results, today) if s.groups else make_slide(s, c, results, today)
    slides = {"chartbook.html": [make(s, cfg) for s in cfg.slides]}
    # slides with nothing private in them are the same in both; "what changed" covers every series
    slides["public.html"] = [done if s == mine and s.id != "changes" else make(s, editions["public.html"])
                             for s, mine, done in zip(editions["public.html"].slides, cfg.slides, slides["chartbook.html"])]
    changes.save_snapshot(results, root / "data" / "snapshots", today, skip={id for id in cfg.series if rewritten(cfg, id)})

    # one text serves both copies, so Claude is given only what may be published
    sections = [s.id for s in cfg.sections] + ([config.OVERVIEW] if any(s.id == SUMMARY for s in cfg.slides) else [])
    facts = {id: commentary.facts(id, editions["public.html"], results, today) for id in sections}
    folder = root / "data" / "commentary"
    written, text_error = commentary.write(facts, folder, rewrite) if write else commentary.saved(facts, folder) or ({}, None)

    out = root / "output"
    out.mkdir(parents=True, exist_ok=True)
    pages = {name: _page(c, slides[name], written, downloaded, today) for name, c in editions.items()}
    if any(k in html for k in keys.values() for html in pages.values()):
        raise RuntimeError("an API key reached the page; nothing was written")
    for name, html in pages.items():
        (out / f"{name}.part").write_text(html)
        (out / f"{name}.part").replace(out / name)
    path, slides = out / "chartbook.html", slides["chartbook.html"]
    images_error = None
    if images:
        try:
            page.export_images({f"{s.id}-{i}": f for s in slides for i, f in enumerate(s.figures, 1)}, out / "images")
        except Exception as e:  # the deck is already written, so report this instead of losing it
            images_error = sources.redact(f"{type(e).__name__}: {e}", keys)
    health = health_table(cfg, results, today)
    if text_error:
        row = dict(series="commentary", title="Text written by Claude", status="unavailable", newest=None, message=sources.redact(text_error, keys))
        health = pd.DataFrame([row, *health.to_dict("records")])
    return Report(path, health, time.monotonic() - began, images_error)
