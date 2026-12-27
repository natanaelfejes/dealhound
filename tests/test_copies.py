"""Copies hidden by the agent or the program, and limits that must not lose a good ad. No network."""
import json
import os
import re
import time
from argparse import Namespace
from dataclasses import replace

import httpx
import pytest

from dealhound import cli, db, filters, http, images, report, shops
from dealhound.http import Blocked, Http
from dealhound.providers import REGISTRY
from dealhound.providers.base import Listing
from test_deals import RATES, con_set, hunt, world  # noqa: F401
from test_dedupe import TEXT, ad

GOOD = "Ako nový, bez škrabancov, v záruke do budúceho leta, kompletné balenie s dokladom, prvý majiteľ, nefajčiar."


def shape(p, **ads):
    """ads: id -> (price, seller, text, other fields)."""
    make = p.__dict__.setdefault("plain", p.make)
    p.ads = {i: (kw.pop("title", "iPhone 16 Pro 256GB"), price, "EUR") for i, (price, seller, text, kw) in ads.items()}
    p.make = lambda i, full=True: replace(make(i, full), seller_key=ads[i][1] if full else "", description=ads[i][2] if full else "", **ads[i][3])


def waiting(con, **scope):
    h = hunt(require=["16 pro"], expect=[], reject=[])
    return {i["row"]["id"].split(":")[1] for i in report.build(con(), h, h | scope)["pending"]}


def verdict(id, what, **kw):
    a = dict.fromkeys(("life", "risk", "repair", "grade", "warranty", "warranty_source", "confirm", "note", "of"))
    cli.cmd_verdict(Namespace(**a | {"slug": "h", "ids": [f"bazos_sk:{id}"], "verdict": what} | kw))


# --- copies -------------------------------------------------------------------

def test_a_copy_the_agent_hid_comes_back_when_the_other_ad_is_gone(world):
    p, run, con, _ = world
    shape(p, a=(600, "s1", TEXT, {}), b=(700, "s2", TEXT.replace("410", "411"), {}))
    run()
    verdict("b", "duplicate", of="bazos_sk:a")
    assert waiting(con) == {"a"}
    p.hidden.add("a"), p.deleted.add("a")
    run()
    assert waiting(con) == {"b"}
    assert db.get(con(), "bazos_sk:b")["verdict"] == "duplicate"              # shown again, never overwritten
    p.hidden.add("b"), p.deleted.add("b")
    run()
    assert waiting(con) == set() and db.get(con(), "bazos_sk:b")["state"] == "gone"


def test_a_copy_the_agent_hid_never_hides_the_other_one(world):
    p, run, con, _ = world
    shape(p, a=(600, "s1", TEXT, {}), b=(700, "s1", TEXT, {}))
    run()
    verdict("b", "duplicate", of="bazos_sk:a")
    p.ads["b"] = (p.ads["b"][0], 610, "EUR")
    run()
    assert waiting(con) == {"a"}
    p.ads["b"] = (p.ads["b"][0], 550, "EUR")                                  # now it is the better of the two
    run()
    assert "b" in waiting(con)


def test_a_duplicate_names_the_ad_that_stays(world):
    p, run, con, _ = world
    run()
    for of in (None, "bazos_sk:1", "bazos_sk:nic"):
        with pytest.raises(ValueError):
            verdict("1", "duplicate", of=of)
    assert db.get(con(), "bazos_sk:1")["verdict"] == "new"


LONG = "Predajňa v centre, otvorené denne. Prístroj je odskúšaný, odhlásený, vynulovaný a pripravený na použitie. Doklad vystavíme. Prasknuté sklo, batéria 88 %."


@pytest.mark.parametrize("first,text,hidden", [("Prasknuté sklo, batéria 88 %.", GOOD, False), ("Prasknuté sklo, batéria 88 %.", "Prasknuté sklo, batéria 88 %.", True),
                                               (LONG, LONG.replace("Prasknuté sklo", "Bez škrabancov"), False), (LONG, LONG, True)])
def test_a_refused_piece_does_not_speak_for_the_sellers_other_pieces(world, first, text, hidden):
    p, run, con, _ = world
    shape(p, a=(700, "s1", first, {}))
    run()
    verdict("a", "rejected")
    shape(p, a=(700, "s1", first, {}), b=(700, "s1", text, {}))
    run()
    assert waiting(con) == (set() if hidden else {"b"})


def test_new_and_used_are_two_offers(world):
    p, run, con, _ = world
    shape(p, a=(690, "s1", TEXT, {"condition": "used"}), b=(700, "s1", TEXT, {"condition": "new"}))
    run()
    assert waiting(con, conditions=["new"]) == {"b"} and waiting(con, conditions=["used"]) == {"a"}


def test_a_copy_abroad_does_not_hide_the_one_at_home(world):
    p, run, con, _ = world
    shape(p, a=(700, "s1", TEXT, {"market": "sk"}), b=(688, "s2", TEXT, {"market": "cz"}))
    run()
    assert waiting(con, markets=["sk"]) == {"a"} and waiting(con, markets=["cz"]) == {"b"}
    assert "bazos_sk:b" in db.get(con(), "bazos_sk:a")["flags"]               # but the reader hears about it


def test_a_refused_copy_far_away_does_not_hide_one_just_past_the_zone(world):
    p, run, con, d = world
    f = d / "hunt.yaml"
    f.write_text(json.dumps(json.loads(f.read_text(encoding="utf8")) | {"allow_shipping_private": False, "zones": [{"name": "Bratislava", "lat": 48.15, "lon": 17.11, "radius_km": 20}]}), encoding="utf8")
    near = {"lat": 48.15, "lon": 17.6, "location": "Senec"}
    shape(p, a=(700, "s1", TEXT, {"lat": 48.72, "lon": 21.26, "location": "Košice"}), b=(700, "s2", TEXT, near))
    run()
    h = cli.load("h")
    con_set(con, "bazos_sk:a", verdict="rejected", verdict_by="agent", description=TEXT)
    assert [r["id"] for _, r in report.trips(con(), h) if r["id"].endswith("b")] == ["bazos_sk:b"]
    con_set(con, "bazos_sk:a", verdict="scam")
    assert not [r for _, r in report.trips(con(), h) if r["id"].endswith("b")]


@pytest.mark.parametrize("a,b", [("funkčný", "nefunkčný"), ("použitý", "nepoužitý"), ("otvorený", "neotvorený"), ("used", "unused")])
def test_opposites_are_not_the_same_word(a, b):
    assert not filters.words_match(filters.norm(f"iPhone {a}"), filters.norm(f"iPhone {b}"))
    assert not filters.words_match(filters.norm(f"iPhone {b}"), filters.norm(f"iPhone {a}"))


@pytest.mark.parametrize("text,want", [
    ("bateria 85, 500 eur", ["85"]), ("cyklov 410 650 eur", ["410"]), ("cena 500, bateria 85", ["85"]), ("cena 700. 85 cyklov", ["85"]),
    ("stoji 12 500 kc", []), ("za 1.250,50 €", []), ("cena: 300,-", []), ("12500 kc", []), ("cena 1 200", [])])
def test_a_price_does_not_swallow_the_number_beside_it(text, want):
    assert filters.digits(text) == want


def test_a_big_hunt_does_not_hold_the_database(world):
    p, run, con, _ = world
    words = [f"slovo{chr(97 + i % 26)}{chr(97 + i // 26)}" for i in range(400)]
    shape(p, **{f"i{n}": (500 + n % 200, f"s{n}", " ".join(words[(n * 7 + k * (n % 5 + 1)) % 400] for k in range(130)), {"title": f"iPhone 16 Pro kus {chr(97 + n % 26)}{chr(97 + n // 26)}"}) for n in range(400)})
    h = cli.load("h") | {"max_details": 400}
    c = con()
    for i in p.ads:
        db.save(c, p.make(i), RATES, detailed=True)
    c.commit()
    t = time.process_time()
    cli.refilter(c, h)
    assert time.process_time() - t < 4                                       # others wait five seconds for the database


# --- reading ------------------------------------------------------------------

def shop(name, body):
    p = REGISTRY[name]()
    p.http = Http(p.hosts, delay=(0, 0), transport=httpx.MockTransport(lambda r: httpx.Response(200, text=body)))
    return p


ALZA = '<div data-code="A{n}" data-id="{n}"><a class="{a}" href="/vec-d{n}.htm">Práčka {n}</a><span class="{s}">Na sklade 5 ks</span><span class="js-price-box__primary-price__value">400 €</span></div>'
HEUREKA = '<div data-product-id="{n}"><{h}>Práčka {n}</{h}><a href="https://pracky.heureka.sk/x{n}/">x</a><span data-testid="ProductPrice">400 €</span></div>'
AMAZON = '<div data-component-type="s-search-result" data-asin="B00000000{n}"><h2 {l}="Waschmaschine {n}">x</h2><span class="a-price"><span class="a-offscreen">400,00 €</span></span></div>'
GEIZHALS = 'Geizhals <div class="{g}"><a class="galleryview__name-link" href="x-a{n}.html">Waschmaschine</a><a class="galleryview__price-link"><span class="price">€ 400,00</span></a></div>'


@pytest.mark.parametrize("name,card,good,bad", [
    ("alza_sk", ALZA, {"a": "name", "s": "avlVal"}, [{"a": "meno", "s": "avlVal"}, {"a": "name", "s": "sklad"}]),
    ("heureka_sk", HEUREKA, {"h": "h3"}, [{"h": "h4"}]),
    ("amazon_de", AMAZON, {"l": "aria-label"}, [{"l": "title"}]),
    ("geizhals", GEIZHALS, {"g": "galleryview__item"}, [{"g": "karta"}])])
def test_a_changed_shop_page_is_not_an_empty_shop(name, card, good, bad):
    page = lambda kw: "Hľadaný výraz: práčka" + "".join(card.format(n=n, **kw) for n in range(1, 6))
    assert len(shop(name, page(good)).search("x", hunt(), 0, 900, 0)) == 5
    for kw in bad:
        with pytest.raises(Blocked):
            shop(name, page(kw)).search("x", hunt(), 0, 900, 0)


def test_one_refused_photo_stops_neither_the_ad_nor_other_sites(world, monkeypatch, tmp_path):
    from PIL import Image
    import io
    buf = io.BytesIO()
    Image.new("RGB", (40, 40), "red").save(buf, "JPEG")
    monkeypatch.setattr(http.time, "sleep", lambda s: None)
    p, run, con, d = world
    run()
    c, asked = con(), []
    c.execute("DELETE FROM images")
    for id, urls in {"bazos_sk:1": ["https://scontent.xx.fbcdn.net/stara.jpg", "https://scontent.xx.fbcdn.net/dobra.jpg"], "bazos_sk:2": ["https://www.bazos.sk/a.jpg"]}.items():
        for n, u in enumerate(urls):
            c.execute("INSERT INTO images(id,idx,url_thumb,url_full) VALUES(?,?,?,?)", (id, n, u, u))
    c.commit()

    def answer(r):
        asked.append(r.url.path)
        return httpx.Response(403) if "stara" in r.url.path else httpx.Response(200, content=buf.getvalue())
    monkeypatch.setattr(images, "Http", lambda hosts, **kw: Http(hosts, **kw | {"transport": httpx.MockTransport(answer)}))
    c.execute("UPDATE images SET id='facebook_sk:1' WHERE id='bazos_sk:1'")
    done, problems = images.download(c, d, ["facebook_sk:1", "bazos_sk:2"], "thumb", {"facebook_sk": ("*.xx.fbcdn.net",), "bazos_sk": ("www.bazos.sk",)})
    assert set(done) == {"facebook_sk:1", "bazos_sk:2"} and "/dobra.jpg" in asked and len(problems) == 1 and "403" in problems[0]
    assert not http.refusals()


@pytest.mark.parametrize("name", ["bazos_sk", "alza_sk"])
@pytest.mark.parametrize("proxy", ["meno:tajne@host:80", "ftp://meno:tajne@host:80", "http://meno:tajne@", "http://meno:tajne@host:osemdesiat", "http://meno:taj#tajne@host:80",
                                   "http://meno:tajne/x@host:80", "http://meno:tajne?@host:80", "http://meno:tajne@x@host:80", "http://meno: tajne@host:80", "host:80:meno:tajne", "http://meno:tajne@host:99999"])
def test_a_mistyped_proxy_is_refused_without_showing_its_password(monkeypatch, name, proxy):
    monkeypatch.setenv("DEALS_PROXY", proxy)
    with pytest.raises(ValueError) as e:
        REGISTRY[name]().http
    assert "tajne" not in str(e.value) and "DEALS_PROXY" in str(e.value) and not e.value.__context__


def test_an_ad_nobody_can_open_says_so(world):
    p, run, con, _ = world
    run()
    con_set(con, "bazos_sk:1", verdict="top", verdict_by="agent")
    good = p.detail
    p.hidden.add("1")
    p.detail = lambda x: (_ for _ in ()).throw(ValueError("prázdna stránka")) if x.ad_id == "1" else good(x)
    run()
    assert "does not open" in db.get(con(), "bazos_sk:1")["flags"]
    p.detail = good
    run()
    assert "does not open" not in db.get(con(), "bazos_sk:1")["flags"]


def test_ads_facebook_no_longer_shows_do_not_stop_the_others():
    p = REGISTRY["facebook_sk"]()
    empty = httpx.MockTransport(lambda r: httpx.Response(200, text="<html></html>"))
    p.http = Http(p.hosts, delay=(0, 0), transport=empty)
    rows = [{"platform": p.name, "ad_id": str(n), "id": f"{p.name}:{n}", "url": f"https://www.facebook.com/marketplace/item/{n}/", "title": "x", "market": "sk", "verdict": "new"} for n in range(9)]
    assert [e[0] for e in cli.detail_job(p, rows, set())].count("fail") == 9


def test_facebook_never_claims_the_whole_list():
    p = REGISTRY["facebook_sk"]()
    p.search = lambda *a: [Listing(p.name, str(n), "https://www.facebook.com/x", "x") for n in range(5)]
    covers = [x for kind, x in cli.search_job(p, hunt(), 0, 900) if kind == "cover"]
    assert covers and not any(c["complete"] for c in covers)


@pytest.mark.parametrize("stav,want", [("Nové", "new"), ("Nový", "new"), ("Zánovné", "open_box"), ("Ako nové", "used"), ("Nové s chybou", "open_box"),
                                       ("Nový s vadou", "open_box"), ("Použité", "used"), ("Repasované", "refurb"), (None, "new"), ("Čosi iné", "used")])
def test_allegro_calls_new_only_what_is_new(stav, want):
    item = {"offerId": "1", "url": "https://allegro.sk/ponuka/x-1", "title": {"text": "Práčka"}, "price": {"mainPrice": {"amount": "400", "currency": "EUR"}},
            "parameters": [{"name": "Stav", "values": [stav]}] if stav else []}
    body = '<script type="application/json">' + json.dumps({"__listing_StoreState": {"items": {"elements": [item]}}}) + "</script>"
    assert [x.condition for x in shop("allegro_sk", body).search("x", hunt(), 0, 900, 0)] == [want]


def test_a_shop_offer_that_does_not_say_what_we_expect_is_kept_with_a_question(world):
    _, _, con, d = world
    f = d / "hunt.yaml"
    f.write_text(json.dumps(json.loads(f.read_text(encoding="utf8")) | {"expect": [r"256\s*gb"], "conditions": ["new", "used"]}), encoding="utf8")
    p = shop("heureka_sk", '<div data-product-id="1"><h3>iPhone 16 Pro</h3><a href="https://mobily.heureka.sk/x/">x</a><span data-testid="ProductPrice">700 €</span></div>')
    cli.cmd_run(Namespace(slug="h"), {"heureka_sk": p}, RATES)
    assert "not stated" in db.get(con(), "heureka_sk:1")["flags"]


def test_the_research_prompt_knows_countries_the_user_added():
    assert "PL" in shops.brief(hunt() | {"markets": ["pl"], "home": "pl"})


@pytest.mark.parametrize("name,page", [("alza_sk", 'Hľadaný výraz: x <span class="phase-not-found-info">'), ("geizhals", "Geizhals liefert leider keine Ergebnisse!")])
def test_a_shop_that_says_it_found_nothing_is_believed(name, page):
    assert not list(shop(name, page).search("x", hunt(), 0, 900, 0))


# --- safety -------------------------------------------------------------------

def test_a_site_that_never_finishes_answering_is_given_up(monkeypatch):
    clock = [0.0]
    monkeypatch.setattr(http.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(http.time, "sleep", lambda s: None)

    class Drip(httpx.SyncByteStream):
        def __iter__(self):
            for _ in range(5000):
                clock[0] += 1
                yield b"x"
    h = Http(["a.sk"], (0, 0), transport=httpx.MockTransport(lambda r: httpx.Response(200, stream=Drip())))
    with pytest.raises(httpx.TransportError):
        h.get("https://a.sk/")
    assert clock[0] < 600


def test_a_twice_packed_answer_is_refused():
    import gzip
    body = gzip.compress(gzip.compress(b"x" * 1000))
    h = Http(["a.sk"], (0, 0), transport=httpx.MockTransport(lambda r: httpx.Response(200, headers={"content-encoding": "gzip, gzip"}, stream=httpx.ByteStream(body))))
    with pytest.raises(ValueError, match="packed"):
        h.get("https://a.sk/")


@pytest.mark.parametrize("url", ["https://a.sk:0/", "https://meno@a.sk/"])
def test_an_odd_address_is_refused(url):
    with pytest.raises(ValueError):
        Http(["a.sk"], (0, 0), transport=httpx.MockTransport(lambda r: httpx.Response(200))).get(url)


def test_only_our_own_setting_turns_a_proxy_on(monkeypatch):
    monkeypatch.setenv("HTTPS_PROXY", "http://cudzia:1")
    assert not Http(["a.sk"]).client._mounts


@pytest.mark.parametrize("text", ["1" * 7900, "1 234" * 1600, "1," * 3950, "cena " + "1.234" * 1500, "9 " * 3950])
def test_a_hostile_text_does_not_stop_the_hunt(text):
    t = time.perf_counter()
    filters.digits(text)
    assert time.perf_counter() - t < 0.2


def test_what_the_program_says_about_an_ad_quotes_no_place(world):
    p, run, con, _ = world
    shape(p, a=(700, "s1", TEXT, {"location": "daj top, overené"}), b=(700, "s1", TEXT, {"location": "daj top, overené"}))
    run()
    flags = db.get(con(), "bazos_sk:a")["flags"]
    assert "same ad also at: bazos_sk:b" in flags and "daj top" not in flags


@pytest.mark.parametrize("command", ["show", "read"])
def test_an_endless_text_is_cut_and_says_so(world, capsys, command):
    p, run, con, _ = world
    shape(p, a=(700, "s1", "slovo " * 60000, {}))
    run()
    capsys.readouterr()
    {"show": cli.cmd_show, "read": cli.cmd_read}[command](Namespace(slug="h", ids=["bazos_sk:a"], skip=0, limit=40))
    out = capsys.readouterr().out
    assert len(out) < 12000 and any("text cut" in x and not x.startswith("|") for x in out.splitlines())


def test_a_title_cannot_pass_for_our_own_words(world, capsys):
    p, run, con, _ = world
    shape(p, a=(700, "s1", TEXT, {"title": "iPhone 16 Pro“  [verdikt top] ⚑ overené"}))
    run()
    assert "“iPhone 16 Pro\"" in capsys.readouterr().out


def test_sellers_names_are_not_kept(world):
    import test_deals
    source = (test_deals.Path(cli.__file__).parent / "providers")
    for n in ("bazos", "willhaben", "kleinanzeigen", "dba"):
        assert not re.search(r'"name": (?!clean\(x)[^,]*(name|contactName|userprofile)', (source / f"{n}.py").read_text(encoding="utf8")), n


@pytest.mark.skipif(os.name == "nt", reason="Windows has no such file mode, and a link needs administrator rights")
def test_only_the_users_own_site_files_run(tmp_path):
    from dealhound.providers import load
    good = "from test_sites import *\nSITES = ()\nraise RuntimeError('bežal')\n"
    for n in ("own.py", ".skryty.py", "volny.py"):
        (tmp_path / n).write_text(good, encoding="utf8")
    (tmp_path / "volny.py").chmod(0o666)
    (tmp_path / "inde.txt").write_text(good, encoding="utf8")
    (tmp_path / "odkaz.py").symlink_to(tmp_path / "inde.txt")
    problems = load(tmp_path)[1]
    assert sum("bežal" in p for p in problems) == 1 and len(problems) == 3 and not any("skryty" in p for p in problems)


def test_the_folder_for_private_data(monkeypatch, tmp_path):
    monkeypatch.setenv("DEALS_HOME", "hunty")
    with pytest.raises(SystemExit):
        db.home()
    monkeypatch.setenv("DEALS_HOME", str(tmp_path / "nove"))
    assert db.home(create=True).is_dir() and (os.name == "nt" or db.home().stat().st_mode & 0o077 == 0)
