"""Load deck.yaml: which series exist, and which slides show them."""
from dataclasses import dataclass, field, fields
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
    less: str | None = None  # another series, subtracted
    after: str | None = None  # only dates after this series ends, for estimates of unpublished periods
    fmt: str | None = None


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


@dataclass
class Config:
    series: dict[str, SeriesSpec]
    slides: list[SlideSpec]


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
    return _make(LineSpec, value, where)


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
        slides.append(_make(SlideSpec, {**value, "charts": charts, "facts": facts}, where))
    return Config(series, slides)


def chart_lines(chart):
    return {**chart.lines, **({chart.total_name: chart.total} if chart.total else {})}


def used(config):
    """Every series some slide needs."""
    lines = [v for s in config.slides for group in [s.facts, *map(chart_lines, s.charts)] for v in group.values()]
    return {id for v in lines for id in (v.series, v.less, v.after) if id}


def undeclared(config):
    return used(config) - set(config.series)
