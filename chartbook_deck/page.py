"""Render slides to one offline HTML file, and figures to PNG."""
import json
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import plotly.graph_objects as go
import plotly.io as pio
from jinja2 import Environment, FileSystemLoader
from plotly.offline import get_plotlyjs

from .charts import AXIS, BLUE, HEIGHT, LABEL_GAP, WIDTH
from .commentary import Commentary


@dataclass
class Slide:
    id: str
    section: str
    title: str
    takeaway: str
    stats: list[tuple[str, str]] = field(default_factory=list)
    figures: list[go.Figure] = field(default_factory=list)
    tag: str | None = None
    table: dict | None = None  # the "what changed" slide
    kind: str = "charts"  # charts | changes | contents | title | returns
    text: Commentary | None = None
    links: list[tuple[str, str]] = field(default_factory=list)  # title and slide id
    images: list[str] | None = None  # names of charts repeated from other slides; None when the figures are this slide's own
    problems: list[tuple[str, str]] = field(default_factory=list)  # chart tag, slide text
    lead_missing: bool = False  # the slide's main series is unavailable

    def image_names(self):
        return self.images or [f"{self.id}-{n}" for n in range(1, len(self.figures) + 1)]


def _json(fig):
    # "</" would let a label end the surrounding <script> element
    return fig.to_json().replace("</", "<\\/")


def _halves(groups):
    """Split groups of rows into two columns: the longest group on the right, the rest on the left."""
    long = max(groups, key=lambda g: len(g[1]))
    rest = [g for g in groups if g is not long]
    return [rest, [long]] if rest else [[long]]


def render(slides, built, sections=None):
    """`sections` gives each section's name and navigation label by id."""
    env = Environment(loader=FileSystemLoader(Path(__file__).parent), autoescape=True)
    env.filters["halves"] = _halves
    first = {}
    for s in slides:
        first.setdefault(s.section, s.id)
    names = {id: (id, id) for id in first} | (sections or {})
    return env.get_template("template.html.j2").render(
        slides=slides, first=first, names=names, titles={s.id: s.title for s in slides}, own={n for s in slides if not s.images for n in s.image_names()}, accent=BLUE, built=f"{built:%B} {built.day}, {built.year}",
        plotlyjs=get_plotlyjs(), figure_json=_json, width=WIDTH, height=HEIGHT,
        label_gap=LABEL_GAP, axis_color=AXIS,
    )


def export_images(figures, outdir):
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    paths = [outdir / f"{name}.png" for name in figures]
    for path in paths:
        path.unlink(missing_ok=True)  # so an old image can't pass for a new one
    if paths:
        # Kaleido can't serialize pandas dates, so hand it plain JSON types
        plain = [json.loads(f.to_json()) for f in figures.values()]
        pio.write_images(plain, paths, width=WIDTH, height=HEIGHT, scale=2.5)
    missing = [p.name for p in paths if not p.exists()]
    if missing:
        raise RuntimeError(f"Images were not written: {', '.join(missing)}")
    return paths
