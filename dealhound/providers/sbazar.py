"""Sbazar.cz through its public JSON. The site has no seller ratings; the seller's name is not kept."""
import re
from urllib.parse import urlsplit

from ..http import Blocked, Gone
from .base import BaseProvider, Listing, Page

API = "https://www.sbazar.cz/api/v1/items/"


class Sbazar(BaseProvider):
    name, market, currency = "sbazar", "cz", "CZK"
    hosts, image_hosts, page_size = ("www.sbazar.cz",), ("d#-a.sdn.cz",), 100

    def _api(self, path, **params):
        try:
            return self.http.get(API + path, params or None).json()
        except ValueError as e:
            raise Blocked("sbazar: the response is not JSON") from e

    def _item(self, x, **kw):
        loc = x.get("locality") or {}
        place = ", ".join(dict.fromkeys(filter(None, (loc.get("municipality"), loc.get("citypart")))))
        return Listing(self.name, str(x["id"]), f"https://www.sbazar.cz/inzerat/{x['seo_name']}", x["name"], market=self.market,
                       price=None if x.get("price_by_agreement") or not x.get("price") else float(x["price"]),
                       currency=self.currency, state="reserved" if x.get("is_reserved") else "active",
                       location=f"{loc.get('zip') or ''} {place}".strip(), **kw)

    def _page(self, **params):
        d = self._api("search", limit=self.page_size, **params)
        if "results" not in d or "pagination" not in d:
            raise Blocked("sbazar: unknown shape of the response")
        return Page([self._item(x) for x in d["results"]], d["pagination"].get("total"))

    def search(self, query, hunt, lo, hi, page, zone=None):
        return self._page(phrase=query, price_from=int(lo), price_to=int(hi), offset=page * self.page_size)

    def detail(self, listing):
        d = self._api(listing.ad_id)
        d = d.get("result", d)
        if "status" not in d:
            raise Blocked("sbazar: unknown shape of the response")
        if d["status"] != "active" or d.get("deactivation_reason"):
            raise Gone(listing.url)
        user = d.get("user") or {}
        since = user.get("ubox_created_date")
        photos = [("https:" + i["url"] if i["url"].startswith("//") else i["url"]) for i in d.get("images") or []]
        return self._item(
            d, description=(d.get("description") or "").replace("\r\n", "\n"), published=d.get("create_date") or "",
            seller_key=f"{self.name}:{user['id']}" if user.get("id") else "", seller={"since": since} if since else {},
            images=[{"full": f"{u}?fl=exf|res,606,606,3|webp,75", "thumb": f"{u}?fl=exf|res,303,303,3|webp,75"} for u in photos])

    def by_seller(self, listing):
        uid = (listing.seller_key or "").removeprefix(f"{self.name}:")
        if not re.fullmatch(r"[0-9]+", uid):
            raise ValueError("seller without an identifier")
        return self._page(user_id=uid, offset=0), {}

    def parse_url(self, url):
        u = urlsplit(url)
        m = re.match(r"/inzerat/(\d+)(?:[-/]|$)", u.path)
        ours = u.hostname in ("sbazar.cz", "www.sbazar.cz")
        return Listing(self.name, m[1], url, "", market=self.market, currency=self.currency) if m and ours else None


SITES = (Sbazar,)
