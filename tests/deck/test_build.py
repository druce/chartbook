import html as html_module
import json
import re
from dataclasses import replace
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml

from chartbook_deck import build, config
from chartbook_deck.config import SeriesSpec
from chartbook_deck.sources import Result
from spec_series import BEFORE_SECTIONS, FREQ, SPEC

ROOT = Path(__file__).parents[2]
TODAY = date(2026, 12, 26)
CONFIG = config.load(ROOT / "deck.yaml")
PAGES = len(CONFIG.slides) + len(CONFIG.sections) + 1  # and the contents page
KEYS = {"FRED_API_KEY": "SECRET123fred", "FMP_API_KEY": "SECRET456fmp"}


def synthetic(spec):
    """Plausible data for one series, ending when its real counterpart would."""
    if spec.id == "FEDTARMD":
        return Result(pd.Series([3.6, 3.4, 3.1, 3.0], index=pd.date_range("2026-01-01", periods=4, freq="YS")), "A", TODAY)
    freq = FREQ.get(spec.id, "M")
    index = dict(D=pd.bdate_range("2015-01-01", "2026-12-24"), W=pd.date_range("1988-01-01", "2026-12-19", freq="W-SAT"),
                 M=pd.date_range("1988-01-01", "2026-11-01", freq="MS"), Q=pd.date_range("1988-01-01", "2026-07-01", freq="QS"),
                 A=pd.date_range("1988-01-01", "2025-01-01", freq="YS"))[freq]
    if spec.id in ("GDPNOW", "STLENI"):
        index = pd.date_range("2013-04-01", "2026-10-01", freq="QS")
    values = pd.Series(100 + np.sin(np.arange(len(index)) / 9) + np.arange(len(index)) / len(index), index=index)
    if spec.id == "USREC":
        values[:] = 0.0
        values["2020-03":"2020-04"] = 1.0
    if spec.id == "TREASURY_CURVE":
        tenors = ["1 Mo", "3 Mo", "6 Mo", "1 Yr", "2 Yr", "5 Yr", "10 Yr", "30 Yr"]
        return Result(pd.DataFrame({t: values / 25 + i / 10 for i, t in enumerate(tenors)}), freq, TODAY)
    return Result(values, freq, TODAY)


@pytest.fixture(scope="module")
def everything():
    return {k: synthetic(s) for k, s in CONFIG.series.items()}


@pytest.fixture
def run(everything, tmp_path, monkeypatch):
    """Build the real deck.yaml from synthetic data, with some results replaced."""
    (tmp_path / "deck.yaml").write_text((ROOT / "deck.yaml").read_text())
    (tmp_path / ".env").write_text("".join(f"{k}={v}\n" for k, v in KEYS.items()))

    def go(images=False, today=TODAY, only=None, write=False, **replaced):
        if only:  # just the slides a test looks at; building all of them takes over a second
            deck = yaml.safe_load((ROOT / "deck.yaml").read_text())
            deck["slides"] = [s for s in deck["slides"] if s["id"] in only]
            deck["sections"] = [x for x in deck["sections"] if any(s["section"] == x["id"] for s in deck["slides"])]
            for x in deck["sections"]:
                x["charts"] = [f'{next(s["id"] for s in deck["slides"] if s["section"] == x["id"] and s.get("charts"))}/1'] * 3
            (tmp_path / "deck.yaml").write_text(yaml.safe_dump(deck, sort_keys=False))
        monkeypatch.setattr(build.sources, "fetch_all", lambda *a, **k: {**everything, **replaced})
        return build.run(tmp_path, today=today, images=images, write=write)

    return go


def slide_spec(id):
    return next(s for s in CONFIG.slides if s.id == id)


def section(html, id):
    return re.search(rf'<section id="slide-{id}".*?</section>', html, re.S)[0]


def test_sections_match_the_spec():
    assert [s.name for s in CONFIG.sections] == [
        "Growth", "Consumer spending", "Income and household finances", "Business investment and profits", "Housing", "Government",
        "Trade and the dollar", "Labor", "Prices", "Fed, bonds and credit", "Stocks and other assets", "Surveys and leading indicators"]
    assert all(len(s.charts) <= 6 for s in CONFIG.slides)


def test_every_slide_series_is_declared():
    assert config.undeclared(CONFIG) == set()


def test_slide_ids_are_unique():
    ids = [s.id for s in CONFIG.slides]
    assert len(ids) == len(set(ids))


def test_whole_deck_builds(run):
    report = run()
    html = report.html.read_text()
    assert html.count("<section") == PAGES and "data unavailable" not in html
    assert not re.search(r"\bnan\b", " ".join(re.findall(r"<h1>.*?</h1>|<dd>.*?</dd>", html)))
    assert set(report.health["status"]) == {"ok"} and report.seconds > 0


def test_first_series_is_blue_on_every_chart(everything):
    for s in CONFIG.slides:
        for chart in s.charts:
            first = build.make_chart(chart, CONFIG, everything, TODAY)[0].data[0]
            assert (first.marker.color if first.type == "bar" else first.line.color) == "#257de0", f"{s.id}: {chart.title}"


def test_unavailable_source_still_builds(run):
    down = Result(None, error="ConnectionError: down")
    html = run(SHILLER_PE=down, SP500_EARNINGS_YIELD=down).html.read_text()
    assert html.count("<section") == PAGES
    assert "data unavailable" in section(html, "stocks") and "data unavailable" not in section(html, "core-pce")


def test_everything_down_still_builds(run):
    report = run(**{k: Result(None, error="ConnectionError: down") for k in CONFIG.series})
    assert report.html.read_text().count("<section") == PAGES
    assert set(report.health["status"]) == {"unavailable"}


def test_one_missing_line_does_not_blank_the_chart(run):
    html = section(run(only=["unemployment"], U6RATE=Result(None, error="down")).html.read_text(), "unemployment")
    assert "U-6 unavailable" in html and '"name":"U-3"' in html


def test_stale_series_is_tagged(run, everything):
    old = Result(everything["UMCSENT"].data[:"2026-05-01"], "M", TODAY)
    html = run(only=["sentiment", "core-pce"], UMCSENT=old).html.read_text()
    assert re.search(r'class="tag">Stale: Michigan consumer sentiment', section(html, "sentiment"))
    assert "STALE" in section(html, "sentiment") and "Stale" not in section(html, "core-pce")


def test_saved_copy_is_tagged_with_its_date(run, everything):
    saved = Result(everything["UNRATE"].data, "M", date(2026, 12, 1), "ConnectionError: down", True)
    report = run(only=["unemployment"], UNRATE=saved)
    assert "Saved copy from Dec 1, 2026" in section(report.html.read_text(), "unemployment")
    assert "Dec 1, 2026" in report.health.set_index("series").loc["UNRATE", "message"]


def test_problems_come_first_in_the_health_report(run):
    health = run(only=["stocks"], VIXCLS=Result(None, error="down")).health
    assert health.iloc[0]["series"] == "VIXCLS" and health.iloc[0]["status"] == "unavailable"


def test_missing_month_is_explained_on_the_chart(run, everything):
    cpi = everything["CPIAUCSL"].data.copy()
    cpi["2025-10-01"] = np.nan
    html = section(run(only=["cpi"], CPIAUCSL=Result(cpi, "M", TODAY)).html.read_text(), "cpi")
    assert "No Oct 2025 value was published" in html


def test_source_line_names_each_publisher_once():
    s = CONFIG.series
    assert build.source_text([s["CPIAUCSL"], s["CPILFESL"]]) == "BLS via FRED"
    assert build.source_text([s["CPIAUCSL"], s["PCEPI"]]) == "BLS, BEA via FRED"
    assert build.source_text([s["BAA10Y"], s["GZ_SPREAD"]]) == "Moody's via FRED; Federal Reserve"


def test_dates_are_given_per_line_when_they_differ():
    m = pd.Series([1.0, 2.0], index=pd.to_datetime(["2026-10-01", "2026-11-01"]))
    d = pd.Series([1.0, 2.0], index=pd.to_datetime(["2026-12-21", "2026-12-22"]))
    assert build.asof_text({"PPI": (m, "M"), "CPI": (m, "M")}) == "Nov 2026"
    assert build.asof_text({"PPI": (m, "M"), "Oil": (d, "D")}) == "Nov 2026 (PPI), Dec 22, 2026 (Oil)"


def test_lines_start_in_1990(everything):
    fig = build.make_chart(slide_spec("core-pce").charts[0], CONFIG, everything, TODAY)[0]
    assert pd.Timestamp(fig.data[0].x[0]) == pd.Timestamp("1990-01-01")


def test_daily_series_subtracted_from_monthly_uses_monthly_averages(everything):
    real = everything["DFII10"].data["2026-11"].mean()
    s, freq, _ = build.make_line(config.LineSpec("SP500_EARNINGS_YIELD", less="DFII10"), everything)
    assert freq == "M" and s["2026-11-01"] == pytest.approx(everything["SP500_EARNINGS_YIELD"].data["2026-11-01"] - real)


def test_estimate_only_shows_quarters_without_published_data(everything):
    s, _, _ = build.make_line(config.LineSpec("GDPNOW", after="A191RL1Q225SBEA"), everything)
    assert list(s.index) == [pd.Timestamp("2026-10-01")]


def test_no_key_in_any_output(run, tmp_path):
    down = {k: Result(None, error="HTTPError: https://x?api_key=[hidden]") for k in ("VIXCLS",)}
    report = run(**down)
    files = [p.read_bytes() for d in ("output", "data") for p in (tmp_path / d).rglob("*") if p.is_file()]
    assert files and not any(k.encode() in b for k in KEYS.values() for b in files)
    assert not any(k in report.health.to_string() for k in KEYS.values())


def test_a_key_in_the_page_stops_the_build(run, everything, monkeypatch):
    monkeypatch.setattr(build.page, "render", lambda *a, **k: "<html>SECRET123fred</html>")
    with pytest.raises(RuntimeError) as e:
        run()
    assert "SECRET" not in str(e.value)


# slide 2

def changes_slide(report):
    return " ".join(re.sub(r"<[^>]+>", " ", section(report.html.read_text(), "changes")).split())


def cut(everything, day):
    """What the data looked like on an earlier day."""
    return {k: Result(r.data[:day], r.freq, date.fromisoformat(day)) for k, r in everything.items()}


def review(run, everything, tmp_path, day, seen):
    run(today=date.fromisoformat(day), **seen)
    return build.changes.mark_reviewed(tmp_path / "data" / "snapshots")


def test_first_run_explains_its_comparison(run):
    assert "First run: compared with data through September 2026" in changes_slide(run())


def test_later_run_names_the_review_date(run, everything, tmp_path):
    review(run, everything, tmp_path, "2026-10-01", cut(everything, "2026-10-01"))
    text = changes_slide(run())
    assert "Since your review on October 1, 2026" in text and "First run" not in text


def test_nothing_new(run, everything, tmp_path):
    review(run, everything, tmp_path, "2026-12-26", {})
    assert "No new data since your last review" in changes_slide(run())


def test_moves_show_before_and_after_and_link_to_their_slide(run, everything):
    jump = everything["UNRATE"].data.copy() / 20
    jump.iloc[-1] += 3
    html = section(run(UNRATE=Result(jump, "M", TODAY)).html.read_text(), "changes")
    row = next(r for r in re.findall(r"<tr>.*?</tr>", html, re.S) if "Unemployment rate" in r)
    before, after = f"{jump['2026-09-01']:.1f}", f"{jump.iloc[-1]:.1f}"
    assert before in row and after in row and 'href="#unemployment"' in row
    assert html.index("Unemployment rate") == min(html.index(t) for t in re.findall(r'<a href="#[\w-]+">(.*?)</a>', html))
    assert len(re.findall(r"<tr>", html.split("</table>")[0])) <= 9  # a heading and at most eight moves


def test_revisions_are_listed_apart_from_moves(run, everything, tmp_path):
    seen = cut(everything, "2026-12-26")
    old = everything["UNRATE"].data.copy()
    old["2026-08-01"] += 0.7
    review(run, everything, tmp_path, "2026-12-20", {**seen, "UNRATE": Result(old, "M", date(2026, 12, 20))})
    text = changes_slide(run())
    assert "Revised" in text and "Unemployment rate, Aug 2026" in text.split("Revised")[1]


def test_changes_too_small_to_show_are_not_revisions(run, everything, tmp_path):
    old = everything["UNRATE"].data.copy()
    old["2026-08-01"] += 0.0004
    review(run, everything, tmp_path, "2026-12-20", {"UNRATE": Result(old, "M", date(2026, 12, 20))})
    assert "Revised" not in changes_slide(run())


def test_series_with_new_data_are_counted(run):
    assert re.search(r"New data: \d+ of \d+ charted measures", changes_slide(run()))


def test_large_units_are_spelled_out(run, everything):
    known = build.measures(CONFIG)
    assert known["PERMIT"].show(1.21) == "1.21 million" and known["USPRIV"].show(6) == "6,000"
    assert known["MEHOINUSA672N"].show(87.5) == "87.5 thousand"
    assert known["UNRATE"].show(4) == "4.0%" and known["UMCSENT"].show(51.5) == "51.5"


# appendix

# the spec's dropped or replaced charts, each with what stands in for it
REPLACED = {"FODSP": "TDSP", "CSCICP03USM665S": "OECD_CONFIDENCE", "EXHOSLUSM495S": "EXISTING_HOME_SALES", "HSFMEDUSM052N": "MEDLISPRIUS",
            "HOSSUPUSM673N": "ACTLISCOUUS", "BAMLC0A4CBBB": "BAA10Y", "MULTPL_SP500_EARNINGS_YIELD_MONTH": "SP500_EARNINGS_YIELD",
            "MULTPL_SP500_DIV_YIELD_MONTH": "SP500_DIVIDEND_YIELD", "MULTPL_SHILLER_PE_RATIO_MONTH": "SHILLER_PE"}


def test_no_current_chart_is_lost():
    cells = json.loads((ROOT / "chartbook.ipynb").read_text())["cells"]
    code = "\n".join("".join(c["source"]) for c in cells if c["cell_type"] == "code")
    current = set(re.findall(r'^chartbook_panel\("([^"]+)"\)', code, re.M))
    drawn = {v.series for s in CONFIG.slides for c in s.charts for v in config.chart_lines(c).values()}
    assert len(current) > 90
    assert current - set(REPLACED) - drawn == set() and set(REPLACED.values()) - drawn == set()


def test_every_declared_series_is_used():
    assert set(CONFIG.series) - config.used(CONFIG) - {"USREC"} == set()


def test_every_chart_has_an_image(run, tmp_path, monkeypatch):
    saved = {}
    monkeypatch.setattr(build.page, "export_images", lambda figures, out: saved.update(figures))
    html = run(images=True).html.read_text()
    buttons = re.findall(r'class="save" data-name="([^"]+)"', html)
    assert set(saved) == set(buttons) and len(saved) == sum(len(s.charts) for s in CONFIG.slides)  # title pages repeat charts, not images


def test_failed_images_do_not_cost_the_deck_or_the_health_report(run, monkeypatch):
    def fail(figures, out):
        raise ValueError("Kaleido is missing at https://x?api_key=SECRET123fred")
    monkeypatch.setattr(build.page, "export_images", fail)
    report = run(images=True)
    assert report.html.exists() and len(report.health) and "Kaleido is missing" in report.images_error and "SECRET" not in report.images_error


def test_notebook_runs_in_the_project_environment():
    kernel = lambda name: json.loads((ROOT / name).read_text())["metadata"]["kernelspec"]["name"]
    assert kernel("chartbook_deck.ipynb") == kernel("chartbook.ipynb")


# from the final review: missing, late or partial data must never read as something else

DOWN = Result(None, error="ConnectionError: down")


def heading(report, id):
    return html_module.unescape(re.search(r"<h1>(.*?)</h1>", section(report.html.read_text(), id))[1])


@pytest.mark.parametrize("series,slide,label", [
    ("DGS10", "long-rates", "The 10-year yield is"), ("UNRATE", "unemployment", "Unemployment is"), ("PCEPILFE", "core-pce", "Core PCE inflation is"),
    ("JTSJOL", "job-turnover", "Job openings are"), ("BAA10Y", "credit-spreads", "Baa corporate"), ("INDPRO", "industry", "Industrial production")])
def test_a_missing_main_series_is_never_replaced_by_another(run, series, slide, label):
    text = heading(run(only=[slide], **{series: DOWN}), slide)
    assert label not in text or "data unavailable" in text


def test_every_headline_without_its_first_series(everything):
    for s in CONFIG.slides:
        if s.charts and "{" in s.takeaway and not s.charts[0].custom and s.charts[0].kind != "ranked":
            first = next(iter(s.charts[0].lines.values())).series
            built = build.make_slide(s, CONFIG, {**everything, first: DOWN}, TODAY)
            full = build.make_slide(s, CONFIG, everything, TODAY)
            clauses = {c.lower() for c in full.takeaway.split("; ")}
            assert built.takeaway.endswith("data unavailable") or {c.lower() for c in built.takeaway.split("; ")} <= clauses, s.id


def test_only_the_clause_without_data_is_dropped(run, everything):
    no_estimate = Result(everything["GDPNOW"].data[:"2026-07-01"], "Q", TODAY)
    text = heading(run(only=["gdp"], GDPNOW=no_estimate), "gdp")
    assert "third quarter" in text and "GDPNow" not in text and "unavailable" not in text
    text = heading(run(only=["indicators"], UNRATE=DOWN), "indicators")
    assert "core inflation is" in text and "unemployment" not in text


def test_saved_copies_behind_the_figures_row_are_tagged(run, everything):
    old = Result(everything["DPCERY2Q224SBEA"].data[:"2025-01-01"], "Q", date(2025, 5, 1), "ConnectionError: down", True)
    assert 'class="tag"' in section(run(only=["gdp-contributions"], DPCERY2Q224SBEA=old).html.read_text(), "gdp-contributions")


@pytest.mark.parametrize("day", ["2026-11-20", "2026-12-17", "2027-02-20"])
def test_late_quarterly_publishers_are_not_called_stale_before_their_next_release(day):
    newest = "2026-04-01" if day < "2027" else "2026-07-01"
    for id in ("TDSP", "CDSP", "IEABC", "GFDEGDQ188S", "DRCCLACBS", "DRSFRMACBS", "USSTHPI"):
        r = Result(pd.Series(1.0, index=pd.date_range(end=newest, periods=30, freq="QS")), "Q", TODAY)
        assert build.checks.check(r, date.fromisoformat(day), CONFIG.series[id].params.get("max_age")).status == "ok", id


def test_a_series_too_old_for_its_chart_window_does_not_stop_the_build(run, everything):
    old = Result(everything["PAYEMS"].data[:"2024-06-01"], "M", date(2024, 7, 5), "ConnectionError: down", True)
    assert "data unavailable" in section(run(only=["indicators"], PAYEMS=old).html.read_text(), "indicators")


def test_a_series_newer_than_the_comparison_does_not_stop_the_build(run, everything):
    new = Result(everything["UNRATE"].data["2026-10-01":], "M", TODAY)
    assert "First run" in changes_slide(run(UNRATE=new))


def test_growing_prices_are_ranked_by_percent_moves():
    index = pd.bdate_range("2015-01-01", periods=3000)
    price = pd.Series(100 * np.exp(np.cumsum(np.random.default_rng(3).normal(0.0006, 0.01, 3000))), index=index)
    base = build.changes.Baseline({"P": price[:-60]}, TODAY, False)
    points, percent = (build.changes.rank({"P": price}, base, relative=r)[0].score for r in (set(), {"P"}))
    logs = np.log(price)
    assert percent == pytest.approx(abs(logs.iloc[-1] - logs.iloc[-61]) / build.changes._typical(logs, 60)) and percent != pytest.approx(points)


def test_dollar_levels_are_relative_and_rates_are_not():
    relative = {id for id, m in build.measures(CONFIG).items() if m.relative}
    assert {"SPX", "NEWORDER", "DTWEXBGS", "PERMIT"} <= relative
    assert not relative & {"UNRATE", "DGS10", "T10Y2Y", "BAA10Y", "CPIAUCSL", "MTSDS133FMS", "GACDISA066MSFRBNY", "SAHMREALTIME"}


def test_projection_label_names_its_year(run):
    html = section(run(only=["fed-policy"]).html.read_text(), "fed-policy")
    assert "Fed projection, 2029" in html


@pytest.mark.parametrize("force", [False, True])
def test_force_reaches_the_downloads(run, tmp_path, everything, monkeypatch, force):
    asked = {}
    run(only=["cpi"])
    monkeypatch.setattr(build.sources, "fetch_all", lambda *a, **k: asked.update(k) or everything)
    build.run(tmp_path, today=TODAY, images=False, force=force, write=False)
    assert asked["force"] is force


# sections, title pages and contents

def deck_with(tmp_path, change):
    deck = yaml.safe_load((ROOT / "deck.yaml").read_text())
    change(deck)
    (tmp_path / "changed.yaml").write_text(yaml.safe_dump(deck, sort_keys=False))
    return tmp_path / "changed.yaml"


@pytest.mark.parametrize("change,culprit", [
    (lambda d: d["slides"][5].update(section="nowhere"), "nowhere"),
    (lambda d: d.update(slides=[s for s in d["slides"] if s["section"] != "labor"]), "labor"),
    (lambda d: d["sections"][0]["charts"].__setitem__(1, "gdp/9"), "gdp/9"),
    (lambda d: d["sections"][0]["charts"].__setitem__(1, "nothing/1"), "nothing/1"),
    (lambda d: d["sections"][0]["charts"].pop(), "growth"),
    (lambda d: d["sections"][0].update(short="A very long label"), "A very long label")])
def test_a_mistake_in_the_sections_is_named(tmp_path, change, culprit):
    with pytest.raises(ValueError, match=re.escape(culprit)):
        config.load(deck_with(tmp_path, change))


@pytest.fixture
def pages(run, monkeypatch):
    """The slides handed to the page, by id."""
    def go(**kwargs):
        seen, real = {}, build.page.render
        monkeypatch.setattr(build.page, "render", lambda slides, *a, **k: seen.update({s.id: s for s in slides}) or real(slides, *a, **k))
        run(**kwargs)
        return seen
    return go


def test_every_section_opens_with_a_title_page(pages):
    slides = list(pages().values())
    for spec in CONFIG.sections:
        mine = [s for s in slides if s.section == spec.id]
        first, others = mine[0], mine[1:]
        assert first.kind == "title" and len(first.figures) == 3 and {s.kind for s in others} <= {"charts", "returns"}
        assert first.links == [(s.title, s.id) for s in others] and first.text.by == "computed"
        assert first.text.headline and all(target in {s.id for s in others} for _, target in first.text.bullets)


def test_text_is_dated_by_the_download_not_by_the_build(pages, everything):
    old = {k: Result(r.data, r.freq, date(2026, 12, 20)) for k, r in everything.items()}
    assert pages(**old)["section-labor"].text.asof == "Dec 20, 2026"


def test_summary_uses_the_title_layout(pages):
    first = next(iter(pages().values()))
    assert (first.id, first.kind, len(first.figures)) == ("indicators", "title", 6) and len(first.text.bullets) >= 3


def test_contents_lists_every_section_in_order(run):
    html = html_module.unescape(section(run().html.read_text(), "contents"))
    assert re.findall(r'href="#([^"]+)"', html) == [f"section-{s.id}" for s in CONFIG.sections]
    assert all(s.name in html and s.about in html for s in CONFIG.sections)


@pytest.mark.parametrize("spec", CONFIG.sections, ids=lambda s: s.id)
def test_a_title_page_without_its_main_series_says_so(everything, spec):
    lead = next(s for s in CONFIG.slides if s.section == spec.id)
    main = next(iter(lead.charts[0].lines))
    down = {**everything, lead.charts[0].lines[main].series: DOWN}
    slides = [build.make_slide(s, CONFIG, down, TODAY) for s in CONFIG.slides if s.section == spec.id]
    title = build.title_page(spec, slides, build.computed_commentary(spec, slides, TODAY))
    assert f"{main} unavailable" in title.tag
    assert title.text.headline == f"{lead.title}: data unavailable" and not re.search(r"\d", title.text.headline.replace(lead.title, ""))
    assert not any("data unavailable" in text for text, _ in title.text.bullets)


def test_a_stale_main_series_is_tagged_on_the_title_page(pages, everything):
    old = Result(everything["PAYEMS"].data[:"2026-04-01"], "M", TODAY)
    assert "Stale: Payrolls" in pages(PAYEMS=old)["section-labor"].tag


def test_links_survive_an_inserted_slide(run, tmp_path):
    before = section(run().html.read_text(), "section-prices")
    deck = yaml.safe_load((tmp_path / "deck.yaml").read_text())
    deck["slides"].insert(4, {**deck["slides"][4], "id": "inserted"})
    (tmp_path / "deck.yaml").write_text(yaml.safe_dump(deck, sort_keys=False))
    assert re.findall(r'href="([^"]+)"', section(run().html.read_text(), "section-prices")) == re.findall(r'href="([^"]+)"', before)


# shares, balances and contributions

def results(freq="Q", **values):
    step, last = dict(Q=("QS", "2026-07-01"), M=("MS", "2026-11-01"))[freq]
    return {k: Result(pd.Series(v, index=pd.date_range(end=last, periods=len(v), freq=step), dtype=float), freq, TODAY) for k, v in values.items()}


def test_a_share_is_percent_of_the_same_period():
    s, _, _ = build.make_line(config.LineSpec("CPATAX", over="GDP"), results(CPATAX=[2800, 2900, 3000], GDP=[28000, np.nan, 30000]))
    assert s.iloc[-1] == 10.0 and np.isnan(s.iloc[1]) and s.iloc[0] == 10.0


def test_a_twelve_month_balance_is_the_difference_of_the_sums():
    ex, im = np.arange(1, 25), np.arange(1, 25) * 3.0
    make = lambda **k: build.make_line(config.LineSpec("EX", how="sum12", less="IM"), results("M", **k))[0]
    s = make(EX=ex, IM=im)
    assert s.iloc[-1] == ex[-12:].sum() - im[-12:].sum() and s.iloc[:11].isna().all()
    im[15] = np.nan
    assert make(EX=ex, IM=im).iloc[15:].isna().all()  # never a partial sum


def test_income_parts_add_up_to_growth():
    rng = np.random.default_rng(1)
    pay, rent, tax = (np.cumsum(rng.uniform(1, 9, 30)) + 1000 for _ in range(3))
    r = results("M", PAY=pay, RENT=rent, TAX=tax, PI=pay + rent - tax)
    parts = [build.make_line(config.LineSpec(id, how="contrib12", of="PI", scale=sign), r)[0] for id, sign in (("PAY", 1), ("RENT", 1), ("TAX", -1))]
    growth = build.make_line(config.LineSpec("PI", how="yoy"), r)[0]
    assert sum(parts).dropna().to_numpy() == pytest.approx(growth.dropna().to_numpy(), abs=0.05) and len(growth.dropna()) == 18


def test_a_missing_denominator_series_is_unavailable_and_named(everything):
    chart = config.ChartSpec("Share", "percent", {"Profits": config.LineSpec("INDPRO", over="TCU")})
    _, lines, problems = build.make_chart(chart, CONFIG, {**everything, "TCU": DOWN}, TODAY)
    assert lines == {} and ("Profits unavailable",) * 2 in problems
    old = Result(everything["TCU"].data[:"2026-03-01"], "M", TODAY)
    assert any("Stale: Capacity use" in text for _, text in build.make_chart(chart, CONFIG, {**everything, "TCU": old}, TODAY)[2])


def test_contributions_need_a_total(tmp_path):
    def change(deck):
        deck["slides"][0]["charts"][0]["lines"] = {"A": {"series": "GDP", "as": "contrib12"}}
    with pytest.raises(ValueError, match="contrib12"):
        config.load(deck_with(tmp_path, change))


@pytest.mark.parametrize("name", SPEC)
def test_section_has_its_charts(name):
    drawn = {id for s in CONFIG.slides if s.section == name for group in [s.facts, *map(config.chart_lines, s.charts)] for v in group.values() for id in v.drawn_from() + [v.after] if id}
    assert SPEC[name] - drawn == set()


JOBS = config.ChartSpec("Jobs by sector", "thousands", {n: config.LineSpec(n) for n in ("Mining", "Health care", "Factories")}, kind="ranked", fmt=",.0f")


def test_lines_can_be_ranked_at_their_latest_month():
    r = results("M", **{"Mining": [5] * 30 + [2], "Health care": [1] * 30 + [60], "Factories": [9] * 30 + [-7]})
    cfg = replace(CONFIG, series={n: SeriesSpec(n, "fred", n, "Thousands", {}, "BLS") for n in r})
    fig, lines, problems = build.make_chart(JOBS, cfg, r, TODAY)
    assert list(fig.data[0].y) == ["Factories", "Mining", "Health care"] and list(fig.data[0].text) == ["\u22127", "2", "60"] and not problems
    assert "Nov 2026" in " ".join(a.text for a in fig.layout.annotations)
    r["Factories"].data.iloc[-1] = np.nan  # last month's bar would be from another month
    fig, lines, problems = build.make_chart(JOBS, cfg, r, TODAY)
    assert "Factories" not in fig.data[0].y and "Factories" not in lines and ("Factories unavailable",) * 2 in problems


def test_a_sentence_names_the_highest_and_lowest_bars():
    r = results("M", **{"Mining": [5, 2], "Health care": [1, 60], "Factories": [9, -7]})
    cfg = replace(CONFIG, series={n: SeriesSpec(n, "fred", n, "Thousands", {}, "BLS") for n in r})
    spec = config.SlideSpec("x", "labor", "Jobs", takeaway="{most} {most.added} {most.size},000 jobs; {least} {least.added} {least.size},000", charts=[JOBS])
    assert build.make_slide(spec, cfg, r, TODAY).takeaway == "Health care added 60,000 jobs; factories subtracted 7,000"


def test_a_difference_is_named_in_the_order_it_is_computed():
    deck = replace(CONFIG, slides=[config.SlideSpec("x", "trade", "T", "", charts=[config.ChartSpec("T", "billions", {"China": config.LineSpec("EXPCH", less="IMPCH", how="sum12")})])])
    assert build.measures(deck)["EXPCH"].name == "Goods exports to China less goods imports from China, 12-month total"


def test_every_section_has_its_list():
    assert set(SPEC) == {s.id for s in CONFIG.sections}


def test_a_value_the_calendar_lacks_is_not_called_unpublished():
    days = pd.date_range("2020-01-01", "2026-11-01", freq="MS")
    s = pd.Series(50.0, index=days).drop(pd.Timestamp("2025-07-01"))
    cfg = replace(CONFIG, series={"A": SeriesSpec("A", "fmp_calendar", "A", "Index", {}, "NFIB via FMP"), "B": SeriesSpec("B", "fred", "B", "Index", {}, "BLS")})
    text = lambda id: " ".join(a.text for a in build.make_chart(config.ChartSpec("T", "index", {id: config.LineSpec(id)}), cfg, {id: Result(s, "M", TODAY), "USREC": DOWN}, TODAY)[0].layout.annotations)
    assert "No Jul 2025 value was published." in text("B") and "FMP has no Jul 2025 value." in text("A") and "published" not in text("A")


def test_no_existing_chart_is_lost():
    drawn = {id for s in CONFIG.slides for c in s.charts for v in config.chart_lines(c).values() for id in v.drawn_from()}
    assert len(BEFORE_SECTIONS) == 135 and BEFORE_SECTIONS - drawn == set()


def test_the_opening_and_no_appendix(run):
    order = re.findall(r'<section[^>]*id="slide-([^"]+)"', run().html.read_text())
    assert order[:5] == ["indicators", "changes", "recession-watch", "contents", "section-growth"]
    assert not any("appendix" in f"{s.id} {s.name}".lower() for s in CONFIG.sections) and {s.section for s in CONFIG.slides} == {"overview", *SPEC}


def test_measures_new_to_the_deck_are_not_moves(everything):
    old = {id: r.data for id, r in everything.items() if id not in ("NFIB", "IMPCH")}  # reviewed before these were added
    slide = build.make_changes(next(s for s in CONFIG.slides if s.id == "changes"), CONFIG, everything, build.changes.Baseline(old, date(2026, 9, 1), False))
    known = build.measures(CONFIG)
    assert not {known["NFIB"].name, known["EXPCH"].name} & {m["name"] for m in slide.table["moves"]}
    assert slide.table["total"] == len([id for id, m in known.items() if not {"NFIB", "IMPCH"} & set(m.line.drawn_from())])
    assert [name for name, *_ in slide.table["sections"]] == [*(s.name for s in CONFIG.sections), "Overview"] and all("section-" not in m["slide"] for m in slide.table["moves"])


# the public copy

def test_private_series_are_only_in_the_local_deck(run):
    report = run()
    local, public = report.html.read_text(), (report.html.parent / "public.html").read_text()
    for words in ("ICE BofA", "MOVE index", "igh-yield bonds pay", "Bond volatility index"):
        assert words in local and words not in public, words
    assert "igh yield" not in public and "bond volatility" not in public.lower()
    ids = lambda html: re.findall(r'<section id="([^"]+)"', html)
    assert ids(public) == ids(local)


def test_private_series_never_reach_claude(everything):
    from chartbook_deck import commentary
    cfg = config.public(CONFIG)
    assert {"BAMLH0A0HYM2", "MOVE"} == {id for id, s in CONFIG.series.items() if s.params.get("private")}
    assert not {"BAMLH0A0HYM2", "MOVE"} & config.used(cfg) and {"BAMLH0A0HYM2", "MOVE"} <= config.used(CONFIG)
    measures = " ".join(f.measure for f in commentary.facts("fed", cfg, everything, TODAY)).lower()
    assert "high yield" not in measures and "volatility" not in measures and "baa" in measures


def test_claude_is_given_the_public_facts(run, monkeypatch):
    from chartbook_deck import commentary
    asked = {}
    monkeypatch.setattr(commentary, "write", lambda facts, *a: asked.update(facts) or ({}, None))
    run(write=True)
    assert not [f for rows in asked.values() for f in rows if "high yield" in f.measure.lower() or "volatility index" in f.measure.lower()]
