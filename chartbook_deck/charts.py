"""Plotly theme and figure builders. Every figure can be shared by itself."""
from dataclasses import dataclass, replace

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

INK, INK_2, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
RECESSION, CONTEXT = "#ececec", "#8f8f8f"
# fixed order, validated for color-vision deficiency on white
CATEGORICAL = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
FONT = "system-ui, -apple-system, 'Segoe UI', sans-serif"

# height used to work out label spacing; also the exported image size
WIDTH, HEIGHT = 960, 540
MARGIN = dict(l=48, r=76, t=66, b=62)
LABEL_GAP = 30


@dataclass
class Panel:
    series: dict[str, pd.Series]
    kind: str  # line | bar | stacked | curve
    units: str
    target: float | None = None
    total: pd.Series | None = None  # stacked: the net, drawn as a marker
    heading: str | None = None
    fmt: str = ",.1f"
    y_range: tuple[float, float] | None = None


def colors_for(names, accent):
    """One series wears the section accent; two are emphasis plus gray context."""
    if len(names) == 1:
        return [accent]
    if len(names) == 2:
        return [accent, CONTEXT]
    return CATEGORICAL[: len(names)]


def recession_bands(flags):
    """Contiguous runs of 1 as (start, end); end is the first month after."""
    on = flags[flags > 0].index
    bands = []
    for day in on:
        after = day + pd.DateOffset(months=1)
        if bands and bands[-1][1] == day:
            bands[-1][1] = after
        else:
            bands.append([day, after])
    return [tuple(b) for b in bands]


def spread(pixels, gap=LABEL_GAP):
    """Move label positions apart to at least `gap`, keeping their order and center."""
    order = np.argsort(pixels, kind="stable")
    placed = np.array(pixels, dtype=float)[order]
    for _ in range(50):
        moved = False
        for i in range(1, len(placed)):
            short = gap - (placed[i] - placed[i - 1])
            if short > 1e-6:
                placed[i - 1] -= short / 2
                placed[i] += short / 2
                moved = True
        if not moved:
            break
    out = np.empty_like(placed)
    out[order] = placed
    return out


def _spacing(index):
    """Median days between observations."""
    return index.to_series().diff().dt.days.median() if len(index) > 1 else 0


def is_quarterly(index):
    return 80 < _spacing(index) < 100


def date_label(day, index):
    return f"Q{day.quarter} {day.year}" if is_quarterly(index) else f"{day:%b %Y}"


def _clean(s):
    """Daily series skip holidays; in slower series an empty period is a real gap."""
    return s.dropna() if isinstance(s.index, pd.DatetimeIndex) and _spacing(s.index) < 5 else s


def _short_ticks(index):
    """Tick positions and labels for spans under about five years; None for longer ones."""
    first, last = index[0], index[-1]
    days = (last - first).days
    if days > 1900:
        return None
    if is_quarterly(index):
        ticks = index if len(index) <= 6 else index[(len(index) - 1) % 2 :: 2]
        name = lambda d: f"Q{d.quarter}"
    elif days > 1200:
        ticks = pd.date_range(first, last, freq="YS")
        return ticks, [str(d.year) for d in ticks]
    else:
        ticks = pd.date_range(first, last, freq="6MS" if days > 400 else "2MS" if days > 120 else "MS")
        name = lambda d: f"{d:%b}"
    labels, year = [], None
    for d in ticks:
        labels.append(name(d) + (f"<br>{d.year}" if d.year != year else ""))
        year = d.year
    return ticks, labels


def _y_range(panel):
    if panel.y_range:
        return panel.y_range
    if panel.kind == "stacked":
        frame = pd.DataFrame(panel.series)
        lo, hi = frame.clip(upper=0).sum(axis=1).min(), frame.clip(lower=0).sum(axis=1).max()
    else:
        values = pd.concat([s.dropna() for s in panel.series.values()])
        lo, hi = values.min(), values.max()
    if panel.total is not None:
        lo, hi = min(lo, panel.total.min()), max(hi, panel.total.max())
    if panel.target is not None:
        lo, hi = min(lo, panel.target), max(hi, panel.target)
    if panel.kind in ("bar", "stacked"):
        lo, hi = min(lo, 0), max(hi, 0)
    pad = (hi - lo or 1) * 0.08
    low_pad = pad * 2 if panel.target == lo else pad  # the target's label sits under its line
    return (lo if lo == 0 else lo - low_pad, hi if hi == 0 else hi + pad)


def _draw(fig, panel, col, accent, show_legend):
    colors = colors_for(list(panel.series), accent)
    hover = f"%{{y:{panel.fmt}}}"
    for (name, s), color in zip(panel.series.items(), colors):
        common = dict(name=name, x=s.index, y=s.to_numpy(dtype=float), hovertemplate=hover,
                      legendgroup=name, showlegend=show_legend and len(panel.series) > 1)
        if panel.kind in ("bar", "stacked"):
            fig.add_bar(marker=dict(color=color, line=dict(color="white", width=1)), row=1, col=col, **common)
        else:
            mode = "lines+markers" if panel.kind == "curve" else "lines"
            fig.add_scatter(mode=mode, line=dict(color=color, width=2), marker=dict(size=8),
                            row=1, col=col, **common)
    if panel.total is not None:
        fig.add_scatter(name="Total", x=panel.total.index, y=panel.total.to_numpy(dtype=float),
                        mode="markers", hovertemplate=hover, showlegend=show_legend,
                        marker=dict(size=9, color=INK, line=dict(color="white", width=2)), row=1, col=col)


def _end_labels(fig, panel, col, y_range, plot_height, edge):
    """Value at the right end of each line, moved apart where lines converge."""
    ends = [(n, s.dropna()) for n, s in panel.series.items() if s.notna().any()]
    if panel.total is not None:
        ends = [("Total", panel.total.dropna())]
    elif panel.kind == "stacked":
        return
    lo, hi = y_range
    at = [-(s.iloc[-1] - lo) / (hi - lo) * plot_height for _, s in ends]
    offsets = spread(at) - np.array(at)
    for (name, s), dy in zip(ends, offsets):
        when = date_label(s.index[-1], s.index) if isinstance(s.index, pd.DatetimeIndex) else ""
        value = format(s.iloc[-1], panel.fmt).replace("-", "\u2212")
        fig.add_annotation(
            name="end-label", x=s.index[-1] if edge is None else edge, y=s.iloc[-1], row=1, col=col,
            text=f"<b>{value}</b><br><span style='font-size:11px;color:{INK_2}'>{when}</span>",
            showarrow=True, arrowhead=0, arrowwidth=1, arrowcolor=AXIS if abs(dy) > 4 else "rgba(0,0,0,0)",
            ax=8, ay=dy, xanchor="left", yanchor="middle", align="left", font=dict(size=14, color=INK),
        )


def build(title, panels, source, asof, accent, recessions=None, tag=None):
    widths = [0.64, 0.36] if len(panels) == 2 else [1 / len(panels)] * len(panels)
    fig = make_subplots(rows=1, cols=len(panels), column_widths=widths, horizontal_spacing=0.09)
    margin = dict(MARGIN, t=MARGIN["t"] + (18 if any(p.heading for p in panels) else 0))
    plot_height = HEIGHT - margin["t"] - margin["b"]
    many = any(len(p.series) > 1 for p in panels)
    for i, panel in enumerate(panels, 1):
        panel = replace(panel, series={name: _clean(s) for name, s in panel.series.items()})
        edge = None
        _draw(fig, panel, i, accent, show_legend=i == 1)
        y_range = _y_range(panel)
        fig.update_yaxes(range=y_range, row=1, col=i)
        dated = [s for s in panel.series.values() if isinstance(s.index, pd.DatetimeIndex)]
        if dated:
            start, end = min(s.index[0] for s in dated), max(s.index[-1] for s in dated)
            half = (end - start) / max(len(dated[0]) - 1, 1) / 2 if panel.kind in ("bar", "stacked") else pd.Timedelta(0)
            edge = end + half
            fig.update_xaxes(range=[start - half, edge], row=1, col=i)
            ticks = _short_ticks(dated[0].index)
            if ticks:
                fig.update_xaxes(tickvals=ticks[0], ticktext=ticks[1], row=1, col=i)
            for x0, x1 in recession_bands(recessions) if recessions is not None else []:
                if x1 > start and x0 < end:
                    fig.add_shape(type="rect", x0=max(x0, start), x1=min(x1, end), y0=0, y1=1,
                                  yref="y domain" if i == 1 else f"y{i} domain", xref="x" if i == 1 else f"x{i}",
                                  fillcolor=RECESSION, line_width=0, layer="below")
        if panel.target is not None:
            fig.add_hline(y=panel.target, line=dict(color=INK_2, width=1.5, dash="6px,4px"), row=1, col=i,
                          annotation=dict(text=f"{panel.target:g}% target", font=dict(size=11, color=INK_2)),
                          annotation_position="bottom left")
        if panel.kind in ("bar", "stacked"):
            fig.add_hline(y=0, line=dict(color=AXIS, width=1), row=1, col=i)
        if panel.heading:
            axis = fig.get_subplot(1, i)
            fig.add_annotation(text=panel.heading, x=axis.xaxis.domain[0], y=1, yshift=4, xref="paper", yref="paper",
                               xanchor="left", yanchor="bottom", showarrow=False, font=dict(size=12, color=INK_2))
        if i == len(panels):
            _end_labels(fig, panel, i, y_range, plot_height, edge)

    fig.update_xaxes(showgrid=False, linecolor=AXIS, tickfont=dict(size=12, color=INK_2), nticks=8, tickangle=0)
    fig.update_yaxes(gridcolor=GRID, zeroline=False, tickfont=dict(size=12, color=INK_2), nticks=7, separatethousands=True)
    fig.update_layout(
        font=dict(family=FONT, color=INK), paper_bgcolor="white", plot_bgcolor="white", margin=margin,
        barmode="relative" if any(p.kind == "stacked" for p in panels) else "group", bargap=0.28,
        barcornerradius=3, hovermode="x unified", hoverlabel=dict(bgcolor="white", font_size=13),
        showlegend=many, legend=dict(orientation="h", x=1, xanchor="right", y=1, yref="container", yanchor="top",
                                     font=dict(size=12, color=INK_2)),
    )
    # an annotation, not layout.title: Plotly clips a two-line title pinned to the top edge
    fig.add_annotation(name="title", text=f"<b>{title}</b><br><span style='font-size:13px;color:{INK_2}'>{panels[0].units}</span>",
                       x=0, y=1, xref="paper", yref="paper", xshift=-34, yshift=margin["t"] - 6, xanchor="left", yanchor="top",
                       align="left", showarrow=False, font=dict(size=17, color=INK))
    fig.add_annotation(text=f"Source: {source}. Data to {asof}.", x=0, y=0, xref="paper", yref="paper", xshift=-34,
                       yshift=-40, xanchor="left", yanchor="top", showarrow=False, font=dict(size=11, color=INK_2))
    if tag:
        fig.add_annotation(text=f"<b>{tag.upper()}</b>", x=1, y=0, xref="paper", yref="paper", yshift=-38, xshift=60,
                           xanchor="right", yanchor="top", showarrow=False, font=dict(size=11, color="white"),
                           bgcolor="#a33a00", borderpad=3)
    return fig
