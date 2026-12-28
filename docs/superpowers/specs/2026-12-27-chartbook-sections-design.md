# Chartbook deck in 12 sections: design

Status: approved by the owner 2026-12-27, with way 1 for Claude's writing. Nothing here is built.
Changes `2026-12-26-chartbook-deck-design.md`. Whatever this document does not mention stays as it is.

## Why

The deck covers the economy unevenly and hides half its charts in an appendix. The owner wants
one organized briefing: a summary, a contents page, then about 12 sections, each opening with a
page on the major developments and trends.

**Success:** the opening and the 12 title pages take about 10 minutes and tell the story.
The charts behind them are there to check it or go deeper.

## Decided with the owner

- No appendix. About 12 sections, including one for each part of the real economy.
- An opening with a summary and charts, and a contents page that links to the sections.
- Every section starts with a title page summarizing developments and trends.
- **Claude writes the title pages at each refresh.** This replaces the rule "no AI-written commentary".
- Add a financial conditions index, corporate profits, and major stock ETFs, including the S&P sectors.
- Downloads are pickled and reused for a day unless forced (2026-12-26).
- All existing charts stay (2026-12-26). Near-duplicates may share one chart.
- **Consistent colors:** the first series is always the same blue, on every chart and every page (2026-12-27).
  The other series follow one fixed order: orange, green, magenta, amber, violet. This replaces one accent
  color per section and gray second lines. Section markers use the same blue.

## Not goals

- No forecasts or investment advice, from us or from Claude.
- No news reading: Claude writes only from the deck's own data.
- No paid data beyond the FMP plan the owner has.

It fails if a title page says something its charts do not support, or if 80 slides bury the story.

## Claude's commentary

**What it writes:** for each section, a headline and three to five bullets. For the opening, a
headline and about five bullets that connect the sections. Each bullet links to its slide.

**What it gets:** a table of facts computed by the build. For each series: latest value and date,
change over 3 months and 1 year, position within its own history since 1990, and any stale, missing
or saved-copy flag. It gets no web access, no files, no keys and nothing about the owner.

**Rules it follows**
1. Every number comes from the facts table, as displayed on the slides.
2. It says what moved and how measures relate. It gives a cause only as arithmetic
   ("inventories added 1.2 of the 4.3 points"), never as a guess.
3. It says when measures disagree, and when something is stale or missing.
4. No forecasts, advice or alarm. Plain words, one idea per bullet.

**Checks before it is shown**
- Every number in the text must match a fact of that section. A section that fails is rewritten once,
  told what was wrong. If it fails again, that page shows computed sentences instead.
- Direction words are not checked by machine. The three charts beside the text are the reader's check.
- The page says "Written by Claude from data to <date>". Computed pages say "Computed from the data".

**When it runs:** after the download, only if the facts changed. Otherwise the saved text is reused.
`REWRITE = True` in the notebook asks for new text. The text is saved in `data/commentary/`,
where it can be edited; an edit lasts until the facts change.

**If Claude is unavailable,** the deck still builds with computed sentences, and the health report says so.

### Ways to run it

1. **The notebook calls Claude Code on this Mac (`claude -p`). Recommended.** One click, the owner's
   existing login, no new key. Uses the plan's allowance, and works only where Claude Code is installed.
2. **The notebook calls the Claude API.** Works anywhere, but needs a new key and separate billing.
3. **The owner asks Claude in a session after each refresh.** Easy to discuss the text, but it is a second
   step, and a deck refreshed without it has old text.

For 1: one call for the whole deck, structured output, no tools, no saved session, run from an empty
folder so that no project files or memory are read. Tried on 2026-12-27 with four facts: valid output in 3.5 seconds.

## Contents

`+` marks a new chart. IDs were confirmed live on 2026-12-26 or 27 unless noted.

**Opening**
1. Summary by Claude, with the six key-indicator charts
2. What changed since the last review
3. Recession watch
4. Contents, with one line and a link for each section

Each section below starts with its title page: Claude's text, three small charts, links to its slides.

**1. Growth**
- Real GDP growth with GDPNow, + St. Louis Fed estimate on the same slide
- Contributions to GDP growth
- Real and nominal GDP
- Industrial production and capacity use
- Productivity; + Weekly Economic Index [WEI, from 2008]

**2. Consumer spending**
- + Contributions: durables, nondurables, services [DDURRY2Q224SBEA, DNDGRY2Q224SBEA, DSERRY2Q224SBEA]
- Real spending; + by type [PCEDGC96, PCENDC96, PCESC96, from 2007]
- Retail sales, total and without vehicles
- + Retail sales by store type, growth over a year [RSMVPD, RSNSR, RSFSDP, RSGASS, RSGMS, RSBMGESD]
- Vehicle sales; auto and retail inventories to sales

**3. Income and household finances**
- Real income and saving rate; + income without transfers [W875RX1]
- + Contributions to income growth: pay, business, rent, assets, transfers, less social insurance
  [W209RC1, A041RC1, A048RC1, PIROA, PCTR, A061RC1; computed as each part's change over the year / total a year ago]
- Real median household income
- + Net worth to income, home equity [HNONWPDPI, OEHRENWBSHNO]
- + Consumer credit: revolving and other [REVOLSL, NONREVSL]; card balances at banks
- Household debt and debt payments
- Delinquencies, + all consumer loans [DRCLACBS]; + card lending standards [DRTSCLCC]

**4. Business investment and profits**
- + Contributions: structures, equipment, intellectual property, housing, inventories
  [A009RY2Q224SBEA, Y033RY2Q224SBEA, Y001RY2Q224SBEA, A011RY2Q224SBEA, A014RY2Q224SBEA]
- Core capital goods orders, + shipments [ANXAVS]
- Durable and factory orders, + durables without transportation [ADXTNO]
- + Construction spending: homes, private and public nonresidential [TLRESCONS, TLNRESCONS, TLPBLCONS, TTLCONS;
  the first two include public projects, so check for overlap before stacking]
- + Construction by type: factories, offices, power, commercial, health [TLMFGCONS, TLOFCONS, TLPWRCONS, TLCOMCONS, TLHLTHCONS, from 2002]
- Factory inventories; + all businesses [ISRATIO], change in real inventories [CBIC1]
- + **Corporate profits** after tax, and as a share of GDP [CPATAX, GDP]
- + Profits at financial and nonfinancial companies [A587RC1Q027SBEA, A463RC1Q027SBEA, from 2001]
- Business loans at banks

**5. Housing**
- Permits and starts; + single-family and apartments [HOUST1F, HOUST5F]
- + Under construction and completed [UNDCONTSA, COMPUTSA]; + builder confidence (FMP)
- New and existing sales; + pending sales, change over a year (FMP)
- Listings and pending listings; + months' supply of new homes [MSACSR]
- Prices: Case-Shiller national and 20 cities, FHFA
- Median list price; + new-home price [MSPUS]; mortgage rate
- + Rent and owners' equivalent rent [CUSR0000SEHA, CUSR0000SEHC]; rental vacancy; + homeownership [RHORUSQ156N]

**6. Government**
- + Contributions: defense, nondefense, state and local [A824RY2Q224SBEA, A825RY2Q224SBEA, A829RY2Q224SBEA]
- Real spending: total, federal, state and local
- + Consumption and investment [A955RC1Q027SBEA, A782RC1Q027SBEA]
- Deficit; + receipts and outlays over 12 months [MTSR133FMS, MTSO133FMS]
- + Social Security, Medicare, Medicaid and interest [W823RC1, W824RC1, W729RC1, A091RC1Q027SBEA]
- Debt; + receipts, outlays and interest as shares of GDP [FYFRGDA188S, FYONGDA188S, FYOIGDA188S]
- Tax receipts; + tariffs [B235RC1Q027SBEA]
- + Federal, state and local jobs [CES9091000001, CES9092000001, CES9093000001]

**7. Trade and the dollar**
- + Contributions: exports and imports [A020RY2Q224SBEA, A021RY2Q224SBEA]
- Trade balance: total, goods, + services [BOPSTB]; + exports and imports [BOPTEXP, BOPTIMP]
- + Goods balance with China, Mexico, Canada and the EU, 12-month sums
  [EXPCH-IMPCH, EXPMX-IMPMX, EXPCA-IMPCA, EXP0003-IMP0003]
- Current account; + net investment position [IIPUSNETIQ, from 2006]
- Dollar indexes: broad, real, advanced economies
- + Euro, yen, yuan, peso [DEXUSEU, DEXJPUS, DEXCHUS, DEXMXUS]
- + Foreign-held federal debt [FDHBFIN]

**8. Labor**
- Payroll change
- + Payroll change by sector, three-month average
  [USMINE, USCONS, MANEMP, USTPU, USINFO, USFIRE, USPBS, USEHS, USLAH, USGOVT, "other services" to find]
- + ADP against official private payrolls [ADPMNUSNERSA, from 2010]; + temporary help [TEMPHELPS]
- Factory jobs and workweek
- Unemployment; + part-time for economic reasons [LNS12032194]
- + Unemployment by race and ethnicity [LNS14000003, LNS14000006, LNS14000009, LNS14032183]
- + Unemployment by education [LNS14027659, LNS14027660, LNS14027662]; + by birthplace [LNU04073395, LNU04073413]
- Prime-age work; participation and employment rates; + participation over 55 [LNS11324230]
- + Length of unemployment: median weeks, share over 27 weeks [UEMPMED, LNS13025703]
- Openings, hires, quits, layoffs; quits rate; + openings per unemployed person [JTSJOL / UNEMPLOY]
- Jobless claims
- Hourly pay; + all workers [CES0500000003]; + Atlanta Fed wage tracker [FRBATLWGT3MMAUMHWGO]
- Employment cost index; unit labor costs

**9. Prices**
- PCE inflation; CPI inflation; recent pace of core inflation (three slides)
- + PCE goods, services, services without energy and housing [DGDSRG3M086SBEA, DSERRG3M086SBEA, IA001260M]
- CPI by category; + groceries and used cars [CUSR0000SAF11, CUSR0000SETA02]
- + Median and trimmed inflation [MEDCPIM158SFRBCLE, TRMMEANCPIM158SFRBCLE, PCETRIM12M159SFRBDAL]; sticky prices
- Producer prices: core, + final demand [PPIFIS]; core processed materials
- Import and export prices
- Market expectations: 5-year, 5-year forward, 10-year
- Survey expectations: Michigan 1-year, + 5-year (FMP), + New York Fed (FMP), + Cleveland Fed model [EXPINF1YR, EXPINF10YR]
- Oil; + gasoline, natural gas [GASREGW, DHHNGSP]
- + Copper, food and all commodities [PCOPPUSDM, PFOODINDEXM, PALLFNFINDEXM]

**10. Fed, bonds and credit**
- Fed target, projection and 2-year yield
- + Fed funds, SOFR and the rate on reserves [EFFR, SOFR, IORB]
- Fed balance sheet: total, + Treasuries, mortgages [TREAST, WSHOMCB]; + reserves, reverse repo [WRESBAL, RRPONTSYD]
- Yield curve; yields from 3 months to 30 years on one chart
- 10-year yield, nominal and real; 10-year less 2-year
- + 10-year term premium [THREEFYTP10]; + bond volatility [^MOVE]
- Credit spreads; + Aaa [AAA10Y]
- + **Financial conditions index**, its own slide: Chicago Fed index and adjusted index [NFCI, ANFCI],
  and its risk, credit and leverage parts [NFCIRISK, NFCICREDIT, NFCILEVERAGE]. Above zero is tighter than average.
- St. Louis and Kansas City stress indexes
- + Bank lending standards for businesses [DRTSCILM]; + commercial property delinquencies [DRCRELEXFACBS]
- M2

**11. Stocks and other assets**
- S&P 500 and VIX
- Valuation: Shiller PE, earnings yield less real yield, earnings and dividend yields
- + **ETF returns**, one table: 1 month, year to date, 1 year, 5 years a year
  - Broad: SPY, RSP (equal weight), QQQ, DIA. Size: IJH, IJR. Style: IWF, IWD
  - Sectors: XLK, XLC, XLY, XLP, XLE, XLF, XLV, XLI, XLB, XLRE, XLU
  - Abroad: EFA, EEM. Bonds: TLT, LQD, HYG. Gold: GLD
- + Sector returns, year to date and 1 year, as ranked bars
- + Sectors against the S&P 500 since 1998: small charts, two slides (real estate from 2015, communications from 2018)
- + Growth against value; small against large; equal weight against S&P 500; US against abroad
- Gold and Bitcoin

**12. Surveys and leading indicators**
- + ISM manufacturing and services (FMP)
- + ISM new orders, prices and employment (FMP)
- Regional Fed factory surveys; + services surveys [BACDINA066MNFRBNY, TSSOSBACTSAMFRBDAL]
- + Philadelphia new orders and prices paid [NOCDFSA066MSFRBPHI, PPCDFSA066MSFRBPHI]
- Michigan sentiment, + current and expected (FMP); + Conference Board confidence (FMP); OECD confidence
- + Small business optimism (FMP)
- + Leading indexes: OECD, Brave-Butters-Kelley [USALOLITOAASTSAM, BBKMLEIX]; Chicago Fed diffusion index
- + Economic policy uncertainty, monthly average [USEPUINDXD]

About 85 slides and 200 charts. Slides hold one to four charts, as now.

## Data notes

- **ETF returns include dividends** (adjusted closes). Adjusted history is rewritten at every dividend,
  so ETFs are left out of the revisions list on slide 2, and their dollar prices are never quoted.
- **FMP surveys:** first-reported values. January 2018 is there and January 2013 is not; the start is to be found
  while building. Several series come from one calendar, so each month is requested once and shared.
- **Conference Board leading index:** FMP has only its monthly change, so it is not charted.
- **Left out:** prime-age participation by sex (not found on FRED), investment-grade spread (3 years only).
- **Units:** the Philadelphia and ISM indexes have different neutral points (0 and 50) and never share an axis.

## Refresh time

About 235 FRED series at one request every 0.6 seconds: roughly two and a half minutes, and five the first time,
when each series' frequency is also read. This replaces the two-minute target. Within a day of a download,
nothing is fetched and the build takes well under a minute, plus Claude's writing when the facts changed.

## Order of work

1. **Three sample pages: contents, Labor title page, ETF returns**, with Claude's real text. *Stop for the owner's reaction.*
2. Commentary: facts table, number check, saved text, fallback.
3. Data: new series, shared FMP calendar, ETF returns, computed shares and balances.
4. Sections 1 to 12, each value spot-checked.
5. Navigation, contents page and links. Remove the appendix. A test confirms that no existing chart was lost.
6. Full check: clean build, every slide viewed, Claude unavailable, a dead source, no key in the output, README.
