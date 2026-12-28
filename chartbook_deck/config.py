"""Load deck.yaml: which series exist, and which slides show them."""
from dataclasses import dataclass, field, fields, replace
from pathlib import Path

import yaml


@dataclass
class SeriesSpec:
    id: str
    source: str
    title: str
    units: str
    params: dict
    publisher: str


@dataclass
class LineSpec:
    """One line of a chart: a series and how to transform it."""
    series: str
    how: str = "level"
    scale: float = 1
    less: str | None = None  # another series, subtracted before the transform
    over: str | None = None  # another series; the line is a percent of it, before the transform
    of: str | None = None  # contrib12: the total this is a part of
    against: str | None = None  # another series; the line is their ratio, 100 at the first shared date
    after: str | None = None  # only dates after this series ends, for estimates of unpublished periods
    fmt: str | None = None
    units: str | None = None  # needed for figures in `facts`, which have no chart to name them

    def drawn_from(self):
        """Every series behind the values of this line."""
        return [id for id in (self.series, self.less, self.over, self.of, self.against) if id]


@dataclass
class ChartSpec:
    title: str
    units: str
    lines: dict[str, LineSpec]
    kind: str = "line"
    total: LineSpec | None = None
    note: str | None = None
    fmt: str = ",.1f"
    years: int | None = None  # show only the most recent years; None for everything since 1990
    y_range: list[float] | None = None
    log: bool = False
    dashed: list[str] = field(default_factory=list)
    total_name: str = "Total"
    span: str | None = None  # ranked_returns: 1m, ytd, 1y or 5y
    custom: str | None = None  # name of a builder in build.py, for charts that are not plain lines or bars


@dataclass
class SlideSpec:
    id: str
    section: str
    title: str
    takeaway: str
    charts: list[ChartSpec] = field(default_factory=list)
    stats: list[list[str]] | None = None  # [label, template]; None for the first line now, 3 months and a year ago
    facts: dict[str, LineSpec] = field(default_factory=dict)  # named in sentences and stats but not drawn
    groups: dict[str, dict[str, str]] = field(default_factory=dict)  # a table of returns: group, then name and series


@dataclass
class SectionSpec:
    id: str
    name: str
    short: str  # navigation label
    about: str  # the line on the contents page
    charts: list[str]  # three charts repeated on the title page, as slide/number


@dataclass
class Config:
    series: dict[str, SeriesSpec]
    slides: list[SlideSpec]
    sections: list[SectionSpec] = field(default_factory=list)


OVERVIEW = "overview"  # the section of the opening slides
LONGEST_LABEL = 12


def _make(cls, values, where):
    unknown = set(values) - {f.name for f in fields(cls)}
    if unknown:
        raise ValueError(f"{where}: unknown field {', '.join(sorted(unknown))}")
    try:
        return cls(**values)
    except TypeError as e:
        raise ValueError(f"{where}: {e}") from None


def _line(value, where):
    if isinstance(value, str):
        return LineSpec(value)
    value = dict(value)
    if "as" in value:
        value["how"] = value.pop("as")
    line = _make(LineSpec, value, where)
    if (line.how == "contrib12") != bool(line.of):
        raise ValueError(f"{where}: {line.series}: contrib12 and `of` go together")
    return line


def _chart(value, where):
    value = dict(value)
    value["lines"] = {name: _line(v, where) for name, v in value.get("lines", {}).items()}
    if value.get("total"):
        value["total"] = _line(value["total"], where)
    return _make(ChartSpec, value, where)


def load(path):
    raw = yaml.safe_load(Path(path).read_text())
    series = {}
    for id, value in raw["series"].items():
        value = dict(value)
        known = {k: value.pop(k, "") for k in ("title", "units", "publisher")}
        series[id] = SeriesSpec(id=id, source=value.pop("source", "fred"), params=value, **known)
    slides = []
    for value in raw["slides"]:
        where = f"slide {value.get('id')}"
        charts = [_chart(c, where) for c in value.get("charts", [])]
        facts = {name: _line(v, where) for name, v in value.get("facts", {}).items()}
        if bare := [name for name, v in facts.items() if not v.units]:
            raise ValueError(f"{where}: facts {', '.join(bare)} need units")
        slides.append(_make(SlideSpec, {**value, "charts": charts, "facts": facts}, where))
    sections = [_make(SectionSpec, v, f"section {v.get('id')}") for v in raw["sections"]]
    _check_sections(sections, slides)
    return Config(series, slides, sections)


def _check_sections(sections, slides):
    known = {s.id for s in sections}
    if len({s.id for s in slides}) < len(slides) or len(known) < len(sections):
        ids = [x.id for x in [*slides, *sections]]
        raise ValueError(f"ids used twice: {', '.join(sorted({i for i in ids if ids.count(i) > 1}))}")
    for s in slides:
        if s.section not in known | {OVERVIEW}:
            raise ValueError(f"slide {s.id}: unknown section {s.section}")
    there = {f"{s.id}/{n}" for s in slides for n in range(1, len(s.charts) + 1)}
    for s in sections:
        if len(s.short) > LONGEST_LABEL:
            raise ValueError(f"section {s.id}: short label {s.short!r} is over {LONGEST_LABEL} characters")
        if not any(slide.section == s.id for slide in slides):
            raise ValueError(f"section {s.id} has no slides")
        if len(s.charts) != 3:
            raise ValueError(f"section {s.id}: {len(s.charts)} charts for its title page, expected 3")
        if missing := [c for c in s.charts if c not in there]:
            raise ValueError(f"section {s.id}: no such chart {', '.join(missing)}")


def chart_lines(chart):
    return {**chart.lines, **({chart.total_name: chart.total} if chart.total else {})}


def used(config):
    """Every series some slide needs."""
    lines = [v for s in config.slides for group in [s.facts, *map(chart_lines, s.charts)] for v in group.values()]
    listed = {id for s in config.slides for rows in s.groups.values() for id in rows.values()}
    return listed | {id for v in lines for id in [*v.drawn_from(), *([v.after] if v.after else [])]}


def public(config):
    """The deck without series marked `private`, whose owners do not allow republishing."""
    private = {id for id, s in config.series.items() if s.params.get("private")}
    keep = lambda lines: {name: v for name, v in lines.items() if not private & {*v.drawn_from(), v.after}}
    slides = []
    for s in config.slides:
        charts = [replace(c, lines=keep(c.lines), total=c.total and keep({"": c.total}).get("")) for c in s.charts]
        groups = {group: {name: id for name, id in rows.items() if id not in private} for group, rows in s.groups.items()}
        slides.append(replace(s, charts=[c for c in charts if c.lines], facts=keep(s.facts), groups=groups))
    _check_sections(config.sections, slides)
    return Config({id: s for id, s in config.series.items() if id not in private}, slides, config.sections)


def undeclared(config):
    return used(config) - set(config.series)
