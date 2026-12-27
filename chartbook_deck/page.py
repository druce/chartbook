"""Render slides to one offline HTML file, and figures to PNG."""
import json
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import plotly.graph_objects as go
import plotly.io as pio
from jinja2 import Environment, FileSystemLoader
from plotly.offline import get_plotlyjs

from .charts import AXIS, HEIGHT, LABEL_GAP, WIDTH

ACCENTS = {
    "Overview": "#191919", "Growth": "#1b64be", "Inflation": "#c8442c", "Labor": "#00755f",
    "Consumer and housing": "#6a4ce2", "Fed and markets": "#a06000", "Appendix": "#666666",
}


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


def _json(fig):
    # "</" would let a label end the surrounding <script> element
    return fig.to_json().replace("</", "<\\/")


def render(slides, built):
    env = Environment(loader=FileSystemLoader(Path(__file__).parent), autoescape=True)
    sections = {}
    for number, s in enumerate(slides, 1):
        sections.setdefault(s.section, number)
    return env.get_template("template.html.j2").render(
        slides=slides, sections=sections, accents=ACCENTS, built=f"{built:%B} {built.day}, {built.year}",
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
