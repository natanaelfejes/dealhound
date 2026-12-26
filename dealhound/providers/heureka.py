"""Heureka: the lowest price of a product across shops."""
from functools import partial
from urllib.parse import quote, urljoin

from .base import parse_price
from .shop import Shop, cards, text


class Heureka(Shop):
    site, conditions, nothing = "heureka", ("new",), "nezodpovedajú žiadne|neodpovídají žádné"

    def __init__(self, market, **kw):
        self.hosts = (f"www.heureka.{market}", f"*.heureka.{market}")
        super().__init__(market, **kw)

    def ask(self, query, lo, hi):
        return self.http.get(f"https://{self.hosts[0]}/", {"h[fraze]": query}).text

    def read(self, html):
        base = f"https://{self.hosts[0]}/"
        for c in cards(html, "[data-product-id]"):
            title = text(c.css_first("h3"))
            if not title:
                yield False
                continue
            links = (urljoin(base, a.attributes.get("href") or "").split("#")[0] for a in c.css("a"))
            # links to single shops go through a click counter; without a product page the search for its name is the better address
            url = next((u for u in links if self.ours(u) and "exit-click" not in u), f"{base}?h%5Bfraze%5D={quote(title)}")
            yield self.offer(c.attributes["data-product-id"], url, title, parse_price(text(c.css_first("[data-testid=ProductPrice]"))))


SITES = (partial(Heureka, "sk"), partial(Heureka, "cz"))
