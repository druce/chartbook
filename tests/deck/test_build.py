import json
import re
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from chartbook_deck import build, config
from chartbook_deck.sources import Result

ROOT = Path(__file__).parents[2]
TODAY = date(2026, 12, 26)
CONFIG = config.load(ROOT / "deck.yaml")
KEYS = {"FRED_API_KEY": "SECRET123fred", "FMP_API_KEY": "SECRET456fmp"}

DAILY = ("DGS DFII DFF DFEDTAR DTB3 SOFR T10Y T5Y BAA10Y BAML DCOIL SPX VIX GOLD BITCOIN DTWEX TREASURY").split()
WEEKLY = ("IC4WSA CC4WSA CCLAC MORTGAGE NFCI STLFSI WALCL").split()
QUARTERLY = ("Q224 Q225 GDPNOW STLENI GDPC1 ECIALL OPHNFB ULCNFB TDSP CDSP DRCC DRSF HDTG USSTHPI RRVR GFDEGDQ GCEC1 FGCEC1 SLCEC1 W006 IEABC").split()
YEARLY = ("A224NBEA A225NBEA MEHOIN").split()


def synthetic(spec):
    """Plausible data for one series, ending when its real counterpart would."""
    has = lambda names: any(n in spec.id for n in names)
    if spec.id == "FEDTARMD":
        return Result(pd.Series([3.6, 3.4, 3.1, 3.0], index=pd.date_range("2026-01-01", periods=4, freq="YS")), "A", TODAY)
    freq = "D" if has(DAILY) else "W" if has(WEEKLY) else "A" if has(YEARLY) else "Q" if has(QUARTERLY) or spec.id == "GDP" else "M"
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

    def go(images=False, today=TODAY, **replaced):
        monkeypatch.setattr(build.sources, "fetch_all", lambda *a, **k: {**everything, **replaced})
        return build.run(tmp_path, today=today, images=images)

    return go


def section(html, id):
    return re.search(rf'<section id="slide-{id}".*?</section>', html, re.S)[0]


def test_main_slides_match_the_spec():
    slides = [s for s in CONFIG.slides if s.section != "Appendix"]
    assert len(slides) == 32
    assert list(dict.fromkeys(s.section for s in slides)) == ["Overview", "Growth", "Inflation", "Labor", "Consumer and housing", "Fed and markets"]


def test_every_slide_series_is_declared():
    assert config.undeclared(CONFIG) == set()


def test_slide_ids_are_unique():
    ids = [s.id for s in CONFIG.slides]
    assert len(ids) == len(set(ids))


def test_whole_deck_builds(run):
    report = run()
    html = report.html.read_text()
    assert html.count("<section") == len(CONFIG.slides) and "data unavailable" not in html
    assert not re.search(r"\bnan\b", " ".join(re.findall(r"<h1>.*?</h1>|<dd>.*?</dd>", html)))
    assert set(report.health["status"]) == {"ok"} and report.seconds > 0


def test_unavailable_source_still_builds(run):
    down = Result(None, error="ConnectionError: down")
    html = run(SHILLER_PE=down, SP500_EARNINGS_YIELD=down).html.read_text()
    assert html.count("<section") == len(CONFIG.slides)
    assert "data unavailable" in section(html, "stocks") and "data unavailable" not in section(html, "core-pce")


def test_everything_down_still_builds(run):
    report = run(**{k: Result(None, error="ConnectionError: down") for k in CONFIG.series})
    assert report.html.read_text().count("<section") == len(CONFIG.slides)
    assert set(report.health["status"]) == {"unavailable"}


def test_one_missing_line_does_not_blank_the_chart(run):
    html = section(run(U6RATE=Result(None, error="down")).html.read_text(), "unemployment")
    assert "U-6 unavailable" in html and '"name":"U-3"' in html


def test_stale_series_is_tagged(run, everything):
    old = Result(everything["UMCSENT"].data[:"2026-05-01"], "M", TODAY)
    html = run(UMCSENT=old).html.read_text()
    assert re.search(r'class="tag">Stale: Michigan consumer sentiment', section(html, "sentiment"))
    assert "STALE" in section(html, "sentiment") and "Stale" not in section(html, "core-pce")


def test_saved_copy_is_tagged_with_its_date(run, everything):
    saved = Result(everything["UNRATE"].data, "M", date(2026, 12, 1), "ConnectionError: down", True)
    report = run(UNRATE=saved)
    assert "Saved copy from Dec 1, 2026" in section(report.html.read_text(), "unemployment")
    assert "Dec 1, 2026" in report.health.set_index("series").loc["UNRATE", "message"]


def test_problems_come_first_in_the_health_report(run):
    health = run(VIXCLS=Result(None, error="down")).health
    assert health.iloc[0]["series"] == "VIXCLS" and health.iloc[0]["status"] == "unavailable"


def test_missing_month_is_explained_on_the_chart(run, everything):
    cpi = everything["CPIAUCSL"].data.copy()
    cpi["2025-10-01"] = np.nan
    html = section(run(CPIAUCSL=Result(cpi, "M", TODAY)).html.read_text(), "cpi")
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
    fig = build.make_chart(CONFIG.slides[8].charts[0], CONFIG, everything, TODAY)[0]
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
    number = [s.id for s in CONFIG.slides].index("unemployment") + 1
    assert before in row and after in row and f'href="#{number}"' in row
    assert html.index("Unemployment rate") == min(html.index(t) for t in re.findall(r'<a href="#\d+">(.*?)</a>', html))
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


def test_appendix_has_at_most_four_charts_per_slide():
    sizes = [len(s.charts) for s in CONFIG.slides if s.section == "Appendix"]
    assert sizes and max(sizes) <= 4 and min(sizes) >= 1


def test_every_chart_has_an_image(run, tmp_path, monkeypatch):
    saved = {}
    monkeypatch.setattr(build.page, "export_images", lambda figures, out: saved.update(figures))
    html = run(images=True).html.read_text()
    buttons = re.findall(r'class="save" data-name="([^"]+)"', html)
    assert set(saved) == set(buttons) and len(buttons) == sum(len(s.charts) for s in CONFIG.slides) == len(set(buttons))


def test_failed_images_do_not_cost_the_deck_or_the_health_report(run, monkeypatch):
    def fail(figures, out):
        raise ValueError("Kaleido is missing at https://x?api_key=SECRET123fred")
    monkeypatch.setattr(build.page, "export_images", fail)
    report = run(images=True)
    assert report.html.exists() and len(report.health) and "Kaleido is missing" in report.images_error and "SECRET" not in report.images_error


def test_notebook_runs_in_the_project_environment():
    kernel = lambda name: json.loads((ROOT / name).read_text())["metadata"]["kernelspec"]["name"]
    assert kernel("chartbook_deck.ipynb") == kernel("chartbook.ipynb")
