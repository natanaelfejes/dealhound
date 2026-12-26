"""DBA.dk through the JSON its pages carry. Private profiles, ratings and MitID need a login: they stay unknown."""
import base64
import json
import re
from urllib.parse import urlsplit

from ..http import Blocked, Gone
from .base import BaseProvider, Listing, Page

BASE = "https://www.dba.dk/recommerce/forsale/"


def results(html):
    m = re.search(r"data-react-query-state[^>]*>\s*([A-Za-z0-9+/=]+)", html)
    for q in json.loads(base64.b64decode(m[1]))["queries"] if m else []:
        data = q["state"].get("data")
        if isinstance(data, dict) and "docs" in data:
            return data
    raise Blocked("dba: page without results (the site changed or checks visitors)")


def item(html):
    m = re.search(r"__staticRouterHydrationData\s*=\s*JSON\.parse\(", html)
    if m:
        data = json.loads(json.JSONDecoder().raw_decode(html[m.end():])[0])
        if found := (data.get("loaderData") or {}).get("item-recommerce"):
            return found
        raise ValueError("detail without ad data")
    raise Blocked("dba: detail without data (the site changed or checks visitors)")


def condition(label):
    """(condition, broken) from the site's own Stand field."""
    s = label.lower()
    if "defekt" in s or "reparation" in s:
        return "used", True
    if not s:
        return None, False
    return ("refurb" if "istandsat" in s else "new" if s.startswith(("ny", "helt ny")) else "used"), False


class Dba(BaseProvider):
    own = {"q", "price_from", "price_to", "page"}
    name, market, currency = "dba", "dk", "DKK"
    hosts, image_hosts, page_size = ("www.dba.dk",), ("images.dbastatic.dk",), 50

    def search(self, query, hunt, lo, hi, page, zone=None):
        r = self.http.get(BASE + "search", self.filters(hunt) | {"q": query, "price_from": int(lo), "price_to": int(hi), "page": page + 1})
        data, out = results(r.text), []
        for d in data["docs"]:
            flags, pos = d.get("flags") or [], d.get("coordinates") or {}
            if d.get("trade_type", "Til salg") != "Til salg" or "sold" in flags:
                continue
            price = d.get("price") or {}
            out.append(Listing(
                self.name, str(d["ad_id"]), f"{BASE}item/{int(d['ad_id'])}", d["heading"], market=self.market,
                channel="dealer" if "retailer" in flags else "private", price=price.get("amount"),
                currency=price.get("currency_code") or self.currency, location=d.get("location") or "",
                lat=pos.get("lat"), lon=pos.get("lon"), ships="shipping_exists" in flags or None))
        size = (data.get("metadata") or {}).get("result_size") or {}
        return Page(out, size.get("match_count"), [str(d["ad_id"]) for d in data["docs"]])

    def detail(self, listing):
        page = item(self.http.get(f"{BASE}item/{listing.ad_id}").text)
        d, shop, deal = page["itemData"], page.get("shopProfileData") or {}, page.get("transactableData") or {}
        meta = d.get("meta") or {}
        if meta.get("isInactive") or d.get("disposed"):  # the page itself still answers 200
            raise Gone(listing.url)
        extras = {e["id"]: str(e.get("value") or "") for e in d.get("extras") or []}
        cond, broken = condition(extras.get("condition", ""))
        pos = (d.get("location") or {}).get("position") or {}
        fee = json.dumps(page.get("transactableUiData") or {}, ensure_ascii=False)
        fee = re.search(r"Fragt fra ([\d.,]+)\s*kr\.(?: \+ Tryg betaling ([\d.,]+)\s*kr)?", fee.replace("\u00a0", " "))
        fees = [float(x.rstrip(".,").replace(".", "").replace(",", ".")) for x in fee.groups() if x] if fee else []
        protected = bool(deal.get("transactable"))
        facts = [f"{e.get('label')}: {e.get('value')}" for e in d.get("extras") or [] if e.get("value")]
        owner = meta.get("ownerId")
        return Listing(
            self.name, listing.ad_id, listing.url, d["title"], market=self.market,
            channel="dealer" if shop or not meta.get("userOwner", True) else "private",
            price=d.get("price"), currency=self.currency, condition=cond, broken=broken,
            description="\n".join([d.get("description") or "", *facts]),
            location=(d.get("location") or {}).get("postalName") or listing.location, lat=pos.get("lat"), lon=pos.get("lng"),
            ships=True if deal.get("eligibleForShipping") else None, protected_payment=protected,
            shipping=sum(fees) or None, published=meta.get("edited") or "",
            seller_key=f"{self.name}:{owner}" if owner else "",
            seller={"verified_id": shop.get("isVerifiedByNationalIdentityNumber")},
            images=[{"thumb": i["uri"].replace("/default/", "/480w/"), "full": i["uri"].replace("/default/", "/1600w/")}
                    for i in d.get("images") or []])

    def parse_url(self, url):
        u = urlsplit(url)
        m = re.search(r"/item/(\d{5,})", u.path)
        if not m or u.hostname not in ("www.dba.dk", "dba.dk"):
            return None
        return Listing(self.name, m[1], f"{BASE}item/{m[1]}", "", market=self.market, currency=self.currency)


SITES = (Dba,)
