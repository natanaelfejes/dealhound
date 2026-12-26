"""Bazoš SK/CZ through the JSON API of its mobile app."""
import email.utils
import re
from functools import partial
from urllib.parse import urlsplit

from ..http import Blocked, Gone
from .base import BaseProvider, Listing, Page, parse_price


class Bazos(BaseProvider):
    page_size = 100  # 200 returns every ad many times over

    def __init__(self, tld, **kw):
        self.tld = self.market = tld
        self.name = f"bazos_{tld}"
        self.currency = {"sk": "EUR", "cz": "CZK"}[tld]
        self.host = f"www.bazos.{tld}"
        self.hosts = self.image_hosts = (self.host,)
        super().__init__(**kw)

    def _api(self, endpoint, **params):
        d = self.http.get(f"https://{self.host}/api/v1/{endpoint}.php", params).json()
        if not (isinstance(d, dict) and "status" in d if endpoint == "ad-detail-2" else isinstance(d, list)):
            raise Blocked(f"{self.name}: unknown shape of the response")
        return d

    def places(self, hunt):  # the site sorts by distance, it never leaves anything out
        return not hunt["allow_shipping_private"] and hunt["zones"] or [None]

    def search(self, query, hunt, lo, hi, page, zone=None):
        params = {"query": query, "offset": page * self.page_size, "limit": self.page_size,
                  "price_from": int(lo), "price_to": int(hi)}
        if zone:
            params |= {"sort": "distance", "latitude": zone["lat"], "longitude": zone["lon"]}
        return self._page(self._api("ads", **params))

    def _page(self, rows):
        return Page(Listing(self.name, x["id"], x["url"], x["title"], market=self.market,
                            price=parse_price(x["price_formatted"]), currency=x.get("currency") or self.currency,
                            location=x.get("locality") or "")
                    for x in rows)

    def detail(self, listing):
        d = self._api("ad-detail-2", ad_id=listing.ad_id, edit="false")
        if d.get("status") not in ("active", "reserved"):
            raise Gone(listing.url)
        when = email.utils.parsedate_to_datetime(d["from"]).isoformat() if d.get("from") else ""
        phone, mail = d.get("phone_id") or "", d.get("email_id") or ""
        price = parse_price(d.get("price")) or parse_price(d.get("price_formatted"))
        return Listing(
            self.name, listing.ad_id, d["url"], d["title"], market=self.market, state=d["status"],
            price=price, currency=d.get("currency") or self.currency,
            description=(d.get("description") or "").replace("\r\n", "\n"),
            location=f"{d.get('zip_code') or ''} {d.get('locality') or ''}".strip(),
            lat=float(d["latitude"]) if d.get("latitude") else None,
            lon=float(d["longitude"]) if d.get("longitude") else None, published=when,
            seller_key=f"{self.name}:{phone or 'mail-' + mail}" if phone or mail else "",
            seller={"phone_id": phone, "email_id": mail,
                    "ads": int(d.get("user_ads_count") or 0),
                    "rating_count": int(d.get("user_reviews_count") or 0)},
            images=[{"full": u, "thumb": re.sub(r"/img/(\d+)/", r"/img/\1t/", u)}
                    for u in d.get("images") or []])

    def seller(self, listing):
        s = listing.seller
        if not s.get("rating_count"):
            return {}
        rows = self._api("ratings", offset=0, limit=20, phone_id=s["phone_id"], email_id=s["email_id"])
        good = sum(r.get("type") == "positive" for r in rows)
        return {"rating_score": good / len(rows) if rows else None,
                "reviews": [{"type": r.get("type"), "date": r.get("from"), "text": r.get("message")} for r in rows]}

    def by_seller(self, listing):
        ids = {k: listing.seller.get(k) or "" for k in ("phone_id", "email_id")}
        if not any(ids.values()):
            raise ValueError("seller without an identifier")
        return self._page(self._api("ads", offset=0, limit=50, **ids)), {}

    def parse_url(self, url):
        u = urlsplit(url)
        m = re.match(r"/inzerat/(\d+)(/|$)", u.path)
        ours = f".{u.hostname}".endswith(f".bazos.{self.tld}")
        return Listing(self.name, m[1], url, "", market=self.market, currency=self.currency) if m and ours else None


SITES = (partial(Bazos, "sk"), partial(Bazos, "cz"))
