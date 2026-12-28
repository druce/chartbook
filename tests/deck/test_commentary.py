import json
import subprocess
from datetime import date

import numpy as np
import pandas as pd
import pytest

from chartbook_deck import build, commentary
from chartbook_deck.commentary import Fact, facts, unsupported, write
from chartbook_deck.sources import Result
from test_build import CONFIG, KEYS, TODAY, everything, run, section  # noqa: F401  (fixtures)

real_ask = commentary.ask


def fact(**k):
    return Fact(**{**dict(slide="unemployment", measure="Unemployment rate, percent", latest="4.0%", date="Nov 2026", change_3m="down 0.1 points from 4.1%",
                          change_1y="down 0.5 points from 4.5%", range="higher than 27% of months since 1990", flag=""), **k})


PAYROLLS = fact(slide="payrolls", measure="Payroll change, one-month change", latest="\u22126,000", change_3m="", change_1y="", range="")
YIELD = fact(slide="long-rates", measure="10-year Treasury yield, percent", latest="5.02%", date="Dec 22, 2026", change_3m="", change_1y="", range="")
MONEY = fact(slide="m2", measure="Fed assets; M2 and U-6 (S&P 500)", latest="6.75 trillion", date="Q3 2026", change_3m="", change_1y="", range="")


@pytest.mark.parametrize("text,bad", [
    ("Payrolls fell by 6,000", []), ("Payrolls: \u22126,000", []), ("Unemployment is 4.0%", []), ("Unemployment is 4.0 percent", []),
    ("Unemployment is 4%", ["4%"]), ("about 50,000 jobs", ["50,000"]), ("The 10-year yield is 5.02%", []), ("a 10% rise", ["10%"]),
    ("the three-month average", []), ("In Nov 2026, or Q3 2026", []), ("in 2019", ["2019"]), ("since 1990", []), ("Q4 2026", ["Q4"]),
    ("$6.75 trillion", []), ("$6.75 billion", ["6.75 billion"]), ("M2, U-6 and the S&P 500", []), ("\u22124.0%", ["\u22124.0%"]),
    ("down 0.5 points, a 0.1-point move", []), ("a range of 4.0-4.5%", []), ("higher than 27% of months", [])])
def test_numbers_must_be_in_the_facts(text, bad):
    assert unsupported(text, [fact(), PAYROLLS, YIELD, MONEY]) == bad


FACTS = {"labor": [fact(), PAYROLLS], "fed": [YIELD]}


def text(id, *bullets, headline="Hiring is weak"):
    return dict(id=id, headline=headline, bullets=[dict(text=t, slide=s) for t, s in bullets])


GOOD = [text("labor", ("Unemployment is 4.0%", "unemployment")), text("fed", ("The 10-year yield is 5.02%", "long-rates"), headline="Yields are high")]


@pytest.fixture
def ask(monkeypatch):
    """Claude's answers, in order; the prompts it was sent."""
    class Ask:
        prompts, answers = [], []

        def __call__(self, prompt, schema, timeout=300):
            self.prompts.append(prompt)
            answer = self.answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return dict(sections=answer)
    stub = Ask()
    stub.prompts, stub.answers = [], []
    monkeypatch.setattr(commentary, "ask", stub)
    return stub


def test_text_is_returned_by_section(ask, tmp_path):
    ask.answers = [GOOD]
    got, error = write(FACTS, tmp_path)
    assert error is None and got["labor"].by == "claude" and got["fed"].headline == "Yields are high"
    assert got["labor"].bullets == [("Unemployment is 4.0%", "unemployment")]


def test_a_wrong_number_is_sent_back_once(ask, tmp_path):
    ask.answers = [[text("labor", ("Unemployment is 3.9%", None)), GOOD[1]], [GOOD[0]]]
    got, error = write(FACTS, tmp_path)
    assert error is None and set(got) == {"labor", "fed"} and len(ask.prompts) == 2
    assert "3.9%" in ask.prompts[1] and "10-year" not in ask.prompts[1]  # only the failed section is asked for


def test_a_second_wrong_number_costs_only_that_section(ask, tmp_path):
    wrong = text("labor", ("Unemployment is 3.9%", None))
    ask.answers = [[wrong, GOOD[1]], [wrong]]
    got, error = write(FACTS, tmp_path)
    assert set(got) == {"fed"} and "labor" in error and "3.9%" in error and len(ask.prompts) == 2
    got, error = write(FACTS, tmp_path)  # not asked again until the facts change, and still reported
    assert set(got) == {"fed"} and "labor" in error and len(ask.prompts) == 2


def test_a_wrong_headline_or_missing_section_is_sent_back(ask, tmp_path):
    ask.answers = [[text("labor", ("Fine", None), headline="Up 99%")], GOOD]
    assert set(write(FACTS, tmp_path)[0]) == {"labor", "fed"} and len(ask.prompts) == 2


def test_a_failed_second_call_keeps_the_good_sections(ask, tmp_path):
    ask.answers = [[GOOD[1]], RuntimeError("usage limit")]
    got, error = write(FACTS, tmp_path)
    assert set(got) == {"fed"} and "usage limit" in error


def test_an_unknown_link_is_dropped_but_not_its_bullet(ask, tmp_path):
    ask.answers = [[text("labor", ("Unemployment is 4.0%", "no-such-slide"), ("Payrolls fell", "long-rates")), GOOD[1]]]
    assert write(FACTS, tmp_path)[0]["labor"].bullets == [("Unemployment is 4.0%", None), ("Payrolls fell", None)]


def test_claude_is_asked_only_when_the_facts_change(ask, tmp_path):
    ask.answers = [GOOD, GOOD, GOOD]
    write(FACTS, tmp_path)
    write(FACTS, tmp_path)
    assert len(ask.prompts) == 1
    write({**FACTS, "labor": [fact(change_3m="unchanged"), PAYROLLS]}, tmp_path)
    assert len(ask.prompts) == 2
    write({**FACTS, "labor": [fact(change_3m="unchanged"), PAYROLLS]}, tmp_path, rewrite=True)
    assert len(ask.prompts) == 3


def test_edited_text_is_shown_while_the_facts_are_unchanged(ask, tmp_path):
    ask.answers = [GOOD, GOOD]
    write(FACTS, tmp_path)
    path = tmp_path / "current.json"
    path.write_text(path.read_text().replace("Hiring is weak", "My own words, 42"))
    assert write(FACTS, tmp_path)[0]["labor"].headline == "My own words, 42"
    assert write({**FACTS, "labor": [fact(latest="4.0%", date="Dec 2026"), PAYROLLS]}, tmp_path)[0]["labor"].headline == "Hiring is weak"


def test_a_damaged_saved_file_is_reported_not_overwritten(ask, tmp_path):
    (tmp_path / "current.json").write_text('{"half an edit')
    got, error = write(FACTS, tmp_path)
    assert got == {} and "current.json" in error and ask.prompts == []
    assert (tmp_path / "current.json").read_text() == '{"half an edit'


def test_old_text_is_not_shown_when_claude_fails(ask, tmp_path):
    ask.answers = [GOOD, RuntimeError("not logged in")]
    write(FACTS, tmp_path)
    got, error = write({**FACTS, "fed": [fact(slide="long-rates")]}, tmp_path)
    assert got == {} and "not logged in" in error


# starting Claude

def finished(monkeypatch, stdout="", code=0, stderr="", raises=None):
    seen = {}

    def fake(command, **k):
        seen.update(k, command=command, files=list(__import__("pathlib").Path(k["cwd"]).iterdir()))
        if raises:
            raise raises
        return subprocess.CompletedProcess(command, code, stdout, stderr)
    monkeypatch.setattr(commentary.subprocess, "run", fake)
    return seen


def test_claude_gets_the_prompt_and_nothing_else(monkeypatch):
    monkeypatch.setenv("FRED_API_KEY", "SECRET")
    seen = finished(monkeypatch, json.dumps(dict(is_error=False, structured_output=dict(sections=[]))))
    assert real_ask("the facts", {"type": "object"}) == dict(sections=[])
    assert set(seen["env"]) == {"HOME", "PATH", "USER"} and seen["input"] == "the facts" and seen["files"] == []
    command = seen["command"]
    assert command[command.index("--tools") + 1] == "" and {"-p", "--restricted", "--strict-mcp-config", "--no-session-persistence"} <= set(command)
    assert seen["timeout"] == 300


@pytest.mark.parametrize("result,words", [
    (dict(raises=FileNotFoundError("claude")), "not installed"), (dict(raises=subprocess.TimeoutExpired("claude", 300)), "300 seconds"),
    (dict(code=1, stderr="boom"), "boom"), (dict(stdout="not json"), "could not be read"),
    (dict(stdout=json.dumps(dict(is_error=True, result="Please run /login"))), "/login"),
    (dict(code=1, stdout=json.dumps(dict(is_error=True, result="usage limit reached"))), "usage limit"),
    (dict(stdout=json.dumps(dict(is_error=False, result="hello"))), "could not be read")])
def test_every_way_claude_can_fail_is_explained(monkeypatch, result, words):
    finished(monkeypatch, **result)
    with pytest.raises(RuntimeError, match=words):
        real_ask("x", {})


# facts

def test_facts_read_as_on_the_slides(everything):
    index = pd.date_range("1990-01-01", "2026-11-01", freq="MS")
    rate = pd.Series(np.linspace(8, 5, len(index)), index=index)
    rate["2026-08-01"], rate["2025-11-01"], rate["2026-11-01"] = 4.1, 4.5, 4.0
    got = facts("labor", CONFIG, {**everything, "UNRATE": Result(rate, "M", TODAY)}, TODAY)
    one = next(f for f in got if f.slide == "unemployment" and "U-3" in f.measure)
    assert (one.latest, one.date, one.change_3m, one.change_1y) == ("4.0%", "Nov 2026", "down 0.1 points from 4.1%", "down 0.5 points from 4.5%")
    assert one.range == "the lowest in data from 1990" and one.flag == ""
    assert {f.slide for f in got} == {s.id for s in CONFIG.slides if s.section == "labor"}


def test_position_in_history(everything):
    index = pd.date_range("2000-01-01", periods=101, freq="MS")
    s = pd.Series([*range(100), 81.5], index=index, dtype=float)
    got = facts("labor", CONFIG, {**everything, "UNRATE": Result(s, "M", TODAY)}, TODAY)
    assert next(f for f in got if "U-3" in f.measure).range == "higher than 82% of months since 2000"


def test_amounts_change_in_percent_and_thousands_are_spelled_out(everything):
    pay = pd.Series(100.0, index=pd.date_range("1990-01-01", "2026-11-01", freq="MS")).cumsum() + 100000
    pay.iloc[-1] -= 106
    got = facts("overview", CONFIG, {**everything, "PAYEMS": Result(pay, "M", TODAY)}, TODAY)
    assert next(f for f in got if f.slide == "indicators" and "Payroll" in f.measure).latest == "\u22126,000"
    stocks = next(f for f in got if f.slide == "indicators" and "S&P 500" in f.measure)
    assert "%" in stocks.change_1y and "points" not in stocks.change_1y


def test_summary_facts_cover_every_section(everything):
    leads = {next(s.id for s in CONFIG.slides if s.section == x.id) for x in CONFIG.sections}
    assert leads | {"indicators", "recession-watch"} == {f.slide for f in facts("overview", CONFIG, everything, TODAY)}


def test_problems_are_flagged_and_explained_to_claude(everything, ask, tmp_path):
    old = Result(everything["UNRATE"].data[:"2026-04-01"], "M", TODAY)
    got = facts("labor", CONFIG, {**everything, "UNRATE": old, "JTSJOL": Result(None, error="https://x?api_key=SECRET123fred")}, TODAY)
    assert "Stale" in next(f for f in got if "U-3" in f.measure).flag
    gone = next(f for f in got if "Openings" in f.measure)
    assert gone.latest == "" and gone.flag == "unavailable"
    ask.answers = [RuntimeError("stop")]
    write({"labor": got}, tmp_path)
    assert "Stale" in ask.prompts[0] and "stale" in commentary.RULES.lower()


def test_prompt_holds_nothing_about_the_owner(everything, ask, tmp_path, monkeypatch):
    import getpass
    from pathlib import Path
    ask.answers = [RuntimeError("stop")]
    write({s.id: facts(s.id, CONFIG, everything, TODAY) for s in CONFIG.sections}, tmp_path)
    prompt = ask.prompts[0] + commentary.RULES
    assert not any(x in prompt for x in (*KEYS.values(), str(Path.home()), getpass.getuser(), "@", str(tmp_path)))


# in the deck

def test_claudes_text_is_on_the_title_page_and_escaped(run, ask):
    class Echo:
        def __call__(self, prompt, schema, timeout=300):
            ids = [s.id for s in CONFIG.sections] + ["overview"]
            return dict(sections=[text(i, ("<b>Plain</b> words", None), headline=f"About {i}") for i in ids])
    commentary.ask = Echo()  # undone by the ask fixture
    report = run(write=True)
    html = report.html.read_text()
    page = section(html, "section-labor")
    assert "About labor" in page and "&lt;b&gt;Plain" in page and "Written by Claude from data to Dec 26, 2026" in page
    assert "About overview" in section(html, "indicators") and "commentary" not in set(report.health["series"])


def test_deck_builds_without_claude_and_says_why(run, ask):
    ask.answers = [RuntimeError("Claude Code is not installed")]
    report = run(write=True)
    assert "Computed from the data" in section(report.html.read_text(), "section-labor")
    row = report.health.set_index("series").loc["commentary"]
    assert "not installed" in row["message"] and report.health.iloc[0]["series"] == "commentary"


def test_a_build_without_writing_never_asks(run, ask):
    report = run(write=False)
    assert ask.prompts == [] and "Computed from the data" in section(report.html.read_text(), "section-labor")


def test_figures_without_a_chart_carry_their_units(everything):
    pay = everything["PAYEMS"].data.copy()
    pay.iloc[-1] = pay.iloc[-2] - 6
    got = facts("labor", CONFIG, {**everything, "PAYEMS": Result(pay, "M", TODAY)}, TODAY)
    total = next(f for f in got if f.measure.startswith("Payrolls"))
    assert total.latest == "\u22126,000" and "one-month change" in total.measure


def test_a_figure_without_units_is_refused(tmp_path):
    from chartbook_deck import config
    path = tmp_path / "deck.yaml"
    path.write_text("series: {}\nsections: []\nslides: [{id: a, section: overview, title: t, takeaway: x, facts: {All: {series: P}}}]")
    with pytest.raises(ValueError, match="a: .*All.*units"):
        config.load(path)


def test_percent_changes_agree_with_the_slides(everything):
    days = pd.date_range("2024-01-01", "2026-11-01", freq="MS")
    starts = pd.Series(930.0, index=days)
    starts.iloc[-1] = 786.4  # 0.79 against 0.93 million would give 15.1%
    results = {**everything, "HOUST1F": Result(starts, "M", TODAY)}
    fact = next(f for f in commentary.facts("housing", CONFIG, results, TODAY) if "Single-family" in f.measure)
    slide = build.make_slide(next(s for s in CONFIG.slides if s.id == "construction"), CONFIG, results, TODAY)
    assert "down 15.4%" in slide.takeaway and fact.change_1y.startswith("down 15.4% from")


def test_a_record_is_not_dated_to_where_the_data_starts():
    s = pd.Series(range(40, 0, -1), index=pd.date_range("2015-12-01", periods=40, freq="MS"), dtype=float)
    assert commentary._position(s, "M") == "the lowest in data from 2015" and "highest since" in commentary.RULES


def test_claudes_text_does_not_stand_in_for_a_missing_main_series(run, monkeypatch):
    def answer(prompt, schema, timeout=300):
        return dict(sections=[text(i, ("Plain words", None), headline=f"About {i}") for i in [s.id for s in CONFIG.sections] + ["overview"]])
    monkeypatch.setattr(commentary, "ask", answer)
    html = run(write=True, USPRIV=Result(None, error="down")).html.read_text()
    page = section(html, "section-labor")
    assert "About labor" not in page and "Payroll change: data unavailable" in page and "Computed from the data" in page
    assert "About prices" in section(html, "section-prices")


def test_projections_for_later_years_are_not_a_change_over_time(everything):
    dots = pd.Series([4.1, 4.6, 4.1, 3.6], index=pd.date_range("2026-01-01", periods=4, freq="YS"))
    got = facts("fed", CONFIG, {**everything, "FEDTARMD": Result(dots, "A", TODAY)}, TODAY)
    one = next(f for f in got if "projection" in f.measure.split(" (")[0])
    assert (one.latest, one.date) == ("3.60%", "2029") and (one.change_3m, one.change_1y, one.range) == ("", "", "")
