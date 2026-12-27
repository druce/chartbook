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
