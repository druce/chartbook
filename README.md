# chartbook
A US economy chartbook pulling data from FRED, Quandl, Stooq

indicators.yaml has a list of indicators to download from those services. 

[Open chartbook](chartbook.ipynb)


## Chart deck

[chartbook_deck.ipynb](chartbook_deck.ipynb) builds a slide deck on the US economy: 32 main slides, then an appendix. It is one HTML file that works offline.

**Set up:** `pip install -r requirements.txt`, then put `FRED_API_KEY` and `FMP_API_KEY` in a file named `.env` here. FMP is used only for existing home sales; without its key that chart says "data unavailable".

**Refresh:** run the notebook's first two code cells. They write `output/chartbook.html` and one image per chart in `output/images/`. The second cell lists any series that is stale, broken or could not be downloaded. If a source is down, the last saved copy is used and the chart is tagged. Data less than a day old is reused, so running again fetches only what is missing or older. To download everything again, set `FORCE = True` in the first code cell. If the report says FRED is refusing requests, wait 15 minutes first.

**Read:** arrow keys move between slides, the section names jump, and "Save image" downloads a chart.

**Mark a review:** when you finish reading, run the notebook's last cell with its comment removed. Slide 2 then shows what moved since that day, however often you refresh in between. Until you mark one, it compares with three months ago.

**Add a chart:** edit [deck.yaml](deck.yaml). Add the series, then a chart on a slide:

```yaml
series:
  HOUST: {title: Housing starts, publisher: Census Bureau}
slides:
  - id: construction
    section: Consumer and housing
    title: Home construction
    takeaway: "Housing starts run at {Starts.last} million a year, {Starts.pct:1y}"
    charts:
      - {title: Housing starts, units: "millions, annual rate", fmt: ",.2f", lines: {Starts: {series: HOUST, scale: 0.001}}}
```

The comments in `deck.yaml` list the transforms, and `takeaway` in `chartbook_deck/changes.py` lists the sentence fields.

**Keep `data/`.** It holds your review marker and the high-yield spread's history, which FRED serves for only three years. Git ignores it.

**Test:** `python -m pytest -q`
