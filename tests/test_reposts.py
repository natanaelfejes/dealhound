"""Reposted ads, shop lists and what the report says about them. No network."""
import json
import os
import subprocess
import sys
import time
from argparse import Namespace

import httpx
import pytest
import yaml

from dealhound import cli, db, fx, http, images, report, shops, value
from dealhound.filters import FROM_TEXT
from dealhound.http import Blocked, Gone, Http
from dealhound.providers import REGISTRY, base
from dealhound.providers.base import Listing, Page
from test_deals import FIX, RATES, con_set, hunt, row, served, world  # noqa: F401
from test_guarded import ad, fb, site
from test_coverage import Site
from test_dedupe import TEXT
from test_copies import GOOD, shape, shop, verdict, waiting
from test_copy_chains import CARD, EDITED, flags, three


# --- copies -------------------------------------------------------------------

@pytest.mark.parametrize("what,word", [("scam", "scam"), ("rejected", "rejected")])
def test_an_edited_repost_of_a_refused_ad_names_that_ad(world, what, word):
    p, run, con, _ = world
    shape(p, a=(600, "s1", TEXT, {}))
    run()
    verdict("a", what)
    shape(p, a=(600, "s1", TEXT, {}), b=(600, "s1", EDITED, {}))
    run()
    assert waiting(con) == {"b"} and "maybe the same ad as bazos_sk:a" in flags(con, "b") and word in flags(con, "b")
    verdict("b", "new", confirm=["copy"])
    run()
    assert "maybe the same" not in flags(con, "b")


def barred(world, **c):
    """a is judged good, then the hunt changes and forbids it for its place"""
    p, run, con, d = world
    near, far = {"lat": 48.15, "lon": 17.11, "location": "Bratislava"}, {"lat": 49.2, "lon": 18.7, "location": "Žilina"}
    shape(p, a=(600, "s1", TEXT, far), c=(610, "s3", c.pop("text", TEXT), c.pop("where", near)))
    return p, run, con, d, lambda: (d / "hunt.yaml").write_text(json.dumps(yaml.safe_load((d / "hunt.yaml").read_text(encoding="utf8")) | {
        "allow_shipping_private": False, "zones": [{"name": "BA", "lat": 48.15, "lon": 17.11, "radius_km": 20}]}), encoding="utf8")


def test_an_ad_the_hunt_forbids_does_not_swallow_a_good_copy(world):
    p, run, con, d, pickup = barred(world)
    copy = p.ads.pop("c")
    run()
    verdict("a", "candidate")
    pickup()
    p.ads["c"] = copy
    run()
    assert "outside your zones" in db.get(con(), "bazos_sk:a")["reasons"]
    assert db.get(con(), "bazos_sk:c")["verdict"] == "new"


def test_a_copy_comes_back_when_the_hunt_forbids_the_other_ad(world):
    p, run, con, d, pickup = barred(world, text=GOOD)
    run()
    verdict("a", "candidate")
    verdict("c", "duplicate", of="bazos_sk:a")
    assert not report.returned(con())
    pickup()
    run()
    assert "did not pass" in report.returned(con())["bazos_sk:c"]


def test_two_forbidden_copies_stay_as_they_are(world):
    p, run, con, d, pickup = barred(world, text=GOOD, where={"lat": 49.2, "lon": 18.7})
    run()
    verdict("a", "candidate")
    verdict("c", "duplicate", of="bazos_sk:a")
    pickup()
    run()
    assert not report.returned(con())


def test_a_copy_of_a_refused_ad_stays_away_after_that_ad_is_gone(world):
    _, _, con, _ = three(world)
    verdict("c", "duplicate", of="bazos_sk:a")
    verdict("a", "scam")
    con_set(con, "bazos_sk:a", state="gone")
    assert waiting(con) == {"b"}


def test_the_cheapest_at_the_end_of_a_chain_can_change_places(world):
    p, run, con, _ = three(world)
    verdict("c", "duplicate", of="bazos_sk:b")
    verdict("b", "duplicate", of="bazos_sk:a")
    p.ads["c"] = (p.ads["c"][0], 550, "EUR")
    run()
    assert "cheaper than bazos_sk:a" in report.returned(con())["bazos_sk:c"]
    verdict("a", "duplicate", of="bazos_sk:c")
    assert waiting(con) == {"c"}


def test_a_long_chain_of_copies_is_quick(world):
    p, run, con, _ = world
    n = 24
    shape(p, **{f"x{i}": (400 + i, f"s{i}", f"{GOOD} Kus číslo {i}.", {}) for i in range(n)})
    run()
    for i in range(n):                                                        # a circle: nobody in it stands for the others
        con_set(con, f"bazos_sk:x{i}", verdict="duplicate", verdict_by="agent", estimates=json.dumps({"of": f"bazos_sk:x{(i - 1) % n}"}))
    t = time.perf_counter()
    assert not report.returned(con())
    assert time.perf_counter() - t < 1


def test_the_report_says_why_a_copy_without_a_price_is_back(world):
    _, _, con, d = three(world)
    verdict("c", "duplicate", of="bazos_sk:a")
    con_set(con, "bazos_sk:a", state="gone")
    con_set(con, "bazos_sk:c", price=None, price_eur=None)
    md = report.write(con(), hunt(require=["16 pro"], expect=[], reject=[]), "h", d)[0].read_text(encoding="utf8")
    assert "copy returned" in md.split("Without a price")[1].split("##")[0]


def test_a_returned_shop_offer_is_shown_even_when_just_verified(world):
    _, run, con, _ = world
    run()
    c = con()
    for i in "xy":
        c.execute("INSERT INTO listings(id,platform,url,title,market,channel,price,currency,price_eur,condition,state,verified_at,verdict,verdict_by,estimates) "
                  "VALUES(?,'shop',?,'iPhone 16 Pro','sk','shop',600,'EUR',600,'new',?,?,?,'agent',?)",
                  (f"shop:{i}", f"https://x.sk/{i}", "gone" if i == "x" else "active", db.now(), "candidate" if i == "x" else "duplicate", json.dumps({"of": "shop:x"} if i == "y" else {})))
    c.commit()
    assert "shop:y" in {r["id"] for r in report.build(c, hunt(require=[], expect=[], reject=[]))["stale"]}


# --- shops --------------------------------------------------------------------

def test_a_price_list_read_by_a_run_is_not_a_checked_shop(world):
    _, _, con, _ = world
    c = con()
    c.execute("INSERT INTO runs(started,finished,scope,status) VALUES(?,?,'{}',?)", (db.now(), db.now(), json.dumps({"alza_sk": "20 výsledkov, ok"})))
    c.commit()
    done, todo = shops.table(c, hunt(markets=["sk"]))
    assert not done
    assert "only leads" in next(head for head, _ in todo if head.startswith("Alza.sk"))


def test_the_shop_list_covers_what_its_reader_sells():
    makers = {n: make() for n, make in REGISTRY.items()}
    for s in shops.SHOPS:
        if s.get("provider"):
            assert set(makers[s["provider"]].conditions) <= set(s["conditions"]), s["name"]


def test_a_specialised_shop_says_what_it_sells():
    todo = [head for head, _ in shops.table(db.connect(":memory:"), hunt(markets=["cz"], conditions=["refurb"]))[1]]
    assert any(h.startswith("FixTime") and "phones" in h for h in todo)


def test_offers_whose_links_lead_nowhere_are_counted():
    class Own(type(REGISTRY["alza_sk"]())):
        def read(self, html):
            yield from (self.offer(n, f"/d{n}.htm", "Vec", 10.0) for n in range(3))
    p = Own("sk")
    p.http = Http(p.hosts, delay=(0, 0), transport=httpx.MockTransport(lambda r: httpx.Response(200, text="x")))
    found = p.search("x", hunt(), 0, 900, 0)
    assert not found and "3" in found.note and "urljoin" in found.note


def test_amazon_and_allegro_count_cards_they_do_not_understand():
    card = '<div data-component-type="s-search-result" data-asin="B0000000{0:02}"><h2 {1}="Vec {0}"></h2><span class="a-price"><span class="a-offscreen">10,00 €</span></span></div>'
    found = shop("amazon_de", "".join(card.format(n, "aria-label" if n < 2 else "nove") for n in range(20))).search("x", hunt(), 0, 900, 0)
    assert len(found) == 2 and "18 of 20" in found.note
    state = {"__listing_StoreState": {"items": {"elements": [{"id": n, "url": f"https://allegro.sk/ponuka/x-{n}"} for n in range(9)]}}}
    found = shop("allegro_sk", f'<script type="application/json">{json.dumps(state)}</script>').search("x", hunt(), 0, 900, 0)
    assert not found and "9 of" in found.note


def test_check_fails_when_the_reader_no_longer_understands_the_page(monkeypatch, capsys):
    html = "".join(CARD.format(n, "name" if n < 3 else "nove-meno") for n in range(1, 24))
    p = shop("alza_sk", html)
    monkeypatch.setitem(cli.REGISTRY, "alza_sk", lambda **kw: p)
    with pytest.raises(SystemExit) as e:
        cli.cmd_check(Namespace(query="x", site="alza_sk", markets=None))
    assert e.value.code == 1 and "21 of 23" in capsys.readouterr().out


class Own(base.BaseProvider):
    name, market, hosts, image_hosts = "own", "sk", ("www.own.sk",), ("img.own.sk",)

    def places(self, hunt):
        return []

    def search(self, *a, **kw):
        return Page([Listing("own", "1", "https://www.own.sk/1", "Vec", market="sk", price=1.0)])

    def detail(self, x):
        return x

    def parse_url(self, url):
        return Listing("own", "1", url, "", market="sk")


def test_check_survives_a_site_without_places(monkeypatch, capsys):
    monkeypatch.setitem(cli.REGISTRY, "own", Own)
    cli.cmd_check(Namespace(query="x", site="own", markets=None))
    assert "own: reads, 1" in capsys.readouterr().out


def test_check_prints_a_sites_note_without_its_control_codes(monkeypatch, capsys):
    class Loud(Own):
        def search(self, *a, **kw):
            return Page([], note="\x1b[2Jvsetko\nown: OK \u202e")
    monkeypatch.setitem(cli.REGISTRY, "own", Loud)
    cli.cmd_check(Namespace(query="x", site="own", markets=None))
    out = capsys.readouterr().out
    assert "vsetko own: OK" in out and "\x1b" not in out and "\u202e" not in out


@pytest.mark.parametrize("kw,word", [({"currency": "€"}, "currency"), ({"channel": "eshop"}, "channel"), ({"state": "sold"}, "state"), ({"price": -1}, "price"),
                                     ({"images": [{"thumb": "https://cdn.ine.sk/1.jpg", "full": "https://img.own.sk/1.jpg"}]}, "image_hosts"), ({"images": ["https://img.own.sk/1.jpg"]}, "images")])
def test_check_names_what_the_program_could_not_use(kw, word):
    good = {"market": "sk", "price": 1.0, "images": [{"thumb": "https://img.own.sk/1.jpg", "full": "https://img.own.sk/1.jpg"}]}
    assert not cli.flaws(Listing("own", "1", "https://www.own.sk/1", "Vec", **good), Own())
    assert any(word in f for f in cli.flaws(Listing("own", "1", "https://www.own.sk/1", "Vec", **good | kw), Own()))


# --- the hunt -----------------------------------------------------------------

def call(*argv):
    args = cli.parser().parse_args(argv)
    return args.fn(args)


def test_a_new_hunt_has_the_zones_the_user_named(tmp_path, monkeypatch):
    monkeypatch.setenv("DEALS_HOME", str(tmp_path))
    zones = lambda slug: yaml.safe_load((tmp_path / slug / "hunt.yaml").read_text(encoding="utf8"))["zones"]
    call("new", "a", "--query", "x", "--markets", "sk,cz,at", "--max", "100")
    assert zones("a") == []
    call("new", "b", "--query", "x", "--markets", "sk,cz,at", "--max", "100", "--pickup-only", "--zone", "Nitra,48.31,18.09,50", "--zone", "Praha,50.08,14.43,30")
    assert zones("b") == [{"name": "Nitra", "lat": 48.31, "lon": 18.09, "radius_km": 50}, {"name": "Praha", "lat": 50.08, "lon": 14.43, "radius_km": 30}]
    with pytest.raises(ValueError, match="zone"):
        call("new", "c", "--query", "x", "--markets", "sk,cz,at", "--max", "100", "--pickup-only")
    with pytest.raises(SystemExit):
        call("new", "d", "--query", "x", "--markets", "sk,cz,at", "--max", "100", "--zone", "Nitra")
    assert not (tmp_path / "c").exists()


def test_a_facebook_link_belongs_to_the_country_of_the_user(world, monkeypatch):
    p, _, con, d = world
    (d / "seed_links.txt").write_text("https://www.facebook.com/marketplace/item/123456789/\n", encoding="utf8")
    asked = []
    provs = {n: REGISTRY[n]() for n in ("facebook_at", "facebook_cz", "facebook_sk")}
    provs["facebook_sk"].http, provs["facebook_cz"].http, provs["facebook_at"].http = None, None, None
    for n, x in provs.items():
        x.search = lambda *a, **kw: Page()
        x.detail = lambda l, n=n: asked.append(n) or (_ for _ in ()).throw(ValueError("x"))
    (d / "hunt.yaml").write_text(json.dumps(yaml.safe_load((d / "hunt.yaml").read_text(encoding="utf8")) | {"markets": ["at", "cz", "sk"], "home": "at"}), encoding="utf8")
    cli.cmd_run(Namespace(slug="h"), provs, {"EUR": 1.0, "CZK": 25.0})
    assert asked == ["facebook_at"]


def test_photos_continue_where_they_stopped_and_keep_to_the_country(world, monkeypatch, capsys):
    p, run, con, d = world
    shape(p, a=(600, "s1", TEXT, {}), b=(650, "s2", GOOD, {}), c=(700, "s3", GOOD + " Iný kus.", {"market": "cz"}))
    run()
    wanted = []
    monkeypatch.setattr(images, "download", lambda con, d, ids, *a, **kw: wanted.append(ids) or ({}, []))
    call("images", "h", "--top", "1")
    f = images.folder(d, "bazos_sk:a")
    f.mkdir(parents=True), (f / "sheet.jpg").touch()
    call("images", "h", "--top", "5", "--markets", "sk")
    assert wanted == [["bazos_sk:a"], ["bazos_sk:b"]] and "1 items already have photos" in capsys.readouterr().out


def test_expired_photos_do_not_silence_the_whole_site(world, monkeypatch):
    from test_copy_chains import photos
    asked, done, problems = photos(world, monkeypatch, lambda r: httpx.Response(403), each=6)
    assert len(asked) == images.TIRED ** 2 and any("photos stopped" in x for x in problems) and not http.refusals()


def test_own_rates_work_without_the_bank(tmp_path, monkeypatch, capsys):
    def down(*a, **kw):
        raise OSError("offline")
    monkeypatch.setattr(fx, "Http", down)
    assert fx.rates(tmp_path, {"CZK": 25}) == {"EUR": 1.0, "CZK": 25.0} and "hunt.yaml" in capsys.readouterr().out
    with pytest.raises(RuntimeError, match="fx:"):
        fx.rates(tmp_path)["CZK"]


def test_a_warranty_without_a_source_does_not_claim_one(world):
    _, run, con, _ = world
    run()
    verdict("1", "candidate", warranty=24)
    assert "source not stated" in db.get(con(), "bazos_sk:1")["warranty_source"]


# --- readers -------------------------------------------------------------------

def test_a_page_the_reader_does_not_know_lets_the_site_rest(world):
    p, _ = site("sbazar", "{}")
    run = lambda: cli.cmd_run(Namespace(slug="h"), {"sbazar": p}, RATES)
    run()
    assert http.refusals()[p.site_key]["n"] == 1
    http.remember(p.site_key, {"n": 1, "until": 0})
    run()
    assert http.refusals()[p.site_key]["n"] == 2                              # the answer itself was 200, yet the rest grows


def stub(p, url):
    return p.parse_url(url)


@pytest.mark.parametrize("name,url,body", [
    ("bazos_sk", "https://www.bazos.sk/inzerat/123/x.php", '{"message": "skúste neskôr"}'),
    ("willhaben", "https://www.willhaben.at/iad/x-1234567/", '<script id="__NEXT_DATA__" type="application/json">{"props": {"pageProps": {"error": 1}}}</script>')])
def test_an_error_page_is_not_a_sold_ad(name, url, body):
    p, _ = site(name, body)
    with pytest.raises(Blocked):
        p.detail(stub(p, url))


def test_a_list_that_is_no_list_is_a_block():
    with pytest.raises(Blocked):
        site("bazos_sk", '{"message": "skúste neskôr"}')[0].search("x", hunt(), 0, 900, 0)


@pytest.mark.parametrize("to,what", [("/m-einloggen.html", Blocked), ("/s-handy-telekom/c173", Gone), ("/", Gone)])
def test_only_a_category_or_the_front_page_means_a_removed_ad(to, what):
    p, _ = site("kleinanzeigen", httpx.Response(302, headers={"location": f"https://www.kleinanzeigen.de{to}"}), "<html></html>")
    with pytest.raises(what):
        p.detail(stub(p, "https://www.kleinanzeigen.de/s-anzeige/x/3000000001-173-1"))


@pytest.mark.parametrize("query,what", [("?fromExpiredAdId=1234567", Gone), ("?fromExpiredAdId=7654321", Blocked), ("", Blocked)])
def test_an_expired_willhaben_ad_that_leads_to_its_category_is_gone(query, what):
    """One expired ad used to count as a refusal, and every other text of the site stayed unread."""
    url = "https://www.willhaben.at/iad/kaufen-und-verkaufen/d/kavovar-1234567/"
    category = '<script id="__NEXT_DATA__" type="application/json">{"props": {"pageProps": {"searchResult": {}}}}</script>'
    p, _ = site("willhaben", httpx.Response(301, headers={"location": f"https://www.willhaben.at/iad/kaufen-und-verkaufen/marktplatz/kaffeevollautomaten-5645{query}"}), category)
    with pytest.raises(what):
        p.detail(stub(p, url))


def kleinanzeigen(old, new):
    return site("kleinanzeigen", (FIX / "kleinanzeigen_search.html").read_text(encoding="utf8").replace(old, new))[0]


def test_ads_whose_links_changed_are_a_block_and_no_empty_list():
    with pytest.raises(Blocked):
        kleinanzeigen("data-href", "data-link").search("x", hunt(), 0, 900, 0)


@pytest.mark.parametrize("text,price", [("599,99 €", 599.99), ("Ab 1.599 €", 1599), ("599 € VB", 599)])
def test_kleinanzeigen_prices(text, price):
    import re
    html = re.sub(r"[\d.]+ ?€( VB)?", text, (FIX / "kleinanzeigen_search.html").read_text(encoding="utf8"))
    assert {x.price for x in site("kleinanzeigen", html)[0].search("x", hunt(), 0, 9000, 0)} == {price}


@pytest.mark.parametrize("state,want", [("Neu", "new"), ("Neu mit Etikett", "new"), ("Neu & OVP", "new"), ("Neuwertig", "used"), ("Sehr Gut", "used")])
def test_kleinanzeigen_condition(state, want):
    from dealhound.providers.kleinanzeigen import condition
    assert condition(state.lower()) == want


def thin(pages, **kw):
    """Pages thinner than announced, as Willhaben sends them; returns the coverage and the notes."""
    p = Own()
    p.page_size, left = 10, list(pages)
    p.places = lambda hunt: [None]
    p.search = lambda *a, **k: left.pop(0)
    events = list(cli.search_job(p, hunt(**kw), 0, 900))
    return [x for k, x in events if k == "cover"][0], [x for k, x in events if k == "note"]


def some(a, b, total=None, **kw):
    return Page([Listing("own", str(n), "https://www.own.sk/1", "Vec", market="sk", price=1.0) for n in range(a, b)], total, **kw)


def test_facebook_says_when_there_is_more_than_it_showed():
    listings = [ad(n) for n in range(19)]
    html = fb(*listings)
    data = json.loads(html.split('<script type="application/json">')[1].split("</script>")[0])

    def edges(x):
        if isinstance(x, dict):
            if "edges" in x:
                x["edges"] += [{"node": {"__typename": "MarketplaceFeedAd"}}] * 5
            x = list(x.values())
        for v in x if isinstance(x, list) else ():
            edges(v)
    edges(data)
    p, _ = site("facebook_sk", html.split('<script type="application/json">')[0] + f'<script type="application/json">{json.dumps(data)}</script>')
    notes = [x for k, x in cli.search_job(p, hunt(zones=[{"name": "BA", "lat": 48.15, "lon": 17.11, "radius_km": 20}], allow_shipping_private=False), 0, 900) if k == "note"]
    assert "at most 24" in notes[0]


def test_facebook_leaves_out_every_neighbour_it_can_name():
    p, _ = site("facebook_at", fb(*(ad(n, town=t) for n, t in enumerate(("Wien, W", "Graz, STMK.", "St. Gallen, Switzerland", "Bolzano, Taliansko", "Linz, Österreich", "Wels"))), lat=48.2083))
    zone = next(z for z in p.places(hunt()) if z["name"] == "Vienna")
    assert [x.location for x in p.search("x", hunt(), 0, 900, 0, zone)] == ["Wien, W", "Graz, STMK.", "Linz, Österreich", "Wels"]


def test_amazon_resale_reads_the_price_and_promises_only_used_goods():
    card = ('<div data-component-type="s-search-result" data-asin="B000000001"><h2 aria-label="Vec"></h2><div data-cy="secondary-offer-recipe">'
            '<span>3 gebrauchte Angebote ab <span>1.120,50 €</span></span></div></div>')
    p = shop("resale_de", card)
    assert [x.price for x in p.search("x", hunt(), 0, 9000, 0)] == [1120.5] and p.conditions == ("used",)


def test_a_condition_the_program_guessed_follows_the_rules(world):
    p, run, con, d = world
    shape(p, a=(600, "s1", "Predám telefón. Repasovaný, záruka 12 mesiacov.", {}))
    h = yaml.safe_load((d / "hunt.yaml").read_text(encoding="utf8"))
    (d / "hunt.yaml").write_text(json.dumps(h | {"conditions": ["used"]}), encoding="utf8")
    run()
    assert db.get(con(), "bazos_sk:a")["condition"] == "used"
    (d / "hunt.yaml").write_text(json.dumps(h | {"conditions": ["used", "refurb"]}), encoding="utf8")
    cli.refilter(con(), cli.load("h"))
    assert db.get(con(), "bazos_sk:a")["condition"] == "refurb"


def test_a_dealer_gives_at_least_what_the_law_says():
    r = {"channel": "dealer", "market": "at", "condition": "used", "warranty_source": FROM_TEXT}
    assert value.warranty(r | {"warranty_months": 6})[0] == value.legal(r | {"warranty_months": 6}) == 12


def test_two_words_with_the_same_incomplete_list_both_say_so():
    s = Site(range(400, 460))
    s.page_size = 10
    events = list(cli.search_job(s, hunt(queries=["gravel bike", "gravelbike"], max_pages=2), 400, 800))
    notes = [v for k, v in events if k == "note"]
    assert len(notes) == 2 and all("not visible" in x for x in notes) and "gravelbike" in notes[1]


def test_copied_photos_do_not_hide_that_the_text_matches_too(world):
    """Same photos on two sites used to be the only thing looked at."""
    p, run, con, _ = world
    shape(p, a=(600, "s1", TEXT, {}), b=(650, "s2", EDITED, {}))
    run()
    c = con()
    c.execute("DELETE FROM images")
    for i in "ab":
        c.executemany("INSERT INTO images(id,idx,dhash) VALUES(?,?,?)", [(f"bazos_sk:{i}", n, x * 16) for n, x in enumerate("5a")])
    c.commit()
    assert images.shared(c)
    cli.refilter(c, cli.load("h"))
    assert "maybe the same" in flags(con, "a") and "same photos at another" in flags(con, "a")


def test_the_smallest_budget_of_requests_still_searches(world):
    p, _, con, d = world
    (d / "hunt.yaml").write_text(json.dumps(yaml.safe_load((d / "hunt.yaml").read_text(encoding="utf8")) | {"max_requests": 1}), encoding="utf8")
    p, asked = site("sbazar", (FIX / "sbazar_search.json").read_text(encoding="utf8"))
    cli.cmd_run(Namespace(slug="h"), {"sbazar": p}, RATES)
    assert len(asked) == 1


# --- Windows ------------------------------------------------------------------

def test_output_is_utf8_whatever_the_console_speaks(tmp_path):
    out = subprocess.run([sys.executable, "-c", "from dealhound.cli import main; main()", "sites"], capture_output=True, env=os.environ | {"PYTHONIOENCODING": "cp1252", "DEALS_HOME": str(tmp_path)})
    assert out.returncode == 0, out.stderr
    assert ".py file" in out.stdout.decode("utf8")


def test_files_are_read_and_written_as_utf8():
    import ast
    from pathlib import Path
    root = Path(cli.__file__).parents[1]
    for f in [*root.glob("dealhound/**/*.py"), *root.glob("bench/*.py"), *root.glob("tests/*.py")]:
        for n in ast.walk(ast.parse(f.read_text(encoding="utf8"))):
            if isinstance(n, ast.Call) and getattr(n.func, "attr", "") in ("read_text", "write_text"):
                assert any(k.arg == "encoding" for k in n.keywords), f"{f.name}:{n.lineno}"
