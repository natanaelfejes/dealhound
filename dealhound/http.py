"""One polite client: allowlisted hosts, paced per host.

A hiccup (timeout, 5xx) is retried after pauses that double and are never even. "Slow down" (429) is obeyed twice.
A refusal is not repeated: the site rests 10 minutes, then 20, 40, ... up to a day, also between runs, until it answers again.
Every site also has a limit an hour and a day, counted across runs. They are advice: the user may change them or switch them off."""
import json
import math
import os
import random
import re
import sqlite3
import threading
import time

import httpx
from curl_cffi import requests as curl

from .db import home

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36")
MAX_BYTES = 20_000_000
TRIES, HOUR, DAY = 4, 3600, 86400
LIMITS = {"DEALS_PER_HOUR": (HOUR, 150, "an hour"), "DEALS_PER_DAY": (DAY, 300, "a day")}  # Kleinanzeigen refused us after 306 in an hour, and once after 152 in ten minutes
PATIENCE = 60  # seconds a run is willing to wait when a site says for how long
DEADLINE = 60  # seconds one answer may take
PROXY = re.compile(r"(?i:https?)://([^\x00-\x20\x7f@/?#:\\]*(:[^\x00-\x20\x7f@/?#:\\]*)?@)?([\w-]+(\.[\w-]+)*\.?|\[[0-9A-Fa-f:]+\])(:(?P<port>[0-9]{1,5}))?/?", re.A)


CHALLENGE = ("cf-mitigated", "x-amzn-waf-action")


def allowed(host, hosts):
    """In an allowed name "#" stands for a server number, "*" for one name between dots."""
    return any(re.fullmatch(re.escape(h).replace(r"\#", "[0-9]{1,5}").replace(r"\*", "[a-z0-9-]+"), host) for h in hosts)


class Blocked(Exception):
    """The site refused or challenged us. This client stops; a stronger way of reading may take over."""


class Resting(Blocked):
    """The refusal is written down: the site is left alone until the time in the message."""


class Gone(Exception):
    """The ad no longer exists."""


class Hidden(ValueError):
    """The site shows the ad to nobody without an account, or no longer to anybody. It does not say which."""


class CapReached(Exception):
    """The requests of this run, or of this hour or day, are used up. until = when there is room again, if waiting helps."""
    until = 0


def checked(proxy):
    """The libraries repeat an address they do not understand, password included, so they get only one we do."""
    if proxy[:5].lower() == "socks":
        raise ValueError("DEALS_PROXY: SOCKS is not supported yet, use http:// or https://")
    m = PROXY.fullmatch(proxy)
    if not m or not 0 < int(m["port"] or 80) < 65536:
        raise ValueError("DEALS_PROXY: the address must look like http://name:password@server:port; write the characters : / ? # @ % and space in the name and password as %3A %2F %3F %23 %40 %25 %20")
    return proxy


class TooSlow(httpx.ReadTimeout):
    """Asking again would only take as long again."""


def said(e, proxy):
    """curl repeats the address of a proxy it cannot use, password included, so then only the kind of the error is told."""
    return type(e).__name__ if proxy else str(e)


class Chrome(httpx.BaseTransport):
    """Sends one request the way Chrome does. Redirects, cookies and every limit stay with the client above it."""
    KEEP = ("cookie", "referer", "accept-language")  # the rest must be Chrome's own, or the disguise contradicts itself

    def __init__(self, proxy=None):
        self.proxy = proxy
        self.session = curl.Session(impersonate="chrome", discard_cookies=True, trust_env=False, proxy=proxy)

    def handle_request(self, request):
        headers = {k: request.headers[k] for k in self.KEEP if k in request.headers}
        if (accept := request.headers.get("accept", "*/*")) != "*/*":  # only when the caller asked for JSON
            headers["accept"] = accept
        try:
            r = self.session.request(request.method, str(request.url), headers=headers, timeout=25, allow_redirects=False, stream=True)
        except curl.exceptions.RequestException as e:
            raise httpx.TransportError(said(e, self.proxy), request=request) from None
        # curl has already unpacked the body
        kept = [(k, v) for k, v in r.headers.multi_items() if k.lower() not in ("content-encoding", "content-length", "transfer-encoding")]
        return httpx.Response(r.status_code, headers=kept, stream=Body(r, request, self.proxy))

    def close(self):
        self.session.close()


class Body(httpx.SyncByteStream):
    def __init__(self, r, request, proxy):
        self.r, self.request, self.proxy = r, request, proxy

    def __iter__(self):
        try:
            yield from self.r.iter_content()
        except curl.exceptions.RequestException as e:
            raise httpx.TransportError(said(e, self.proxy), request=self.request) from None

    def close(self):
        self.r.close()


class Pace:
    """When a site may be asked again. All readers of one site share it, e.g. Facebook in five countries."""
    def __init__(self):
        self.next, self.lock = 0.0, threading.Lock()


PACE = {}
REMEMBER = threading.Lock()


def grow(first, n, most=DAY):
    """The n-th pause: doubles every time, with up to as much again added so that programs do not return together."""
    return min(most, first * 2 ** n * random.uniform(1, 2))


def memory():
    return home() / ".sites.json"


def refusals():
    """{site: {"n": refusals in a row, "until": when it may be asked again}}"""
    try:
        return {k: {"n": int(v["n"]), "until": float(v["until"])} for k, v in json.loads(memory().read_text(encoding="utf8")).items()}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def remember(site, rest=None):
    # two runs refused in the same instant may lose one record; lock the file if that ever matters
    with REMEMBER:
        known = refusals()
        if known.pop(site, None) is None and rest is None:
            return
        if rest:
            known[site] = rest
        part = memory().with_suffix(f".{os.getpid()}")
        part.write_text(json.dumps(known), encoding="utf8")
        part.replace(memory())


def setting(key, site):
    """(name, value) of the user's setting; the one for a single site wins, as with DEALS_PROXY."""
    return next(((k, os.environ[k].strip()) for k in (f"{key}_{site.upper()}", key) if os.environ.get(k, "").strip()), (key, None))


def limits(site):
    """{setting: requests}, 0 = no limit"""
    found = {}
    for key, (_, advised, _) in LIMITS.items():
        name, v = setting(key, site)
        if v is not None and not re.fullmatch("[0-9]{1,9}", v):
            raise ValueError(f"{name} must be a whole number, 0 = no limit")
        found[name] = advised if v is None else int(v)
    return found


def pause(site):
    """How many times longer than ours the user wants the pauses."""
    name, v = setting("DEALS_PAUSE", site)
    try:
        times = float(v or 1)
    except ValueError:
        times = -1
    if not (times >= 0 and math.isfinite(times)):
        raise ValueError(f"{name} must be a number: 2 = pauses twice as long, 0 = none")
    return times


def rests(site):
    name, v = setting("DEALS_REST", site)
    if v not in (None, "on", "off"):
        raise ValueError(f"{name} must be on or off")
    return v != "off"


class Log:
    """When each site was asked in the last day, shared by all runs. It holds no addresses."""

    def __init__(self, site, limits):
        self.site, self.limits = site, limits

    def ask(self, sql, *values):
        path = home() / ".requests.sqlite"
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        con = None
        try:
            con = sqlite3.connect(path, timeout=30)
            con.execute("CREATE TABLE IF NOT EXISTS requests(site, at)")
            with con:
                return con.execute(sql, values).fetchone()
        except sqlite3.Error as e:
            stop = CapReached(f"cannot count requests, {path}: {e}; if the file is damaged, delete it")
            stop.until = math.inf  # waiting does not help
            raise stop from None
        finally:
            if con:
                con.close()

    def last(self):
        return (self.ask("SELECT max(at) FROM requests WHERE site=? AND at<=?", self.site, time.time()) or [None])[0]

    def check(self):
        full = []
        for (name, most), (span, _, words) in zip(self.limits.items(), LIMITS.values()):
            if not most:
                continue
            now = time.time()
            # the one that has to grow old before there is room again
            row = self.ask("SELECT at FROM requests WHERE site=? AND at>? AND at<=? ORDER BY at DESC LIMIT 1 OFFSET ?", self.site, now - span, now, most - 1)
            if row:
                e = CapReached(f"the limit of {most} request{'s' * (most != 1)} {words} is used up, go on after {time.strftime('%d. %m. %H:%M', time.localtime(row[0] + span + 60))}; the user may change it with {name}")
                e.until = row[0] + span + 60
                full.append(e)
        if full:
            raise max(full, key=lambda e: e.until)

    def add(self):
        now = time.time()
        self.ask("DELETE FROM requests WHERE at<?", now - DAY)
        self.ask("INSERT INTO requests VALUES(?,?)", self.site, now)


class Http:
    """chrome = speak like the browser; fresh = every request is a first visit, for sites that refuse the second one.
    name = the site whose limits hold; without it (photos, exchange rates) only the cap does."""

    def __init__(self, hosts, delay=(2.0, 4.0), cap=150, transport=None, chrome=False, fresh=False, proxy=None, name=""):
        times = pause(name) if name else 1
        delay = tuple(x * times for x in delay)
        self.hosts, self.delay, self.cap, self.chrome, self.fresh = frozenset(hosts), delay, cap, chrome, fresh
        proxy = (os.environ.get("DEALS_PROXY") if proxy is None else proxy) or None  # "" = none, even when there is a general one
        proxy = proxy and checked(proxy)
        if chrome and transport is None:
            transport, proxy = Chrome(proxy), None
        self.wait = False  # wait for the next hour instead of stopping at the hourly limit
        self.was = 0  # refusals in a row before the first answer of this run
        self.count, self.pace, self.site = 0, PACE.setdefault(self.hosts, Pace()), " ".join(sorted(self.hosts))
        self.log, self.rests = name and Log(self.site, limits(name)), not name or rests(name)
        self.client = httpx.Client(
            http2=transport is None, timeout=25, transport=transport, proxy=proxy, trust_env=False,
            headers={"User-Agent": UA, "Accept-Language": "sk,cs;q=0.9,de;q=0.8,en;q=0.7"},
            event_hooks={"request": [self._check], "response": [self._rest]})

    def _check(self, request):  # runs for every hop of a redirect
        if request.url.scheme != "https" or not allowed(request.url.host, self.hosts) or request.url.port is not None or request.url.userinfo:
            raise ValueError(f"address not allowed: {request.url}")
        if self.count >= self.cap:
            raise CapReached(f"cap of {self.cap} requests per run")
        wait = self.pace.next - time.monotonic()
        if self.log:
            self._room()
            if not self.count and (last := self.log.last()):  # the run before this one may have ended a second ago
                wait = max(wait, last + random.uniform(*self.delay) - time.time())
        time.sleep(max(0.0, wait))
        self.count += 1
        if self.log:
            self.log.add()
        self.asked = time.monotonic()

    def _room(self):
        while True:
            try:
                return self.log.check()
            except CapReached as e:
                left = e.until - time.time()
                if not self.wait or left > HOUR + 60:
                    raise
                time.sleep(max(1, left))

    def _rest(self, response=None):
        self.pace.next = time.monotonic() + random.uniform(*self.delay)

    def _challenge(self, r):
        if r.status_code in (401, 403, 429) or self.chrome and r.status_code == 503 or any(h in r.headers for h in CHALLENGE):
            raise Blocked(f"HTTP {r.status_code} {r.url.host}")

    def _read(self, url, params, headers=None):
        """Like client.get, but skips the bodies of redirects and gives up once the unpacked body is too large."""
        if self.fresh:
            self.client.cookies.clear()
        request = self.client.build_request("GET", url, params=params, headers=headers)
        for _ in range(6):
            r = self.client.send(request, stream=True)
            if not r.next_request:
                break
            r.close()
            self._challenge(r)
            request = r.next_request
        else:
            raise httpx.TooManyRedirects(f"too many redirects: {url}", request=request)
        try:
            if "," in r.headers.get("content-encoding", ""):
                raise ValueError(f"response packed more than once: {url}")
            body = bytearray()
            for chunk in r.iter_bytes():
                body += chunk
                if len(body) > MAX_BYTES:
                    raise ValueError(f"response too big: {url}")
                if time.monotonic() - self.asked > DEADLINE:
                    raise TooSlow(f"response takes longer than {DEADLINE} s", request=request)
            headers = [(k, v) for k, v in r.headers.multi_items() if k not in ("content-encoding", "content-length")]
            return httpx.Response(r.status_code, headers=headers, content=bytes(body), request=r.request)
        finally:
            r.close()

    def refused(self, why, wish=0):
        """Also for a reader that got an answer it does not know: get() has cleared the record by then."""
        n = max(self.was, refusals().get(self.site, {"n": 0})["n"])
        until = time.time() + max(grow(600, min(n, 20)), min(wish, DAY))
        remember(self.site, {"n": n + 1, "until": until})
        return Resting(f"{why}; {self._resting(until)}")

    def _resting(self, until):
        return "DEALS_REST is off, so the next run asks it again" if not self.rests else f"the site rests until {time.strftime('%d. %m. %H:%M', time.localtime(until))}"

    def get(self, url, params=None, headers=None, ok=(200,)):
        with self.pace.lock:
            if self.rests and (until := refusals().get(self.site, {"until": 0})["until"]) > time.time():
                raise Resting(f"it refused us recently; {self._resting(until)} (the user may switch this off with DEALS_REST=off)")
            for attempt in range(TRIES):
                try:
                    r = self._read(url, params, headers)
                except httpx.TransportError as e:
                    if attempt == TRIES - 1 or isinstance(e, TooSlow):
                        raise
                    self.pace.next = time.monotonic() + grow(2, attempt)
                    continue
                except Blocked as e:
                    raise self.refused(e) from e
                self._rest()
                if r.status_code in (404, 410):
                    raise Gone(str(r.url))
                if r.status_code != 200 and r.status_code in ok and not (r.status_code == 403 and any(h in r.headers for h in CHALLENGE)):  # the caller knows this answer
                    return r
                if r.status_code == 429:
                    wish = r.headers.get("retry-after", "")
                    wish = int(wish) if re.fullmatch("[0-9]{1,6}", wish) else 0
                    if attempt >= 2 or wish > PATIENCE:
                        raise self.refused(f"HTTP 429 {r.url.host}", wish)
                    self.pace.next = time.monotonic() + max(grow(7.5, attempt), wish * random.uniform(1, 1.5))
                    continue
                try:
                    self._challenge(r)
                    if len(r.content) < 20_000 and re.search(rb'<meta http-equiv="refresh"[^>]*bm-verify=', r.content):
                        raise Blocked(f"verification page {r.url.host}")
                except Blocked as e:
                    raise self.refused(e) from e
                if r.status_code >= 500 and attempt < TRIES - 1:
                    self.pace.next = time.monotonic() + grow(2, attempt)
                    continue
                r.raise_for_status()
                if r.status_code != 200:
                    raise self.refused(f"unexpected HTTP {r.status_code} {r.url.host}")
                self.was = max(self.was, refusals().get(self.site, {"n": 0})["n"])
                remember(self.site)
                return r
