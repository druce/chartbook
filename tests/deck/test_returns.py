import re
import threading
import time
from datetime import date

import numpy as np
import pandas as pd
import pytest

from chartbook_deck import build, changes, charts, commentary, config, returns, sources
from chartbook_deck.sources import Result
from test_build import CONFIG, TODAY, everything, pages, run, section, slide_spec  # noqa: F401  (fixtures)


def closes(values, days):
    return pd.Series(values, index=pd.to_datetime(days), dtype=float)


def test_one_year_and_five_years_a_year():
    assert returns.total(closes([100, 110], ["2025-12-24", "2026-12-24"]), "1y") == pytest.approx(10)
    assert returns.total(closes([100, 161.051], ["2021-12-24", "2026-12-24"]), "5y") == pytest.approx(10)


def test_one_month_starts_at_the_last_close_on_or_before_the_day():
    assert returns.total(closes([90, 100, 105, 110], ["2026-11-20", "2026-11-23", "2026-11-25", "2026-12-24"]), "1m") == pytest.approx(10)


def test_a_history_that_is_too_short_gives_nothing():
    two_years = pd.Series(100.0, index=pd.bdate_range("2024-12-24", "2026-12-24"))
    assert returns.total(two_years, "5y") is None and returns.total(two_years, "1y") == 0
    assert returns.show(None) == "\u2013" and returns.show(-3.04) == "\u22123.0"
    assert returns.total(two_years["2026-06-01":], "ytd") is None
    assert returns.total(closes([], []), "1m") is None


def test_year_to_date_runs_from_the_last_december_close():
    s = closes([80, 100, 101, 120], ["2025-12-31", "2026-12-30", "2026-12-31", "2027-01-04"])
    assert returns.total(s, "ytd") == pytest.approx((120 / 101 - 1) * 100)
    assert returns.ytd_label(s.index[-1], date(2027, 1, 5)) == "2027 to date"


def test_before_the_first_trading_day_it_covers_the_year_just_ended():
    s = closes([80, 100], ["2025-12-31", "2026-12-31"])
    assert returns.total(s, "ytd") == pytest.approx(25)
    assert returns.ytd_label(s.index[-1], date(2027, 1, 2)) == "2026"


def test_relative_starts_at_100_on_the_later_start():
    a = pd.Series([50.0, 60, 90], index=pd.bdate_range("2020-01-02", periods=3))
    b = pd.Series([10.0, 10, 10, 20], index=pd.bdate_range("2020-01-01", periods=4))
    got = returns.relative(a, b)
    assert got.index[0] == pd.Timestamp("2020-01-02") and list(got) == pytest.approx([100, 120, 90])


def ranked(values):
    return charts.build("T", charts.Panel({"Return": pd.Series(values)}, "ranked", "percent"), source="S", asof="Dec 24, 2026")


def test_ranked_bars_descend_and_labels_stay_inside():
    fig = ranked({"Energy": -12.5, "Technology": 30.0, "Health care": 4.0})
    bar = fig.data[0]
    # horizontal bars are drawn from the bottom up
    assert list(bar.y)[::-1] == ["Technology", "Health care", "Energy"] and bar.orientation == "h" and bar.marker.color == "#257de0"
    assert list(bar.text)[::-1] == ["30.0", "4.0", "\u221212.5"]
    low, high = fig.layout.xaxis.range
    room = charts.WIDTH - fig.layout.margin.l - fig.layout.margin.r
    pixels = lambda v: (v - low) / (high - low) * room
    assert pixels(-12.5) > 40 and room - pixels(30.0) > 40  # about 6 characters at 13px
    assert ranked({"A": -1.0, "B": -2.0}).layout.xaxis.range[1] >= 0


# downloading

def test_adjusted_closes_include_dividends_and_go_two_at_a_time(monkeypatch, tmp_path):
    now, most, asked, lock = [0], [0], [], threading.Lock()

    class Ticker:
        def __init__(self, name):
            self.name = name

        def history(self, start, auto_adjust):
            with lock:
                now[0] += 1
                most[0] = max(most[0], now[0])
                asked.append((self.name, auto_adjust))
            time.sleep(0.02)
            with lock:
                now[0] -= 1
            return pd.DataFrame({"Close": 1.0}, index=pd.bdate_range("2020-01-01", periods=20, tz="America/New_York"))

    monkeypatch.setattr("yfinance.Ticker", Ticker)
    specs = {t: config.SeriesSpec(t, "yahoo", t, "", dict(ticker=t, **({"adjusted": True} if t != "SPX" else {})), "Yahoo") for t in ("SPX", "A", "B", "C", "D", "E")}
    got = sources.fetch_all(specs, tmp_path, {}, today=TODAY)
    assert all(r.error is None for r in got.values()) and most[0] <= 2
    assert dict(asked) == dict(SPX=False, A=True, B=True, C=True, D=True, E=True)


# in the deck

ETFS = [id for id, s in CONFIG.series.items() if s.params.get("adjusted")]


def test_the_table_holds_every_fund_in_the_spec():
    groups = slide_spec("etf-returns").groups
    tickers = {name: [CONFIG.series[id].params["ticker"] for id in rows.values()] for name, rows in groups.items()}
    assert tickers == {"Broad": ["SPY", "RSP", "QQQ", "DIA"], "Size": ["IJH", "IJR"], "Style": ["IWF", "IWD"],
                       "Sectors": ["XLK", "XLC", "XLY", "XLP", "XLE", "XLF", "XLV", "XLI", "XLB", "XLRE", "XLU"],
                       "Abroad": ["EFA", "EEM"], "Bonds": ["TLT", "LQD", "HYG"], "Gold": ["GLD"]}


def test_table_shows_returns_and_a_dash_for_short_histories(run, everything):
    young = Result(everything["ETF_XLC"].data["2024-01-01":], "D", TODAY)
    html = section(run(only=["etf-returns", "sector-returns"], ETF_XLC=young).html.read_text(), "etf-returns")
    row = next(r for r in re.findall(r"<tr>.*?</tr>", html, re.S) if "XLC" in r)
    cells = [c.strip() for c in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)][-4:]
    assert cells[3] == "\u2013" and all(re.fullmatch(r"\u2212?\d+\.\d", c) for c in cells[:3])
    assert "2026 to date" in html and "include dividends" in html and "Yahoo Finance" in html


def test_a_missing_fund_is_named_and_the_rest_stay(run):
    down = Result(None, error="down")
    html = run(only=["etf-returns", "sector-returns"], ETF_XLK=down).html.read_text()
    assert "Technology" in re.search(r'class="tag">(.*?)<', section(html, "etf-returns"))[1] and "Health care" in section(html, "etf-returns")
    bars = section(html, "sector-returns")
    assert "data unavailable" not in bars and "Technology unavailable" in bars and "Health care" in bars


def test_rescaled_history_is_not_a_revision_and_prices_stay_off_slide_2(run, everything, tmp_path):
    before = {id: Result(everything[id].data[:"2026-12-10"] * 1.02, "D", date(2026, 12, 10)) for id in ETFS}
    run(today=date(2026, 12, 10), **before)
    changes.mark_reviewed(tmp_path / "data" / "snapshots")
    html = section(run().html.read_text(), "changes")
    assert ETFS and not any(CONFIG.series[id].title in html for id in ETFS)
    assert not set(ETFS) & set(build.measures(CONFIG))
    assert not set(ETFS) & set(changes.baseline(tmp_path / "data" / "snapshots", everything, TODAY).values)


def test_sentences_name_the_best_and_worst(pages, everything):
    index = everything["ETF_XLE"].data.index
    up = Result(pd.Series(np.linspace(50, 200, len(index)), index=index), "D", TODAY)
    down = Result(pd.Series(np.linspace(200, 50, len(index)), index=index), "D", TODAY)
    seen = pages(only=["etf-returns", "sector-returns"], ETF_XLE=up, ETF_XLU=down)
    for id in ("etf-returns", "sector-returns"):
        words = seen[id].takeaway
        low = words.lower()
        assert words[0].isupper() and "energy" in low and "utilities" in low and low.index("energy") < low.index("utilities")
    assert seen["etf-returns"].kind == "returns"


def test_relative_performance_is_drawn_from_100(everything):
    chart = next(c for s in CONFIG.slides for c in s.charts for v in c.lines.values() if v.against and v.series == "ETF_XLRE")
    fig, lines, _ = build.make_chart(chart, CONFIG, everything, TODAY)
    assert next(iter(lines.values()))[0].iloc[0] == 100 and fig.data[0].y[0] == 100


def test_claude_gets_each_funds_returns(everything):
    got = commentary.facts("stocks", CONFIG, everything, TODAY)
    one = next(f for f in got if f.slide == "etf-returns" and "SPY" in f.measure)
    assert re.search(r"1 month [\u2212\d.]+%, 2026 to date [\u2212\d.]+%, 1 year [\u2212\d.]+%, 5 years [\u2212\d.]+% a year", one.latest)


def test_names_read_naturally_inside_a_sentence():
    assert [returns.inside(n) for n in ("Energy", "Health care", "S&P 500", "Nasdaq 100", "Dow industrials")] == ["energy", "health care", "the S&P 500", "the Nasdaq 100", "the Dow industrials"]


def test_a_bar_that_rounds_to_zero_has_no_minus_sign():
    fig = charts.build("T", charts.Panel({"Jobs": pd.Series({"Mining": -0.3, "Factories": 12.0})}, "ranked", "thousands", fmt=",.0f"), source="S", asof="Nov 2026")
    assert list(fig.data[0].text) == ["0", "12"]
