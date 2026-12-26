"""What every shop and price list shares: one page of current prices. A site adds where to ask and how to read the page."""
import json
import re
from urllib.parse import urlsplit

from selectolax.lexbor import LexborHTMLParser

from ..filters import find, norm
from ..http import Blocked, allowed
from .base import CURRENCY, BaseProvider, Listing, Page


def cards(html, selector):
    return LexborHTMLParser(html).css(selector)


def text(node):
    return re.sub(r"\s+", " ", node.text()).strip() if node else ""


class Shop(BaseProvider):
    """A subclass says where to ask and what stands on the page; a page it does not recognise is a block, not zero offers."""
    site, max_pages, chrome, prices = "", 1, True, True
    currency = None  # needed only for a country base.py does not know
    nothing = None  # what the site writes when it found nothing

    def __init__(self, market, **kw):
        self.name, self.market, self.currency = f"{self.site}_{market}", market, self.currency or CURRENCY.get(market)
        super().__init__(**kw)

    def search(self, query, hunt, lo, hi, page, zone=None):
        if page:
            return Page()
        html = self.ask(query, lo, hi)
        if note := self.elsewhere(html):
            return Page(note=note)
        out, known, silent, odd, lost = {}, 0, 0, 0, 0
        for x in self.read(html):
            if x is False:
                odd += 1
                continue
            known += 1
            silent += bool(x and not x.price)
            if x and x.price:
                if self.ours(x.url):
                    out.setdefault(x.ad_id, x)
                else:
                    lost += 1
        if not known and not (self.nothing and re.search(self.nothing, html)):
            raise Blocked(f"{self.name}: a page without offers that we do not recognise")
        note = f"{silent} of {silent + len(out)} offers have no price, maybe they are not sent to your address" if silent > len(out) else None
        if lost > len(out):
            note = f"{lost} of {lost + len(out)} offers lack a full address of this site (urljoin in the reader helps)"
        if odd > known:
            note = f"{odd} of {odd + known} cards on the page are unknown to us, the site has probably changed"
        return Page(out.values(), note=note, odd=odd > known or lost > len(out))

    def elsewhere(self, html):
        """A sentence for the user when the site answered with something else than offers."""

    # read(html) yields an offer, None for a card it understood but cannot use (sold out), and False for a card it did not understand
    def ours(self, url):
        u = urlsplit(url)
        return u.scheme == "https" and allowed(u.hostname or "", self.hosts)

    def offer(self, i, url, title, price, condition="new"):
        if condition == "new" and find("refurb", norm(title)):
            condition = "refurb"
        return Listing(self.name, str(i), url, title, market=self.market, channel="shop", price=price, currency=self.currency, condition=condition)


def scripts(html, word):
    """The JSON blocks of a page that mention the word."""
    for s in LexborHTMLParser(html).css('script[type="application/json"]'):
        if word in (t := s.text()):
            try:
                yield json.loads(t)
            except ValueError:
                continue
