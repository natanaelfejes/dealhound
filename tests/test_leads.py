"""Prices read from shops, places without coordinates and the end of a list. No network."""
import json

import httpx
import pytest
from test_coverage import Site, search
from test_deals import BA, GRAZ, RATES, Fake, hunt, offer, row, world  # noqa: F401 (world is a fixture)
from test_sources import call, say  # noqa: F401 (call is a fixture)

from dealhound import cli, db, filters, http, report, value
from dealhound.providers.bazos import Bazos
from dealhound.providers.dba import Dba
from dealhound.providers.kleinanzeigen import Kleinanzeigen
from dealhound.providers.willhaben import Willhaben
from dealhound.providers.base import Listing, Page


def test_pickup_only_shows_a_named_place_without_coordinates(call, world):
    p, run, con, d = world
    say(d, **BA, allow_shipping_private=False)
    make = p.make
    p.make = lambda i, full=True: (lambda x: setattr(x, "location", "1050 Wien" if i == "1" else "") or x)(make(i, full))
    assert run()["new"] == ["bazos_sk:1"]
    one = db.get(con(), "bazos_sk:1")
    assert one["verdict"] == "new" and "place unknown" in one["flags"] and "1050 Wien" in one["flags"]
    assert db.get(con(), "bazos_sk:2")["verdict"] == "rejected"        # nothing to check the place by
    call("verdict", "h", "bazos_sk:1", "candidate")
    assert "BREAKS HUNT.YAML bazos_sk:1" in call("list", "h")         # still the user's limit until somebody confirms it
    call("verdict", "h", "bazos_sk:1", "candidate", "--confirm", "place")
    assert "BREAKS" not in call("list", "h")


class Prices(Fake):
    name, market = "geizhals", "at"

    def search(self, query, hunt, lo, hi, page, zone=None):
        return [Listing("geizhals", i, f"https://geizhals.at/{i}.html", t, market="at", channel="shop", condition="new", price=x)
                for i, (t, x, _) in self.ads.items() if i not in self.hidden]


def test_geizhals_prices_are_shown_as_offers_to_check(call, world):
    p, _, con, d = world
    say(d, markets=["at"])
    g = Prices({"v1": ("iPhone 16 Pro 256GB", 740, "EUR"), "v2": ("iPhone 16 Pro 256GB blau", 700, "EUR")})
    cli.cmd_run(type("A", (), {"slug": "h"})(), {"geizhals": g}, RATES)
    out = call("list", "h")
    assert "https://geizhals.at/v1.html" in out and out.index("geizhals:v2") < out.index("geizhals:v1")
    call("report", "h")
    assert "geizhals:v1" in next((d / "reports").glob("*.md")).read_text(encoding="utf8")
    c = con()
    c.execute("UPDATE listings SET last_seen='2026-01-01T00:00:00+01:00' WHERE id='geizhals:v1'")
    c.commit()
    assert "geizhals:v1" not in call("list", "h")                       # last month's price is not an offer


def test_willhaben_fields_reach_the_filter():
    data = {"props": {"pageProps": {"advertDetails": {
        "id": "1", "description": "iPhone 16 Pro", "advertStatus": {"id": "active"},
        "attributes": {"attribute": [{"name": "DESCRIPTION", "values": ["Top Zustand"]}, {"name": "PRICE", "values": ["600"]}]},
        "attributeInformation": [
            {"treeAttributeElement": {"label": "Speicherkapazität"}, "values": [{"label": "128 GB"}]},
            {"treeAttributeElement": {"label": "Zustand"}, "values": [{"label": "Neuwertig"}]}]}}}}
    p = Willhaben()
    p.http = http.Http(p.hosts, (0, 0), transport=httpx.MockTransport(
        lambda r: httpx.Response(200, text=f'<script id="__NEXT_DATA__" type="x">{json.dumps(data)}</script>')))
    x = p.detail(Listing("willhaben", "1", "", ""))
    assert x.description == "Speicherkapazität: 128 GB\nTop Zustand" and x.condition == "used"
    assert any("rejected word" in f for f in filters.check(row(x.title, x.description), hunt(reject=[r"128\s*gb"]))[1])


def test_a_private_sellers_claimed_warranty_is_worth_nothing_until_checked():
    h = hunt()
    claim = offer("claim", 600, grade=5, risk=0.05) | {"warranty_months": 24, "warranty_source": filters.FROM_TEXT}
    plain = offer("plain", 600, grade=5, risk=0.05)
    months, why = value.warranty(claim)
    assert months == 0 and "24 months" in why and "not verified" in why
    assert value.assess(claim, {}, h, 600)["repair"] == value.assess(plain, {}, h, 600)["repair"]
    assert value.rank([claim, plain | {"price_eur": 610}], {}, h, 600)[1][0]["row"]["id"] == "plain"   # cheaper, not better covered
    assert value.rank([claim, plain], {}, h, 600)[1] == []
    assert value.rank([claim, plain | {"price_eur": 590}], {}, h, 600)[1] == []                       # the claim may still be true
    assert value.warranty(claim | {"warranty_source": "overené v inzeráte"})[0] == 24
    assert value.warranty(claim | {"channel": "dealer"})[0] == 12       # the law, not the claim


class Thin(Site):
    """Reports pages of ten and serves eight."""
    def search(self, query, hunt, lo, hi, page, zone=None):
        self.asked.append(page)
        ids = list(self.ads)[page * 8:(page + 1) * 8]
        return Page([self.make(i, full=False) for i in ids], total=len(self.ads))


def test_short_pages_do_not_end_the_reading_early():
    s = Thin([500] * 40)
    ids, [c] = search(s, max_pages=10)
    assert len(ids) == 40 and c["complete"] and s.asked == [0, 1, 2, 3, 4]
    s = Thin([500] * 40)
    s.past_end = False                                                 # nobody knows what the site answers there
    ids, [c] = search(s, max_pages=10)
    assert len(ids) == 32 and not c["complete"] and s.asked == [0, 1, 2, 3]
    assert Kleinanzeigen.past_end is False


def test_reading_past_the_end_stops_and_is_no_false_alarm():
    class Short(Site):
        def search(self, *a, **k):
            return Page(super().search(*a, **k), total=40)             # one ad sold meanwhile
    s = Short([500] * 39)
    ids, [c] = search(s, max_pages=10)
    assert len(ids) == 39 and c["complete"] and len(s.asked) == 5
    s = Short([500] * 39)
    events = list(cli.search_job(s, hunt(max_pages=4), 400, 800))
    assert len(s.asked) == 4 and not [v for k, v in events if k == "note"]


def test_zones_do_not_repeat_a_list_already_read_whole():
    zones = [BA["zones"][0] | {"name": n} for n in ("BA", "NZ", "RK")]
    def asked(ads):
        p, seen = Fake(ads), []
        p.search = lambda q, h, lo, hi, page, zone=None: seen.append((zone["name"], q)) or Page(
            [p.make(i, full=False) for i in list(p.ads)[page * 30:(page + 1) * 30]])
        list(cli.search_job(p, hunt(zones=zones, allow_shipping_private=False, queries=["a", "b"], max_pages=1), 0, 1000))
        return seen
    one = ("iPhone 16 Pro", 500, "EUR")
    assert asked({"1": one}) == [("BA", "a"), ("BA", "b")]
    assert len(asked({str(i): one for i in range(60)})) == 6            # cut lists differ by zone


def test_bazos_addresses():
    sk, cz = Bazos("sk"), Bazos("cz")
    for url in ("https://bazos.sk/inzerat/123456789/x.php", "https://mobil.bazos.sk/inzerat/123456789", "https://www.bazos.sk/inzerat/123456789/"):
        assert sk.parse_url(url).ad_id == "123456789" and not cz.parse_url(url)
    assert cz.parse_url("https://bazos.cz/inzerat/1/x.php").currency == "CZK"
    for url in ("https://evilbazos.sk/inzerat/1/x.php", "https://bazos.sk.evil.com/inzerat/1/", "https://bazos.sk/inzerat/1x/"):
        assert not sk.parse_url(url)


def test_commented_seed_links_are_skipped(world):
    p, run, con, d = world
    (d / "seed_links.txt").write_text(
        "# https://www.bazos.sk/inzerat/901/a.php\nhttps://www.bazos.sk/inzerat/902/a.php#foto  # https://www.bazos.sk/inzerat/903/a.php\n", encoding="utf8")
    p.ads["902"] = ("iPhone 16 Pro 256GB", 650, "EUR")
    run()
    assert [r["ad_id"] for r in con().execute("SELECT ad_id FROM listings WHERE seed=1")] == ["902"]


def test_kleinanzeigen_robot_page_stops_the_seller_check():
    p = Kleinanzeigen()
    p.http = http.Http(p.hosts, (0, 0), transport=httpx.MockTransport(
        lambda r: httpx.Response(200, text="<h1>Bitte bestätige, dass du kein Roboter bist</h1>")))
    with pytest.raises(http.Blocked):
        p.by_seller(Listing("kleinanzeigen", "1", "", "", seller_key="kleinanzeigen:7"))


# --- the check of the fixes above ---------------------------------------------

@pytest.fixture
def geizhals(world):
    """A hunt in Austria whose only source is Geizhals; go() runs it."""
    _, _, con, d = world
    say(d, markets=["at"], queries=["a", "b"])
    g = Prices({"v1": ("iPhone 16 Pro 256GB", 740, "EUR")})
    return g, lambda: cli.cmd_run(type("A", (), {"slug": "h"})(), {"geizhals": g}, RATES), con, d


def built():
    return report.build(cli.opened("h")[1], cli.load("h"))


def test_an_old_geizhals_price_is_never_ranked(geizhals):
    _, go, con, _ = geizhals
    go()
    c = con()
    c.execute("UPDATE listings SET verdict='candidate', verdict_by='agent', last_seen='2026-01-01T00:00:00+01:00'")
    c.commit()
    data = built()
    assert not (data["ranked"] or data["stale"] or data["barred"])


def test_geizhals_prices_do_not_push_out_offers_entered_by_hand(call, geizhals):
    g, go, con, d = geizhals
    g.ads = {f"v{i}": ("iPhone 16 Pro 256GB", 500 + i, "EUR") for i in range(29)}
    go()
    id = call("offer", "h", "--url", "https://shop.at/a", "--title", "iPhone 16 Pro 256GB", "--price", "700", "--market", "at", "--condition", "new").split()[0]
    assert id in call("list", "h")
    out = call("report", "h")
    text = next((d / "reports").glob("*.md")).read_text(encoding="utf8")
    assert id in text and "and 15 more" in text and "to check 30" in out


def test_geizhals_price_follows_the_market_and_the_budget(call, geizhals):
    g, go, con, _ = geizhals
    g.ads["v2"] = ("Hülle iPhone 16 Pro 256GB", 12, "EUR")
    go()
    assert [r["id"] for r in built()["stale"]] == ["geizhals:v1"]
    g.ads["v1"] = ("iPhone 16 Pro 256GB", 950, "EUR")
    go()
    assert db.get(con(), "geizhals:v1")["price"] == 950 and not built()["stale"]


def test_geizhals_never_claims_an_unread_query(geizhals, capsys):
    g, go, con, _ = geizhals
    search = g.search
    def blocked(*a, **k):
        raise http.Blocked("HTTP 403")
    g.search = blocked
    go()
    g.search = search
    capsys.readouterr()
    go()
    assert "unread" not in capsys.readouterr().out


def test_facebook_tracking_does_not_split_one_post(call, world):
    offer_ = lambda q: call("offer", "h", "--url", f"https://www.facebook.com/groups/1/permalink.php?{q}", "--title", "iPhone 16 Pro 256GB",
                            "--price", "600", "--market", "sk", "--condition", "used", "--channel", "private").split()[0]
    one = offer_("story_fbid=7&id=1&__cft__[0]=AZa&__tn__=R")
    assert one == offer_("story_fbid=7&id=1&__cft__[0]=AZb&fbclid=x") != offer_("story_fbid=8&id=1")


def test_corrected_channel_drops_the_estimates_made_for_the_other(call, world):
    _, _, con, _ = world
    base = ("offer", "h", "--url", "https://x.sk/a", "--title", "iPhone 16 Pro 256GB", "--price", "600", "--market", "sk", "--condition", "used")
    id = call(*base, "--verified").split()[0]
    call("verdict", "h", id, "candidate", "--risk", "0.01")
    call(*base, "--channel", "private", "--verified")
    assert json.loads(db.get(con(), id.replace("shop:", "manual:"))["estimates"]) == {}


def test_a_cut_list_of_shop_offers_says_how_many_are_left(call, world):
    for i in range(3):
        call("offer", "h", "--url", f"https://shop{i}.sk/x", "--title", "iPhone 16 Pro", "--price", "700", "--condition", "new", "--market", "sk")
    out = call("list", "h", "--limit", "2")
    assert out.count("\nCHECK ") == 2 and "1 more, --limit shows them" in out


def test_a_skipped_shop_is_not_offered_and_its_link_says_so(call, world, capsys):
    p, run, con, folder = world
    settings = json.loads((folder / "hunt.yaml").read_text(encoding="utf8"))
    assert "Alza.sk" in call("shops", "h")
    (folder / "hunt.yaml").write_text(json.dumps(settings | {"skip": ["alza_sk", "sbazar"]}), encoding="utf8")
    assert "Alza.sk" not in call("shops", "h")
    (folder / "seed_links.txt").write_text("https://www.sbazar.cz/inzerat/123456789-x", encoding="utf8")
    run()
    out = capsys.readouterr().out
    assert "sbazar" in out and "skipped in hunt.yaml" in out and "--markets" not in out
