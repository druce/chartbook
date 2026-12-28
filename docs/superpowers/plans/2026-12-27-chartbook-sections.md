# Chartbook in 12 Sections Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn the chart deck into an opening, a contents page and 12 sections, each opening with a page written by Claude, with about 85 added charts.

**Architecture:** `deck.yaml` gains a list of sections; the build generates a title page for each and the contents page. A new `commentary.py` turns the data into a facts table, has the local `claude` command write from it, and checks every number before use. New data goes through the existing cache and downloaders.

**Tech Stack:** Python 3.12, pandas 3, Plotly 6.9, Jinja2, PyYAML, yfinance, pytest, Claude Code CLI. No new packages.

**Spec:** `docs/superpowers/specs/2026-12-27-chartbook-sections-design.md`. Chart lists and series IDs are there and are not repeated here.

## Global Constraints

- `chartbook.ipynb` and `indicators.yaml` are never modified. `.gitignore` holds the owner's uncommitted edits: never stage it. Nothing is pushed.
- The first series is `#257de0` on every chart. Others follow `charts.CATEGORICAL` in order.
- Data under 24 hours old is not downloaded again unless `force=True`. Building and testing reuse the owner's cache; never force a full download.
- FRED: one request every 0.6 seconds; stop at the first 403.
- API keys never appear in HTML, images, logs, exceptions, snapshots, facts or prompts.
- Never fill in a missing value. October 2025 stays a gap.
- Claude gets the facts table and nothing else: no tools, files, web, keys or owner details.
- Every number in Claude's text matches a fact of that section. No causes, forecasts or advice.
- No existing chart is lost. Unit tests use no network and never call Claude.

## Review Focus

1. Claude is missing, logged out, slow or out of allowance: the deck builds with computed sentences and the health report says why. (Task 3)
2. Claude returns a number that is not in the facts, an unknown slide link, or markup: the text is refused or escaped, never shown as fact. (Task 3)
3. A section's main series is stale or missing: the title page says so, and no other series takes its place. (Tasks 2, 3)
4. An ETF pays a dividend, or the year has just begun: adjusted history is not reported as a revision, and "year to date" in the first days of January is measured from the last December close. (Task 4)
5. An FMP survey is renamed or missing for some months: a gap or a failure, never a value from a similarly named event. (Task 6)

## Files

| File | Change |
|---|---|
| `chartbook_deck/commentary.py` | New: facts, prompt, call, number check, saved text |
| `chartbook_deck/returns.py` | New: ETF returns and relative performance |
| `chartbook_deck/config.py` | `SectionSpec`; new `LineSpec` fields |
| `chartbook_deck/build.py` | Title pages, contents, ranked bars, new line arithmetic |
| `chartbook_deck/charts.py` | One color order; `ranked` kind |
| `chartbook_deck/page.py`, `template.html.j2` | Contents, title page and returns-table layouts; navigation for 12 sections |
| `chartbook_deck/sources.py` | Shared FMP calendar; dividend-adjusted closes |
| `chartbook_deck/changes.py` | Leave adjusted prices out of revisions |
| `deck.yaml`, `chartbook_deck.ipynb`, `README.md` | Content, `REWRITE` flag, instructions |

---

### Task 1: One color order

**Files:** Modify `charts.py`, `page.py`, `build.py`, `template.html.j2`; test `test_charts.py`, `test_page.py`

**Interfaces:** Produces `colors_for(names: list[str]) -> list[str]`; `charts.build(title, panel, source, asof, recessions=None, tag=None, note=None)`. The `accent` parameter and `page.ACCENTS` are gone. `charts.BLUE = CATEGORICAL[0]`.

- [ ] **Step 1: Failing tests**
  - `colors_for(["a"]) == ["#257de0"]`; `colors_for(["a", "b"]) == ["#257de0", "#f47230"]`; eight names give `CATEGORICAL`; nine raise `ValueError`.
  - `test_first_series_is_blue_on_every_chart`: build every slide of `deck.yaml` from synthetic data; the first line or bar trace of each figure is `#257de0`.
  - The page's CSS defines `--accent:#257de0` once and no section sets another.
- [ ] **Step 2:** Run `python -m pytest -q tests/deck/test_charts.py tests/deck/test_page.py`. Expected: the new tests fail.
- [ ] **Step 3:** Implement. Remove `accent` from every caller.
- [ ] **Step 4:** Run the whole suite. Expected: pass. View slides 1, 5, 10, 16 and 27 at 1280x720.
- [ ] **Step 5:** Commit `feat: the first series is the same blue on every chart`.

### Task 2: Sections, title pages and contents

**Files:** Modify `config.py`, `build.py`, `page.py`, `template.html.j2`; test `test_build.py`, `test_page.py`

**Interfaces:**
- `deck.yaml`: `sections: [{id, name, short, about, charts: [slide-id/1, ...]}]`. `short` is the navigation label, at most 12 characters. `about` is the one line on the contents page. `charts` names exactly three charts to repeat on the title page. A slide's `section` is a section id or `overview`.
- `config.SectionSpec(id, name, short, about, charts)`; `Config.sections: list[SectionSpec]`.
- `page.Slide` gains `kind: str = "charts"` (`charts | changes | contents | title | returns`), `text: Commentary | None`, `links: list[tuple[str, str]]` (title, slide id).
- `commentary.Commentary(headline: str, bullets: list[tuple[str, str | None]], by: str, asof: str)`; `by` is `claude` or `computed`. Defined here, filled by Task 3.
- `build.computed_commentary(section, slides) -> Commentary`: the section's first slide takeaway as headline, the next four takeaways as bullets linked to their slides, leaving out any that end in "data unavailable".

- [ ] **Step 1: Failing tests**
  - Loading rejects a slide with an unknown section, a section without slides, and a title-page chart that does not exist, each naming the culprit.
  - Every section's first slide has `kind == "title"`, three figures, and links to all of its other slides.
  - The contents page lists every section in order, and each link opens that section's title page.
  - With a section's main series down, its title page names the missing series in the tag, and the headline contains no value of another series.
  - Links are by slide id, so inserting a slide does not break them.
- [ ] **Step 2:** Run them. Expected: fail.
- [ ] **Step 3:** Implement. Title page: text on the left at 45% width, three charts stacked on the right, links along the bottom. Slide 1 uses the same layout with its six charts. Images are exported once, from the chart's own slide.
- [ ] **Step 4:** Run the suite. Expected: pass. At 1280x720 and 1920x1080 the navigation fits on one row and nothing overlaps.
- [ ] **Step 5:** Commit `feat: sections with title pages and a contents page`.

### Task 3: Commentary written by Claude

**Files:** Create `commentary.py`, `tests/deck/test_commentary.py`; modify `build.py`, `chartbook_deck.ipynb`

**Interfaces:**
- `Fact(slide: str, measure: str, latest: str, date: str, change_3m: str, change_1y: str, range: str, flag: str)`. All text, formatted as on the slides. `range` reads like "higher than 82% of months since 1990".
- `facts(section_id, cfg, results, today) -> list[Fact]`
- `unsupported(text: str, facts: list[Fact]) -> list[str]`: numbers in the text that no fact contains.
- `ask(prompt: str, schema: dict, timeout=180) -> dict`: the only function that starts a process.
- `write(sections: dict[str, list[Fact]], folder: Path, rewrite=False) -> tuple[dict[str, Commentary], str | None]`: text by section id, plus `overview`; and an error for the health report.
- `build.run(root, today=None, images=True, force=False, rewrite=False, write=True)`. `write=False` uses saved or computed text and never calls Claude.

- [ ] **Step 1: Failing tests** (`ask` is replaced by a stub)
  - `unsupported`: "fell by 6,000" is supported by "−6,000"; "4.0%" by "4.0%"; "4%" and "about 50,000" are not. Numbers in measure names ("10-year"), years and dates in the facts are allowed. "three-month" in words is ignored.
  - A section with an unsupported number is asked for once more, with the offending numbers named; a second failure gives `by == "computed"` for that section only.
  - An unknown slide id in a bullet drops the link, not the bullet. `<b>` in the text is shown as text.
  - Unchanged facts: no call. Changed facts: one call. `rewrite=True`: a call. Text edited in the saved file is shown while the facts are unchanged.
  - Command not found, non-zero exit, timeout, `is_error`, or invalid JSON: every section is computed, the error reaches `Report.health` as a row named `commentary`, and saved text with old facts is not shown as current.
  - The prompt contains no key, home folder, user name or email. The process environment holds only `HOME`, `PATH` and `USER`.
  - A stale series' fact carries the flag, and the prompt tells Claude to mention it.
- [ ] **Step 2:** Run them. Expected: fail.
- [ ] **Step 3:** Implement. Command, checked on 2026-12-27:
  `claude -p --tools "" --restricted --strict-mcp-config --no-session-persistence --model opus --output-format json --json-schema <schema> --system-prompt <rules>`, prompt on standard input, run in a new empty folder; the text is in `structured_output`. One call covers all sections and the overview; a retry covers only failed sections. Saved as `data/commentary/current.json` with a hash of the facts and rules.
  The rules are the spec's four, and: lead with what changed most or matters most; connect measures instead of listing them; no bullet merely restates a chart title and its value; headline at most 90 characters, bullets at most 170.
- [ ] **Step 4:** Run the suite. Expected: pass. Then one real call on the labor facts; compare each statement with its chart.
- [ ] **Step 5:** Commit `feat: title pages written by Claude from the deck's data, with every number checked`.

### Task 4: ETF returns

**Files:** Create `returns.py`, `tests/deck/test_returns.py`; modify `sources.py`, `charts.py`, `changes.py`, `build.py`, `deck.yaml`

**Interfaces:**
- Series option `adjusted: true` for `yahoo`: closes that include dividends.
- `returns.total(s: pd.Series, span: str) -> float | None`; `span` is `1m`, `ytd`, `1y` or `5y` (per year). None when history is too short.
- `returns.relative(s, benchmark) -> pd.Series`: ratio, 100 at the first shared date.
- `Panel.kind == "ranked"`: horizontal bars in one blue, sorted, each labeled with its value.
- Slide kind `returns`: groups of (name, ticker, four returns).

- [ ] **Step 1: Failing tests**
  - 100 to 110 over a year gives `1y == 10.0`; 100 to 161.051 over five years gives `5y == 10.0` a year; two years of history gives `5y is None`, shown as a dash.
  - On January 2 with no trading yet, `ytd` is measured from the last close of the year before last to the latest close, and its label names the year it covers. From the first trading day on, it is measured from the last December close.
  - `relative` starts at 100 on the later start date of the two.
  - Rescaled history of an `adjusted` series yields no entry in `changes.revisions` and no dollar price on slide 2.
  - Ranked bars are in descending order, and negative values keep their labels inside the plot.
- [ ] **Step 2:** Run them. Expected: fail.
- [ ] **Step 3:** Implement. Yahoo requests run two at a time. Tickers and groups are in the spec, section 11.
- [ ] **Step 4:** Run the suite. Expected: pass. Compare three 1-year returns with the fund companies' published figures.
- [ ] **Step 5:** Commit `feat: stock, sector, bond and gold ETF returns`.

### Task 5: Sample for the owner

- [ ] **Step 1:** With today's cached data, build the contents page, the Labor title page with Claude's text, the ETF returns table and the sector bars. Sections not yet filled show only the slides they already have.
- [ ] **Step 2:** View each at 1280x720 and 1920x1080. Fix what overlaps or reads badly.
- [ ] **Step 3: STOP.** Show the owner the pages and ask what to change.

### Task 6: New data

**Files:** Modify `sources.py`, `config.py`, `build.py`, `transforms.py`, `deck.yaml`; test `test_sources.py`, `test_transforms.py`, `test_build.py`

**Interfaces:**
- `LineSpec.over: str | None`: 100 times this series divided by another, for the same period.
- `less` and `over` are applied before the transform, so `{series: EXPCH, less: IMPCH, as: sum12}` is a 12-month balance.
- `LineSpec.how == "contrib12"` with `of: <id>`: change over 12 months as a percent of the total 12 months earlier.
- FMP series share each month's calendar through `Web.once`; months already saved for every series are not requested.

- [ ] **Step 1: Failing tests**
  - CPATAX 3,000 over GDP 30,000 gives 10.0. A missing denominator leaves a gap.
  - `sum12` of exports less imports equals the difference of the two sums; one missing month leaves gaps, never a partial sum.
  - Income parts by `contrib12`, with social insurance at scale −1, add up to total income growth within 0.05.
  - Two FMP series over the same three months make three requests. "ISM Services PMI" does not match "ISM Services Prices" or "S&P Global Services PMI". A survey released in the month it measures (Michigan, builder confidence, Conference Board) is dated to that month, and ISM to the month before.
  - Adding a series downloads only that series.
- [ ] **Step 2:** Run them. Expected: fail.
- [ ] **Step 3:** Implement. Find the first month FMP has each survey, and set `start`. Declare every new series in the spec with title, publisher and, where publication is late, `max_age`.
- [ ] **Step 4:** Run the suite. Expected: pass. One download of the new series only: no errors, and each newest value matches the publisher's latest release date.
- [ ] **Step 5:** Commit `feat: about 110 new series, shares, balances and income contributions`.

### Tasks 7 to 9: Fill the sections

Three tasks with the same steps, each ending in its own commit:
**7:** Growth, Consumer spending, Income and household finances, Business investment and profits.
**8:** Housing, Government, Trade and the dollar, Labor.
**9:** Prices, Fed bonds and credit, Stocks and other assets, Surveys and leading indicators.

**Files:** Modify `deck.yaml`; test `test_build.py`

Choices the spec leaves open: stacked contributions are yearly since 1990 with the latest quarter in the figures row, like slide 5 today. Payrolls by sector are ranked bars of the three-month average. Construction by type is lines, not a stack, because total nonresidential includes public projects. Surveys centered on 50 and on 0 never share an axis.

- [ ] **Step 1: Failing test** `test_section_has_its_charts[<section>]`: every series the spec lists for the section is drawn on one of its slides.
- [ ] **Step 2:** Run it. Expected: fail, naming the missing series.
- [ ] **Step 3:** Add the slides. Each has a computed takeaway whose clauses stand alone.
- [ ] **Step 4:** Run the suite, then the layout check on the new slides at 1280x720. Expected: pass, no overlaps. View every slide.
- [ ] **Step 5:** Compare each slide's latest value with its publisher or Dew's PDF. Record matches and differences.
- [ ] **Step 6:** Commit `feat: <sections>`.

### Task 10: Opening, and the end of the appendix

**Files:** Modify `deck.yaml`, `build.py`, `changes.py`; test `test_build.py`, `test_changes.py`

- [ ] **Step 1: Failing tests**
  - `test_no_existing_chart_is_lost`: every series drawn at commit `b413cb9` is still drawn. The list is stored in the test.
  - No section is called Appendix. The opening is summary, what changed, recession watch, contents, in that order.
  - Slide 2 groups by the 12 sections and links to the slide about each measure, not to a title page. Measures new to the deck are not reported as moves at the first review after the change.
- [ ] **Step 2:** Run them. Expected: fail.
- [ ] **Step 3:** Move the remaining appendix charts to the sections in the spec, then delete the appendix.
- [ ] **Step 4:** Run the suite. Expected: pass.
- [ ] **Step 5:** Commit `feat: opening pages; every chart now lives in a section`.

### Task 11: Full check

- [ ] **Step 1:** Run the notebook. Record the time with cached data, with and without new text. Do not force a full download; estimate it from the request count.
- [ ] **Step 2:** Run with `claude` off the path, then with one source blocked, both in a scratch copy. Expected: a complete deck, with tags and health rows.
- [ ] **Step 3:** View every slide at 1280x720 and the opening and title pages at 1920x1080. Read all of Claude's text against the charts.
- [ ] **Step 4:** Search `output/`, `data/`, the notebook and the branch's changes for each key. Expected: none. Check that the owner's three files are unchanged.
- [ ] **Step 5:** Update `README.md`: sections, `REWRITE`, editing the text, what happens without Claude Code. Commit `docs: the 12-section deck`.
- [ ] **Step 6:** One independent review of the whole branch, then one fix pass.
