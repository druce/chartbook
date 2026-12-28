# US chartbook deck: design and plan

Status: approved by the owner 2026-12-26, and built.

**Changed on 2026-12-27** by `2026-12-27-chartbook-sections-design.md`: 12 sections instead of main slides and an
appendix, and title pages written by Claude. Rules marked *(changed)* below no longer hold as first written.

## Why

A personal briefing on the US economy, reviewed every so often to understand
the current environment. Now and then a single chart gets shared.

- **Reader:** the owner, returning after weeks or months.
- **Success:** in about 10 minutes the deck shows where things stand and what
  moved since the last review. Any chart makes sense when shared by itself.

## Decided with the owner

- A new notebook generates a web slide deck: one HTML file, opened in a browser.
- Mislabeled frequencies are fixed. Dead sources are replaced, or dropped if
  there is no good replacement. Short-history series get a better source.
- Inspiration: Brian Dew's US Chartbook (185-page PDF, 2026-12-24).
- All 50 leftover charts stay. *(changed)* They move from the appendix into the sections.
- One long-history chart, not a long-history and recent-detail pair (decided on the
  look sample). Slide 1's small charts keep their recent windows. Slide 5 shows GDP
  contributions by year, with the latest quarter in the row of figures below.

## Not goals

- No PowerPoint, hosting, scheduling or live dashboard.
- Not a 185-page reference book, and no microdata (CPS) analysis.
- No forecasts of our own. *(changed)* Commentary written by Claude is allowed on the opening and section title pages, from the deck's own data and with its numbers checked.

It fails if it becomes 100 similar line charts, or if a chart looks fine while
its data is stale or wrong.

## Taken from Dew's chartbook

We borrow ideas, not code or text.

| Idea | Use here |
|---|---|
| Key-indicators front page | Slide 1: six small charts, including the 10-year yield |
| Chart title says what, italic line says units | Every chart |
| Last value and date labeled on the line | Every time series |
| Gray recession bands | Every chart with long history |
| Bars for changes, stacked bars for contributions | Payrolls, monthly inflation, GDP |
| Direct labels instead of legends | Wherever lines are far enough apart |
| One accent color per section | *(changed)* Dropped: the first series and the section markers are always the same blue |
| Nowcast shown apart from published data | GDP |
| Sentences computed from the data | One takeaway per slide |
| Compact comparison tables | Inflation and rates slides |

Left out: long explanatory prose and dense pages. A slide gets one idea.

## The deck

Slides are 16:9, with keyboard navigation and a clickable section index.

    INFLATION                                      data to Nov 2026
    Core PCE inflation is 3.4%, up 0.3 points in three months
    +-----------------------------------------------------------+
    | since 1990, recessions shaded                             |
    |                                                           |
    +-----------------------------------------------------------+
    Latest 3.4   3 months ago 3.1   1 year ago 2.7
    Source: BEA via FRED                            [save image]

The numbers above are illustrative of format.

### Main slides (32)

FRED IDs are in brackets. All were confirmed live on 2026-12-26 unless noted.

**Overview**
1. Key indicators: GDP growth, core PCE, unemployment, payroll change, 10-year yield, S&P 500
2. What changed since the last review: largest moves, and series with new data
3. Recession watch: Sahm rule [SAHMREALTIME], 10y-3m spread [T10Y3M], recession probability [RECPROUSM156N]

**Growth**
4. Real GDP, quarterly annualized [A191RL1Q225SBEA] with GDPNow [GDPNOW] marked as an estimate
5. Contributions to GDP growth [DPCERY2Q224SBEA, A006RY2Q224SBEA, A822RY2Q224SBEA, A019RY2Q224SBEA]
6. Industrial production and capacity use [INDPRO, TCU]
7. Core capital goods orders [NEWORDER]
8. Regional Fed surveys: Philadelphia, New York, Dallas

**Inflation**
9. Core and headline PCE [PCEPILFE, PCEPI]
10. CPI and core CPI [CPIAUCSL, CPILFESL]
11. Core CPI and core PCE, three-month annualized rate, since 1990
12. CPI by category: food, energy, core goods, shelter, core services [CPIUFDSL, CPIENGSL, CUSR0000SACL1E, CUSR0000SAH1, CUSR0000SASLE]
13. Pipeline: core PPI, import prices, oil [PPICOR, IR, DCOILWTICO]
14. Expected inflation: 5y and 5y5y breakevens, Michigan survey [T5YIE, T5YIFR, MICH]

**Labor**
15. Monthly payroll change, private and government, with 3-month average [PAYEMS, USPRIV, USGOVT]
16. Unemployment: U-3 and U-6 [UNRATE, U6RATE]
17. Prime-age employment and participation [LNS12300060, LNS11300060]
18. Openings, hires, quits, layoffs [JTSJOL, JTSHIL, JTSQUL, JTSLDL]
19. Jobless claims, initial and continued [IC4WSA, CC4WSA]
20. Wages against inflation [AHETPI, ECIALLCIV, CPIAUCSL]

**Consumer and housing**
21. Real spending and real income [PCEC96, DSPIC96], with saving rate [PSAVERT]
22. Debt burden and delinquencies [TDSP, DRCCLACBS, DRSFRMACBS]
23. Sentiment: Michigan [UMCSENT] and OECD confidence
24. Construction: permits and starts [PERMIT, HOUST]
25. Home sales: new [HSN1F] and existing (FMP)
26. Home prices and mortgage rate [CSUSHPISA, MORTGAGE30US]

**Fed and markets**
27. Fed funds target, 2-year yield and the Fed's median projection [DFEDTARU, DFEDTARL, DGS2, FEDTARMD]
28. Yield curve: now, 1 week, 3 months and 1 year ago (Treasury)
29. Nominal and real 10-year yields, 10y-2y spread [DGS10, DFII10, T10Y2Y]
30. Credit spreads: Baa [BAA10Y], Fed corporate spread, high yield [BAMLH0A0HYM2]
31. Stocks: S&P 500, VIX, Shiller PE, earnings yield less the real 10-year yield
32. Government, trade and dollar: deficit [MTSDS133FMS, 12-month sum], debt/GDP [GFDEGDQ188S], trade balance [BOPGSTB], broad dollar [DTWEXBGS]

### Appendix

All 50 of today's indicator charts that are not on a main slide are kept (owner's
decision, 2026-12-26). Corrected, four to a slide, same style. Also added:
Realtor.com list price and active listings, Fed balance sheet, M2, gold and Bitcoin.

## Data problems and fixes

| Problem | Fix |
|---|---|
| multpl.com refuses connections | Shiller's `ie_data.xls`, whose link is found on shillerdata.com. Compute earnings and dividend yield from E/P and D/P; end those lines at the last real value. The Yale copy stops in 2023, so do not use it. |
| Wrong frequency labels (15 series) | Take frequency from FRED's metadata, not a hand-typed label |
| Weekly credit-card loans stacked by month | Average within each month before computing growth |
| Monthly deficit is seasonal noise | Rolling 12-month sum |
| FODSP stopped in 2023 | TDSP. Narrower: debt payments only |
| CSCICP03USM665S stopped in Jan 2024 | OECD API, dataflow DF_CLI, measure CCICP, USA |
| Existing home sales: 13 months | FMP economic calendar. First-reported values, in millions at an annual rate; note this on the chart |
| Existing price and months' supply: 13 months | Realtor.com list price and active listings [MEDLISPRIUS, ACTLISCOUUS], from July 2016. Titles say what they are |
| BBB spread: 3 years | Dropped; BAA10Y covers it |
| High-yield spread: 3 years | Keep, and save each download so history accumulates. Show with the Fed's Gilchrist-Zakrajsek spread (monthly from 1973, `ebp_csv.csv`) |
| Oct 2025 missing for CPI, unemployment, import prices | Leave a gap in levels. Compute growth by calendar date, never by row count. Never fill in a value |

**CPI contributions:** FRED has no ready series, so slide 12 shows each
category's inflation rate. Contributions need BLS weights and are left for later.

## How it is built

New files only. `chartbook.ipynb` and `indicators.yaml` stay as they are.

- `deck.yaml`: series, slides, sections and notes. Adding a chart means editing this.
- `chartbook_deck/`: small Python modules for sources, transforms, charts, checks and the page.
- `chartbook_deck.ipynb`: runs the refresh and shows results inline.
- `output/`: `chartbook.html` and `images/*.png`.
- `data/`: downloads as pickles, reused for a day unless forced *(changed)*, and one dated snapshot per run.

Choices made here, open to correction:

- **Plotly**, as today. The HTML embeds it, so the deck works offline.
- **A review is marked explicitly.** Every run saves a snapshot, but the comparison point moves only when the owner runs the notebook's "mark as reviewed" cell. Refreshing twice, or while developing, never loses it.
- **First run:** compares with today's data cut off three months ago. No historical vintages are downloaded.
- **"Largest moves" are relative to each series' own normal.** Change since the last review, divided by the typical size of changes over the same span in the past 10 years, excluding 2020-21. Main-slide series only. Revisions to old values are listed separately, not ranked.
- **The shared image is one chart, not the slide.** Each image carries its own title, units, source, data date and any stale tag. Appendix charts export individually.
- **Takeaways on chart slides use fixed sentence templates** filled from the data. *(changed)* Title pages are written by Claude.
- **History starts in 1990**, or at the first available date.
- **COVID extremes:** where 2020-21 would flatten everything else, the axis is cut and a
  note on the chart gives the date and value that runs off it.
- **`data/` and `output/` are ignored by git.** API keys never reach the HTML, images or logs.
- **New package:** `xlrd`, to read Shiller's file. `pytest` for tests.
- **Refresh target: about two minutes.** *(changed: about two and a half, with the added series)* The test run of the old notebook took almost seven. Downloads run in parallel within FRED's rate limit, and images render as a batch.

### Checks on every refresh

- **Stale:** newest value is older than expected for its frequency. The slide shows a visible "stale" tag.
- **Broken:** duplicate dates, empty data or an unexpectedly short history.
- **Failed source:** use the last saved data, tagged with its date. One failure never stops the deck.
- The notebook ends with a one-table health report.

## Approaches considered

1. **Notebook to web deck (chosen).** Interactive, one file, easy to refresh; not editable in PowerPoint.
2. **Notebook to PowerPoint.** Easy to edit and forward, but static, and edits are lost at each refresh.
3. **Live dashboard.** Always current, but needs hosting and suits a read-through less well.

## Order of work

1. **Look:** three real slides (key indicators, core PCE, GDP contributions). *Stop for the owner's reaction.*
2. **Data:** all sources, frequency handling, checks and snapshots, with tests for growth across the Oct 2025 gap, weekly-to-monthly averaging and stale detection.
3. **Main slides:** 32 slides, each value spot-checked against its publisher or Dew's PDF.
4. **What changed:** snapshot comparison and takeaway sentences.
5. **Appendix and image export.**
6. **Full check:** clean run, view every slide, simulate a dead source, confirm no key appears in the output, update the README.
