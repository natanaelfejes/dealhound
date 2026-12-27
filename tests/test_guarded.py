"""Shops and Facebook, read by the client that speaks like Chrome. Pages here are invented in the shape the sites sent on 25 Dec 2026."""
import json
import threading
import time
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from dealhound import cli, http, report, shops
from dealhound.hunt import MARKETS
from dealhound.providers import LEADS
from dealhound.providers import REGISTRY
from dealhound.providers.base import Listing
from test_deals import RATES, Fake, world  # noqa: F401
from test_pricing import hunt

BA = {"name": "Bratislava", "lat": 48.15, "lon": 17.11, "radius_km": 30}


def site(name, *pages, status=200):
    """The provider answered by these pages in turn, and the addresses it asked for."""
    asked, left = [], list(pages)

    def answer(r):
        asked.append(r)
        x = left.pop(0) if len(left) > 1 else left[0]
        return x if isinstance(x, httpx.Response) else httpx.Response(status, text=x)
    p = REGISTRY[name]()
    p.http = http.Http(p.hosts, (0, 0), transport=httpx.MockTransport(answer), chrome=p.chrome, fresh=p.fresh)
    return p, asked


def look(p, lo=0, hi=2000, page=0, zone=None):
    return p.search("práčka bosch", hunt(), lo, hi, page, zone)


def script(data):
    return f'<script type="application/json">{json.dumps(data)}</script>'


def test_the_shop_list_knows_every_reader():
    known = {s["provider"]: s for s in shops.SHOPS if "provider" in s}
    assert set(known) == set(LEADS)
    for name, s in known.items():
        p = REGISTRY[name]()
        assert s["check"] == "agent" and s["market"] == p.market and set(p.conditions) <= set(s["conditions"]) and any(s["host"] in h for h in p.hosts)
    assert not {s["host"] for s in shops.SHOPS} & {"sbazar.cz", "facebook.com"}      # read as classifieds


# --- shops ---------------------------------------------------------------------

def alza(*cards, head="Hľadaný výraz: x"):
    return f"<h1>{head}</h1>" + "".join(
        f'<div data-code="C{i}" data-id="{i}"><a class="name" href="/vec-d{i}.htm?o=1"> Práčka  {i} </a>'
        f'<span class="js-price-box__primary-price__value">{price}</span><span class="avlVal">{stock}</span></div>' for i, price, stock in cards)


def test_alza_tells_new_open_box_and_used_apart_and_skips_what_is_sold_out():
    p, asked = site("alza_sk", alza((1, "1 219 €", "Na sklade > 5 ks"), (2, "522,90 €", "Rozbalené - na sklade 2 ks"), (3, "400 €", "Použité - na sklade 1 ks"),
                                    (4, "450 €", "Zánovné"), (5, "300 €", "Momentálne nedostupné"), (6, "", "Na sklade")))
    got = look(p)
    assert [(x.ad_id, x.price, x.condition) for x in got] == [("1", 1219, "new"), ("2", 522.9, "open_box"), ("3", 400, "used"), ("4", 450, "open_box")]
    assert got[0].url == "https://www.alza.sk/vec-d1.htm" and got[0].title == "Práčka 1" and got[0].channel == "shop"
    assert (got[0].platform, got[0].market, got[0].currency) == ("alza_sk", "sk", "EUR")
    assert look(p, page=1) == [] and len(asked) == 1


def test_heureka_takes_the_lowest_price_and_never_a_click_counter():
    card = ('<li data-product-id="7"><a href="/exit-click-web?et=abc">x</a><h3><a href="{}">Bosch WUU28T62BY</a></h3>{}'
            '<div data-testid="ProductPrice">13 990,00 – 15 589,00 Kč</div></li>')
    p, _ = site("heureka_cz", card.format("/exit-click-web?et=abc", '<a href="https://pracky.heureka.cz/bosch-wuu28t62by/#recenze">92 %</a>'))
    [x] = look(p)
    assert (x.price, x.currency, x.url, x.title) == (13990, "CZK", "https://pracky.heureka.cz/bosch-wuu28t62by/", "Bosch WUU28T62BY")
    p, _ = site("heureka_cz", card.format("/exit-click-web?et=abc", '<a href="https://evil.com/x">y</a>'))
    assert look(p)[0].url == "https://www.heureka.cz/?h%5Bfraze%5D=Bosch%20WUU28T62BY"


def allegro(*items):
    return script({"__listing_StoreState": {"items": {"elements": [{"type": "banner"}, *items], "searchMeta": {"totalCount": len(items)}}}})


def offer(i, url, stav=None, sponsored=False):
    return {"type": "product", "offerId": i, "url": url, "title": {"text": f"Práčka {i}"}, "isSponsored": sponsored,
            "price": {"mainPrice": {"amount": "783.44", "currency": "EUR"}}, "parameters": [{"name": "Stav", "values": [stav]}] if stav else []}


def test_allegro_unwraps_advertised_links_and_reads_the_condition():
    click = "https://allegro.sk/events/clicks?a=1&redirect=https%3A%2F%2Fallegro.sk%2Fponuka%2F11%3Fbi_s%3Dads"
    evil = "https://allegro.sk/events/clicks?redirect=https%3A%2F%2Fevil.com%2Fponuka%2F14"
    p, asked = site("allegro_sk", allegro(offer("11", click, sponsored=True), offer("11", "https://allegro.sk/produkt/x?offerId=11"),
                                          offer("12", "https://allegro.sk/produkt/y?offerId=12", "použité"), offer("13", "https://allegro.sk/ponuka/13", "po renovácii"),
                                          offer("14", evil)))
    got = look(p, 300, 500)
    assert [(x.ad_id, x.url, x.condition) for x in got] == [
        ("11", "https://allegro.sk/ponuka/11", "new"), ("12", "https://allegro.sk/produkt/y?offerId=12", "used"),
        ("13", "https://allegro.sk/ponuka/13", "refurb")]
    assert p.fresh and got[0].price == 783.44
    q = parse_qs(asked[0].url.query.decode())
    assert q == {"string": ["práčka bosch"], "cena-od": ["300"], "cena-do": ["500"]}


def amazon(*cards):
    return "".join(f'<div data-component-type="s-search-result" data-asin="{asin}"><h2>Bosch</h2><h2 aria-label="{t}"><span>{t}</span></h2>'
                   + (f'<span class="a-price"><span class="a-offscreen">{price}</span></span>' if price else "")
                   + (f'<div data-cy="secondary-offer-recipe"><span>Weitere</span><span class="a-color-base">{other}</span></div>' if other else "")
                   + "</div>" for asin, t, price, other in cards)


def test_amazon_opens_the_front_page_first_and_keeps_new_and_resale_apart():
    page = amazon(("B0AAAAAAA1", "Waschmaschine", "489,84 €", "400,00 €"), ("B0AAAAAAA2", "Phone (Generalüberholt)", "€1,069.00", ""), ("B0AAAAAAA3", "Ohne", "", "71 €"))
    front = httpx.Response(202, text="", headers={"set-cookie": "s=1", "x-amzn-waf-action": "challenge"})
    p, asked = site("amazon_de", front, page)
    got = look(p)
    assert [r.url.path for r in asked] == ["/", "/s"] and asked[1].headers["cookie"] == "s=1"
    assert [(x.ad_id, x.price, x.condition, x.url) for x in got] == [
        ("B0AAAAAAA1", 489.84, "new", "https://www.amazon.de/dp/B0AAAAAAA1"), ("B0AAAAAAA2", 1069, "refurb", "https://www.amazon.de/dp/B0AAAAAAA2")]
    look(p)
    assert len(asked) == 3                                              # the front page is opened once per run
    p, asked = site("resale_at", front, page)
    assert [(x.ad_id, x.price, x.condition) for x in look(p)] == [("B0AAAAAAA1", 400, "used"), ("B0AAAAAAA3", 71, "used")]
    assert "warehouse-deals" in str(asked[1].url) and got[0].market == "de"


def test_amazon_shows_other_goods_when_it_found_nothing():
    other = amazon(("B0AAAAAAA1", "Aufnäher", "6,61 €", "5,00 €"))
    for name in ("amazon_de", "resale_at"):
        assert look(site(name, "", '{"totalResultCount":0}' + other)[0]) == [] and look(site(name, "", '{"totalResultCount":0}')[0]) == []
        assert len(look(site(name, "", '{"totalResultCount":10}' + other)[0])) == 1


def test_amazon_stops_when_the_front_page_refuses_or_the_search_is_challenged():
    for pages in ([httpx.Response(403, text="")], [httpx.Response(202, text=""), httpx.Response(202, text="", headers={"x-amzn-waf-action": "challenge"})],
                  [httpx.Response(200, text="", headers={"x-amzn-waf-action": "captcha"})]):
        http.memory().unlink(missing_ok=True)                           # the last refusal is another story
        p, asked = site("amazon_de", *pages)
        with pytest.raises(http.Blocked):
            look(p)
        assert len(asked) == len(pages)


def test_zbozi_prices_come_in_hundredths():
    item = {"id": "ea55", "displayName": "Pračka Bosch", "url": "https://www.zbozi.cz/nabidka/ea55/", "minPrice": 1399000, "availability": "in_stock"}
    p, asked = site("zbozi", json.dumps({"status": 200, "products": [item, item | {"id": "x", "minPrice": None}, item | {"id": "y", "url": "https://evil.com/"}]}))
    [x] = look(p)
    assert (x.price, x.currency, x.url) == (13990, "CZK", "https://www.zbozi.cz/nabidka/ea55/")
    assert asked[0].headers["accept"] == "application/json" and asked[0].url.path == "/api/v3/zbozi/zi-search"
    assert look(site("zbozi", json.dumps({"status": 200, "products": []}))[0]) == []


def test_a_word_zbozi_answers_with_a_category_is_said_and_the_other_words_go_on():
    category = json.dumps({"status": 301, "redirectUrl": "/domaci-spotrebice/pracky/?vyrobce=bosch"})
    good = json.dumps({"status": 200, "products": [{"id": "ea55", "displayName": "Pračka Bosch", "url": "https://www.zbozi.cz/nabidka/ea55/", "minPrice": 1399000}]})
    p, asked = site("zbozi", httpx.Response(301, text=category), good)
    events = list(cli.search_job(p, hunt(queries=["pračka bosch", "bosch wuu28t62by"]), 0, 20000))
    assert [len(x) for k, x in events if k == "found"] == [0, 1] and len(asked) == 2
    [note] = [x for k, x in events if k == "note"]
    assert "pračka bosch" in note and "more exact product name" in note and "https://www.zbozi.cz/domaci-spotrebice/pracky/?vyrobce=bosch" in note
    assert [x["complete"] for k, x in events if k == "cover"] == [False, True]


NOT_FOUND = alza(head='<span class="phase-not-found-info">Nech hľadám ako hľadám, som nenašiel.</span>')
NOTHING = {"alza_sk": NOT_FOUND, "alza_cz": NOT_FOUND, "heureka_sk": "<h2>Vašim požiadavkám nezodpovedajú žiadne produkty.</h2>",
           "allegro_sk": allegro(), "zbozi": '{"status": 200, "products": []}'}


@pytest.mark.parametrize("name", sorted(LEADS - {"geizhals"}))
def test_a_page_without_offers_is_a_block_unless_the_site_says_it_found_nothing(name):
    for odd in ("<h1>Just a moment...</h1>", "", "{}", script({"x": 1})):
        with pytest.raises(http.Blocked):
            look(site(name, odd)[0])
    if name in NOTHING:
        assert look(site(name, NOTHING[name])[0]) == []


@pytest.mark.parametrize("name", sorted(LEADS))
def test_every_price_list_says_what_it_sells(name):
    p = REGISTRY[name]()
    assert p.conditions and set(p.conditions) <= {"new", "open_box", "refurb", "used"} and p.name == name and name in MARKETS[p.market]


# --- Facebook ------------------------------------------------------------------

def ad(i, title="Bicykel", price="80.00", shown="80 €", town="Senec, Slovakia", **kw):
    return {"id": str(i), "marketplace_listing_title": title, "listing_price": {"amount": price, "formatted_amount": shown}, "is_sold": False, "is_pending": False,
            "is_live": True, "location": {"reverse_geocode": {"city": town.split(",")[0], "city_page": {"display_name": town}}}, "delivery_types": ["IN_PERSON"],
            "marketplace_listing_seller": {"name": "Jana Tajná", "id": "5"}, "primary_listing_photo": {"image": {"uri": "https://scontent-vie1-1.xx.fbcdn.net/a.jpg"}}} | kw


def fb(*ads, lat=48.1477, nothing=False):
    units = [{"node": {"__typename": "MarketplaceSearchFeedNoResults"}}] if nothing else [{"node": {"listing": a}} for a in ads]
    return script({"filter_location_latitude": lat, "data": {"marketplace_search": {"feed_units": {"edges": units}}}})


def test_facebook_reads_an_ad_without_the_sellers_name():
    p, asked = site("facebook_sk", fb(ad(1), ad(2, "Kolo", "1500.00", "1 500 Kč", "Brno, Czech Republic"), ad(3, is_sold=True), ad(4, is_pending=True, delivery_types=["IN_PERSON", "SHIPPING_ONSITE"])))
    page = look(p, 50, 900, zone=p.places(hunt(zones=[BA], allow_shipping_private=False))[0])
    assert [(x.ad_id, x.price, x.currency, x.state, x.ships) for x in page] == [("1", 80, "EUR", "active", None), ("4", 80, "EUR", "reserved", True)]
    assert page.ids == ["1", "2", "3", "4"] and page.total is None      # the Czech one belongs to facebook_cz, the sold one to nobody
    x = page[0]
    assert x.url == "https://www.facebook.com/marketplace/item/1/" and x.location == "Senec, Slovakia" and "Tajná" not in str(x)
    assert str(asked[0].url) == "https://www.facebook.com/marketplace/bratislava/search?query=pr%C3%A1%C4%8Dka+bosch&minPrice=50&maxPrice=900"


def test_facebook_that_does_not_know_the_town_is_no_result():
    """It answers with San Francisco and a perfectly good page."""
    p, _ = site("facebook_sk", fb(ad(1, town="Oakley, California"), lat=37.7793))
    with pytest.raises(http.Blocked, match="another place"):
        look(p, zone=p.places(hunt())[0])
    assert look(site("facebook_sk", fb(nothing=True))[0], zone=p.places(hunt())[0]) == []
    for odd in (fb(), "<h1>Log in</h1>"):
        with pytest.raises(http.Blocked):
            look(site("facebook_sk", odd)[0], zone=p.places(hunt())[0])


def test_facebook_goes_where_the_zones_are():
    names = lambda name, **kw: [z["name"] for z in REGISTRY[name]().places(hunt(**kw))]
    assert names("facebook_sk", zones=[BA], allow_shipping_private=False) == ["Bratislava"]
    assert names("facebook_at", zones=[BA], allow_shipping_private=False) == ["Vienna"]          # 55 km away, its circle reaches the zone
    assert names("facebook_de", zones=[BA], allow_shipping_private=False) == []
    assert names("facebook_at", zones=[BA]) == ["Vienna"]                                        # hardly any ad there is posted
    assert len(names("facebook_cz", zones=[])) > 4


def detail(**kw):
    return script({"x": [{"id": "9", "marketplace_listing_title": "Bicykel Kellys", "redacted_description": {"text": "Rám 19, volajte 0900 123 456"},
                          "listing_price": {"amount": "185.00", "currency": "EUR"}, "location": {"latitude": 48.14, "longitude": 17.11}, "location_text": {"text": "Bratislava, BL"},
                          "is_sold": False, "is_live": True, "is_pending": False, "creation_time": 1790500639, "attribute_data": [{"attribute_name": "Stav", "value": "used_good", "label": "Používané"}],
                          "delivery_types": ["IN_PERSON"], "listing_photos": [{"image": {"uri": "https://scontent-vie1-1.xx.fbcdn.net/b.jpg"}}]} | kw,
                         {"id": "9", "marketplace_listing_title": None}, {"id": "8", "marketplace_listing_title": "Iný", "is_sold": True}]})


def test_facebook_detail():
    stub = REGISTRY["facebook_sk"]().parse_url("https://www.facebook.com/marketplace/item/9/?ref=search&__tn__=x")
    assert stub.ad_id == "9" and not REGISTRY["facebook_sk"]().parse_url("https://evilfacebook.com/marketplace/item/9/")
    x = site("facebook_sk", detail())[0].detail(stub)
    assert (x.title, x.price, x.lat, x.location, x.condition, x.state) == ("Bicykel Kellys", 185, 48.14, "Bratislava, BL", "used", "active")
    assert x.description.startswith("Rám 19") and x.published.startswith("2026-09-27") and x.images[0]["full"].endswith("b.jpg")
    assert site("facebook_sk", detail(attribute_data=[{"value": "new"}]))[0].detail(stub).condition == "new"
    for kw in ({"is_sold": True}, {"is_live": False}):
        with pytest.raises(http.Gone):
            site("facebook_sk", detail(**kw))[0].detail(stub)
    with pytest.raises(ValueError, match="did not show"):                   # an empty page is no proof that it was sold
        site("facebook_sk", "<title>Facebook</title>")[0].detail(stub)


# --- in a run ------------------------------------------------------------------

class Town(Fake):
    """Shows at most 24 ads for a place and a word, and does not say how many there are."""
    name, max_pages, page_size, local = "facebook_sk", 1, 24, True

    def __init__(self, prices):
        super().__init__({str(i): ("iPhone 16 Pro", p, "EUR") for i, p in enumerate(prices)})
        self.asked = []

    def places(self, hunt):
        return [{"name": "A"}, {"name": "B"}]

    def search(self, query, hunt, lo, hi, page, zone=None):
        self.asked.append((zone["name"], lo, hi, page))
        return [self.make(i, full=False) for i, (_, p, _) in self.ads.items() if lo <= p <= hi][:24]


def seen(p, **kw):
    ev = list(cli.search_job(p, hunt(queries=["a"], **kw), 0, 1000))
    return {x.ad_id for k, v in ev if k == "found" for x in v}, [v for k, v in ev if k == "cover"], [v for k, v in ev if k == "note"]


def test_a_site_with_one_page_is_never_asked_for_a_second_and_says_so():
    p = Town(range(0, 1000, 10))
    ids, covers, notes = seen(p)
    assert p.asked == [("A", 0, 1000, 0), ("B", 0, 1000, 0)] and len(ids) == 24
    assert not covers[0]["complete"] and covers[0]["total"] is None and "at most 24" in notes[0]
    assert not any(c["complete"] for c in seen(Town([5] * 9))[1])                # around a town is never the whole country


def test_price_bands_open_a_site_that_shows_one_page():
    p = Town(range(0, 1000, 10))
    ids, covers, notes = seen(p, price_split=True)
    assert len(ids) == 100 and not notes
    assert len(p.asked) <= 2 * (2 * cli.MAX_BANDS - 1)


def test_a_market_without_a_town_in_reach_says_it(monkeypatch):
    p = Town([5])
    monkeypatch.setattr(p, "places", lambda h: [])
    ids, covers, notes = seen(p)
    assert not ids and not p.asked and "zones" in notes[0]


def test_price_lists_run_only_for_the_conditions_they_sell(world, monkeypatch):  # noqa: F811
    _, _, con, d = world
    y = json.loads((d / "hunt.yaml").read_text(encoding="utf8"))
    (d / "hunt.yaml").write_text(json.dumps(y | {"markets": ["at"], "conditions": ["used"]}), encoding="utf8")
    monkeypatch.setattr(cli.fx, "rates", lambda *a: RATES)
    made = []
    monkeypatch.setattr(cli, "fetch", lambda jobs, *a, **kw: made.extend(jobs) or [])
    args = cli.parser().parse_args(["run", "h"])
    args.fn(args)
    assert "resale_at" in made and "willhaben" in made and not {"geizhals", "amazon_at"} & set(made)


def test_a_shop_price_is_a_lead_like_any_other(world, capsys):  # noqa: F811
    _, _, con, d = world
    class Alza(Fake):
        name = "alza_sk"
        def make(self, i, full=True):
            x = super().make(i, full)
            x.platform, x.channel, x.condition = "alza_sk", "shop", "open_box"
            return x
    p = Alza({"1": ("iPhone 16 Pro 256GB", 700, "EUR"), "2": ("Kryt na iPhone 16", 9, "EUR")})
    cli.cmd_run(type("A", (), {"slug": "h"})(), {"alza_sk": p}, RATES)
    data = report.build(con(), cli.load("h"))
    assert [r["id"] for r in data["stale"]] == ["alza_sk:1"] and not data["ranked"]


def test_a_facebook_link_goes_to_the_market_that_is_being_read(world, monkeypatch):  # noqa: F811
    _, _, con, d = world
    (d / "seed_links.txt").write_text("https://www.facebook.com/marketplace/item/77/\n", encoding="utf8")
    y = json.loads((d / "hunt.yaml").read_text(encoding="utf8"))
    (d / "hunt.yaml").write_text(json.dumps(y | {"markets": ["cz"]}), encoding="utf8")
    p = Fake({})
    p.name, p.market, p.detail = "facebook_cz", "cz", lambda x: Listing("facebook_cz", x.ad_id, x.url, "iPhone 16 Pro", market="cz", price=600)
    cli.cmd_run(type("A", (), {"slug": "h"})(), {"facebook_cz": p}, RATES)
    assert con().execute("SELECT title FROM listings WHERE id='facebook_cz:77'").fetchone()[0] == "iPhone 16 Pro"


def test_a_price_in_crowns_is_compared_with_the_budget_in_crowns(world):  # noqa: F811
    _, _, con, d = world
    class Alza(Fake):
        name, market = "alza_cz", "cz"
        def make(self, i, full=True):
            x = super().make(i, full)
            x.platform, x.channel, x.market = "alza_cz", "shop", "cz"
            return x
    cli.cmd_run(type("A", (), {"slug": "h"})(), {"alza_cz": Alza({"1": ("iPhone 16 Pro", 15000, "CZK"), "2": ("iPhone 16 Pro", 40000, "CZK")})}, RATES)
    assert [r[0] for r in con().execute("SELECT ad_id FROM listings")] == ["1"]


def test_readers_of_one_site_share_its_pause():
    times = []
    def client():
        return http.Http(["a.sk"], (0.1, 0.1), transport=httpx.MockTransport(lambda r: times.append(time.monotonic()) or httpx.Response(200)))
    jobs = [threading.Thread(target=client().get, args=("https://a.sk/",)) for _ in range(4)]
    [j.start() for j in jobs], [j.join() for j in jobs]
    assert len(times) == 4 and all(b - a >= 0.09 for a, b in zip(sorted(times), sorted(times)[1:]))


def test_check_asks_every_site_once_and_says_which_reader_works(monkeypatch, capsys):
    asked = []
    class One(Fake):
        def __init__(self, name, **kw):
            super().__init__({"1": ("Bosch", 100, "EUR")})
            self.name = name
        def search(self, q, h, lo, hi, page, zone=None):
            asked.append((self.name, q))
            if self.name == "alza_sk":
                raise http.Blocked("HTTP 403 www.alza.sk")
            return [] if self.name == "heureka_sk" else super().search(q, h, lo, hi, page)
    monkeypatch.setattr(cli, "REGISTRY", {n: (lambda n=n, **k: One(n)) for n in REGISTRY})
    with pytest.raises(SystemExit) as e:
        cli.cmd_check(cli.parser().parse_args(["check", "--markets", "sk", "--query", "bosch"]))
    out = capsys.readouterr().out
    assert e.value.code == 1 and sorted(asked) == [(n, "bosch") for n in sorted(MARKETS["sk"])]
    assert "bazos_sk: reads, 1" in out and "alza_sk: BLOCKED: HTTP 403" in out and "heureka_sk: reads, but found nothing" in out


def test_a_shop_page_that_mostly_hides_its_prices_says_so():
    front = "<html>" + "x" * 30000
    hidden = [(f"B0AAAAAAA{i}", "Waschmaschine", "", "") for i in range(2, 5)]
    p, _ = site("amazon_at", front, amazon(("B0AAAAAAA1", "Waschmaschine", "430,00 €", ""), *hidden))
    got = look(p)
    assert len(got) == 1 and got.note == "3 of 4 offers have no price, maybe they are not sent to your address"
    p, _ = site("amazon_at", front, amazon(("B0AAAAAAA1", "Waschmaschine", "430,00 €", ""), hidden[0]))
    assert look(p).note is None
