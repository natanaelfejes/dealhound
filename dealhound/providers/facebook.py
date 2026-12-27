"""Facebook Marketplace as a visitor without an account sees it: up to 24 ads around a town per search, no second page.

The seller's name comes with the page and is not kept."""
import datetime as dt
import re
from functools import partial
from pathlib import Path
from urllib.parse import urlsplit

import yaml

from ..filters import distance_km
from ..http import Blocked, Gone, Hidden
from .base import CURRENCY, BaseProvider, Listing, Page
from .shop import scripts

TOWNS = yaml.safe_load((Path(__file__).parent.parent / "rules" / "facebook.yaml").read_text(encoding="utf8"))
SIGNS = {"€": "EUR", "EUR": "EUR", "Kč": "CZK", "CZK": "CZK", "DKK": "DKK", "kr.": "DKK", "kr": "DKK"}
# the last word of a place; a region's own code (W, STMK., NÖ) is not here and belongs to the country we asked about
COUNTRY = {name: code for code, names in {
    "sk": "Slovakia Slovensko Slowakei", "cz": "Czechia Česko Tschechien", "at": "Austria Rakúsko Rakousko Österreich",
    "dk": "Denmark Dánsko Danmark Dänemark", "de": "Germany Nemecko Německo Deutschland Tyskland", "hu": "Hungary Maďarsko Magyarország Ungarn",
    "pl": "Poland Poľsko Polsko Polska Polen", "ch": "Switzerland Švajčiarsko Švýcarsko Schweiz", "it": "Italy Taliansko Itálie Italia Italien",
    "si": "Slovenia Slovinsko Slovenija Slowenien", "ua": "Ukraine Ukrajina", "se": "Sweden Švédsko Sverige Schweden", "no": "Norway Norge",
    "nl": "Netherlands Holandsko Nederland Niederlande", "be": "Belgium Belgien", "fr": "France Francúzsko Frankreich", "lu": "Luxembourg Luxemburg",
    "li": "Liechtenstein", "hr": "Croatia Chorvátsko Hrvatska"}.items() for name in names.split()} | {"Czech Republic": "cz"}
RADIUS_KM = 65  # what the site searches around a town; it cannot be changed without an account


def walk(x):
    if isinstance(x, dict):
        yield x
        x = x.values()
    elif not isinstance(x, list):
        return
    for v in x:
        yield from walk(v)


def photos(nodes):
    return [{"thumb": u, "full": u} for n in nodes if (u := ((n or {}).get("image") or {}).get("uri"))]


class Facebook(BaseProvider):
    hosts, image_hosts = ("www.facebook.com",), ("*.xx.fbcdn.net", "scontent.*.fna.fbcdn.net")
    page_size, max_pages, local, chrome = 24, 1, True, True

    def __init__(self, market, **kw):
        self.name, self.market, self.currency = f"facebook_{market}", market, CURRENCY[market]
        super().__init__(**kw)

    def places(self, hunt):
        towns = [t for t in TOWNS if t["market"] == self.market]
        if not hunt["zones"]:  # with zones only the towns around them: of 3,300 ads six offered delivery, and every town costs a request per word
            return towns
        out = []
        for z in hunt["zones"]:
            by = sorted(((distance_km(z["lat"], z["lon"], t["lat"], t["lon"]), t) for t in towns), key=lambda x: x[0])
            whole = [t for d, t in by if d + z["radius_km"] <= RADIUS_KM][:1]
            out += [t for t in whole or [t for d, t in by if d < z["radius_km"] + RADIUS_KM] if t not in out]
        return out

    def _item(self, x, **kw):
        p, ships = x.get("listing_price") or {}, any("SHIPPING" in t for t in x.get("delivery_types") or [])
        sign = re.search("|".join(map(re.escape, SIGNS)), p.get("formatted_amount") or "")
        currency = p.get("currency") or (SIGNS[sign[0]] if sign else None)
        price = float(p.get("amount") or 0) if currency else 0  # "free" mostly means "ask me"
        return Listing(self.name, str(x["id"]), f"https://www.facebook.com/marketplace/item/{x['id']}/", x["marketplace_listing_title"], market=self.market,
                       price=price or None, currency=currency or self.currency, state="reserved" if x.get("is_pending") else "active", ships=True if ships else None, **kw)

    def search(self, query, hunt, lo, hi, page, zone=None):
        zone = zone or self.places(hunt | {"zones": []})[0]
        html = self.http.get(f"https://www.facebook.com/marketplace/{zone['id']}/search", {"query": query, "minPrice": int(lo), "maxPrice": int(hi)}).text
        lat = re.search(r'"filter_location_latitude":\s*(-?[\d.]+)', html)
        units = [e.get("node") or {} for d in scripts(html, "marketplace_search") for x in walk(d) if isinstance(x.get("marketplace_search"), dict)
                 for e in ((x["marketplace_search"].get("feed_units") or {}).get("edges") or [])]
        if not lat or not units:
            raise Blocked(f"{self.name}: a page without ads that we do not recognise")
        if abs(float(lat[1]) - zone["lat"]) > 0.6:
            raise Blocked(f"{self.name}: Facebook searched another place than {zone['name']}")
        ads = {str(x["id"]): x for x in (u.get("listing") or {} for u in units) if x.get("id") and x.get("marketplace_listing_title")}
        if not ads and not any(u.get("__typename") == "MarketplaceSearchFeedNoResults" for u in units):
            raise Blocked(f"{self.name}: a page without ads that we do not recognise")
        out = []
        for x in ads.values():
            town = (((x.get("location") or {}).get("reverse_geocode") or {}).get("city_page") or {}).get("display_name") or ""
            if not x.get("is_sold") and x.get("is_live", True) and COUNTRY.get(town.split(", ")[-1], self.market) == self.market:  # the neighbours' provider has the rest
                out.append(self._item(x, location=town, images=photos([x.get("primary_listing_photo")])))
        return Page(out, None, ads, size=len(units))

    def detail(self, listing):
        html, x = self.http.get(listing.url).text, {}
        for d in scripts(html, listing.ad_id):
            for part in walk(d):
                if part.get("id") == listing.ad_id:
                    x |= {k: v for k, v in part.items() if v is not None}
        if not x.get("marketplace_listing_title") or not (x.get("redacted_description") or x.get("listing_photos")):
            raise Hidden("Facebook did not show the ad, it may be deleted")
        if x.get("is_sold") or x.get("is_live") is False:
            raise Gone(listing.url)
        place, state = x.get("location") or {}, next((a.get("value") for a in x.get("attribute_data") or [] if str(a.get("value")).startswith(("new", "used"))), None)
        since = x.get("creation_time")
        return self._item(x, description=(x.get("redacted_description") or {}).get("text") or "", location=(x.get("location_text") or {}).get("text") or "",
                          lat=place.get("latitude"), lon=place.get("longitude"), images=photos(x.get("listing_photos") or []),
                          published=dt.datetime.fromtimestamp(since, dt.timezone.utc).isoformat() if since else "",
                          condition=state and ("new" if state == "new" else "used"))

    def parse_url(self, url):
        u = urlsplit(url)
        m = re.match(r"/marketplace/item/(\d+)(?:/|$)", u.path)
        ours = f".{u.hostname}".endswith(".facebook.com")
        return Listing(self.name, m[1], f"https://www.facebook.com/marketplace/item/{m[1]}/", "", market=self.market, currency=self.currency) if m and ours else None


SITES = (partial(Facebook, "sk"), partial(Facebook, "cz"), partial(Facebook, "at"), partial(Facebook, "dk"), partial(Facebook, "de"))
