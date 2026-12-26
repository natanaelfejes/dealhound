"""The contract every marketplace plugin implements."""
import os
import re
from dataclasses import dataclass, field
from functools import cached_property

from ..http import Http

CURRENCY = {"sk": "EUR", "cz": "CZK", "at": "EUR", "dk": "DKK", "de": "EUR"}


@dataclass
class Listing:
    platform: str
    ad_id: str
    url: str
    title: str
    market: str = ""
    channel: str = "private"          # private | dealer | shop
    price: float | None = None
    currency: str = "EUR"
    condition: str | None = None      # new | open_box | refurb | used; None = infer from text
    state: str | None = None          # active | reserved | gone; None = this page does not say
    description: str = ""
    location: str = ""
    lat: float | None = None
    lon: float | None = None
    ships: bool | None = None
    protected_payment: bool | None = None
    shipping: float | None = None     # listing currency
    published: str = ""
    seller_key: str = ""
    seller: dict = field(default_factory=dict)
    images: list = field(default_factory=list)  # [{"thumb": url, "full": url}]
    warranty_months: int | None = None
    warranty_source: str = ""
    return_days: int | None = None
    broken: bool = False

    @property
    def id(self):
        return f"{self.platform}:{self.ad_id}"


class Page(list):
    """One result page. total = results the site reports, None when it does not say;
    ids = every ad on the page, also those left out of the list (wanted, sold); note = why this is not the answer to the query;
    size = places on the page when some hold no ad; odd = the reader no longer understands most of the page."""

    def __init__(self, found=(), total=None, ids=None, note=None, size=None, odd=False):
        super().__init__(found)
        self.total = total if type(total) is int and total >= 0 else None
        self.ids = [x.ad_id for x in self] if ids is None else list(ids)
        self.size, self.odd = size or len(self.ids), odd
        self.note = note


def parse_price(text):
    """'19 999 Kč', '3.550 kr.', '€ 529,99' -> float; 'Dohodou' -> None."""
    m = re.search(r"\d[\d\s.,\u00a0\u202f]*", str(text or ""))
    if not m:
        return None
    s = re.sub(r"\s", "", m[0]).rstrip(".,")
    dec = re.search(r"[.,](\d{1,2})$", s)
    whole = re.sub(r"[.,]", "", s[:dec.start()] if dec else s)
    return float(f"{whole}.{dec[1]}" if dec else whole)


def plain(pattern, v):
    return type(v) in (str, int, bool) and re.fullmatch(pattern, str(v))


class BaseProvider:
    """A site is one file: a subclass and a tuple SITES of what makes it (docs: sbazar.py for classifieds, alza.py for a shop)."""
    name = market = ""  # market = country, two letters
    prices = False  # True = shop prices to check by hand, False = ads we judge
    tip = ""  # what an agent should know before searching here
    own = None  # our own search parameters; naming them lets hunt.yaml add any other filter of the site
    currency = "EUR"
    hosts: tuple = ()
    image_hosts: tuple = ()
    page_size = 30
    max_pages = 50  # as many as the site shows for one search
    local = False  # every place in places() is a list of its own, not another order of the same one
    conditions = ()  # what a price list sells; classifieds sell everything
    chrome = fresh = False  # see Http
    delay = (2.0, 4.0)  # seconds between two requests
    cap = 150  # requests in one run
    past_end = True  # a page after the last one is known to come back empty, so it may be asked for

    @cached_property
    def http(self):
        """Made at the first request. DEALS_PROXY_<SITE> beats DEALS_PROXY; an empty value means none."""
        return Http(self.hosts, self.delay, self.cap, chrome=self.chrome, fresh=self.fresh, proxy=os.environ.get(f"DEALS_PROXY_{self.name.upper()}"), name=self.name)

    def accepts(self, f):
        """Are these filters from hunt.yaml safe to put in the address?"""
        return all(plain("[A-Za-z_]+", k) and k.lower() not in self.own
                   and all(plain("[A-Za-z0-9_.:/-]+", x) for x in (v if isinstance(v, list) else [v])) for k, v in f.items())

    def filters(self, hunt):
        """This site's own filters from hunt.yaml."""
        f = (hunt.get("portal_filters") or {}).get(self.name) or {}
        return {k: str(v).lower() if isinstance(v, bool) else v for k, v in f.items()}

    def __init__(self, http=None, cap=None):
        self.cap = cap or self.cap
        if http:
            self.http = http

    @property
    def site_key(self):  # how Http remembers a refusal
        return " ".join(sorted(self.hosts))

    def places(self, hunt):
        """Where to search: one entry per run of the query. [None] = the whole country, [] = nothing in reach of the zones."""
        return [None]

    def search(self, query, hunt, lo, hi, page, zone=None):
        """One result Page of Listings. lo/hi are in the site's currency; page starts at 0."""
        raise NotImplementedError

    def detail(self, listing):
        """Full Listing. Raises Gone when the ad was sold or removed."""
        raise NotImplementedError

    def seller(self, listing):
        """Extra seller facts to merge into listing.seller. May cost a request."""
        return {}

    def by_seller(self, listing):
        """(Page of the seller's ads, facts about the seller); None when the site hides it from visitors."""
        return None

    def parse_url(self, url):
        """A stub Listing when the URL belongs to this site, else None."""
        return None
