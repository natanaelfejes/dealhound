"""Allegro.sk and Allegro.cz."""
from functools import partial
from urllib.parse import parse_qs, urlsplit

from ..filters import norm
from .shop import Shop, scripts


class Allegro(Shop):
    site, conditions, fresh = "allegro", ("new", "open_box", "refurb", "used"), True
    delay = (60.0, 90.0)  # refused a second page after 22 seconds; an old parameter name costs a redirect, so a second page too
    PATH = {"sk": "vyhladavanie", "cz": "vyhledavani"}
    STATE = (("zanov", "open_box"), ("chyb", "open_box"), ("vad", "open_box"), ("pouzit", "used"), ("renov", "refurb"), ("repas", "refurb"), ("obnov", "refurb"), ("rozbal", "open_box"), ("otvoren", "open_box"),
             ("otevren", "open_box"), ("vystav", "open_box"))

    def __init__(self, market, **kw):
        self.hosts = (f"allegro.{market}",)
        super().__init__(market, **kw)

    def ask(self, query, lo, hi):
        return self.http.get(f"https://{self.hosts[0]}/{self.PATH[self.market]}", {"string": query, "cena-od": int(lo), "cena-do": int(hi)}).text

    def read(self, html):
        state = next((d["__listing_StoreState"] for d in scripts(html, "__listing_StoreState") if "__listing_StoreState" in d), None)
        if not state:
            return
        yield None  # the list is there, even if empty
        for x in state["items"]["elements"]:
            if not x.get("offerId") or not x.get("url"):
                yield False
                continue
            url = x["url"]
            if "/events/clicks" in url:  # an advertised offer; its own address is inside
                url = parse_qs(urlsplit(url).query).get("redirect", [""])[0].split("?")[0]
            price = x["price"]["mainPrice"]
            stav = next((norm(p["values"][0]) for p in x.get("parameters") or [] if p["name"] == "Stav" and p.get("values")), "")
            # only pieces that are not new say so: on 25 December 2026 69 of 72 offers had no such field, the other three said "použité"
            condition = "new" if stav in ("", "nove", "novy", "nova") else next((c for s, c in self.STATE if s in stav), "used")
            item = self.offer(x["offerId"], url, x["title"]["text"], float(price["amount"]), condition)
            item.currency = price["currency"]
            yield item


SITES = (partial(Allegro, "sk"), partial(Allegro, "cz"))
