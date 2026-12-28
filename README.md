# chartbook
A US economy chartbook pulling data from FRED, Quandl, Stooq

indicators.yaml has a list of indicators to download from those services. 

[Open chartbook](chartbook.ipynb)


## Chart deck

**[See the live chartbook](https://druce.ai/chartbook/)**

[chartbook_deck.ipynb](chartbook_deck.ipynb) builds a slide deck on the US economy: an opening, then 12 sections from growth to surveys, about 120 slides in all. It is one HTML file that works offline.

**Set up:** `pip install -r requirements.txt`, then put `FRED_API_KEY` and `FMP_API_KEY` in a file named `.env` here. FMP supplies existing and pending home sales and the ISM, Michigan, Conference Board, NFIB, home builder and New York Fed surveys; without its key those charts say "data unavailable".

**Refresh:** run the notebook's first two code cells. They write `output/chartbook.html` and one image per chart in `output/images/`. The second cell lists any series that is stale, broken or could not be downloaded. If a source is down, the last saved copy is used and the chart is tagged. Data less than a day old is reused, so running again fetches only what is missing or older. To download everything again, set `FORCE = True` in the first code cell. If the report says FRED is refusing requests, wait 15 minutes first.

**Title pages:** the opening slide and each section's first page are written by Claude, through [Claude Code](https://claude.com/claude-code) on your own account. Claude is sent a table of the deck's figures and nothing else: no files, keys or web access. Every number it writes is checked against that table, and a page with a number that does not match is not used. The text is saved in `data/commentary/` and reused until the figures change; set `REWRITE = True` in the first code cell for new text. If Claude Code is missing, signed out or too slow, the deck still builds, with sentences computed from the data, and the health report says why. The foot of each page says which kind it is.

**Edit the text:** change `data/commentary/current.json`, then build again. Your wording stays until the figures change or you set `REWRITE = True`.

**Read:** arrow keys move between slides, the section names jump, and "Save image" downloads a chart.

**Mark a review:** when you finish reading, run the notebook's last cell with its comment removed. Slide 2 then shows what moved since that day, however often you refresh in between. Until you mark one, it compares with three months ago.

**Publish:** after a refresh, run `./publish.sh`. It puts `output/public.html` on the web at <https://druce.ai/chartbook/>, through the `gh-pages` branch, which holds only that page and is replaced each time. It first searches the page for your keys, your email address and local file paths, and publishes nothing if it finds any. The page is public, including the text on the title pages.

Every refresh writes `output/public.html` beside your own `output/chartbook.html`. It leaves out series marked `private: true` in `deck.yaml`: the high-yield spread and the bond volatility index, because ICE does not allow republishing its data without written permission. Claude is not given those series either, so its text never mentions them.

**Add a chart:** edit [deck.yaml](deck.yaml). Sections are listed near the top, each with three charts for its title page. Add the series, then a chart on a slide:

```yaml
series:
  HOUST: {title: Housing starts, publisher: Census Bureau}
slides:
  - id: construction
    section: housing
    title: Home construction
    takeaway: "Housing starts run at {Starts.last} million a year, {Starts.pct:1y}"
    charts:
      - {title: Housing starts, units: "millions, annual rate", fmt: ",.2f", lines: {Starts: {series: HOUST, scale: 0.001}}}
```

The comments in `deck.yaml` list the transforms, and `takeaway` in `chartbook_deck/changes.py` lists the sentence fields.

**Keep `data/`.** It holds your review marker and the high-yield spread's history, which FRED serves for only three years. Git ignores it.

**Test:** `python -m pytest -q`
