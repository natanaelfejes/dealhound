"""Kleinanzeigen.de from its server-rendered HTML."""
import datetime as dt
import json
import re
from urllib.parse import quote, urlsplit

from selectolax.lexbor import LexborHTMLParser

from ..http import Blocked, Gone
from .base import BaseProvider, Listing, Page, parse_price, plain
from .willhaben import text

BASE = "https://www.kleinanzeigen.de"
# The site publishes a badge instead of a score; the numbers only place it on the 0..1 scale.
BADGES = {"top": 0.95, "ok": 0.8, "na ja": 0.5, "naja": 0.5}


def clean(node):
    return re.sub(r"\s+", " ", node.text()).strip() if node else ""


def condition(state):
    """The site's own Zustand field, lower case."""
    if "überholt" in state or "refurb" in state:
        return "refurb"
    return "new" if re.match(r"neu\b", state) else "used" if state else None


def unpack(v):
    """Astro's [type, value] encoding: 1 = list, 0 = plain value or object."""
    kind, x = v[0], v[1] if len(v) > 1 else None
    if kind == 1:
        return [unpack(i) for i in x]
    return {k: unpack(i) for k, i in x.items()} if kind == 0 and isinstance(x, dict) else x


class Kleinanzeigen(BaseProvider):
    own = set()
    delay = (10.0, 15.0)  # refused us after 152 requests in ten minutes; 100 at 15 to 30 s passed

    def accepts(self, f):
        attributes = f.get("attributes", [])
        return (not f or not set(f) - {"category", "attributes"} and plain(r"[a-z0-9-]+/c\d+", f.get("category"))
                and isinstance(attributes, list) and all(plain(r"[a-z0-9_]+\.[a-z0-9_]+:[A-Za-z0-9_.,-]+", a) for a in attributes))

    name, market = "kleinanzeigen", "de"
    hosts, image_hosts, page_size = ("www.kleinanzeigen.de",), ("img.kleinanzeigen.de",), 25
    past_end = False

    def search(self, query, hunt, lo, hi, page, zone=None):
        words = quote("-".join(re.findall(r"\w+", query.lower())))
        nth = f"seite:{page + 1}/" if page else ""
        f = self.filters(hunt)
        slug, code = f["category"].split("/") if f else ("", "")
        r = self.http.get(f"{BASE}/s-{slug and slug + '/'}anzeige:angebote/preis:{int(lo)}:{int(hi)}/{nth}{words}/k0"
                          + "+".join([code, *f.get("attributes", [])]))
        tree = LexborHTMLParser(r.text)
        cards = tree.css("article[data-adid]")
        if not cards and "keine Ergebnisse" in r.text:
            return Page([], 0)
        if not cards:
            raise Blocked("kleinanzeigen: page without results (the site changed or checks visitors)")
        return self._page(cards, r.text)

    def _page(self, cards, html):
        out = []
        for c in cards:
            a = c.css_first("h2 a, h3 a")
            url = c.attributes.get("data-href") or ""
            if not a or not url.startswith("/s-anzeige/"):
                continue
            ps = [clean(p) for p in c.css("p")]
            price = next((p for p in ps if re.match(r"(?:Ab )?[\d.]+(?:,\d\d)? ?€", p)), None)
            ld = c.css_first('script[type="application/ld+json"]')
            out.append(Listing(
                self.name, c.attributes["data-adid"], BASE + url, clean(a), market=self.market, price=parse_price(price),
                description=self._teaser(ld.text()) if ld else "",
                location=next((s for n in c.css("span, .aditem-main--top--left") if re.match(r"\d{5} ", s := clean(n))), ""),
                ships=True if "Versand möglich" in clean(c) else None))
        if not out:
            raise Blocked("kleinanzeigen: ads in an unknown shape (the site changed)")
        total = re.search(r"\d[\d.]* - \d[\d.]* von (\d[\d.]*)", html.split("<article")[0])  # sellers write only inside articles
        return Page(out, int(total[1].replace(".", "")) if total else None, [c.attributes["data-adid"] for c in cards])

    @staticmethod
    def _teaser(raw):
        try:
            return str(json.loads(raw).get("description") or "")
        except (ValueError, AttributeError):
            return ""

    def detail(self, listing):
        r = self.http.get(listing.url)
        if listing.ad_id not in r.url.path:  # removed ads redirect to a category or the front page
            if r.url.path == "/" or r.url.path.startswith("/s-"):
                raise Gone(listing.url)
            raise Blocked(f"kleinanzeigen: instead of the ad came the page {r.url.path[:40]}")
        t = LexborHTMLParser(r.text)
        f = self._island(t) or self._classic(t, r.text)  # the site serves either layout at random
        if not f:
            if "viewad-" in r.text:
                raise ValueError("unknown shape of the ad")
            raise Blocked("kleinanzeigen: detail without data (the site changed or checks visitors)")
        if f["gone"]:
            raise Gone(listing.url)
        # the seller picks the name, so every fact comes from its own element, never from the block's text
        since = re.fullmatch(r"(?:Aktiv seit )?(\d\d)\.(\d\d)\.(\d{4})", f["since"] or "")
        mood = re.fullmatch(r"(TOP|OK|Na ja|Naja) Zufriedenheit", clean(t.css_first('#viewad-contact a[href*="/nutzerbewertung/"]')), re.I)
        state = f["info"].get("Zustand", "").lower()
        ship = f["ship"]
        cost = re.search(r"([\d.,]+) ?€", ship)
        cost = parse_price(cost[1]) if cost else None
        return Listing(
            self.name, listing.ad_id, listing.url, f["title"], market=self.market,
            channel="dealer" if f["dealer"] else "private", price=f["price"],
            condition=condition(state),
            broken="defekt" in state, state="reserved" if f["reserved"] else "active",
            description="\n".join([text(f["html"]), *(f"{k}: {v}" for k, v in f["info"].items())]),
            location=f["location"], lat=f["lat"], lon=f["lon"],
            ships="versand" in ship.lower() if ship else None,
            shipping=cost + f["fee"] if cost is not None else None, protected_payment=f["protected"],
            published=f["posted"], seller_key=f"{self.name}:{f['user']}" if f["user"] else "",
            seller={"badge": mood[0] if mood else None,
                    "since": dt.date(*map(int, reversed(since.groups()))).isoformat() if since else None,
                    "rating_score": BADGES[mood[1].lower()] if mood else None},
            images=[{"thumb": u + "?rule=$_35.AUTO", "full": u + "?rule=$_57.AUTO"} for u in dict.fromkeys(f["photos"])])

    @staticmethod
    def _island(t):
        """New layout: the whole ad sits in one component's props."""
        for n in t.css("astro-island[props]"):
            raw = n.attributes["props"]
            if "userDetails" not in raw:
                continue
            d = {k: unpack(v) for k, v in json.loads(raw).items()}.get("data") or {}
            if "userDetails" not in d:
                continue
            u, geo, st, price = d["userDetails"], d.get("locationSearchParameters") or {}, d.get("adStatus") or {}, d.get("price") or {}
            return {
                "title": d["title"], "html": d.get("description") or "", "price": price.get("amount"),
                "info": {a["localizedName"]: a["localizedValue"] for a in d.get("localizedAttributes") or []},
                "gone": bool(st.get("deletedOrExpiredAd") or st.get("paused") or st.get("soldAd") or st.get("sold")),
                "reserved": any(v is True and "reserved" in k.lower() for k, v in st.items()),
                "dealer": bool(u.get("commercial")), "user": u.get("userId"),
                "since": u.get("userSince"),
                "location": geo.get("location") or "", "lat": geo.get("latitude"), "lon": geo.get("longitude"),
                "ship": d.get("shippingHeader") or "", "protected": bool(d.get("securePayment")),
                "fee": (d.get("buyerFeeInEuroCent") or 0) / 100, "posted": d.get("formattedCreationDate") or "",
                "photos": [i["thumbnailUrl"].split("?")[0] for i in (d.get("imageDetails") or {}).get("imageList") or []]}
        return None

    @staticmethod
    def _classic(t, html):
        title, desc = t.css_first("#viewad-title"), t.css_first("#viewad-description-text")
        if not title or not desc:
            return None
        info = {}
        for li in t.css(".addetailslist--detail"):
            if v := li.css_first(".addetailslist--detail--value"):
                info[clean(li).removesuffix(clean(v)).strip()] = clean(v)
        # badge class known from the site's markup, not yet seen on a live reserved ad
        badge = " ".join(clean(n) for n in t.css(".pvap-reserved-title")
                         if "is-hidden" not in (n.attributes.get("class") or "")).lower()
        contact = t.css_first("#viewad-contact")
        about = [clean(n) for n in contact.css(".userprofile-vip-details-text")] if contact else []
        link = contact.css_first('a[href*="userId="]') if contact else None
        user = re.search(r"userId=(\d+)", link.attributes["href"]) if link else None
        geo = {m.attributes["property"]: m.attributes.get("content") for m in t.css('meta[property^="og:l"]')}
        posted = re.search(r"\d\d\.\d\d\.\d{4}", clean(t.css_first("#viewad-extra-info")))
        return {
            "title": clean(title), "html": desc.html, "price": parse_price(clean(t.css_first("#viewad-price"))), "info": info,
            "gone": bool(re.search("gelöscht|verkauft", badge)), "reserved": "reserviert" in badge,
            "dealer": any(a.startswith("Gewerblich") for a in about),
            "since": next((a for a in about if a.startswith("Aktiv seit")), None), "user": user[1] if user else None,
            "location": clean(t.css_first("#viewad-locality")),
            "lat": float(geo["og:latitude"]) if geo.get("og:latitude") else None,
            "lon": float(geo["og:longitude"]) if geo.get("og:longitude") else None,
            "ship": clean(t.css_first(".boxedarticle--details--shipping")), "protected": None, "fee": 0,
            "posted": posted[0] if posted else "",
            "photos": re.findall(r'data-imgsrc="(https://img\.kleinanzeigen\.de/[^"?]+)', html)}

    def by_seller(self, listing):
        user = listing.seller_key.partition(":")[2]
        if not re.fullmatch(r"\d+", user):
            raise ValueError("seller without an identifier")
        r = self.http.get(f"{BASE}/s-bestandsliste.html", {"userId": user})
        cards = LexborHTMLParser(r.text).css("article[data-adid]")
        if not cards:  # we came from one of the seller's ads, so an empty profile is not a fact
            raise Blocked("kleinanzeigen: profile without ads (the site changed or checks visitors)")
        return self._page(cards, r.text), {}

    def parse_url(self, url):
        u = urlsplit(url)
        m = re.match(r"/s-anzeige/(?:[^/]*/)?(\d{6,})(-\d+-\d+)?", u.path)
        if not m or u.hostname not in ("www.kleinanzeigen.de", "kleinanzeigen.de"):
            return None
        return Listing(self.name, m[1], f"{BASE}{u.path}", "", market=self.market)


SITES = (Kleinanzeigen,)
