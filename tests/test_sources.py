"""Shops, legal warranties, private offers entered by hand and a seller's other ads. No network."""
import datetime as dt
import json

import httpx
import pytest
from test_deals import BA, FIX, RATES, hunt, offer, served, world  # noqa: F401 (world is a fixture)

from dealhound import cli, db, http, report, shops, value
from dealhound.hunt import CONDITIONS, MARKETS
from dealhound.providers.bazos import Bazos
from dealhound.providers.dba import Dba
from dealhound.providers.kleinanzeigen import Kleinanzeigen
from dealhound.providers.willhaben import Willhaben
from dealhound.providers.base import Listing


@pytest.fixture
def call(world, monkeypatch, capsys):
    """Runs one `deals` command line and returns what it printed."""
    monkeypatch.setattr(cli.fx, "rates", lambda *a: RATES)
    def go(*argv):
        args = cli.parser().parse_args(argv)
        capsys.readouterr()
        args.fn(args)
        return capsys.readouterr().out
    return go


def say(d, **kw):
    f = d / "hunt.yaml"
    f.write_text(json.dumps(json.loads(f.read_text(encoding="utf8")) | kw), encoding="utf8")


# --- legal warranty ----------------------------------------------------------

@pytest.mark.parametrize("market,condition,channel,months", [
    ("sk", "new", "shop", 24), ("cz", "used", "dealer", 12), ("at", "refurb", "shop", 12), ("de", "open_box", "shop", 12),
    ("dk", "used", "dealer", 24), ("dk", "new", "shop", 24), ("sk", "new", "private", 0), ("dk", "used", "private", 0)])
def test_unknown_warranty_falls_back_to_the_law(market, condition, channel, months):
    o = offer("a", 600, channel, condition) | {"market": market, "warranty_months": None, "warranty_source": ""}
    got, source = value.warranty(o)
    assert got == months and ("registered business" in source) == (channel != "private") and ("pass on" in source) == (channel == "private")
    assert value.assess(o, {}, hunt(), 600)["warranty"] == months


def test_stated_warranty_always_wins():
    o = offer("a", 600, "shop", "used", 36) | {"warranty_source": "predajca X"}
    assert value.warranty(o) == (36, "predajca X")
    assert value.warranty(o | {"warranty_months": 0})[0] == 0


def test_unverified_warranty_never_removes_a_verified_one():
    sure, legal = offer("sure", 650, "shop", "refurb", 12, grade=5), offer("legal", 500, "shop", "refurb", grade=5)
    legal |= {"warranty_months": None}
    assert value.rank([sure, legal], {}, hunt(), 600)[1] == []
    assert [i["row"]["id"] for i in value.rank([sure, legal | {"warranty_months": 12}], {}, hunt(), 600)[1]] == ["sure"]


def test_report_names_the_source_of_the_warranty(call, world):
    p, run, con, d = world
    run()
    call("offer", "h", "--url", "https://shop.sk/a", "--title", "iPhone 16 Pro 256GB", "--price", "600", "--market", "sk", "--condition", "refurb", "--verified")
    call("verdict", "h", "bazos_sk:1", "candidate")
    md = report.write(con(), cli.load("h"), "h", d)[0].read_text(encoding="utf8")
    assert "12 months" in md and "registered business" in md and "pass on" in md


# --- a private person sells, entered by hand ---------------------------------

FB = ("offer", "h", "--url", "https://www.facebook.com/marketplace/item/123456/?ref=search", "--title", "iPhone 16 Pro 256GB",
      "--price", "600", "--market", "sk", "--condition", "used", "--channel", "private", "--place", "Bratislava")


def test_private_offer_is_judged_as_a_private_seller(call, world):
    p, run, con, d = world
    run()
    call(*FB, "--verified")
    r = dict(con().execute("SELECT * FROM listings WHERE platform='manual'").fetchone())
    assert (r["channel"], r["url"], r["location"]) == ("private", "https://www.facebook.com/marketplace/item/123456/", "Bratislava")
    [i] = [i for i in report.build(cli.opened("h")[1], cli.load("h"))["ranked"] if i["row"]["id"] == r["id"]]
    assert i["value"]["risk"] >= 0.08 and i["value"]["warranty"] == 0
    assert not any(run().values()) and p.details == 2                        # it is no news and no portal is asked about it
    assert db.get(con(), r["id"])["state"] == "active" and db.get(con(), r["id"])["verdict"] == "candidate"


def test_private_offer_needs_a_fresh_look(call, world):
    p, run, con, _ = world
    call(*FB)
    b = report.build(cli.opened("h")[1], cli.load("h"))
    assert not b["ranked"] and [r["platform"] for r in b["stale"]] == ["manual"]
    call(*FB, "--verified")
    c = con()
    c.execute("UPDATE listings SET verified_at=?", ((dt.datetime.now().astimezone() - dt.timedelta(hours=49)).isoformat(),))
    c.commit()
    assert not report.build(c, cli.load("h"))["ranked"]


def test_private_offer_obeys_pickup_only(call, world):
    _, _, _, d = world
    say(d, **BA, allow_shipping_private=False)
    id = call(*FB, "--verified").split()[0]
    assert report.build(cli.opened("h")[1], cli.load("h"))["barred"]
    call("verdict", "h", id, "candidate", "--confirm", "place")
    assert report.build(cli.opened("h")[1], cli.load("h"))["ranked"]


def test_supported_portals_are_not_entered_by_hand(call):
    with pytest.raises(ValueError, match="deals link h"):
        call("offer", "h", "--url", "https://www.dba.dk/recommerce/forsale/item/12345678", "--title", "x", "--price", "1",
             "--market", "dk", "--condition", "used", "--channel", "private")


def test_a_facebook_group_post_points_to_the_manual_entry(world, capsys):
    p, run, con, d = world
    (d / "seed_links.txt").write_text("https://www.facebook.com/groups/1/permalink/2/", encoding="utf8")
    run()
    assert "--channel private" in capsys.readouterr().out


# --- the seller's other ads --------------------------------------------------

def test_sellers_other_ads_per_site():
    s = Listing("bazos_cz", "1", "", "", seller_key="bazos_cz:111", seller={"phone_id": "111", "email_id": "222"})
    p, urls = Bazos("cz"), []
    p.http = http.Http(p.hosts, (0, 0), transport=httpx.MockTransport(
        lambda r: urls.append(r.url) or httpx.Response(200, content=(FIX / "bazos_search.json").read_bytes())))
    ads, _ = p.by_seller(s)
    assert len(ads) == 4 and ads[0].price == 19999 and urls[0].params["phone_id"] == "111" and "query" not in urls[0].params

    html = (FIX / "willhaben_search.html").read_text(encoding="utf8").replace(
        '"pageProps": {', '"pageProps": {"trustSignals": {"reputation": {"feedback": {"overallScore": 0.9, "receivedCount": 7}}}, ', 1)
    p, urls = Willhaben(), []
    p.http = http.Http(p.hosts, (0, 0), transport=httpx.MockTransport(lambda r: urls.append(r.url) or httpx.Response(200, text=html)))
    ads, facts = p.by_seller(Listing("willhaben", "1", "", "", seller_key="willhaben:x", seller={"login_id": 55}))
    assert ads and facts["rating_count"] == 7 and urls[0].path.endswith("/verkaeuferprofil/55")

    p, urls = Kleinanzeigen(), []
    p.http = http.Http(p.hosts, (0, 0), transport=httpx.MockTransport(
        lambda r: urls.append(r.url) or httpx.Response(200, content=(FIX / "kleinanzeigen_search.html").read_bytes())))
    ads, _ = p.by_seller(Listing("kleinanzeigen", "1", "", "", seller_key="kleinanzeigen:77"))
    assert len(ads) == 2 and str(urls[0]) == "https://www.kleinanzeigen.de/s-bestandsliste.html?userId=77"
    for key in ("kleinanzeigen:7&x=1", "kleinanzeigen:"):
        with pytest.raises(ValueError):
            p.by_seller(Listing("kleinanzeigen", "1", "", "", seller_key=key))
    assert Dba().by_seller(Listing("dba", "1", "", "", seller_key="dba:1")) is None


def test_seller_command_saves_shows_and_waits_a_week(call, world, monkeypatch):
    p, run, con, _ = world
    run()
    asked = []
    def by_seller(x):
        asked.append(x.seller_key)
        return [Listing("bazos_sk", str(n), f"https://www.bazos.sk/{n}", f"iPhone 16 Pro\nč. {n}", price=600) for n in range(60)], {"rating_count": 3}
    p.by_seller = by_seller
    monkeypatch.setitem(cli.REGISTRY, "bazos_sk", lambda **k: p)
    out = call("seller", "h", "bazos_sk:1")
    data = db.seller(con(), "s1")
    assert asked == ["s1"] and len(data["other_ads"]) == 50 and data["rating_count"] == 3 and "\n" not in data["other_ads"][0]["title"]
    assert "50" in out
    call("seller", "h", "bazos_sk:1")
    assert asked == ["s1"]                                                    # still fresh
    out = call("show", "h", "bazos_sk:1")
    assert "iPhone 16 Pro č. 7" in out.split("UNTRUSTED")[1] and "č. 7" not in out.split("UNTRUSTED")[0]
    assert "similar items" in db.get(con(), "bazos_sk:1")["flags"] and db.get(con(), "bazos_sk:1")["verdict"] == "new"
    assert "similar items" not in db.get(con(), "bazos_sk:2")["flags"]
    assert not value.doubts(db.get(con(), "bazos_sk:1"))                      # it is a question about the seller, not the goods
    run()
    assert len(db.seller(con(), "s1")["other_ads"]) == 50                     # a later run keeps them
    with pytest.raises(ValueError):
        call("seller", "h", *[f"bazos_sk:{n}" for n in range(11)])


def test_seller_command_stops_at_a_block(call, world, monkeypatch):
    p, run, con, _ = world
    run()
    asked = []
    def by_seller(x):
        asked.append(x)
        raise http.Blocked("HTTP 403")
    p.by_seller = by_seller
    monkeypatch.setitem(cli.REGISTRY, "bazos_sk", lambda **k: p)
    out = call("seller", "h", "bazos_sk:1", "bazos_sk:2")
    assert len(asked) == 1 and "BLOCKED" in out
    p.by_seller = lambda x: None
    assert "without signing in" in call("seller", "h", "bazos_sk:1")


# --- shops and the research prompt -------------------------------------------

def test_shop_list_is_usable():
    names = [s["name"] for s in shops.SHOPS]
    assert len(names) == len(set(names))
    for s in shops.SHOPS:
        assert s["market"] in {*MARKETS, "any"} and set(s["conditions"]) <= set(CONDITIONS) and s["check"] in ("agent", "manual")
        assert s["url"].startswith("https://") and s["url"].count("{q}") == (s["host"] != "apple.com")
    for m in MARKETS:
        assert {c for s in shops.SHOPS if s["market"] == m for c in s["conditions"]} >= {"new", "refurb"}


def test_shops_checked_and_unchecked(call, world):
    _, _, con, d = world
    say(d, queries=["l'oréal & co"], markets=["sk", "cz"])
    out = call("shops", "h")
    assert "l%27or%C3%A9al%20%26%20co" in out and "'" not in out and "Heureka.sk" in out and "Geizhals" not in out
    assert "Heureka.sk" in out.split("NOT CHECKED")[1]
    call("shops", "h", "--done", "heureka.sk", "--note", "nič vhodné")
    call("offer", "h", "--url", "https://www.refurbed.sk/p/x", "--title", "iPhone 16 Pro", "--price", "600", "--market", "sk", "--condition", "refurb", "--verified")
    done, todo = call("shops", "h").split("NOT CHECKED")
    assert "nič vhodné" in done and "refurbed.sk" in done and "refurbed.cz" in todo and "Heureka.sk" not in todo
    assert "refurbed.sk" not in call("shops", "h", "--conditions", "new")
    md, page, _ = report.write(con(), cli.load("h"), "h", d)
    for text in (md.read_text(encoding="utf8"), page.read_text(encoding="utf8")):
        assert "not checked" in text.lower() and "nič vhodné" in text
    c = con()
    old = (dt.datetime.now().astimezone() - dt.timedelta(hours=49)).isoformat()
    c.execute("UPDATE shop_checks SET at=?", (old,))
    c.execute("UPDATE listings SET verified_at=?", (old,))
    c.commit()
    done, todo = call("shops", "h").split("NOT CHECKED")
    assert "Heureka.sk" in todo and "refurbed.sk" in todo
    with pytest.raises(ValueError):
        call("shops", "h", "--done", "neexistuje")


def test_a_lookalike_address_does_not_mark_a_shop(call):
    call("offer", "h", "--url", "https://notrefurbed.sk/x", "--title", "iPhone 16 Pro", "--price", "600", "--market", "sk", "--condition", "refurb")
    call(*FB)
    assert "refurbed.sk" in call("shops", "h").split("NOT CHECKED")[1]


def test_brief_carries_the_hunt(call, world):
    _, _, _, d = world
    say(d, queries=["sony 35mm"], markets=["sk", "dk"], budget_eur={"min": 100, "max": 450}, conditions=["used"])
    out = call("brief", "h")
    for word in ("sony 35mm", "450 €", "Slovakia", "Denmark", "3 years", "used"):
        assert word in out
    assert "Czechia" not in out and "{" not in out


# --- what the last review found ----------------------------------------------

def test_show_works_before_the_detail_is_loaded(call, world):
    p, run, con, d = world
    say(d, max_details=0)
    run()
    assert db.get(con(), "bazos_sk:1")["detail_at"] is None
    assert "bazos_sk:2" in call("show", "h", "bazos_sk:1", "bazos_sk:2")


def test_unknown_stock_is_not_zero(call, world, monkeypatch):
    p, run, con, _ = world
    run()
    c = con()
    c.execute("UPDATE listings SET seller_key='s1'")
    c.commit()
    p.by_seller = lambda x: None
    monkeypatch.setitem(cli.REGISTRY, "bazos_sk", lambda **k: p)
    out = call("seller", "h", "bazos_sk:1", "bazos_sk:2")
    assert "has 0" not in out and "bazos_sk:2: not found out" in out


def test_an_unverified_offer_does_not_mark_the_shop(call):
    offer_ = ("offer", "h", "--url", "https://www.refurbed.sk/p/x", "--title", "iPhone 16 Pro", "--price", "600", "--market", "sk", "--condition", "refurb")
    call(*offer_)
    assert "refurbed.sk" in call("shops", "h").split("NOT CHECKED")[1]
    call(*offer_, "--verified")
    assert "refurbed.sk" in call("shops", "h").split("NOT CHECKED")[0]


def test_two_facebook_posts_stay_apart(call, world):
    post = "https://www.facebook.com/permalink.php?story_fbid={}&id=9"
    ids = {call("offer", "h", "--url", post.format(n), *FB[4:]).split()[0] for n in (111, 222)}
    assert len(ids) == 2


def test_forgotten_private_channel_can_be_corrected(call, world):
    _, _, con, _ = world
    shop = call(*(x for x in FB if x not in ("--channel", "private")), "--warranty", "24", "--warranty-source", "x", "--verified").split()[0]
    call("verdict", "h", shop, "top", "--note", "videl som")
    fixed = call(*FB, "--verified").splitlines()[-1].split()[0]
    [r] = con().execute("SELECT * FROM listings WHERE url LIKE '%facebook%'").fetchall()
    assert (r["id"], r["channel"], r["verdict"], r["note"], r["warranty_months"]) == (fixed, "private", "top", "videl som", None)


def test_allegro_and_amazon_are_offered(call, world):
    _, _, _, d = world
    say(d, markets=["sk", "cz", "at"])
    todo = call("shops", "h").split("NOT CHECKED")[1]
    for name in ("Allegro.sk", "Allegro.cz", "Amazon.de (AT)", "Amazon Resale (AT)"):
        assert name in todo


def test_a_new_offer_does_not_mark_the_resale_shop(call, world):
    _, _, _, d = world
    say(d, markets=["at"])
    offer_ = ("offer", "h", "--url", "https://www.amazon.de/dp/x", "--title", "iPhone 16 Pro", "--price", "600", "--market", "at", "--verified", "--condition")
    call(*offer_, "new")
    done, todo = call("shops", "h").split("NOT CHECKED")
    assert "Amazon.de (AT)" in done and "Amazon Resale (AT)" in todo
