"""Amazon.de and its returned goods (Resale)."""
import re
from functools import partial

from .base import parse_price
from .shop import Shop, cards, text


class Amazon(Shop):
    """Amazon.de for buyers in Germany and Austria. resale = the used and returned pieces it sells itself."""
    hosts, nothing = ("www.amazon.de",), r'"totalResultCount":\s*0\b'
    GERMAN = {"accept-language": "de-DE,de;q=0.9"}

    def __init__(self, market, resale=False, **kw):
        self.resale, self.site, self.opened = resale, "resale" if resale else "amazon", False
        self.conditions = ("used",) if resale else ("new", "refurb")
        super().__init__(market, **kw)

    def ask(self, query, lo, hi):
        if not self.opened:  # a search without the cookies of the front page is refused; 202 brings them too
            self.http.get("https://www.amazon.de/", headers=self.GERMAN, ok=(200, 202))
            self.opened = True
        only = {"i": "warehouse-deals"} if self.resale else {}
        return self.http.get("https://www.amazon.de/s", {"k": query, "low-price": int(lo), "high-price": int(hi)} | only, self.GERMAN).text

    def read(self, html):
        if re.search(self.nothing, html):  # the cards are then other goods
            return
        for c in cards(html, 'div[data-component-type="s-search-result"][data-asin]'):
            asin, title = c.attributes["data-asin"], next((h.attributes["aria-label"] for h in c.css("h2") if h.attributes.get("aria-label")), "")
            if self.resale:
                price = next((t for s in c.css('[data-cy="secondary-offer-recipe"] span') if (t := re.search(r"[\d.]+(?:,\d\d)? ?€", text(s)))), None)
                price = price and price[0]
            else:
                price = text(c.css_first(".a-price .a-offscreen"))
            if title and re.fullmatch("[A-Z0-9]{10}", asin or ""):
                yield self.offer(asin, f"https://www.amazon.de/dp/{asin}", title.removeprefix("Gesponserte Anzeige – "), parse_price(price), "used" if self.resale else "new")
            else:
                yield False


SITES = (partial(Amazon, "at"), partial(Amazon, "de"), partial(Amazon, "at", resale=True), partial(Amazon, "de", resale=True))
