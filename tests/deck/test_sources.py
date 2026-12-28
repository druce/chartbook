import json
import pickle
from datetime import date

import numpy as np
import pandas as pd
import pytest
import requests

from chartbook_deck import config, sources

KEYS = {"FRED_API_KEY": "SECRET123fred", "FMP_API_KEY": "SECRET456fmp"}


class Reply:
    def __init__(self, body, status=200):
        self.text = body if isinstance(body, str) else json.dumps(body)
        self.content, self.status_code = self.text.encode(), status

    def json(self):
        return json.loads(self.text)

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code} for url: https://x?api_key={KEYS['FRED_API_KEY']}")


class Web:
    """Stands in for the network: answers by a piece of the URL, and records what was asked."""

    def __init__(self, monkeypatch):
        self.replies, self.calls = {}, []
        monkeypatch.setattr(sources.requests, "get", self.get)
        monkeypatch.setattr(sources.time, "sleep", lambda s: None)
        monkeypatch.setattr(sources, "REUSE_HOURS", 0)  # most tests ask twice in a row on purpose

    def get(self, url, params=None, **kwargs):
        self.calls.append((url, params or {}))
        # the longest match wins, so ".../series/observations" is not answered by ".../series"
        part = max((p for p in self.replies if p in url), key=len)
        reply = self.replies[part]
        reply = reply(params) if callable(reply) else reply
        if isinstance(reply, Exception):
            raise reply
        return reply if isinstance(reply, Reply) else Reply(reply)

    def fred(self, values, freq="M"):
        self.replies["fred/series"] = {"seriess": [{"frequency_short": freq, "title": "T"}]}
        self.replies["fred/series/observations"] = {"observations": [{"date": d, "value": v} for d, v in values.items()]}


@pytest.fixture
def web(monkeypatch):
    return Web(monkeypatch)


def spec(id="X", source="fred", **params):
    return config.SeriesSpec(id=id, source=source, title="T", units="", params=params, publisher="P")


def fetch(tmp_path, s, today=date(2026, 12, 26)):
    return sources.fetch_all({s.id: s}, tmp_path, KEYS, today=today)[s.id]


def files(folder):
    return {p.name: p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def test_frequency_comes_from_fred_metadata(web, tmp_path):
    web.fred({"2026-10-01": "-5", "2026-11-01": "-7"}, freq="M")
    r = fetch(tmp_path, spec("MTSDS133FMS"))
    assert r.freq == "M" and r.error is None and not r.from_cache and r.fetched == date(2026, 12, 26)
    assert r.data["2026-11-01"] == -7


def test_missing_values_stay_missing(web, tmp_path):
    web.fred({"2026-09-01": "1", "2026-10-01": ".", "2026-11-01": "3"})
    assert np.isnan(fetch(tmp_path, spec()).data["2026-10-01"])


def test_failed_source_uses_cache_and_says_so(web, tmp_path):
    web.fred({"2026-11-01": "3.4"})
    fetch(tmp_path, spec(), today=date(2026, 12, 1))
    web.replies["observations"] = web.replies["fred/series/observations"] = requests.ConnectionError("down")
    r = fetch(tmp_path, spec())
    assert r.from_cache and r.error and r.freq == "M"
    assert r.data["2026-11-01"] == 3.4 and r.fetched == date(2026, 12, 1)


def test_failed_source_without_cache_returns_no_data(web, tmp_path):
    web.replies["fred"] = requests.ConnectionError("down")
    r = fetch(tmp_path, spec())
    assert r.data is None and r.error and not r.from_cache


def test_one_failure_does_not_stop_the_others(web, tmp_path):
    web.fred({"2026-11-01": "3.4"})
    web.replies["ebp_csv"] = Reply("gone", 404)
    got = sources.fetch_all({"X": spec(), "GZ": spec("GZ", "fed_ebp", column="gz_spread")}, tmp_path, KEYS)
    assert got["X"].error is None and got["GZ"].error


@pytest.mark.parametrize("body", [{"observations": []}, {"observations": [{"date": "2026-11-01", "value": "."}]}])
def test_empty_200_is_failure_and_keeps_cache(web, tmp_path, body):
    web.fred({"2026-11-01": "3.4"})
    fetch(tmp_path, spec())
    before = files(tmp_path)
    web.replies["fred/series/observations"] = body
    r = fetch(tmp_path, spec())
    assert r.error and r.from_cache and files(tmp_path) == before


@pytest.mark.parametrize("message", [
    "https://x?api_key=SECRET123fred&file_type=json", "https://x?from=1&apikey=SECRET456fmp", "odd SECRET456fmp text"])
def test_key_is_redacted(web, tmp_path, message):
    web.replies["fred"] = requests.ConnectionError(message)
    r = fetch(tmp_path, spec())
    assert r.error and "SECRET" not in r.error


def test_http_error_with_key_in_url_is_redacted_everywhere(web, tmp_path, capsys):
    web.replies["fred"] = Reply("no", 500)
    r = fetch(tmp_path, spec())
    out = capsys.readouterr()
    assert "500" in r.error and "SECRET" not in r.error + out.out + out.err + repr(r)


def test_rate_limit_is_retried(web, tmp_path):
    web.fred({"2026-11-01": "3.4"})
    good, tries = web.replies["fred/series/observations"], []
    web.replies["fred/series/observations"] = lambda p: tries.append(1) or (Reply("slow down", 429) if len(tries) == 1 else Reply(good))
    assert fetch(tmp_path, spec()).error is None and len(tries) == 2


def test_limiter_spreads_requests_over_a_minute():
    now = [0.0]
    limiter = sources.Limiter(3, 60, clock=lambda: now[0], sleep=lambda s: now.__setitem__(0, now[0] + s))
    stamps = [limiter.wait() or now[0] for _ in range(7)]
    assert stamps[2] == 0 and stamps[3] >= 60 and stamps[6] >= 120


def test_metadata_is_not_downloaded_again_the_same_year(web, tmp_path):
    web.fred({"2026-11-01": "3.4"})
    fetch(tmp_path, spec(), today=date(2026, 12, 1))
    web.calls.clear()
    assert fetch(tmp_path, spec(), today=date(2027, 11, 20)).freq == "M"
    assert [u for u, _ in web.calls if not u.endswith("observations")] == []


def test_short_history_accumulates(web, tmp_path):
    s = spec("BAMLH0A0HYM2", accumulate=True)
    web.fred({"2023-12-20": "3.0", "2023-12-26": "3.1"}, "D")
    fetch(tmp_path, s)
    web.fred({"2023-12-26": "3.2", "2023-12-27": "3.3"}, "D")
    r = fetch(tmp_path, s)
    assert [f"{d:%Y-%m-%d}" for d in r.data.index] == ["2023-12-20", "2023-12-26", "2023-12-27"]
    assert r.data["2023-12-26"] == 3.2  # the newer download wins
    web.replies["fred/series/observations"] = requests.ConnectionError("down")
    assert len(fetch(tmp_path, s).data) == 3


def shiller_sheet():
    nan = np.nan
    return pd.DataFrame({
        "Date": ["2026.08", "2026.09", "2026.1", "2026.11", None],
        "P": [7000, 8000, 7500, 7600, "Nov price is a note"],
        "D": [70, 80, nan, nan, nan], "E": [280, 240, nan, nan, nan], "CAPE": [40.0, 41.0, 39.0, 38.5, nan]})


def test_shiller_yields_end_at_last_real_earnings(web, tmp_path, monkeypatch):
    web.replies["shillerdata.com"] = '<a href="//img1.example.com/x/ie_data.xls?ver=1&amp;b=2">data</a>'
    web.replies["ie_data.xls"] = "binary"
    monkeypatch.setattr(sources, "read_shiller", lambda content: shiller_sheet())
    specs = {c: spec(c, "shiller", column=c) for c in ("earnings_yield", "dividend_yield", "cape")}
    got = sources.fetch_all(specs, tmp_path, KEYS)
    yields = got["earnings_yield"].data
    assert yields.index[-1] == pd.Timestamp("2026-09-01") and yields.notna().all() and yields.iloc[-1] == 3.0
    assert got["dividend_yield"].data.iloc[-1] == 1.0
    assert got["cape"].data["2026-10-01"] == 39.0  # 2026.1 is October, not January
    assert got["cape"].data.index[-1] == pd.Timestamp("2026-11-01")
    assert len([u for u, _ in web.calls if "ie_data" in u]) == 1  # one download feeds all three
    assert [u for u, _ in web.calls if "ie_data" in u][0].endswith("ver=1&b=2")


def home_sales(params):
    month = params["from"][:7]
    ev = lambda name, day, actual: {"event": name, "country": "US", "date": f"{month}-{day} 15:00:00", "actual": actual}
    rows = {"2026-12": [ev("Existing Home Sales (Nov)", "09", 3.49), ev("Existing Home Sales MoM (Nov)", "09", -6.2)],
            "2026-01": [ev("Existing Home Sales (Dec)", "14", 4.35)],
            "2026-11": [ev("Existing Home Sales (Oct)", "20", None)]}
    return Reply(rows.get(month, []) + [ev("GDP", "20", 1.0)])


def test_existing_home_sales_parses_month_from_event(web, tmp_path):
    web.replies["economic-calendar"] = home_sales
    r = fetch(tmp_path, spec("EHS", "fmp_calendar", event="Existing Home Sales", start="2025-12"))
    assert r.data["2026-11-01"] == 3.49 and r.freq == "M"
    assert r.data["2025-12-01"] == 4.35  # released in January
    assert list(r.data.index) == sorted(r.data.index) and pd.Timestamp("2026-10-01") not in r.data.dropna().index


def test_only_uncached_months_are_requested(web, tmp_path):
    web.replies["economic-calendar"] = home_sales
    s = spec("EHS", "fmp_calendar", event="Existing Home Sales", start="2025-12")
    fetch(tmp_path, s)
    web.calls.clear()
    fetch(tmp_path, s)
    asked = {p["from"][:7] for _, p in web.calls}
    assert "2026-12" not in asked and "2026-01" not in asked and "2026-11" in asked


def test_empty_fmp_calendar_is_failure_and_keeps_cache(web, tmp_path):
    web.replies["economic-calendar"] = home_sales
    s = spec("EHS", "fmp_calendar", event="Existing Home Sales", start="2025-12")
    fetch(tmp_path, s)
    before = files(tmp_path)
    web.replies["economic-calendar"] = []
    r = fetch(tmp_path, s)
    assert r.error and r.from_cache and files(tmp_path) == before


def test_oecd_rows_are_sorted_by_month(web, tmp_path):
    web.replies["sdmx.oecd.org"] = "REF_AREA,TIME_PERIOD,OBS_VALUE\nUSA,2026-11,96.5\nUSA,2026-10,96.1\n"
    r = fetch(tmp_path, spec("OECD", "oecd", key="k"))
    assert list(r.data) == [96.1, 96.5] and r.data.index[-1] == pd.Timestamp("2026-11-01")


def test_treasury_curve_survives_the_cache(web, tmp_path):
    csv = lambda p: Reply('Date,"1 Mo","1.5 Month","10 Yr"\n12/24/2026,4.35,4.44,5.04\n12/23/2026,4.35,,5.03\n')
    web.replies["home.treasury.gov"] = csv
    s = spec("CURVE", "treasury", curve="daily_treasury_yield_curve")
    fresh = fetch(tmp_path, s)
    web.replies["home.treasury.gov"] = Reply("no", 503)
    saved = fetch(tmp_path, s)
    assert saved.from_cache and list(saved.data.columns) == ["1 Mo", "1.5 Month", "10 Yr"]
    assert saved.data.loc["2026-12-24", "10 Yr"] == 5.04
    pd.testing.assert_frame_equal(fresh.data, saved.data, check_freq=False, check_names=False, check_index_type=False)


def test_block_page_is_a_failure_not_data(web, tmp_path):
    web.replies["ebp_csv"] = "<html>Access denied</html>"
    r = fetch(tmp_path, spec("GZ", "fed_ebp", column="gz_spread"))
    assert r.data is None and r.error


def test_config_loads_series_and_slides(tmp_path):
    path = tmp_path / "deck.yaml"
    path.write_text("""
series:
  PCEPILFE: {title: Core PCE prices, publisher: BEA}
  EHS: {source: fmp_calendar, title: Existing home sales, publisher: NAR via FMP, event: Existing Home Sales}
sections: []
slides:
  - id: pce
    section: overview
    title: PCE inflation
    takeaway: "Core PCE inflation is {last}%"
    charts:
      - {title: PCE inflation, units: percent, lines: {Core: {series: PCEPILFE, as: yoy}, Raw: EHS}}
""")
    c = config.load(path)
    assert c.series["PCEPILFE"].source == "fred" and c.series["EHS"].params == {"event": "Existing Home Sales"}
    lines = c.slides[0].charts[0].lines
    assert (lines["Core"].series, lines["Core"].how, lines["Raw"].series, lines["Raw"].how) == ("PCEPILFE", "yoy", "EHS", "level")


def test_config_rejects_unknown_fields(tmp_path):
    path = tmp_path / "deck.yaml"
    path.write_text("series: {}\nslides: [{id: a, section: s, title: t, takeaway: x, chart: []}]")
    with pytest.raises(ValueError, match="slide a"):
        config.load(path)


def test_yahoo_days_after_today_are_left_out(tmp_path, monkeypatch):
    import yfinance  # bitcoin trades around the clock, so in UTC its last day can be tomorrow
    index = pd.DatetimeIndex(["2026-12-26", "2026-12-27"], tz="UTC")
    fake = type("T", (), {"__init__": lambda s, t: None, "history": lambda s, **k: pd.DataFrame({"Close": [1.0, 2.0]}, index=index)})
    monkeypatch.setattr(yfinance, "Ticker", fake)
    assert list(fetch(tmp_path, spec("BTC", "yahoo", ticker="BTC-USD")).data) == [1.0]


def age(folder, hours, id="X"):
    """Make a saved copy look as if it was downloaded that long ago."""
    path = folder / f"{id}.pkl"
    path.write_bytes(pickle.dumps({**pickle.loads(path.read_bytes()), "at": sources.time.time() - hours * 3600}))


@pytest.mark.parametrize("hours,asks", [(0, False), (23, False), (25, True)])
def test_data_under_a_day_old_is_not_downloaded_again(web, tmp_path, monkeypatch, hours, asks):
    monkeypatch.setattr(sources, "REUSE_HOURS", 24)
    web.fred({"2026-11-01": "3.4"})
    fetch(tmp_path, spec())
    age(tmp_path, hours)
    web.calls.clear()
    r = fetch(tmp_path, spec())
    assert bool(web.calls) == asks and r.data["2026-11-01"] == 3.4 and r.error is None and not r.from_cache


def test_force_downloads_even_fresh_data(web, tmp_path, monkeypatch):
    monkeypatch.setattr(sources, "REUSE_HOURS", 24)
    web.fred({"2026-11-01": "3.4"})
    fetch(tmp_path, spec())
    web.fred({"2026-11-01": "3.5"})
    assert fetch(tmp_path, spec()).data["2026-11-01"] == 3.4
    assert sources.fetch_all({"X": spec()}, tmp_path, KEYS, force=True)["X"].data["2026-11-01"] == 3.5


def test_reuse_lasts_a_day():
    assert sources.REUSE_HOURS == 24


def test_saved_copy_is_one_pickle_of_the_pandas_data(web, tmp_path):
    web.fred({"2026-10-01": ".", "2026-11-01": "3.4"})
    r = fetch(tmp_path, spec())
    assert [p.name for p in tmp_path.iterdir()] == ["X.pkl"]
    pd.testing.assert_series_equal(pd.read_pickle(tmp_path / "X.pkl")["data"], r.data)


def test_unreadable_saved_copy_is_set_aside_not_overwritten(web, tmp_path):
    (tmp_path / "X.pkl").write_bytes(b"not a pickle")
    web.fred({"2026-11-01": "3.4"})
    assert fetch(tmp_path, spec()).error is None
    assert (tmp_path / "X.pkl.unreadable").read_bytes() == b"not a pickle"


def test_changing_only_the_stale_limit_does_not_download_again(web, tmp_path, monkeypatch):
    monkeypatch.setattr(sources, "REUSE_HOURS", 24)
    web.fred({"2026-11-01": "3.4"})
    fetch(tmp_path, spec())
    web.calls.clear()
    fetch(tmp_path, spec(max_age=280))
    assert not web.calls


def test_a_rerun_asks_only_for_what_failed(web, tmp_path, monkeypatch):
    monkeypatch.setattr(sources, "REUSE_HOURS", 24)
    web.fred({"2026-11-01": "3.4"})
    web.replies["ebp_csv"] = Reply("gone", 404)
    specs = {"X": spec(), "GZ": spec("GZ", "fed_ebp", column="gz_spread")}
    sources.fetch_all(specs, tmp_path, KEYS)
    web.calls.clear()
    sources.fetch_all(specs, tmp_path, KEYS)
    assert {u for u, _ in web.calls} == {sources.EBP_URL}


def test_after_fred_refuses_nothing_more_is_sent_to_it(web, tmp_path):
    web.replies["fred"] = Reply("<H1>Access Denied</H1>", 403)
    web.replies["ebp_csv"] = "date,gz_spread\n2026-11-01,1.08\n"
    specs = {f"S{i}": spec(f"S{i}") for i in range(40)}
    got = sources.fetch_all({**specs, "GZ": spec("GZ", "fed_ebp", column="gz_spread")}, tmp_path, KEYS)
    assert len([u for u, _ in web.calls if "stlouisfed" in u]) <= sources.FRED_AT_ONCE
    assert all("FRED is refusing requests" in got[i].error for i in specs) and got["GZ"].error is None


def test_fred_requests_are_spread_out_not_sent_in_a_burst():
    web = sources.Web(KEYS)
    assert web.limiter.most == 1 and web.limiter.seconds >= 0.6  # at most 100 a minute, evenly


def test_a_series_edited_in_the_config_is_downloaded_again(web, tmp_path, monkeypatch):
    monkeypatch.setattr(sources, "REUSE_HOURS", 24)
    web.fred({"2026-11-01": "3.4"})
    fetch(tmp_path, spec())
    web.calls.clear()
    fetch(tmp_path, spec(fred_id="OTHER"))
    assert web.calls


def test_much_shorter_history_is_a_failure_and_keeps_the_cache(web, tmp_path):
    days = [f"{d:%Y-%m-%d}" for d in pd.date_range("2010-01-01", periods=120, freq="MS")]
    web.fred({d: "1" for d in days})
    fetch(tmp_path, spec())
    before = files(tmp_path)
    web.fred({d: "1" for d in days[-15:]})
    r = fetch(tmp_path, spec())
    assert r.from_cache and "15 values" in r.error and len(r.data) == 120 and files(tmp_path) == before


def treasury_files(web, published):
    def reply(year):
        if year not in published:
            return Reply("<html>none</html>")
        days = pd.bdate_range(f"{year}-01-02", min(pd.Timestamp(f"{year}-12-31"), pd.Timestamp("2027-01-05")))
        return Reply("Date,10 Yr\n" + "".join(f"{d:%m/%d/%Y},5.0\n" for d in days))
    for year in (2024, 2025, 2026, 2027):
        web.replies[f"csv/{year}/all"] = reply(year)


@pytest.mark.parametrize("published,last", [((2025, 2026), "2026-12-31"), ((2025, 2026, 2027), "2027-01-05")])
def test_yield_curve_reaches_back_a_year_in_early_january(web, tmp_path, published, last):
    treasury_files(web, published)
    r = fetch(tmp_path, spec("CURVE", "treasury", curve="c"), today=date(2027, 1, 5))
    assert r.error is None and str(r.data.index[-1].date()) == last
    assert r.data.index[0] <= r.data.index[-1] - pd.DateOffset(years=1)


def test_a_missing_treasury_year_is_a_failure_later_on(web, tmp_path):
    treasury_files(web, (2025, 2026))
    assert fetch(tmp_path, spec("CURVE", "treasury", curve="c"), today=date(2027, 3, 5)).error


# several surveys from one calendar

def surveys(rows):
    """Answers a month's request from {day released: [(event, value)]}."""
    def answer(params):
        month = params["from"][:7]
        found = [{"event": e, "country": "US", "date": f"{day} 15:00:00", "actual": v} for day, events in rows.items() if day[:7] == month for e, v in events]
        return Reply(found + [{"event": "GDP", "country": "US", "date": f"{month}-20", "actual": 1.0}])
    return answer


DECEMBER = {"2026-10-01": [("ISM Services PMI (Sep)", 52.0), ("Michigan Consumer Expectations (Oct)", 50.0)],
            "2026-11-04": [("ISM Services PMI (Oct)", 54.5), ("ISM Services Prices (Oct)", 73.0), ("S&P Global Services PMI (Oct)", 55.1)],
            "2026-11-20": [("Michigan Consumer Expectations (Nov)", 52.9)],
            "2026-12-03": [("ISM Services PMI (Nov)", 53.0)],
            "2026-12-11": [("Michigan Consumer Expectations (Dec)", 51.0)]}
ISM = lambda **k: spec("ISM", "fmp_calendar", event="ISM Services PMI", start="2026-10", **k)
EXPECT = lambda **k: spec("EXPECT", "fmp_calendar", event="Michigan Consumer Expectations", start="2026-10", dated="same month", **k)


def test_surveys_share_each_months_calendar(web, tmp_path):
    web.replies["economic-calendar"] = surveys(DECEMBER)
    got = sources.fetch_all({"ISM": ISM(), "EXPECT": EXPECT()}, tmp_path, KEYS, today=date(2026, 12, 26))
    assert len(web.calls) == 3 and all(r.error is None for r in got.values())
    assert got["ISM"].data["2026-10-01"] == 54.5  # not the prices index or the other firm's survey


def test_surveys_are_dated_to_the_month_they_measure(web, tmp_path):
    web.replies["economic-calendar"] = surveys({**DECEMBER, "2026-11-20": [("Michigan Consumer Expectations (Oct)", 52.9)]})  # FMP mislabels some
    got = sources.fetch_all({"ISM": ISM(), "EXPECT": EXPECT()}, tmp_path, KEYS, today=date(2026, 12, 26))
    assert got["ISM"].data.index[-1] == pd.Timestamp("2026-11-01")
    assert got["EXPECT"].data["2026-11-01"] == 52.9 and got["EXPECT"].data["2026-10-01"] == 50.0


def test_the_final_survey_replaces_the_preliminary_one(web, tmp_path):
    web.replies["economic-calendar"] = surveys(DECEMBER)
    run = lambda day: sources.fetch_all({"EXPECT": EXPECT()}, tmp_path, KEYS, today=day)["EXPECT"].data["2026-12-01"]
    assert run(date(2026, 12, 12)) == 51.0
    web.replies["economic-calendar"] = surveys({"2026-12-23": [("Michigan Consumer Expectations (Dec)", 53.5)], **DECEMBER})
    assert run(date(2027, 1, 4)) == 53.5  # the last release of the month counts, whatever the order of the reply


def test_a_renamed_survey_leaves_a_gap_and_listed_names_fill_it(web, tmp_path):
    web.replies["economic-calendar"] = surveys({**DECEMBER, "2026-11-04": [("ISM Non-Manufacturing PMI (Oct)", 54.5)]})
    get = lambda event, id: sources.fetch_all({id: spec(id, "fmp_calendar", event=event, start="2026-10")}, tmp_path, KEYS, today=date(2026, 12, 26))[id].data
    assert pd.Timestamp("2026-10-01") not in get("ISM Services PMI", "A").index
    assert get(["ISM Services PMI", "ISM Non-Manufacturing PMI"], "B")["2026-10-01"] == 54.5


def test_old_gaps_are_not_asked_for_again(web, tmp_path):
    months = {f"2026-{m:02d}-03": [("ISM Services PMI", 50.0 + m)] for m in range(1, 13) if m != 3}
    web.replies["economic-calendar"] = surveys(months)
    s = spec("ISM", "fmp_calendar", event="ISM Services PMI", start="2026-01")
    sources.fetch_all({"ISM": s}, tmp_path, KEYS, today=date(2026, 12, 26))
    web.calls.clear()
    sources.fetch_all({"ISM": s}, tmp_path, KEYS, today=date(2026, 12, 26))
    assert "2026-03" not in {p["from"][:7] for _, p in web.calls}
    longer = spec("ISM", "fmp_calendar", event="ISM Services PMI", start="2025-12")  # an edited series looks everywhere
    sources.fetch_all({"ISM": longer}, tmp_path, KEYS, today=date(2026, 12, 26))
    assert {"2025-12", "2026-03"} <= {p["from"][:7] for _, p in web.calls}


def test_adding_a_series_downloads_only_that_series(web, tmp_path, monkeypatch):
    monkeypatch.setattr(sources, "REUSE_HOURS", 24)
    web.fred({"2026-10-01": "1", "2026-11-01": "2"})
    sources.fetch_all({"A": spec("A")}, tmp_path, KEYS)
    web.calls.clear()
    sources.fetch_all({"A": spec("A"), "B": spec("B")}, tmp_path, KEYS)
    assert {p["series_id"] for _, p in web.calls} == {"B"}
