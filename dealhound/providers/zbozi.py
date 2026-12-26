"""Zboží.cz: the lowest price of a product across shops."""
import json
import re
from urllib.parse import urljoin

from .shop import Shop


class Zbozi(Shop):
    site, conditions, hosts, delay = "zbozi", ("new",), ("www.zbozi.cz",), (12.0, 15.0)  # it answers 429 to anything faster

    def __init__(self, **kw):
        super().__init__("cz", **kw)
        self.name = "zbozi"

    def ask(self, query, lo, hi):
        return self.http.get("https://www.zbozi.cz/api/v3/zbozi/zi-search", {"query": query},
                             {"accept": "application/json", "referer": "https://www.zbozi.cz/"}, ok=(200, 301)).text

    def elsewhere(self, html):
        if m := re.search(r'"redirectUrl":\s*"(/[^"\s]*)"', html):
            return f"the site sends a general word to the category {urljoin('https://www.zbozi.cz/', m[1])}, a more exact product name is needed"

    def read(self, html):
        try:
            products = json.loads(html)["products"]
        except (ValueError, KeyError, TypeError):
            return
        yield None
        for x in products:
            yield self.offer(x["id"], x["url"], x["displayName"], (x.get("minPrice") or 0) / 100)


SITES = (Zbozi,)
