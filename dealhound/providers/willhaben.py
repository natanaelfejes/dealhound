"""Willhaben.at through the __NEXT_DATA__ JSON its pages carry."""
import json
import re
from urllib.parse import urlsplit

from selectolax.lexbor import LexborHTMLParser

from ..http import Blocked, Gone
from .base import BaseProvider, Listing, Page, parse_price

BASE = "https://www.willhaben.at/iad/"
CONDITION = {"neu": "new", "neuwertig": "used", "gebraucht": "used", "generalüberholt": "refurb",
             "refurbished": "refurb", "ausstellungsstück": "open_box"}


def next_data(html):
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    if not m:
        raise Blocked("willhaben: page without data (the site changed or checks visitors)")
    return json.loads(m[1])["props"]["pageProps"]


def attrs(ad):
    return {a["name"]: a["values"][0] for a in ad["attributes"]["attribute"] if a.get("values")}


def coords(a):
    m = re.fullmatch(r"(-?[\d.]+),(-?[\d.]+)", a.get("COORDINATES", ""))
    return (float(m[1]), float(m[2])) if m else (None, None)


def text(html):
    html = re.sub(r"<br\s*/?>|</p>|</li>|</div>", "\n", html or "")
    return re.sub(r"\n{3,}", "\n\n", LexborHTMLParser(f"<body>{html}</body>").body.text()).strip()


def pictures(ad):
    return [{"thumb": i["mainImageUrl"], "full": i.get("referenceImageUrl") or i["mainImageUrl"]}
            for i in (ad.get("advertImageList") or {}).get("advertImage") or []]


class Willhaben(BaseProvider):
    own = {"keyword", "price_from", "price_to", "rows", "page"}
    name, market = "willhaben", "at"
    hosts, image_hosts, page_size = ("www.willhaben.at",), ("cache.willhaben.at",), 200

    def search(self, query, hunt, lo, hi, page, zone=None):
        r = self.http.get(BASE + "kaufen-und-verkaufen/marktplatz",
                          self.filters(hunt) | {"keyword": query, "PRICE_FROM": int(lo), "PRICE_TO": int(hi),
                           "rows": self.page_size, "page": page + 1})
        return self._page(next_data(r.text)["searchResult"])

    def _page(self, found):
        out = []
        for ad in found["advertSummaryList"]["advertSummary"]:
            a = attrs(ad)
            lat, lon = coords(a)
            out.append(Listing(
                self.name, str(ad["id"]), BASE + a.get("SEO_URL", f"object?adId={ad['id']}"), ad["description"],
                market=self.market, channel="private" if a.get("ISPRIVATE") == "1" else "dealer",
                price=parse_price(a.get("PRICE")), description=a.get("BODY_DYN", ""),
                location=f"{a.get('POSTCODE', '')} {a.get('LOCATION', '')}".strip(), lat=lat, lon=lon,
                state=self._state(ad)))
        return Page(out, found.get("rowsFound"))

    @staticmethod
    def _state(ad):
        s = (ad.get("advertStatus") or {}).get("id", "active")
        if s == "reserved" or "reserviert" in (ad.get("description") or "").lower():
            return "reserved"
        return "active" if s == "active" else "gone"

    def detail(self, listing):
        # the short address only redirects to the long one, so an ad known by its long address costs one request, not two
        own = re.fullmatch(rf"({re.escape(BASE)}kaufen-und-verkaufen/d/[\w-]*-{re.escape(listing.ad_id)}/)(\?.*)?", listing.url)
        try:
            r = self.http.get(own[1]) if own else None
        except Gone:  # a new title changes the long address, only the number stays
            r = None
        r = r or self.http.get(BASE + "object", {"adId": listing.ad_id})
        if r.url.params.get("fromExpiredAdId") == listing.ad_id:  # an expired ad leads to its category
            raise Gone(listing.url)
        ad = next_data(r.text).get("advertDetails")
        if not ad:  # a deleted ad answers 404
            raise Blocked("willhaben: detail without ad data (the site changed or checks visitors)")
        if self._state(ad) == "gone":
            raise Gone(listing.url)
        a, info = attrs(ad), {}
        for i in ad.get("attributeInformation") or []:
            info[i["treeAttributeElement"]["label"]] = [v["label"] for v in i["values"]]
        state = (info.get("Zustand") or [""])[0].lower()
        handover = " ".join(info.get("Übergabe") or []).lower()
        s = ad.get("sellerProfileUserData") or {}
        prices = [o["price"] for o in (ad.get("p2ppOptions") or {}).get("deliveryOptions") or [] if o.get("price")]
        lat, lon = coords(a)
        private = s.get("private", a.get("ISPRIVATE", "1") == "1")
        sid = ad.get("loginUUid") or ad.get("loginId") or ""
        return Listing(
            self.name, listing.ad_id, str(r.url), ad["description"], market=self.market,
            channel="private" if private else "dealer", state=self._state(ad),
            price=parse_price(a.get("PRICE")), condition=CONDITION.get(state), broken=state == "defekt",
            # fields first: the filter reads only the beginning of a very long text
            description="\n".join([*(f"{k}: {', '.join(v)}" for k, v in info.items() if v and k not in ("Zustand", "Übergabe")),
                                   text(a.get("DESCRIPTION"))]),
            location=f"{(ad.get('advertAddressDetails') or {}).get('postCode') or ''} "
                     f"{(ad.get('advertAddressDetails') or {}).get('postalName') or ''}".strip(),
            lat=lat, lon=lon, ships=("versand" in handover) if handover else None,
            protected_payment=bool(prices), shipping=min(prices) if prices else None,
            published=ad.get("firstPublishedDate") or "", seller_key=f"{self.name}:{sid}" if sid else "",
            seller={"since": (s.get("registerDate") or "")[:10],
                    "ads": s.get("activeAdCount"), "login_id": ad.get("loginId")},
            images=pictures(ad))

    def seller(self, listing):
        if listing.channel != "private" or not listing.seller.get("login_id"):
            return {}
        try:
            r = self.http.get(BASE + f"kaufen-und-verkaufen/verkaeuferprofil/{int(listing.seller['login_id'])}")
        except Gone:  # seller without a public profile; says nothing about the ad
            return {}
        return self._trust(next_data(r.text))

    @staticmethod
    def _trust(data):
        t = data.get("trustSignals") or {}
        f = (t.get("reputation") or {}).get("feedback") or {}
        return {"rating_score": f.get("overallScore"), "rating_count": f.get("receivedCount") or 0,
                "reply_time": t.get("replyTime")}

    def by_seller(self, listing):
        if not listing.seller.get("login_id"):
            raise ValueError("seller without an identifier")
        data = next_data(self.http.get(BASE + f"kaufen-und-verkaufen/verkaeuferprofil/{int(listing.seller['login_id'])}").text)
        return self._page(data["searchResult"]), self._trust(data)

    def parse_url(self, url):
        u = urlsplit(url)
        m = re.search(r"-(\d{6,})/?$", u.path) or re.search(r"adId=(\d{6,})", u.query)
        ours = u.hostname in ("www.willhaben.at", "willhaben.at")
        return Listing(self.name, m[1], url, "", market=self.market) if m and ours else None


SITES = (Willhaben,)
