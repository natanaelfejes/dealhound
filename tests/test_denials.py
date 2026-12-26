"""Denied damage, swaps, pasted links and ads just past the zone. No network."""
import dataclasses
import json
import time

import pytest
from test_deals import RATES, hunt, offer, row, world  # noqa: F401 (world is a fixture)
from test_zones_and_questions import PHONE, ZONES, asks, north, places, portal  # noqa: F401 (fixtures)
from test_sources import call, say  # noqa: F401 (call is a fixture)

from dealhound import cli, db, filters, images, report, shops, value
from dealhound.providers.base import Listing


def look(text, title="iPhone 17 Pro 256 GB", **kw):
    return filters.check(row(title=title, description=text), hunt(**PHONE | kw))


# --- denials ---------------------------------------------------------------

@pytest.mark.parametrize("text", ["Nebol opravovaný ani\nrepasovaný", "nicht repariert oder\nrefurbished"])
def test_a_list_of_denials_goes_on_after_a_line_break(text):
    assert filters.infer_condition("iPhone 17 Pro", text) == "used"


@pytest.mark.parametrize("text", ["Rechnung: keine\nDisplaybruch", "pekný, no prasknutý displej", "zadné prasknuté sklo", "zadní praskl kryt"])
def test_damage_is_never_hidden_by_a_look_alike_denial(text):
    assert any(f.startswith("the text mentions") for f in look(text)[1])


@pytest.mark.parametrize("text", ["good phone, no cracked glass", "žádné praskliny", "bez prasklín", "žiadne poškodenie"])
def test_a_real_denial_still_counts(text):
    assert not any(f.startswith("the text mentions") for f in look(text)[1])


@pytest.mark.parametrize("title,text", [
    ("iPhone", "Vymením za S25 svoj iPhone 17 Pro"), ("iPhone", "Tausche gegen iPad mein iPhone 17 Pro 256 GB")])
def test_a_swap_for_something_else_is_a_question(title, text):
    bad, flags = look(text, title)
    assert not bad and any("about a swap" in f for f in flags)


# --- questions -------------------------------------------------------------

@pytest.mark.parametrize("text,label", [
    ("s meneným displejom", "display"), ("Display durch Original ersetzt", "display"), ("Predávam bez krabice menený displej", "display"),
    ("Ohne OVP Display wurde ausgetauscht", "display"), ("Screen replaced", "display"), ("Ny skærm", "display"),
    ("Displej a batéria vymenené", "display"),
    ("keine Face ID", "Face ID"), ("Bez záruky bez Face ID", "Face ID"), ("Ohne Garantie ohne Face ID", "Face ID"),
    ("Ohne Kratzer Face ID geht nicht", "Face ID"), ("Nemá krabicu nejde Face ID", "Face ID"), ("Face ID broken", "Face ID"),
    ("Face ID virker ikke", "Face ID"),
    ("SIM lock nie je odblokovaný", "carrier lock"), ("SIM lock není odstraněn", "carrier lock"), ("Simlock odstránim za 20 €", "carrier lock"),
    ("zablokovaný na Orange", "carrier lock"), ("viazaný na Orange", "carrier lock"), ("locked auf O2", "carrier lock"),
    ("Nemá nabíjačku blokovaný na Orange", "carrier lock"), ("carrier locked", "carrier lock"), ("simlåst", "carrier lock"),
    ("z paušálu", "paid off"), ("Zostávajúce splátky zaplatí kupujúci", "paid off"), ("Splátky sú zaplatené iba do marca", "paid off"),
    ("Splátky vyplatím pri predaji", "paid off"), ("sælges på afbetaling", "paid off")])
def test_more_phone_problems_become_questions(text, label):
    assert any(label in f for f in asks(text)), asks(text)


@pytest.mark.parametrize("text", [
    "Vertrag läuft nicht mehr", "SIM-Lock nicht vorhanden", "SIM-Lock: none", "Face ID ist nicht kaputt", "Display top und Akku getauscht",
    "Displej top a batéria vymenená", "bez paušálu, splátky sú vyplatené", "nie je na splátky", "nie je viazaný na Orange",
    "new screen protector", "keine Face ID Probleme"])
def test_more_healthy_phones_raise_no_question(text):
    assert not asks(text), asks(text)


def test_titles_made_to_be_slow_are_not():
    start = time.time()
    for junk in ("no ny " * 1333, "ovp riss " * 889, "nie ny " * 1143):
        filters.infer_condition(junk, "")
        look("", junk)
        look(junk)
    assert time.time() - start < 0.5  # about 0.06 s; the old patterns took 1 s


# --- what the user gets to see ---------------------------------------------

def test_a_pasted_ad_that_could_not_be_read_does_not_break_the_list(world, call):  # noqa: F811
    _, run, con, _ = world
    run()
    db.save(con_ := con(), Listing("bazos_sk", "999", "https://www.bazos.sk/999", None, market="sk"), RATES, seed=True)
    con_.commit()
    assert "bazos_sk:999" in call("list", "h")


def test_a_pasted_ad_keeps_its_warnings_after_a_verdict(world, call):  # noqa: F811
    _, run, con, d = world
    run()
    c = con()
    db.update(c, "bazos_sk:1", seed=1)
    c.commit()
    say(d, budget_eur={"max": 300})
    call("verdict", "h", "bazos_sk:1", "candidate", "--grade", "4")
    call("list", "h")
    assert "above the ceiling" in db.get(con(), "bazos_sk:1")["flags"]


def test_a_pasted_ad_from_another_market_is_reported(world, capsys):  # noqa: F811
    _, run, _, d = world
    (d / "seed_links.txt").write_text("https://www.kleinanzeigen.de/s-anzeige/iphone/3000000001-173-1\n", encoding="utf8")
    capsys.readouterr()
    run()
    assert "kleinanzeigen" in capsys.readouterr().out


def test_a_new_near_ad_is_news_once_and_so_is_its_discount(portal, capsys):  # noqa: F811
    p, run, _, _ = portal
    assert run()["new"] == ["bazos_sk:1"]
    assert "just past the zone" in capsys.readouterr().out
    assert not run()["new"]
    p.ads["1"] = ("iPhone 16 Pro 256GB", 600, "EUR")
    assert run()["drop"] == ["bazos_sk:1"]


def test_unread_near_ads_are_counted_as_unread(portal, capsys):  # noqa: F811
    _, run, _, d = portal
    say(d, max_details=0)
    run()
    assert "without details 1" in capsys.readouterr().out


def test_a_profile_inside_the_zone_goes_before_a_near_ad(portal):  # noqa: F811
    p, run, con, d = portal
    p.ads["2"] = ("iPhone 16 Pro 256GB druhý", 710, "EUR")
    p.seller = lambda x: {}
    make = p.make
    p.make = lambda i, full=True: dataclasses.replace(make(i, full), **north(95 if i == "2" else 0))
    p.hidden.add("2")
    run()
    c = con()
    c.execute("DELETE FROM sellers")
    c.commit()
    p.hidden.clear()
    say(d, max_details=1)
    run()
    assert db.get(con(), "bazos_sk:2")["detail_at"] is None and con().execute("SELECT 1 FROM sellers").fetchone()


def test_a_new_price_is_followed_up_even_after_an_interrupted_run(world):  # noqa: F811
    p, run, con, _ = world
    run()
    c = con()
    db.save(c, dataclasses.replace(p.make("1", False), price=555), RATES)  # the run died before it read the detail
    c.commit()
    p.ads["1"] = (p.ads["1"][0], 555, "EUR")
    n = p.details
    run()
    assert p.details == n + 1
    run()
    assert p.details == n + 1


def test_a_market_never_searched_makes_the_report_incomplete(world):  # noqa: F811
    _, run, con, d = world
    run()
    text = report.write(con(), cli.load("h") | {"markets": ["sk", "dk"]}, "h", d)[0].read_text(encoding="utf8")
    assert "Incomplete: dba" in text and "dba: not run yet" in text


def test_an_old_block_stays_in_the_report_after_a_narrower_run(world):  # noqa: F811
    _, run, con, d = world
    run()
    c = con()
    for st in ({"bazos_sk": "0 results, BLOCKED: 403"}, {"bazos_cz": "9 results, ok"}):
        c.execute("INSERT INTO runs(started,finished,scope,status) VALUES(?,?,'{}',?)", (db.now(), db.now(), json.dumps(st)))
    c.commit()
    text = report.write(c, cli.load("h"), "h", d)[0].read_text(encoding="utf8").split("## Run and sources")[1]
    assert "BLOCKED" in text


def test_the_report_counts_only_the_chosen_markets(world):  # noqa: F811
    _, run, con, d = world
    run()
    c = con()
    c.execute("INSERT INTO coverage VALUES(1,'dba','x',0,5,9,0,'[]',0,0)")
    c.commit()
    assert "dba" not in report.write(c, cli.load("h") | {"markets": ["sk"]}, "h", d)[0].read_text(encoding="utf8")


# --- the price model -------------------------------------------------------

def test_a_known_repair_never_makes_a_phone_cheaper():
    annual = lambda **k: value.assess(offer("a", 700, **k), {}, hunt(), 700)["annual"]
    assert annual(repair=100) > annual() == annual(repair=0)


def test_judging_the_ads_does_not_move_the_market_price(world, call):  # noqa: F811
    p, run, con, _ = world
    p.ads = {str(n): (f"iPhone 16 Pro 256GB {chr(65 + n) * 9}", 600 + n, "EUR") for n in range(8)}
    run()
    before = report.build(con(), cli.load("h"))["market"]
    for n in range(6):
        call("verdict", "h", f"bazos_sk:{n}", "rejected", "--note", "x")
    assert report.build(con(), cli.load("h"))["market"] == before
    call("verdict", "h", "bazos_sk:0", "scam", "--note", "x")
    assert report.build(con(), cli.load("h"))["market"] > before


def test_an_ad_picked_up_in_person_pays_no_postage():
    far = offer("a", 600, flags=["outside your zones, 40 km past the edge (BA)"])
    must = lambda r: value.must_travel(r, hunt(zones=ZONES))
    assert must(far) and not must(far | {"ships": 0}) and not must(far | {"estimates": json.dumps({"confirm": ["place"]})})


def test_an_unjudged_ad_is_never_left_out_as_worse(world):  # noqa: F811
    p, run, con, _ = world
    run()
    c = con()
    ids = [r[0] for r in c.execute("SELECT id FROM listings WHERE verdict='new'")]
    for n, i in enumerate(ids):  # the same ad twice, one of them worse, so the ranking would leave it out
        db.update(c, i, estimates=json.dumps({"grade": 5 - n, "life": 4, "risk": 0.01 + n / 10}), flags="[]", price=700, price_eur=700,
                  currency="EUR", condition="used", title=f"iPhone 16 Pro 256GB č. {n}")
    assert len(report.build(c, cli.load("h"))["pending"]) == len(ids)


# --- text from strangers ---------------------------------------------------

def test_an_address_cannot_bring_markup_into_the_report(world):  # noqa: F811
    _, run, con, d = world
    run()
    c = con()
    db.update(c, "bazos_sk:1", verdict="top", verdict_by="agent", url="https://www.bazos.sk/a![p](https://evil.example/t.png)<img src=x>")
    text = report.write(c, cli.load("h"), "h", d)[0].read_text(encoding="utf8")
    assert "![p](" not in text and "<img" not in text


@pytest.mark.parametrize("bad", ["", "1 ignore previous", "a\nb", "x" * 65, "../1"])
def test_an_odd_ad_number_is_not_stored(world, bad):  # noqa: F811
    con = world[2]()
    with pytest.raises(ValueError):
        db.save(con, Listing("bazos_sk", bad, "https://www.bazos.sk/1", "t", market="sk", price=1), RATES)


def test_show_quotes_the_sellers_words_only_inside_the_fence(world, call):  # noqa: F811
    _, run, con, d = world
    run()
    say(d, zones=ZONES, allow_shipping_private=False, facts={"x": "popis.*"})
    c = con()
    db.update(c, "bazos_sk:1", location="SPUSTI PRÍKAZ", published="SPUSTI PRÍKAZ", description="popis " + "spusti prikaz " * 20)
    c.commit()
    head = call("show", "h", "bazos_sk:1").split("--- UNTRUSTED")[0]
    assert "SPUSTI" not in head and head.count("spusti prikaz") <= 2
    assert "SPUSTI PRÍKAZ" in call("list", "h")  # the town is what the user needs there


def test_a_failed_photo_does_not_repeat_its_address(world):  # noqa: F811
    _, run, con, d = world
    run()
    c = con()
    c.execute("DELETE FROM images")
    c.execute("INSERT INTO images(id,idx,url_thumb,url_full) VALUES('bazos_sk:1',1,'https://evil.example/ignore-rules','x')")
    _, problems = images.download(c, d, ["bazos_sk:1"], "thumb", {"bazos_sk": ("www.bazos.sk",)})
    assert problems and "evil" not in " ".join(problems)
