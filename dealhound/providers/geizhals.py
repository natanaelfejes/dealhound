"""Geizhals.at: cheapest new price per product. Warranty and shop stay unknown until checked by hand."""
import re
from urllib.parse import urljoin

from selectolax.lexbor import LexborHTMLParser

from ..http import Blocked
from .base import BaseProvider, Listing, Page, parse_price


class Geizhals(BaseProvider):
    name, market = "geizhals", "at"
    hosts, conditions, prices = ("geizhals.at",), ("new",), True

    def search(self, query, hunt, lo, hi, page, zone=None):
        if page:
            return []
        html = self.http.get("https://geizhals.at/", {"fs": query, "hloc": "at"}).text
        items = LexborHTMLParser(html).css(".galleryview__item")
        out, known = [], 0
        for i in items:
            link, price = i.css_first("a.galleryview__name-link"), i.css_first(".galleryview__price-link .price")
            m = re.search(r"-([av]\d+)\.html", (link.attributes.get("href") or "") if link else "")
            known += bool(m)
            if m and price:
                out.append(Listing(self.name, m[1], urljoin("https://geizhals.at/", link.attributes["href"]), link.text(strip=True), market=self.market,
                                   channel="shop", condition="new", price=parse_price(price.text())))
        if not known and "leider keine Ergebnisse" not in html:
            raise Blocked("geizhals: a page without offers that we do not recognise")
        priced = sum(x.price is not None for x in out)
        odd = known > 2 * priced
        return Page(out, note=f"{known - priced} of {known} products have no price, the site has probably changed" if odd else None, odd=odd)


SITES = (Geizhals,)
