# US Chartbook Deck Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A notebook that refreshes US economic data and generates a good-looking, self-contained web slide deck with shareable chart images.

**Architecture:** `deck.yaml` declares series and slides. A small package downloads and caches series, transforms them, checks them, builds Plotly figures and renders one HTML file. A thin notebook runs it and reports data health.

**Tech Stack:** Python 3.12 (`/opt/anaconda3/envs/chartbook`), pandas 3.0, Plotly 6.9, Kaleido 1.3, Jinja2, PyYAML, requests, yfinance, xlrd, pytest.

**Spec:** `docs/superpowers/specs/2026-12-26-chartbook-deck-design.md`. It holds the slide list, FRED IDs and source decisions; this plan does not repeat them.

## Global Constraints

- `chartbook.ipynb` and `indicators.yaml` are never modified. New files only, except `.gitignore`, `requirements.txt` and `README.md`.
- API keys never appear in HTML, images, logs, exceptions or snapshots.
- `data/` and `output/` are ignored by git.
- Never fill in a missing value. October 2025 stays a gap.
- Growth is computed by calendar date, never by row count.
- One failed source never stops the deck.
- FRED: at most 100 requests a minute. Refresh target: about two minutes.
- Unit tests use no network. Live checks are marked `@pytest.mark.live` and skipped by default.
- History starts 1990-01-01, or at the first available date.
- Load the `dataviz` skill before writing chart code.
- Run tests with `/opt/anaconda3/envs/chartbook/bin/python -m pytest`.

## Review Focus

1. The first run has no snapshot: slide 2 compares with data cut off three months ago, and says so. (Task 6)
2. A source is down and nothing is cached: its slide shows "data unavailable" and the deck still builds. (Task 5)
3. A request error contains the URL with the API key: the key is redacted before display. (Task 2)
4. A source returns HTTP 200 with an empty list, as FMP did in testing: treated as a failure, and the cache is not overwritten. (Task 2)
5. A series is discontinued but still downloads: tagged stale, never shown as current. (Task 3)

## Files

| File | Responsibility |
|---|---|
| `deck.yaml` | Series, slides, sections, takeaway templates |
| `chartbook_deck/config.py` | Load and validate `deck.yaml` |
| `chartbook_deck/sources.py` | One downloader per source, cache, redaction |
| `chartbook_deck/transforms.py` | Growth, averages, rolling sums, regular calendar |
| `chartbook_deck/checks.py` | Stale and broken data |
| `chartbook_deck/charts.py` | Plotly theme and figure builders |
| `chartbook_deck/changes.py` | Snapshots, review marker, ranking, takeaways |
| `chartbook_deck/page.py`, `template.html.j2` | HTML deck and image export |
| `chartbook_deck/build.py` | Runs everything; the notebook calls this |
| `chartbook_deck.ipynb` | Refresh, health report, "mark as reviewed" cell |
| `tests/deck/` | Tests, one file per module |

---

### Task 1: Look sample (stop for the owner)

**Files:** Create `chartbook_deck/{__init__,charts,page}.py`, `chartbook_deck/template.html.j2`, `tests/deck/test_charts.py`, `tests/deck/test_page.py`. Modify `.gitignore`, `requirements.txt` (add `xlrd`, `jinja2`, `pytest`).

**Interfaces, produces:**
- `charts.Panel(series: dict[str, pd.Series], kind: str, units: str, target: float | None = None)`, a dataclass; `kind` is `line`, `bar`, `stacked` or `curve`
- `charts.build(title: str, panel: Panel, source: str, asof: str, accent: str, recessions: pd.Series | None = None, tag: str | None = None) -> go.Figure`
- `page.Slide(id, section, title, takeaway, stats: list[tuple[str, str]], figures: list[go.Figure], tag: str | None = None)`, a dataclass
- `page.render(slides: list[Slide], built: date) -> str`
- `page.export_images(figures: dict[str, go.Figure], outdir: Path) -> list[Path]`

- [ ] **Step 1:** Create branch `chartbook-deck`. Add `data/` and `output/` to `.gitignore`. Install `xlrd` and `pytest` in the `chartbook` environment.
- [ ] **Step 2: Write failing tests**

```python
def test_last_value_is_labeled(line_fig):          # series ends 3.4 in Nov 2026
    assert any("3.4" in a.text and "Nov" in a.text for a in line_fig.layout.annotations)

def test_recessions_are_shaded(line_fig):           # one recession in the fixture
    assert len([s for s in line_fig.layout.shapes if s.type == "rect"]) == 1

def test_missing_month_breaks_the_line(gap_fig):
    assert gap_fig.data[0].connectgaps is not True
    assert np.isnan(gap_fig.data[0].y).sum() == 1

def test_figure_stands_alone(line_fig):             # what a shared image must carry
    text = line_fig.to_json()
    for s in ("Core PCE inflation", "one-year change, percent", "Source: BEA", "Nov 2026"):
        assert s in text

def test_deck_is_offline_and_navigable(html):
    assert "cdn.plot.ly" not in html
    assert html.count("<section") == 3 and "ArrowRight" in html
```

- [ ] **Step 3:** Run them. Expected: FAIL, modules missing.
- [ ] **Step 4:** Implement. Embed Plotly once with `include_plotlyjs=True` on the first figure and `False` after. Export with one `pio.write_images(...)` call at 1200x675, `scale=2`.
- [ ] **Step 5:** Run tests. Expected: 5 passed.
- [ ] **Step 6:** Build slides 1, 5 and 9 with live FRED data from a temporary script outside the repo. View all three in a browser at 1440x900 and 1280x720, and open the three images. No overlapping labels, clipped titles or console errors.
- [ ] **Step 7:** Commit. **STOP: show the owner and wait for their reaction before Task 2.**

### Task 2: Data sources and cache

**Files:** Create `chartbook_deck/config.py`, `chartbook_deck/sources.py`, `deck.yaml` (series only), `tests/deck/test_sources.py`, `tests/deck/fixtures/`.

**Interfaces, produces:**
- `config.load(path: Path) -> Config`, with `.series: dict[str, SeriesSpec]` and `.slides: list[SlideSpec]`
- `SeriesSpec(id, source, title, units, params: dict, publisher: str)`
- `sources.Result(data: pd.Series | pd.DataFrame | None, freq: str | None, fetched: date | None, error: str | None, from_cache: bool)`; `freq` is `D`, `W`, `M`, `Q` or `A`
- `sources.fetch_all(specs: dict[str, SeriesSpec], cache: Path, keys: dict[str, str]) -> dict[str, Result]`
- `sources.redact(text: str, keys: dict[str, str]) -> str`

Sources: `fred`, `treasury`, `yahoo`, `shiller`, `oecd`, `fmp_calendar`, `fed_ebp`. The Treasury and Yahoo logic can follow `chartbook.ipynb` cell 6.

- [ ] **Step 1: Write failing tests** with HTTP mocked

```python
def test_frequency_comes_from_fred_metadata():      # MTSDS133FMS was labeled Q
    assert fetch("MTSDS133FMS").freq == "M"

def test_failed_source_uses_cache_and_says_so():
    r = fetch_with_error(cached=True)
    assert r.from_cache and r.data is not None and r.error

def test_failed_source_without_cache_returns_no_data():
    r = fetch_with_error(cached=False)
    assert r.data is None and r.error

def test_empty_200_is_failure_and_keeps_cache():
    before = cache_bytes(); r = fetch_with_body("[]")
    assert r.error and cache_bytes() == before

def test_key_is_redacted():
    r = fetch_with_error(message="https://x?api_key=SECRET123")
    assert "SECRET123" not in r.error

def test_short_history_accumulates():               # high yield: FRED serves 3 years
    assert merged(old=["2023-12-20"], new=["2023-12-26"]) == ["2023-12-20", "2023-12-26"]

def test_shiller_yields_end_at_last_real_earnings():
    assert yields.index[-1] == last_row_with_earnings and yields.notna().all()

def test_existing_home_sales_parses_month_from_event():
    # event "Existing Home Sales (Nov)", released 2026-12-09, actual 3.49
    assert ehs.loc["2026-11-01"] == 3.49
```

- [ ] **Step 2:** Run them. Expected: FAIL.
- [ ] **Step 3:** Implement. Use a thread pool with a shared FRED rate limiter. For accumulating series, new values win on overlapping dates. The FMP downloader requests one month at a time from 2016, skips "MoM" events, and later fetches only months not cached. A release in January reporting "(Dec)" belongs to the prior year. Read Shiller's `Date` as text, because 2026.1 means October.
- [ ] **Step 4:** Run tests. Expected: 8 passed.
- [ ] **Step 5:** Add every series in the spec to `deck.yaml`, plus all 50 appendix series. Run a live fetch. Expected: every series returns data, no key in the log, and time recorded.
- [ ] **Step 6:** Commit.

### Task 3: Transforms and checks

**Files:** Create `chartbook_deck/transforms.py`, `chartbook_deck/checks.py`, `tests/deck/test_transforms.py`, `tests/deck/test_checks.py`.

**Interfaces, produces:**
- `transforms.regular(s, freq) -> pd.Series`: full calendar with NaN for missing periods
- `transforms.growth(s, freq, months: int) -> pd.Series`: percent change by calendar date
- `transforms.diff(s, freq) -> pd.Series`; `transforms.to_monthly(s) -> pd.Series`; `transforms.rolling_sum(s, n: int) -> pd.Series`
- `checks.check(result: Result, today: date) -> Health(status: str, last: date | None, message: str)`; `status` is `ok`, `stale`, `broken` or `unavailable`

- [ ] **Step 1: Write failing tests**

```python
def test_growth_across_october_2025_gap():
    g = growth(cpi_with_missing("2025-10"), "M", 12)
    assert np.isnan(g["2025-10-01"]) and np.isnan(g["2026-10-01"])
    assert g["2026-11-01"] == pytest.approx(3.73, abs=0.01)   # 337.196 / 325.063

def test_weekly_becomes_one_value_per_month():
    m = to_monthly(weekly); assert m.index.is_unique and m["2026-11-01"] == weekly["2026-11"].mean()

def test_partial_latest_month_is_dropped():         # weekly data ending 2026-12-09
    assert to_monthly(weekly).index[-1] == pd.Timestamp("2026-11-01")

def test_rolling_sum_needs_every_month():
    assert np.isnan(rolling_sum(one_missing, 12).iloc[-1])

@pytest.mark.parametrize("freq,last,status", [
    ("Q", "2023-07-01", "stale"), ("M", "2024-01-01", "stale"),
    ("Q", "2026-07-01", "ok"), ("M", "2026-09-01", "ok"),
    ("D", "2026-12-18", "ok"), ("A", "2025-01-01", "ok")])
def test_stale_limits(freq, last, status): ...      # today is 2026-12-26

def test_duplicate_dates_are_broken(): assert check(dupes, today).status == "broken"
```

- [ ] **Step 2:** Run them. Expected: FAIL.
- [ ] **Step 3:** Implement. Stale limits, in days from the observation date: D 14, W 28, M 130, Q 230, A 800. Allow a per-series `max_age` in `deck.yaml`.
- [ ] **Step 4:** Run tests. Expected: all pass. Run the checks on live data; explain or fix every result that is not `ok`.
- [ ] **Step 5:** Commit.

### Task 4: Snapshots, what changed, takeaways

**Files:** Create `chartbook_deck/changes.py`, `tests/deck/test_changes.py`.

**Interfaces, produces:**
- `changes.save_snapshot(results: dict[str, Result], dir: Path, today: date) -> Path`
- `changes.mark_reviewed(dir: Path) -> date`: marks the newest snapshot
- `changes.baseline(dir: Path, results, today) -> Baseline(values: dict[str, pd.Series], asof: date, first_run: bool)`
- `changes.rank(now: dict[str, pd.Series], base: Baseline, n: int = 8) -> list[Move(id, before, after, score)]`
- `changes.revisions(now, base) -> list[Revision(id, date, before, after)]`
- `changes.takeaway(template: str, s: pd.Series, freq: str) -> str`

- [ ] **Step 1: Write failing tests**

```python
def test_refreshing_does_not_move_the_baseline():
    save("2026-10-01"); mark_reviewed(d); save("2026-12-25"); save("2026-12-26")
    assert baseline(d, now, today).asof == date(2026, 10, 1)

def test_first_run_uses_data_from_three_months_ago():
    b = baseline(empty_dir, now, date(2026, 12, 26))
    assert b.first_run and all(s.index[-1] <= pd.Timestamp("2026-09-26") for s in b.values.values())

def test_ranking_is_relative_to_normal_moves():     # +1.0 on a calm series beats +50 on a jumpy one
    assert rank(now, base)[0].id == "calm"

def test_covid_excluded_from_normal(): assert score(with_2020_spike) == score(without_spike)
def test_revision_is_listed_not_ranked(): ...       # old value edited, latest unchanged
def test_no_new_data_is_not_a_move(): assert rank(same, same_base) == []

def test_takeaway_direction_words():
    assert takeaway(T, rising) == "Core PCE inflation is 3.4%, up 0.4 points in three months"
    assert "unchanged" in takeaway(T, flat)
```

- [ ] **Step 2:** Run them. Expected: FAIL.
- [ ] **Step 3:** Implement. Score is the change divided by the standard deviation of changes over the same span in the past 10 years, excluding 2020-2021. Compare values after rounding for display, so a takeaway never says "up 0.0".
- [ ] **Step 4:** Run tests. Expected: all pass. Commit.

### Task 5: Main slides, build and notebook

**Files:** Create `chartbook_deck/build.py`, `chartbook_deck.ipynb`, `tests/deck/test_build.py`. Modify `deck.yaml`, `chartbook_deck/charts.py`.

**Interfaces, produces:** `build.run(root: Path, today: date | None = None, images: bool = True) -> Report(html: Path, health: pd.DataFrame, seconds: float)`

- [ ] **Step 1: Write failing tests**

```python
def test_main_slides_match_the_spec(): assert len(main_slides(config)) == 32
def test_every_slide_series_is_declared(): assert undeclared(config) == set()
def test_unavailable_source_still_builds():
    assert "data unavailable" in run_with_down("shiller").html.read_text()
def test_stale_series_is_tagged(): assert "stale" in run_with_stale("UMCSENT").html.read_text()
def test_values_beyond_the_axis_are_noted():         # payrolls, Apr 2020
    assert "Apr 2020" in note_of(chart_with_y_range(-1000, 1000))
def test_no_key_in_any_output(): assert not any(k in b for k in KEYS for b in all_output_bytes())
```

- [ ] **Step 2:** Run them. Expected: FAIL.
- [ ] **Step 3:** Implement `build.run`, and define slides 1 and 3-32 in `deck.yaml`. The notebook has three cells: run, health table, and `mark_reviewed`, which is commented out with a one-line instruction.
- [ ] **Step 4:** Run tests. Expected: all pass.
- [ ] **Step 5:** Compare the latest value on every main slide with its publisher or Dew's PDF. Known checks: core PCE 3.4 (Nov 2026), unemployment 4.0, U-6 7.5, real GDP 4.3 (Q3), payrolls -6k. Write down any difference and its cause. Dew's 4.0 for October CPI will not match, because that month has no year-ago value here.
- [ ] **Step 6:** View all slides in a browser and fix layout problems. Commit.

### Task 6: "What changed" slide

**Files:** Modify `chartbook_deck/build.py`, `chartbook_deck/template.html.j2`, `tests/deck/test_build.py`.

- [ ] **Step 1: Write failing tests**

```python
def test_first_run_explains_its_comparison():
    assert "First run: compared with data through September 2026" in slide(2)
def test_later_run_names_the_review_date(): assert "Since your review on October 1, 2026" in slide(2)
def test_nothing_new(): assert "No new data since your last review" in slide(2)
```

- [ ] **Step 2:** Run, implement, run again. Expected: FAIL, then PASS. The slide lists the 8 largest moves (before, after, link to the slide), series with new data, and revisions. Commit.

### Task 7: Appendix and images

**Files:** Modify `deck.yaml`, `chartbook_deck/build.py`, `tests/deck/test_build.py`.

- [ ] **Step 1: Write failing tests**

```python
def test_no_current_chart_is_lost():
    # every chartbook_panel id in chartbook.ipynb, minus the spec's dropped or replaced ids
    assert notebook_ids() - REPLACED - deck_ids() == set()
def test_appendix_has_at_most_four_charts_per_slide(): assert max(sizes) <= 4
def test_every_chart_has_an_image(): assert image_ids() == chart_ids()
```

`REPLACED` = `FODSP`, `CSCICP03USM665S`, `EXHOSLUSM495S`, `HSFMEDUSM052N`, `HOSSUPUSM673N`, `BAMLC0A4CBBB`, and the three `MULTPL_*` ids. Their replacements must be in the deck.

- [ ] **Step 2:** Run, implement, run again. Expected: FAIL, then PASS. "Save image" downloads that chart, built in the browser with Plotly's own export so the HTML stays one file.
- [ ] **Step 3:** View every appendix slide. Commit.

### Task 8: Full check and README

- [ ] **Step 1:** Delete only `data/` and `output/` created by this project's own runs, then run the notebook from the top. Expected: no errors, and every health row `ok` or explained.
- [ ] **Step 2:** Run it again with the cache. Record both times against the two-minute target.
- [ ] **Step 3:** Block shillerdata.com and run again. Expected: saved data used and tagged, deck complete.
- [ ] **Step 4:** Search `output/`, `data/` and the notebook for each key in `.env`. Expected: no matches.
- [ ] **Step 5:** Confirm `git diff main -- chartbook.ipynb indicators.yaml` is empty.
- [ ] **Step 6:** Add to `README.md`: how to refresh, add a chart and mark a review. Commit.
