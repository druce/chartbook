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
        charts.Panel({"Core PCE": monthly(values)}, "line", "one-year change, percent"),
        source="BEA via FRED",
        asof="Nov 2026",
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
    fig = charts.build("T", panel, source="S", asof="Nov 2026")
    ends = [a for a in fig.layout.annotations if a.name == "end-label"]
    # both sit at nearly the same height, so their pixel offsets must separate them; with the 1px between the values that is a line of text
    assert len(ends) == 2 and abs(ends[0].ay - ends[1].ay) >= 17
    assert all("<br>" not in a.text for a in ends)


def test_stale_tag_travels_with_the_chart():
    panel = charts.Panel({"A": monthly(range(24))}, "line", "percent")
    fig = charts.build("T", panel, source="S", asof="Nov 2026", tag="stale")
    assert any("stale" in a.text.lower() for a in fig.layout.annotations)


def quarterly_bars():
    s = pd.Series([2.0, -1.0, 0.8, 4.3], index=pd.to_datetime(["2025-10-01", "2026-01-01", "2026-04-01", "2026-07-01"]))
    return charts.build("GDP", charts.Panel({"GDP": s}, "bar", "percent"), source="S", asof="Q3 2026")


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
    fig = charts.build("Y", charts.Panel({"Y": s}, "line", "percent"), source="S", asof="Mar 2026")
    assert not np.isnan(np.asarray(fig.data[0].y, dtype=float)).any()


def test_title_sits_inside_the_top_margin(line_fig):
    title = next(a for a in line_fig.layout.annotations if a.name == "title")
    # top-anchored text pushed up from the plot edge must start below the image edge
    assert title.yanchor == "top" and 0 < title.yshift < line_fig.layout.margin.t


def test_years_are_named_as_years():
    s = pd.Series([2.9, 3.0, 2.3], index=pd.to_datetime(["2023-01-01", "2024-01-01", "2025-01-01"]))
    fig = charts.build("GDP", charts.Panel({"GDP": s}, "bar", "percent"), source="S", asof="2025")
    end = next(a for a in fig.layout.annotations if a.name == "end-label")
    assert "2025" in end.text and "Jan" not in end.text


def test_one_plot_per_chart(line_fig):
    assert [k for k in line_fig.to_plotly_json()["layout"] if k.startswith("xaxis")] == ["xaxis"]


def test_lines_are_named_at_their_ends():
    names = ["Core", "A much longer series name"]
    fig = charts.build("T", charts.Panel({n: monthly(np.linspace(0, i + 1, 24)) for i, n in enumerate(names)}, "line", "percent"),
                       source="S", asof="Nov 2026")
    ends = [a.text for a in fig.layout.annotations if a.name == "end-label"]
    assert [n for n, t in zip(names, ends) if n in t] == names
    assert fig.layout.margin.r > charts.MARGIN["r"]  # room for the long name


def annual_stack():
    years = pd.date_range("1990-01-01", "2025-01-01", freq="YS")
    names = ["Consumer spending", "Investment", "Government", "Net exports"]
    flags = pd.Series(0.0, index=pd.date_range("1990-01-01", "2026-11-01", freq="MS"))
    flags["2001-04":"2001-11"] = 1.0
    panel = charts.Panel({n: pd.Series(0.5, index=years) for n in names}, "stacked", "points", total=pd.Series(2.0, index=years))
    return charts.build("GDP", panel, source="S", asof="2025", recessions=flags)


def test_bars_sit_on_the_period_they_measure():
    fig = annual_stack()
    # bars and the total marker cover the calendar year, so a 2001 recession falls inside the 2001 bar
    assert {(t.xperiod, t.xperiodalignment) for t in fig.data} == {("M12", "middle")}
    low, high = map(pd.Timestamp, fig.layout.xaxis.range)
    assert (low, high) == (pd.Timestamp("1990-01-01"), pd.Timestamp("2026-01-01"))
    ticks = dict(zip(fig.layout.xaxis.ticktext, map(pd.Timestamp, fig.layout.xaxis.tickvals)))
    assert ticks["2000"].month in (6, 7) and ticks["2000"].year == 2000
    assert {t.xperiod for t in quarterly_bars().data} == {"M3"}


def test_line_ends_have_a_dot_and_no_legend():
    fig = charts.build("T", charts.Panel({"A": monthly(range(24)), "B": monthly(range(1, 25))}, "line", "percent"),
                       source="S", asof="Nov 2026")
    dots = [t for t in fig.data if t.mode == "markers"]
    assert [(len(t.x), t.y[0], t.cliponaxis) for t in dots] == [(1, 23, False), (1, 24, False)]
    assert fig.layout.showlegend is False and annual_stack().layout.showlegend is True


def test_shading_and_notes_are_explained_only_when_present(line_fig):
    text = lambda f: " ".join(a.text for a in f.layout.annotations)
    assert "Shaded: recessions." in text(line_fig)
    assert "Shaded" not in text(quarterly_bars())
    fig = charts.build("T", charts.Panel({"A": monthly(range(24))}, "line", "percent"), source="S", asof="Nov 2026",
                       note="Core excludes food and energy.")
    assert "Core excludes food and energy." in text(fig)


def one_line(s, **panel):
    return charts.build("T", charts.Panel({"A": s}, panel.pop("kind", "line"), "thousands", **panel), source="S", asof="Nov 2026")


def note_of(fig):
    return next(a.text for a in fig.layout.annotations if a.name == "source")


def test_values_beyond_the_axis_are_noted():
    s = monthly([100.0] * 96)
    s["2020-04-01"], s["2020-06-01"] = -20471, 4631
    note = note_of(one_line(s, kind="bar", y_range=(-1000, 1000), fmt=",.0f"))
    assert "\u221220,471 in Apr 2020" in note and "4,631 in Jun 2020" in note
    assert "axis" not in note_of(one_line(monthly([100.0] * 96), y_range=(-1000, 1000)))


def test_log_axis_places_labels_by_ratio():
    fig = one_line(monthly([100.0, 1000.0, 10000.0]), log=True)
    assert fig.layout.yaxis.type == "log"
    lo, hi = fig.layout.yaxis.range  # Plotly wants powers of ten here
    assert lo < 2 and 4 < hi < 5
    assert [a for a in fig.layout.annotations if a.name == "end-label"][0].y == 4  # also in powers of ten


def test_many_bars_are_not_hidden_by_their_outlines():
    fig = one_line(monthly([100.0] * 400), kind="bar")
    assert fig.data[0].marker.line.width == 0
    assert one_line(monthly([100.0] * 12), kind="bar").data[0].marker.line.width == 1


def test_total_over_many_bars_is_a_line():
    s = monthly([100.0] * 400)
    panel = charts.Panel({"A": s, "B": s}, "stacked", "thousands", total=s * 2, total_name="3-month average")
    fig = charts.build("T", panel, source="S", asof="Nov 2026")
    assert fig.data[-1].mode == "lines" and fig.data[-1].name == "3-month average"


def test_bars_from_different_periods_are_not_squeezed_side_by_side():
    q = pd.Series([2.0, 3.0], index=pd.to_datetime(["2026-04-01", "2026-07-01"]))
    e = pd.Series([0.8], index=pd.to_datetime(["2026-10-01"]))
    fig = charts.build("T", charts.Panel({"GDP": q, "Estimate": e}, "bar", "percent"), source="S", asof="Q3 2026")
    assert fig.layout.barmode == "relative"
    assert pd.Timestamp(fig.layout.xaxis.range[1]) == pd.Timestamp("2027-01-01")


def test_projection_is_dashed():
    fig = charts.build("T", charts.Panel({"A": monthly([1, 2, 3]), "Plan": monthly([3, 4], "2029-01-01")}, "line", "percent", dashed=("Plan",)),
                       source="S", asof="Nov 2026")
    assert [t.line.dash for t in fig.data if t.name] == [None, "dot"]


def test_unavailable_chart_says_so():
    fig = charts.unavailable("Shiller PE", "ratio", "Robert Shiller")
    text = fig.to_json()
    assert "data unavailable" in text and "Shiller PE" in text


def test_log_axis_ticks_are_plain_numbers():
    axis = one_line(monthly([350.0, 1000.0, 7431.0]), log=True).layout.yaxis
    assert list(axis.tickvals) == [500, 1000, 2000, 5000] and list(axis.ticktext) == ["500", "1,000", "2,000", "5,000"]


def test_curve_names_every_maturity():
    tenors = ["1 Mo", "3 Mo", "6 Mo", "1 Yr", "2 Yr", "3 Yr", "5 Yr", "7 Yr", "10 Yr", "20 Yr", "30 Yr"]
    curve = pd.Series(np.linspace(4, 5, 11), index=tenors)
    fig = charts.build("T", charts.Panel({"Latest": curve, "1 year ago": curve - 1}, "curve", "percent"), source="S", asof="Dec 24, 2026")
    assert list(fig.layout.xaxis.tickvals) == tenors


def test_wide_log_axis_shows_powers_of_ten_only():
    assert list(one_line(monthly([200.0, 1000.0, 120000.0]), log=True).layout.yaxis.ticktext) == ["1,000", "10,000", "100,000"]


def test_note_for_stacked_bars_gives_the_whole_stack():
    a, b = monthly([100.0] * 96), monthly([10.0] * 96)
    a["2020-04-01"], b["2020-04-01"] = -19551, -920
    panel = charts.Panel({"Private": a, "Government": b}, "stacked", "thousands", total=a, y_range=(-1000, 1000), fmt=",.0f")
    assert "\u221220,471 in Apr 2020" in note_of(charts.build("T", panel, source="S", asof="Nov 2026"))


def test_colors_follow_one_order():
    assert charts.colors_for(["a"]) == ["#257de0"] == [charts.BLUE]
    assert charts.colors_for(["a", "b"]) == ["#257de0", "#f47230"]
    assert charts.colors_for(list("abcdefgh")) == charts.CATEGORICAL
    with pytest.raises(ValueError):
        charts.colors_for(list("abcdefghi"))
