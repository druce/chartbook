import numpy as np
import pandas as pd
import pytest

from chartbook_deck import charts


def monthly(values, end="2026-11-01"):
    return pd.Series(values, index=pd.date_range(end=end, periods=len(values), freq="MS"))


def recession_flags():
    flags = monthly([0.0] * 24)
    flags.iloc[5:8] = 1.0
    return flags


def core_pce(values):
    return charts.build(
        "Core PCE inflation",
        charts.Panel({"Core PCE": monthly(values)}, "line", "one-year change, percent", target=2.0),
        source="BEA via FRED",
        asof="Nov 2026",
        accent="#c8442c",
        recessions=recession_flags(),
    )


@pytest.fixture
def line_fig():
    return core_pce(list(np.linspace(2.6, 3.4, 24)))


@pytest.fixture
def gap_fig():
    values = list(np.linspace(2.6, 3.4, 24))
    values[10] = np.nan
    return core_pce(values)


def test_last_value_is_labeled(line_fig):
    assert any("3.4" in a.text and "Nov" in a.text for a in line_fig.layout.annotations)


def test_recessions_are_shaded(line_fig):
    rects = [s for s in line_fig.layout.shapes if s.type == "rect"]
    assert len(rects) == 1
    # flags 5..7 of 24 months ending Nov 2026 are May-Jul 2025; the band runs to the next month
    assert pd.Timestamp(rects[0].x0) == pd.Timestamp("2025-05-01")
    assert pd.Timestamp(rects[0].x1) == pd.Timestamp("2025-08-01")


def test_missing_month_breaks_the_line(gap_fig):
    assert gap_fig.data[0].connectgaps is not True
    assert np.isnan(np.asarray(gap_fig.data[0].y, dtype=float)).sum() == 1


def test_figure_stands_alone(line_fig):
    text = line_fig.to_json()
    for s in ("Core PCE inflation", "one-year change, percent", "Source: BEA", "Nov 2026"):
        assert s in text


def test_close_end_labels_do_not_overlap():
    panel = charts.Panel(
        {"A": monthly(np.linspace(0, 3.40, 24)), "B": monthly(np.linspace(0, 3.41, 24))}, "line", "percent"
    )
    fig = charts.build("T", panel, source="S", asof="Nov 2026", accent="#257de0")
    ends = [a for a in fig.layout.annotations if a.name == "end-label"]
    # both sit at nearly the same height, so their pixel offsets must separate them
    assert len(ends) == 2 and abs(ends[0].ay - ends[1].ay) >= 28


def test_stale_tag_travels_with_the_chart():
    panel = charts.Panel({"A": monthly(range(24))}, "line", "percent")
    fig = charts.build("T", panel, source="S", asof="Nov 2026", accent="#257de0", tag="stale")
    assert any("stale" in a.text.lower() for a in fig.layout.annotations)


def quarterly_bars():
    s = pd.Series([2.0, -1.0, 0.8, 4.3], index=pd.to_datetime(["2025-10-01", "2026-01-01", "2026-04-01", "2026-07-01"]))
    return charts.build("GDP", charts.Panel({"GDP": s}, "bar", "percent"), source="S", asof="Q3 2026", accent="#257de0")


def test_quarters_are_named_as_quarters():
    fig = quarterly_bars()
    end = next(a for a in fig.layout.annotations if a.name == "end-label")
    assert "Q3 2026" in end.text and "Jul" not in end.text
    assert fig.layout.xaxis.ticktext[-1].startswith("Q3")


def test_bar_label_clears_the_last_bar():
    fig = quarterly_bars()
    end = next(a for a in fig.layout.annotations if a.name == "end-label")
    assert pd.Timestamp(end.x) == pd.Timestamp(fig.layout.xaxis.range[1]) > pd.Timestamp("2026-07-01")


def test_dates_are_never_slanted(line_fig):
    assert line_fig.layout.xaxis.tickangle == 0


def test_market_holidays_do_not_break_daily_lines():
    days = pd.bdate_range("2026-01-01", periods=60)
    s = pd.Series(np.linspace(4, 5, 60), index=days)
    s.iloc[12] = np.nan
    fig = charts.build("Y", charts.Panel({"Y": s}, "line", "percent"), source="S", asof="Mar 2026", accent="#257de0")
    assert not np.isnan(np.asarray(fig.data[0].y, dtype=float)).any()


def test_title_sits_inside_the_top_margin(line_fig):
    title = next(a for a in line_fig.layout.annotations if a.name == "title")
    # top-anchored text pushed up from the plot edge must start below the image edge
    assert title.yanchor == "top" and 0 < title.yshift < line_fig.layout.margin.t


def test_target_label_has_room_below_the_line(line_fig):
    low, high = line_fig.layout.yaxis.range
    assert (2.0 - low) / (high - low) >= 0.1


def test_years_are_named_as_years():
    s = pd.Series([2.9, 3.0, 2.3], index=pd.to_datetime(["2023-01-01", "2024-01-01", "2025-01-01"]))
    fig = charts.build("GDP", charts.Panel({"GDP": s}, "bar", "percent"), source="S", asof="2025", accent="#257de0")
    end = next(a for a in fig.layout.annotations if a.name == "end-label")
    assert "2025" in end.text and "Jan" not in end.text


def test_one_plot_per_chart(line_fig):
    assert [k for k in line_fig.to_plotly_json()["layout"] if k.startswith("xaxis")] == ["xaxis"]


def test_lines_are_named_at_their_ends():
    names = ["Core", "A much longer series name"]
    fig = charts.build("T", charts.Panel({n: monthly(np.linspace(0, i + 1, 24)) for i, n in enumerate(names)}, "line", "percent"),
                       source="S", asof="Nov 2026", accent="#257de0")
    ends = [a.text for a in fig.layout.annotations if a.name == "end-label"]
    assert [n for n, t in zip(names, ends) if n in t] == names
    assert fig.layout.margin.r > charts.MARGIN["r"]  # room for the long name
