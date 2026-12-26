"""Alza.sk and Alza.cz, also its unpacked and used pieces."""
import re
from functools import partial
from urllib.parse import urljoin

from ..filters import norm
from .base import parse_price
from .shop import Shop, cards, text


class Alza(Shop):
    site, conditions, nothing = "alza", ("new", "open_box", "used"), "phase-not-found-info"

    def __init__(self, market, **kw):
        self.hosts = (f"www.alza.{market}",)
        super().__init__(market, **kw)

    def ask(self, query, lo, hi):
        return self.http.get(f"https://{self.hosts[0]}/search.htm", {"exps": query}).text

    def read(self, html):
        for c in cards(html, "[data-code][data-id]"):
            a, stock = c.css_first("a.name"), norm(text(c.css_first(".avlVal, .stock")))
            condition = ("used" if stock.startswith("pouzit") else "open_box" if stock.startswith(("rozbal", "zanov")) else "new")
            if not a or not stock:
                yield False
                continue
            if not re.match("na sklad|skladom|skladem|rozbal|zanov|pouzit", stock):  # sold out, or only announced
                yield None
                continue
            yield self.offer(c.attributes["data-id"], urljoin(f"https://{self.hosts[0]}/", a.attributes.get("href") or "").split("?")[0], text(a),
                             parse_price(text(c.css_first(".js-price-box__primary-price__value"))), condition)


SITES = (partial(Alza, "sk"), partial(Alza, "cz"))
