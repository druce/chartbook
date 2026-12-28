"""The words on the summary and the title pages, written by Claude from a table of facts and checked against it."""
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import astuple, dataclass, fields
from pathlib import Path

RULES = """You write the summary pages of a chartbook on the US economy. The reader is an investor who knows the terms and has ten minutes.

You get a table of facts for each section. For each section write a headline and three to five bullets; for the section "overview" write a headline and five bullets that connect the sections.

Facts
- Every number you write must be in that section's facts, written with the same digits: 4.0%, not 4%. Do not calculate, round, add up or average. Write every quantity in digits.
- You may give a value, its date, its change over three months or a year, and its place in its own history. Quote dates and years only from the facts.
- "The lowest in data from 2015" means the data starts in 2015. Keep that meaning: never write "the lowest since 2015" or "highest since", which say it was once as low or as high.
- Say what moved and how measures relate. Give a cause only when it is arithmetic shown in the facts, such as one part's contribution to a total. Never guess at a cause, and do not hint at one by joining two moves with "as", "amid" or "after".
- Say when measures disagree. If the flag column marks something you mention as stale, unavailable, a saved copy or suspect, say so. If a section's main measure is flagged, mention that.
- No forecasts of your own, no advice, no alarm. Published estimates and projections in the facts may be reported as what they are.
- Mind the units and the period of each measure. A one-month change is not a trend, and a yearly figure is not the latest quarter.

Writing
- Lead with what changed most or matters most. The headline states the section's main development as a sentence.
- Connect measures instead of listing them. No bullet merely repeats a chart's title and its value.
- Plain words, one idea to a bullet, no jargon beyond the names of the measures. No semicolons or dashes joining sentences. Do not address the reader.
- Headline: 90 characters at most. Bullet: 170 characters at most.
- For each bullet, give the id of the slide that best shows it, from the slide column."""

SCHEMA = {"type": "object", "required": ["sections"], "additionalProperties": False, "properties": {"sections": {"type": "array", "items": {
    "type": "object", "required": ["id", "headline", "bullets"], "additionalProperties": False, "properties": {
        "id": {"type": "string"}, "headline": {"type": "string"}, "bullets": {"type": "array", "items": {
            "type": "object", "required": ["text", "slide"], "additionalProperties": False,
            "properties": {"text": {"type": "string"}, "slide": {"type": "string"}}}}}}}}}

SAVED = "current.json"
PERIODS = dict(D="days", W="weeks", M="months", Q="quarters", A="years")


@dataclass
class Commentary:
    headline: str
    bullets: list[tuple[str, str | None]]  # text, and the id of the slide that shows it
    by: str  # claude | computed
    asof: str = ""


@dataclass
class Fact:
    slide: str
    measure: str
    latest: str
    date: str
    change_3m: str
    change_1y: str
    range: str  # "higher than 82% of months since 1990"
    flag: str


# The facts

def _position(s, freq):
    s = s["1990":].dropna()
    last, before, since = s.iloc[-1], s.iloc[:-1], s.index[0].year
    if before.empty:
        return ""
    if (before < last).all():
        return f"the highest in data from {since}"
    if (before > last).all():
        return f"the lowest in data from {since}"
    return f"higher than {min(99, max(1, round((before < last).mean() * 100)))}% of {PERIODS[freq]} since {since}"


def _change(s, freq, months, show, digits, units, how):
    from .changes import number, value_before
    then = value_before(s, freq, months)
    if then is None:
        return ""
    full = abs(s.dropna().iloc[-1] / then - 1) * 100 if then else 0  # from unrounded values, as on the slides
    last, then = round(s.dropna().iloc[-1], digits), round(then, digits)
    if last == then:
        return "unchanged"
    way = "up" if last > then else "down"
    if how == "level" and "percent" not in units and s.min() > 0:  # prices and amounts
        return f"{way} {full:.1f}% from {show(then)}"
    size = f"{number(abs(last - then), f',.{digits}f')} points" if "percent" in units else show(abs(last - then))
    return f"{way} {size} from {show(then)}"


def _return_facts(slide, cfg, results, today):
    """Fund returns: a row for each fund in a table, and one for each ranking."""
    from . import build, returns
    found, percent = [], lambda v: f"{returns.show(v)}%"
    flag = lambda ids: "; ".join(text for _, text in build._problems(ids, cfg, results, today))
    for rows in slide.groups.values():
        for name, id in rows.items():
            measure, s = f"{name}, {cfg.series[id].params['ticker']} (fund return with dividends)", results[id].data
            if s is None:
                found.append(Fact(slide.id, measure, "", "", "", "", "", "unavailable"))
                continue
            last = s.dropna().index[-1]
            values = [f"{returns.label(span, last, today)} {percent(v)}{' a year' if span == '5y' else ''}" for span in returns.TABLE if (v := returns.total(s, span)) is not None]
            found.append(Fact(slide.id, measure, ", ".join(values), build._day(s, "D"), "", "", "", flag([id])))
    for chart in slide.charts:
        if chart.custom == "ranked_returns":
            _, lines, day = build._ranked_returns(chart, cfg, results, today)
            order = sorted(((returns.total(s, chart.span), name) for name, (s, *_) in lines.items()), reverse=True)
            if order:
                period = returns.label(chart.span, max(s.index[-1] for s, *_ in lines.values()), today)
                found.append(Fact(slide.id, f"Ranking of returns with dividends, {period}", ", ".join(f"{name} {percent(v)}" for v, name in order), day, "", "", "",
                                  flag([v.series for name, v in chart.lines.items() if name in lines])))
    return found


def facts(section_id, cfg, results, today):
    """What Claude may say about a section: one row for each line on its slides."""
    from . import build, changes, config  # here because build imports this module
    slides = [s for s in cfg.slides if s.section == section_id and (s.charts or s.groups)]
    if section_id == config.OVERVIEW:
        slides += [next(s for s in cfg.slides if s.section == x.id) for x in cfg.sections]
    found = []
    for slide in slides:
        found += _return_facts(slide, cfg, results, today)
        rows = [(c, name, v) for c in slide.charts if not c.custom for name, v in config.chart_lines(c).items()]
        rows += [(None, name, v) for name, v in slide.facts.items()]
        for chart, name, v in rows:
            fmt, units = v.fmt or (chart.fmt if chart else ",.1f"), chart.units if chart else v.units
            title = f"{chart.title}: {name}" if chart and len(config.chart_lines(chart)) > 1 else chart.title if chart else cfg.series[v.series].title
            measure = f"{title} ({'; '.join(filter(None, [units, chart and chart.note]))})"
            line = build.make_line(v, results)
            if line is None:
                if not v.after or results[v.series].data is None:
                    found.append(Fact(slide.id, measure, "", "", "", "", "", "unavailable"))
                continue
            s, freq, _ = line
            unit, digits = build._unit(units, spell_out=True), int(fmt[-2])
            show = lambda value, fmt=fmt, unit=unit: changes.number(value, fmt) + build.spelled(unit, fmt)
            flag = "; ".join(text for _, text in build._problems(v.drawn_from(), cfg, results, today))
            change = lambda months: _change(s, freq, months, show, digits, units, v.how)
            # projections for later years are not a history, so they have no change or record
            history = ("", "", "") if v.how == "year_end" else (change(3), change(12), _position(s, freq))
            found.append(Fact(slide.id, measure, show(s.dropna().iloc[-1]), build._day(s, freq), *history, flag))
    return list({(f.slide, f.measure): f for f in found}.values())


# Are the numbers in the text in the facts?

NUMBER = re.compile(r"(?P<word>[A-Za-z&][\w&]*-?)?(?P<sign>(?<![\d.])[\u2212-])?(?P<digits>\d[\d,]*(?:\.\d+)?)(?P<percent>%| percent\b)?(?:,? (?P<size>thousand|million|billion|trillion)\b)?")


@dataclass(frozen=True)
class Number:
    digits: str
    negative: bool
    percent: bool
    size: str | None
    label: str | None  # Q3, U-6, M2
    text: str


def _numbers(text):
    for m in NUMBER.finditer(text):
        digits = m["digits"].rstrip(",")
        label = f"{m['word']}{digits}" if m["word"] else None
        percent = bool(m["percent"])
        shown = label or f"{m['sign'] or ''}{digits}{'%' if percent else ''}{' ' + m['size'] if m['size'] else ''}"
        yield Number(digits, bool(m["sign"]), percent, m["size"], label, shown)


def unsupported(text, facts):
    """Numbers in the text that no fact contains, with their units and minus signs."""
    names, values = set(), set()
    for f in facts:
        names |= {n.label or n.digits for t in (f.measure, f.date) for n in _numbers(t)}
        names |= {n.digits for n in _numbers(f.range) if not n.percent}
        values |= {n for t in (f.latest, f.change_3m, f.change_1y, f.range) for n in _numbers(t)}

    def ok(n):
        if n.label:
            return n.label in names
        if n.digits in names and not (n.percent or n.size or n.negative):
            return True
        return any(v.digits == n.digits and (v.percent or not n.percent) and (v.size == n.size or not n.size) and (v.negative or not n.negative) for v in values)

    return list(dict.fromkeys(n.text for n in _numbers(text) if not ok(n)))


# Asking

def ask(prompt, schema, timeout=300):
    """Claude's answer as data. The only function that starts a process: no tools, no files, no keys."""
    home = os.environ.get("HOME", str(Path.home()))
    env = dict(HOME=home, PATH=os.pathsep.join([os.environ.get("PATH", os.defpath), f"{home}/.local/bin", "/opt/homebrew/bin"]), USER=os.environ.get("USER", ""))
    command = [shutil.which("claude", path=env["PATH"]) or "claude", "-p", "--tools", "", "--restricted", "--strict-mcp-config", "--no-session-persistence",
               "--model", "opus", "--output-format", "json", "--json-schema", json.dumps(schema), "--system-prompt", RULES]
    with tempfile.TemporaryDirectory() as empty:
        try:
            done = subprocess.run(command, input=prompt, capture_output=True, text=True, timeout=timeout, cwd=empty, env=env)
        except FileNotFoundError:
            raise RuntimeError("Claude Code is not installed, or its folder is not on the path") from None
        except subprocess.TimeoutExpired:
            raise RuntimeError(f"Claude did not answer within {timeout} seconds") from None
    try:
        reply = json.loads(done.stdout)
    except ValueError:
        reply = None
    if done.returncode or (isinstance(reply, dict) and reply.get("is_error")):
        why = (reply.get("result") if isinstance(reply, dict) else None) or done.stderr.strip() or f"exit code {done.returncode}"
        raise RuntimeError(f"Claude could not write the text: {str(why)[:200]}")
    answer = reply.get("structured_output") if isinstance(reply, dict) else None
    if not isinstance(answer, dict):
        raise RuntimeError("Claude's answer could not be read")
    return answer


def _table(id, rows):
    clean = lambda v: re.sub(r"\s+", " ", v)
    return "\n".join([f"## {id}", " | ".join(f.name for f in fields(Fact)), *(" | ".join(map(clean, astuple(f))) for f in rows)])


def _prompt(sections, faults=None):
    parts = [_table(id, rows) for id, rows in sections.items()]
    if faults:
        parts.append("These sections were written before and refused. Write them again, using only numbers from the facts.\n"
                     + "\n".join(f"- {id}: {why}" for id, why in faults.items()))
    return "\n\n".join([*parts, f"Write these sections: {', '.join(sections)}."])


def _read(answer, sections):
    """(text by section, what is wrong by section)"""
    good, faults = {}, {}
    items = answer.get("sections")
    by_id = {x["id"]: x for x in items if isinstance(x, dict) and "id" in x} if isinstance(items, list) else {}
    for id, rows in sections.items():
        try:
            item = by_id[id]
            slides = {f.slide for f in rows}
            text = Commentary(str(item["headline"]).strip(), [(str(b["text"]).strip(), b["slide"] if b.get("slide") in slides else None) for b in item["bullets"]], "claude")
        except (KeyError, TypeError, AttributeError):
            faults[id] = "missing or incomplete"
            continue
        wrong = unsupported("\n".join([text.headline, *(t for t, _ in text.bullets)]), rows)
        if wrong:
            faults[id] = f"numbers that are not in the facts: {', '.join(wrong)}"
        elif not text.headline or not text.bullets:
            faults[id] = "missing or incomplete"
        else:
            good[id] = text
    return good, faults


# Saving

def _mark(sections):
    return hashlib.sha256((RULES + json.dumps({id: [astuple(f) for f in rows] for id, rows in sections.items()})).encode()).hexdigest()


def _summary(faults):
    return "; ".join(f"{id}: {why}" for id, why in faults.items()) or None


def saved(sections, folder):
    """(text, error) written earlier for exactly these facts, or None. The file may have been edited by hand."""
    path = Path(folder) / SAVED
    if not path.exists():
        return None
    try:
        kept = json.loads(path.read_text())
        if kept["facts"] != _mark(sections):
            return None
        return {id: Commentary(t["headline"], [(b["text"], b["slide"]) for b in t["bullets"]], "claude") for id, t in kept["sections"].items()}, _summary(kept["refused"])
    except (ValueError, KeyError, TypeError, AttributeError):
        return {}, f"data/commentary/{SAVED} cannot be read. Correct the last edit, or delete the file to have the text written again"


def write(sections, folder, rewrite=False):
    """Text by section id, and an error for the health report. Sections left out were not written or were refused."""
    if not rewrite and (kept := saved(sections, folder)):
        return kept
    try:
        good, faults = _read(ask(_prompt(sections), SCHEMA), sections)
    except RuntimeError as e:
        return {}, str(e)
    if faults:
        again = {id: sections[id] for id in faults}
        try:
            better, faults = _read(ask(_prompt(again, faults), SCHEMA), again)
            good |= better
        except RuntimeError as e:
            return good, f"{e}. Not written: {', '.join(again)}"  # not saved, so the next run asks again
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    text = {id: dict(headline=t.headline, bullets=[dict(text=a, slide=b) for a, b in t.bullets]) for id, t in good.items()}
    part = folder / f"{SAVED}.part"
    part.write_text(json.dumps(dict(sections=text, refused=faults, facts=_mark(sections)), indent=2, ensure_ascii=False))
    part.replace(folder / SAVED)
    return good, _summary(faults)
