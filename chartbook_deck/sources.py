"""Download each series from its publisher, and keep the last good copy on disk."""
import html
import io
import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import quote

import pandas as pd
import requests

FRED = "https://api.stlouisfed.org/fred"
HISTORY = "1988-01-01"  # charts start in 1990; growth needs earlier values
METADATA_DAYS = 365
REUSE_HOURS = 24  # a series downloaded this recently is not asked for again, unless forced
FRED_GAP = 0.6  # seconds between requests: FRED allows about 100 a minute, and blocks an address that sends bursts
FRED_AT_ONCE = 4
YAHOO_AT_ONCE = 2
FMP_AT_ONCE = 6
TREASURY_URL = ("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/"
                "{year}/all?type={curve}&field_tdr_date_value={year}&page&_format=csv")
OECD_URL = "https://sdmx.oecd.org/public/rest/data/{key}?startPeriod=1988-01&format=csvfile"
EBP_URL = "https://www.federalreserve.gov/econres/notes/feds-notes/ebp_csv.csv"
FMP_URL = "https://financialmodelingprep.com/stable/economic-calendar"


@dataclass
class Result:
    data: pd.Series | pd.DataFrame | None
    freq: str | None = None  # D, W, M, Q or A
    fetched: date | None = None
    error: str | None = None
    from_cache: bool = False


class Limiter:
    """At most `most` calls in any `seconds` window, shared by all threads."""

    def __init__(self, most, seconds, clock=time.monotonic, sleep=lambda s: time.sleep(s)):
        self.most, self.seconds, self.clock, self.sleep = most, seconds, clock, sleep
        self.stamps, self.lock = [], threading.Lock()

    def wait(self):
        with self.lock:
            if len(self.stamps) >= self.most:
                pause = self.stamps[-self.most] + self.seconds - self.clock()
                if pause > 0:
                    self.sleep(pause)
            self.stamps.append(self.clock())


def redact(text, keys):
    text = re.sub(r"(api_?key=)[^&\s'\")]+", r"\1[hidden]", str(text), flags=re.I)
    for key in filter(None, keys.values()):
        text = text.replace(key, "[hidden]").replace(quote(key, safe=""), "[hidden]")
    return text


class Refused(Exception):
    """FRED has blocked this address for a while. Asking again only makes the block last longer."""


class Web:
    """HTTP for one refresh: retries, FRED's rate limit, and one download per shared file."""

    def __init__(self, keys):
        self.keys, self.limiter = keys, Limiter(1, FRED_GAP)
        self.fred_slots, self.refused = threading.Semaphore(FRED_AT_ONCE), False
        self.fmp_slots = threading.Semaphore(FMP_AT_ONCE)
        self.yahoo_slots = threading.Semaphore(YAHOO_AT_ONCE)
        self.shared, self.lock = {}, threading.Lock()

    def get(self, url, params=None):
        if not url.startswith(FRED):
            return self._get(url, params)
        with self.fred_slots:
            return self._get(url, params, self._wait_for_fred)

    def _wait_for_fred(self, reply=None):
        self.refused = self.refused or (reply is not None and reply.status_code == 403)
        if self.refused:
            raise Refused("FRED is refusing requests from this address. Wait 15 minutes or more, then run again")
        if reply is None:
            self.limiter.wait()

    def _get(self, url, params, check=lambda reply=None: None):
        for attempt in range(4):
            check()
            try:
                reply = requests.get(url, params=params, timeout=(10, 45))
            except requests.ConnectionError:
                if attempt:
                    raise
                continue
            check(reply)
            if reply.status_code != 429 or attempt == 3:
                break
            time.sleep(10 * (attempt + 1))
        reply.raise_for_status()
        return reply

    def once(self, name, load):
        """Run `load` once per refresh even when several series need its result."""
        with self.lock:
            lock = self.shared.setdefault(name, dict(lock=threading.Lock()))
        with lock["lock"]:
            if "error" in lock:
                raise lock["error"]
            if "value" not in lock:
                try:
                    lock["value"] = load()
                except Exception as e:
                    lock["error"] = e
                    raise
            return lock["value"]


def _csv(reply, *columns):
    """Parse a CSV reply, refusing a web page or a file whose layout changed."""
    frame = pd.read_csv(io.StringIO(reply.text))
    missing = [c for c in columns if c not in frame]
    if missing:
        raise ValueError(f"expected column {missing[0]} is missing from the download")
    return frame


def _series(values, dates):
    s = pd.Series(pd.to_numeric(pd.Series(list(values)), errors="coerce").to_numpy(dtype=float), index=pd.DatetimeIndex(dates))
    return s.sort_index()


# One downloader per source: (web, spec, saved Result or None, today) -> (data, freq)

def fred(web, spec, saved, today):
    ask = dict(series_id=spec.params.get("fred_id", spec.id), api_key=web.keys.get("FRED_API_KEY", ""), file_type="json")
    # a series' frequency hardly ever changes, so its metadata is not worth a request every time
    if saved and saved.freq and saved.checked and (today - saved.checked).days < METADATA_DAYS:
        freq = saved.freq
    else:
        freq = web.get(f"{FRED}/series", ask).json()["seriess"][0]["frequency_short"][0]
    rows = web.get(f"{FRED}/series/observations", {**ask, "observation_start": HISTORY}).json()["observations"]
    return _series([r["value"] for r in rows], pd.to_datetime([r["date"] for r in rows])), freq


def treasury(web, spec, saved, today):
    frames = []
    # one file per calendar year, far enough back to compare with a year ago
    for year in range((today - timedelta(days=380)).year, today.year + 1):
        try:
            frames.append(_csv(web.get(TREASURY_URL.format(year=year, curve=spec.params["curve"])), "Date"))
        except (ValueError, requests.HTTPError):
            if year < today.year or today.timetuple().tm_yday > 10:
                raise  # only a brand-new year may have no rates yet
    frame = pd.concat(frames)
    frame["Date"] = pd.to_datetime(frame["Date"], format="%m/%d/%Y")
    frame = frame.drop_duplicates("Date").set_index("Date").sort_index()
    return frame.astype(float), "D"


def yahoo(web, spec, saved, today):
    import yfinance
    with web.yahoo_slots:
        # adjusted closes include dividends, so their whole history is rewritten at every payment
        closes = yfinance.Ticker(spec.params["ticker"]).history(start=HISTORY, auto_adjust=bool(spec.params.get("adjusted")))["Close"]
    closes.index = pd.DatetimeIndex(closes.index).tz_localize(None).normalize()
    return closes[~closes.index.duplicated(keep="last")][:pd.Timestamp(today)], "D"


def read_shiller(content):
    # as text: the sheet writes October 2026 as the number 2026.1
    return pd.read_excel(io.BytesIO(content), sheet_name="Data", header=7, dtype={"Date": str})


def _shiller_table(web):
    page = web.get("https://shillerdata.com/").text
    found = re.search(r"(?:https?:)?//[^\s\"'<>\\]+/ie_data\.xls[^\s\"'<>\\]*", page)
    if not found:
        raise ValueError("no ie_data.xls link on shillerdata.com")
    link = html.unescape(found.group())
    raw = read_shiller(web.get("https:" + link if link.startswith("//") else link).content)
    raw = raw[raw["Date"].astype(str).str.fullmatch(r"\d{4}\.\d{1,2}")]
    parts = raw["Date"].str.split(".", expand=True)
    months = pd.to_datetime(parts[0] + "-" + parts[1].map(lambda m: "10" if m == "1" else m.zfill(2)) + "-01")
    price, earnings, dividends, cape = (_series(raw[c], months) for c in ("P", "E", "D", "CAPE"))
    return dict(earnings_yield=earnings / price * 100, dividend_yield=dividends / price * 100, cape=cape)


def shiller(web, spec, saved, today):
    return web.once("shiller", lambda: _shiller_table(web))[spec.params["column"]].dropna()[HISTORY:], "M"


def oecd(web, spec, saved, today):
    frame = _csv(web.get(OECD_URL.format(key=spec.params["key"])), "TIME_PERIOD", "OBS_VALUE")
    return _series(frame["OBS_VALUE"], pd.to_datetime(frame["TIME_PERIOD"] + "-01")), "M"


def fed_ebp(web, spec, saved, today):
    frame = web.once("ebp", lambda: _csv(web.get(EBP_URL), "date", spec.params["column"]))
    return _series(frame[spec.params["column"]], pd.to_datetime(frame["date"]))[HISTORY:], "M"


def _calendar_month(web, first, today):
    """Every US release of one month. Surveys share it, so each month is asked for once in a refresh."""
    last = first + pd.offsets.MonthEnd(0)
    with web.fmp_slots:
        events = web.get(FMP_URL, {"from": f"{first:%Y-%m-%d}", "to": f"{last:%Y-%m-%d}", "apikey": web.keys.get("FMP_API_KEY", "")}).json()
    if not events and (last.date() < today or today.day > 5):
        raise ValueError(f"empty calendar for {first:%B %Y}")
    return sorted((e for e in events if e.get("country") == "US" and e.get("actual") is not None), key=lambda e: e["date"])


def fmp_calendar(web, spec, saved, today):
    """First-reported values from a calendar of releases, asked for one month at a time.

    `event` is the exact name, or a list where FMP renamed it. A release is dated by the month in its name, else the
    month before; `dated: same month` is for surveys released in the month they measure, whose names FMP sometimes gets wrong.
    """
    events, same = spec.params["event"], spec.params.get("dated") == "same month"
    name = re.compile("(?:" + "|".join(map(re.escape, [events] if isinstance(events, str) else events)) + r")(?: \((\w{3})\))?")
    lag = pd.DateOffset(months=0 if same else 1)
    releases = pd.date_range(spec.params["start"], today, freq="MS")
    have, recent = set(), releases[0]
    if saved is not None and len(seen := saved.data.dropna()):
        have = set(seen.index)
        if getattr(saved, "asked", "") == _asked(spec):  # older gaps were looked at before, and are gaps in the calendar
            recent = seen.index[-1] - pd.DateOffset(months=3)
        if same:
            have.discard(seen.index[-1])  # it may be the preliminary figure
    wanted = [m for m in releases if m - lag not in have and m >= recent]

    def month(first):
        found = {}
        for e in web.once(f"fmp {first:%Y-%m}", lambda: _calendar_month(web, first, today)):
            match = name.fullmatch(e["event"])
            if not match:
                continue
            released = pd.Timestamp(e["date"])
            number = released.month if same else pd.to_datetime(match[1], format="%b").month if match[1] else (first - pd.DateOffset(months=1)).month
            found[pd.Timestamp(released.year - (number > released.month), number, 1)] = float(e["actual"])
        return found

    with ThreadPoolExecutor(FMP_AT_ONCE) as pool:
        found = {k: v for part in pool.map(month, wanted) for k, v in part.items()}
    new = pd.Series(found, dtype=float, index=pd.DatetimeIndex(found))
    return (new if saved is None else merge(saved.data, new)).sort_index(), "M"


DOWNLOADERS = dict(fred=fred, treasury=treasury, yahoo=yahoo, shiller=shiller, oecd=oecd, fed_ebp=fed_ebp, fmp_calendar=fmp_calendar)


def merge(old, new):
    """Old dates are kept; where both have a value the newer download wins."""
    return new.combine_first(old).sort_index()


@dataclass
class Saved(Result):
    checked: date | None = None  # when the metadata was last read
    at: float = 0  # when it was downloaded, in seconds
    asked: str = ""  # what was asked for, to notice an edited series


def _load(cache, id):
    path = cache / f"{id}.pkl"
    if not path.exists():
        return None
    try:
        return Saved(**pd.read_pickle(path))
    except Exception:  # damaged, or written by a pandas this one cannot read
        path.replace(cache / f"{id}.pkl.unreadable")  # it may hold history that cannot be downloaded again
        return None


def _asked(spec):
    return json.dumps([spec.source, {k: v for k, v in spec.params.items() if k != "max_age"}], sort_keys=True, default=str)


def _save(cache, spec, data, freq, fetched, checked):
    cache.mkdir(parents=True, exist_ok=True)
    part = cache / f"{spec.id}.pkl.part"
    pd.to_pickle(dict(data=data, freq=freq, fetched=fetched, checked=checked, at=time.time(), asked=_asked(spec)), part)
    part.replace(cache / f"{spec.id}.pkl")


def fetch_all(specs, cache, keys, today=None, force=False):
    """Every series, by id. Saved copies under a day old are used as they are; `force` downloads those too."""
    today, cache, web = today or date.today(), Path(cache), Web(keys)

    def one(spec):
        saved = _load(cache, spec.id)
        if saved and not force and saved.asked == _asked(spec) and time.time() - saved.at < REUSE_HOURS * 3600:
            return Result(saved.data, saved.freq, saved.fetched)
        try:
            data, freq = DOWNLOADERS[spec.source](web, spec, saved, today)
            if data.empty or not data.notna().to_numpy().any():
                raise ValueError("the source answered but sent no data")
            if spec.params.get("accumulate") and saved:
                data = merge(saved.data, data)
            elif saved and saved.asked == _asked(spec) and isinstance(data, pd.Series) and len(data) < 0.9 * len(saved.data):
                raise ValueError(f"the source sent only {len(data)} values where it used to send {len(saved.data):,}")
            fresh = saved and saved.checked and (today - saved.checked).days < METADATA_DAYS
            _save(cache, spec, data, freq, today, saved.checked if fresh else today)
            return Result(data, freq, today)
        except Exception as e:  # any source can fail in its own way; the deck goes on without it
            error = redact(f"{type(e).__name__}: {e}", keys)[:300]
            return Result(saved.data, saved.freq, saved.fetched, error, True) if saved else Result(None, error=error)

    # FRED calls wait their turn, so start the other sources first
    order = sorted(specs.values(), key=lambda s: s.source == "fred")
    with ThreadPoolExecutor(12) as pool:
        done = dict(zip([s.id for s in order], pool.map(one, order)))
    return {id: done[id] for id in specs}
