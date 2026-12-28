"""Plotly theme and figure builders. Every figure can be shared by itself."""
from dataclasses import dataclass, replace

import numpy as np
import pandas as pd
import plotly.graph_objects as go

INK, INK_2, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
RECESSION = "#ececec"
# fixed order, validated for color-vision deficiency on white. Any two of the first four can touch
# in a stack with negatives, so those are checked in every pairing, not only as neighbors.
CATEGORICAL = ["#257de0", "#f47230", "#00b894", "#c43d8a", "#f2a600", "#6a4ce2", "#008a17", "#ec4647"]
BLUE = CATEGORICAL[0]  # the first series on every chart, and the section markers
FONT = "system-ui, -apple-system, 'Segoe UI', sans-serif"

# height used to work out label spacing; also the exported image size
WIDTH, HEIGHT = 960, 540
MARGIN = dict(l=48, r=76, t=66, b=62)
LABEL_GAP = 19
DENSE = 60  # more bars than this: no outlines, and the total becomes a line


@dataclass
class Panel:
    series: dict[str, pd.Series]
    kind: str  # line | bar | stacked | curve | ranked
    units: str
    total: pd.Series | None = None  # stacked: the net, drawn as a marker
    fmt: str = ",.1f"
    y_range: tuple[float, float] | None = None
    total_name: str = "Total"
    log: bool = False
    dashed: tuple[str, ...] = ()  # projections


def colors_for(names):
    """The first series is always the same blue; the others follow one order."""
    if len(names) > len(CATEGORICAL):
        raise ValueError(f"{len(names)} series on one chart, but only {len(CATEGORICAL)} colors")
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


def is_annual(index):
    return _spacing(index) > 300


def is_quarterly(index):
    return 80 < _spacing(index) < 100


def _period_months(index):
    """Months each observation covers, for data slow enough to draw as bars; None for weekly or faster."""
    return 12 if is_annual(index) else 3 if is_quarterly(index) else 1 if _spacing(index) > 27 else None


def date_label(day, index):
    if is_annual(index):
        return str(day.year)
    return f"Q{day.quarter} {day.year}" if is_quarterly(index) else f"{day:%b %Y}"


def _hover_date(index):
    return "%Y" if is_annual(index) else "Q%q %Y" if is_quarterly(index) else "%b %Y" if _spacing(index) > 27 else "%b %-d, %Y"


def _clean(s):
    """Daily series skip holidays; in slower series an empty period is a real gap."""
    return s.dropna() if isinstance(s.index, pd.DatetimeIndex) and _spacing(s.index) < 5 else s


def _short_ticks(index):
    """Tick positions and labels for annual data and spans under about five years; else None."""
    first, last = index[0], index[-1]
    days = (last - first).days
    if is_annual(index):
        step = 1 if len(index) <= 10 else 2 if len(index) <= 20 else 5
        ticks = index[index.year % step == 0]
        return ticks, [str(d.year) for d in ticks]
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
        values = np.concatenate([s.dropna().to_numpy() for s in panel.series.values()])
        lo, hi = values.min(), values.max()
    if panel.total is not None:
        lo, hi = min(lo, panel.total.min()), max(hi, panel.total.max())
    if panel.kind in ("bar", "stacked"):
        lo, hi = min(lo, 0), max(hi, 0)
    if panel.log:
        lo, hi = np.log10(lo), np.log10(hi)
    pad = (hi - lo or 1) * 0.08
    return (lo if lo == 0 else lo - pad, hi if hi == 0 else hi + pad)


def _period(panel, index):
    """Center bars on the period they measure, so they line up with recession bands."""
    months = _period_months(index) if panel.kind in ("bar", "stacked") and isinstance(index, pd.DatetimeIndex) else None
    return dict(xperiod=f"M{months}", xperiodalignment="middle") if months else {}


def _draw(fig, panel):
    hover = f"%{{y:{panel.fmt}}}"
    for (name, s), color in zip(panel.series.items(), colors_for(list(panel.series))):
        common = dict(name=name, x=s.index, y=s.to_numpy(dtype=float), hovertemplate=hover, **_period(panel, s.index))
        if panel.kind in ("bar", "stacked"):
            fig.add_bar(marker=dict(color=color, line=dict(color="white", width=1 if len(s) <= DENSE else 0)), **common)
        else:
            mode = "lines+markers" if panel.kind == "curve" else "lines"
            fig.add_scatter(mode=mode, line=dict(color=color, width=2, dash="dot" if name in panel.dashed else None), marker=dict(size=8), **common)
            ends = s.dropna()[-1:]
            if mode == "lines" and len(ends):
                fig.add_scatter(x=ends.index, y=ends.to_numpy(dtype=float), mode="markers", marker=dict(color=color, size=7),
                                cliponaxis=False, hoverinfo="skip", showlegend=False)
    if panel.total is not None:
        fig.add_scatter(name=panel.total_name, x=panel.total.index, y=panel.total.to_numpy(dtype=float),
                        mode="markers" if len(panel.total) <= DENSE else "lines", line=dict(color=INK, width=2),
                        hovertemplate=hover, marker=dict(size=9, color=INK, line=dict(color="white", width=2)),
                        **_period(panel, panel.total.index))


def _end_labels(fig, panel, y_range, edge):
    """Value at the right end of each line, moved apart where lines converge."""
    ends = [(name, s.dropna()) for name, s in panel.series.items() if s.notna().any()]
    if panel.total is not None:
        ends = [(panel.total_name, panel.total.dropna())]
    elif panel.kind == "stacked":
        return
    lo, hi = y_range
    plot_height = HEIGHT - MARGIN["t"] - MARGIN["b"]
    height = [np.log10(s.iloc[-1]) if panel.log else s.iloc[-1] for _, s in ends]  # annotations on a log axis use powers of ten
    at = [-(y - lo) / (hi - lo) * plot_height for y in height]
    for (name, s), y, dy in zip(ends, height, spread(at) - np.array(at)):
        if len(ends) > 1:
            join, small, drop = " ", name, 0  # one line; the shared date is in the source line
        else:
            small = date_label(s.index[-1], s.index) if isinstance(s.index, pd.DatetimeIndex) else ""
            join, drop = ("<br>", 9) if small else ("", 0)  # half a line down, so the value is level with the end
        value = format(s.iloc[-1], panel.fmt).replace("-", "\u2212")
        fig.add_annotation(
            name="end-label", x=s.index[-1] if edge is None else edge, y=y,
            text=f"<b>{value}</b>{join}<span style='font-size:11px;color:{INK_2}'>{small}</span>",
            showarrow=True, arrowhead=0, arrowwidth=1, arrowcolor=AXIS if abs(dy) > 4 else "rgba(0,0,0,0)",
            ax=12, ay=dy + drop, xanchor="left", yanchor="middle", align="left", font=dict(size=14, color=INK),
        )


def _beyond(panel):
    """Name the values an axis cut leaves out, so a cut never hides them."""
    if not panel.y_range:
        return ""
    everything = list(panel.series.values())
    if panel.kind == "stacked":
        everything = [pd.DataFrame(panel.series).sum(axis=1)]
    out = []
    for pick, outside in (("idxmin", lambda s: s[s < panel.y_range[0]]), ("idxmax", lambda s: s[s > panel.y_range[1]])):
        found = [(s, outside(s)) for s in everything]
        found = [(getattr(o, pick)(), o.min() if pick == "idxmin" else o.max(), s.index) for s, o in found if len(o)]
        if found:
            day, value, index = (min if pick == "idxmin" else max)(found, key=lambda f: f[1])
            out.append(f"{format(value, panel.fmt)} in {date_label(day, index)}".replace("-", "\u2212"))
    return f"Off the axis: {' and '.join(out)}." if out else ""


def unavailable(title, units, source):
    """Stands in for a chart whose data could not be downloaded."""
    fig = go.Figure()
    fig.update_layout(font=dict(family=FONT, color=INK), paper_bgcolor="white", plot_bgcolor="white", margin=MARGIN)
    fig.update_xaxes(visible=False).update_yaxes(visible=False)
    _title(fig, title, units)
    fig.add_annotation(text="data unavailable", x=0.5, y=0.5, xref="paper", yref="paper", showarrow=False, font=dict(size=16, color=INK_2))
    fig.add_annotation(name="source", text=f"Source: {source}.", x=0, y=0, xref="paper", yref="paper", xshift=-34, yshift=-40,
                       xanchor="left", yanchor="top", showarrow=False, font=dict(size=11, color=INK_2))
    return fig


def _title(fig, title, units):
    # an annotation, not layout.title: Plotly clips a two-line title pinned to the top edge
    fig.add_annotation(name="title", text=f"<b>{title}</b><br><span style='font-size:13px;color:{INK_2}'>{units}</span>",
                       x=0, y=1, xref="paper", yref="paper", xshift=-34, yshift=MARGIN["t"] - 6, xanchor="left", yanchor="top",
                       align="left", showarrow=False, font=dict(size=17, color=INK))


def _foot(fig, source, asof, notes, tag):
    fig.add_annotation(name="source", text=f"Source: {source}. Data to {asof}." + (f"<br>{notes}" if notes else ""), align="left", x=0, y=0, xref="paper", yref="paper", xshift=-34,
                       yshift=-40, xanchor="left", yanchor="top", showarrow=False, font=dict(size=11, color=INK_2))
    if tag:
        fig.add_annotation(name="tag", text=f"<b>{tag.upper()}</b>", x=1, y=0, xref="paper", yref="paper", yshift=-38, xshift=60,
                           xanchor="right", yanchor="top", showarrow=False, font=dict(size=11, color="white"),
                           bgcolor="#a33a00", borderpad=3)


def _ranked(title, panel, source, asof, tag, note):
    """Horizontal bars from highest to lowest, each with its value."""
    (name, values), = panel.series.items()
    values = values.sort_values()  # Plotly draws from the bottom up
    low, high = min(values.min(), 0), max(values.max(), 0)
    room = (high - low or 1) * 0.17  # for the value beyond each bar
    fig = go.Figure(go.Bar(name=name, x=values.to_numpy(), y=list(values.index), orientation="h", marker=dict(color=BLUE), hoverinfo="skip",
                           text=[format(v, "z" + panel.fmt if "z" not in panel.fmt else panel.fmt).replace("-", "\u2212") for v in values], textposition="outside", textfont=dict(size=13, color=INK), cliponaxis=False))
    left = 7 * max(map(len, values.index)) + 16
    fig.update_xaxes(range=[low - room if low else 0, high + room if high else 0], showticklabels=False, showgrid=False, zeroline=True, zerolinecolor=AXIS)
    fig.update_yaxes(tickfont=dict(size=13, color=INK), ticks="outside", ticklen=6, tickcolor="rgba(0,0,0,0)", showgrid=False)
    fig.update_layout(font=dict(family=FONT, color=INK), paper_bgcolor="white", plot_bgcolor="white", margin=dict(MARGIN, l=left, r=20), bargap=0.3, barcornerradius=3)
    _title(fig, title, panel.units)
    _foot(fig, source, asof, note, tag)
    for a in fig.layout.annotations:
        a.xshift = 60 - 20 if a.name == "tag" else MARGIN["l"] - 34 - left  # level with other charts' titles
    return fig


def build(title, panel, source, asof, recessions=None, tag=None, note=None):
    if panel.kind == "ranked":
        return _ranked(title, panel, source, asof, tag, note)
    fig = go.Figure()
    panel = replace(panel, series={name: _clean(s) for name, s in panel.series.items()})
    bars = panel.kind in ("bar", "stacked")
    y_range, edge, shaded = _y_range(panel), None, False
    _draw(fig, panel)
    longest = max(map(len, panel.series)) if len(panel.series) > 1 and panel.kind != "stacked" else 0
    margin = dict(MARGIN, r=max(MARGIN["r"], 6 * longest + 60))  # value and name share a line
    dated = [s for s in panel.series.values() if isinstance(s.index, pd.DatetimeIndex)]
    if dated:
        start, end = min(s.index[0] for s in dated), max(s.index[-1] for s in dated)
        months = _period_months(dated[0].index) if bars else None
        edge = end + pd.DateOffset(months=months) if months else end
        fig.update_xaxes(range=[start, edge], hoverformat=_hover_date(dated[0].index))
        ticks = _short_ticks(dated[0].index)
        if ticks:
            if months:
                ticks = [d + (d + pd.DateOffset(months=months) - d) / 2 for d in ticks[0]], ticks[1]
            fig.update_xaxes(tickvals=ticks[0], ticktext=ticks[1])
        for x0, x1 in recession_bands(recessions) if recessions is not None else []:
            if x1 > start and x0 < edge:
                shaded = True
                fig.add_shape(type="rect", x0=max(x0, start), x1=min(x1, edge), y0=0, y1=1, yref="y domain",
                              fillcolor=RECESSION, line_width=0, layer="below")
    if bars:
        fig.add_hline(y=0, line=dict(color=AXIS, width=1))
    _end_labels(fig, panel, y_range, edge)

    longest_bars = max(map(len, panel.series.values())) if bars else 0
    fig.update_xaxes(showgrid=False, linecolor=AXIS, ticks="outside", ticklen=5, tickcolor=AXIS, tickfont=dict(size=12, color=INK_2), nticks=10, tickangle=0)
    fig.update_yaxes(range=y_range, gridcolor=GRID, zeroline=False, tickfont=dict(size=12, color=INK_2), nticks=7,
                     separatethousands=True, type="log" if panel.log else None)
    if panel.log:
        low, high = (10**y for y in y_range)
        ticks = [m * 10**p for p in range(-3, 9) for m in ((1, 2, 5) if high < 100 * low else (1,)) if low <= m * 10**p <= high]
        fig.update_yaxes(tickvals=ticks, ticktext=[f"{v:,g}" for v in ticks])
    if panel.kind == "curve":
        names = list(max(panel.series.values(), key=len).index)
        fig.update_xaxes(tickvals=names, range=[-0.3, len(names) - 0.8])
    fig.update_layout(
        font=dict(family=FONT, color=INK), paper_bgcolor="white", plot_bgcolor="white", margin=margin,
        barmode="relative", bargap=0.28 if longest_bars <= DENSE else 0.1, barcornerradius=3,
        hovermode="x unified", hoverlabel=dict(bgcolor="white", font_size=13), showlegend=bars and len(panel.series) > 1,  # lines are named at their ends
        legend=dict(orientation="h", x=1, xanchor="right", y=1, yref="container", yanchor="top",
                    font=dict(size=12, color=INK_2)),
    )
    _title(fig, title, panel.units)
    notes = " ".join(filter(None, ["Shaded: recessions." if shaded else "", _beyond(panel), note]))
    if notes:
        fig.update_layout(margin_b=MARGIN["b"] + 14)
    _foot(fig, source, asof, notes, tag)
    return fig
