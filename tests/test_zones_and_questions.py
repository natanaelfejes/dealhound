"""Distance from a zone, and problems in the text that become questions. No network."""
import dataclasses
import json

import pytest
from test_deals import hunt, row, world  # noqa: F401 (world is a fixture)
from test_sources import call, say  # noqa: F401 (call is a fixture)

from dealhound import cli, db, filters, images, report, shops

ZONES = [{"name": "Malá", "lat": 48.0, "lon": 17.0, "radius_km": 20}, {"name": "Veľká", "lat": 49.0, "lon": 17.0, "radius_km": 90}]
KM = 1 / 111.19  # one kilometre in degrees of latitude
PHONE = {"checklist": "apple_iphone", "require": [r"1[67]\W*pro"], "expect": [], "reject": []}


def north(km):
    """A place this many km north of the big zone's centre."""
    return {"lat": 49.0 + km * KM, "lon": 17.0}


def asks(text, title="iPhone 17 Pro 256 GB"):
    return [f for f in filters.check(row(title=title, description=text), hunt(**PHONE))[1] if f.startswith("ask about")]


def test_distance_is_measured_from_the_edge_of_the_zone_that_is_nearest_to_reach():
    # 30 km from the small zone's centre is 10 km out; the big zone's centre is 81 km away, yet its edge is behind us
    h = hunt(zones=ZONES, allow_shipping_private=False)
    assert filters.zone_distance(row(lat=48.0 + 30 * KM, lon=17.0), h)[1] is True
    bad, _ = filters.check(row(**north(95)), h)
    assert bad == ["outside your zones, 5 km past the edge (Veľká), no delivery"]


def test_an_unknown_place_has_no_distance():
    assert filters.zone_distance(row(), hunt(zones=ZONES)) == (None, None, None)


@pytest.fixture
def places(world):  # noqa: F811
    """Three ads: 5 km and 25 km past the edge, and 60 km past it."""
    p, run, con, d = world
    p.ads = {str(n): (f"iPhone 16 Pro 256GB {n}", 600 + n, "EUR") for n in (1, 2, 3)}
    say(d, zones=ZONES, allow_shipping_private=False)
    run()
    c = con()
    for id, km in (("1", 115), ("2", 95), ("3", 150)):
        db.update(c, f"bazos_sk:{id}", **north(km))
    c.commit()
    return con, d


def test_ads_just_past_the_zone_are_listed_nearest_first(places, call):  # noqa: F811
    con, d = places
    out = call("list", "h")
    assert "JUST PAST THE ZONE (2)" in out and "1 more are farther than 30 km" in out
    assert out.index("bazos_sk:2") < out.index("bazos_sk:1") and "bazos_sk:3" not in out
    md, page, data = report.write(con(), cli.load("h"), "h", d)
    assert [r["id"] for r in data["near"]] == ["bazos_sk:2", "bazos_sk:1"]
    for text in (md.read_text(encoding="utf8"), page.read_text(encoding="utf8")):
        assert "Just past a zone" in text and "5 km past the edge" in text


def test_an_ad_with_another_fault_is_not_offered_as_near(places):
    con, _ = places
    c = con()
    db.update(c, "bazos_sk:2", title="iPhone 14")
    c.commit()
    assert [r["id"] for r in report.build(cli.opened("h")[1], cli.load("h"))["near"]] == ["bazos_sk:1"]


def test_a_near_ad_the_agent_turned_down_stays_down(places, call):  # noqa: F811
    con, _ = places
    call("verdict", "h", "bazos_sk:2", "rejected", "--note", "x")
    assert [r["id"] for r in report.build(cli.opened("h")[1], cli.load("h"))["near"]] == ["bazos_sk:1"]


def test_a_report_is_provisional_until_every_ad_is_judged(world, call):  # noqa: F811
    p, run, con, d = world
    p.ads = {str(n): (f"iPhone 16 Pro 256GB {chr(65 + n) * 9}", 600 + n, "EUR") for n in range(17)}
    run()
    write = lambda: [f.read_text(encoding="utf8") for f in report.write(cli.opened("h")[1], cli.load("h"), "h", d)[:2]]
    for text in write():
        assert "PRELIMINARY: nobody has judged 17 items" in text and "and 2 more" in text
    for n in range(17):
        call("verdict", "h", f"bazos_sk:{n}", "rejected", "--note", "x")
    for text in write():
        assert "PRELIMINARY" not in text


def test_the_report_says_what_the_price_floor_hid(world):  # noqa: F811
    _, run, con, d = world
    run()
    assert "nothing below 400 € was searched" in report.write(con(), cli.load("h"), "h", d)[0].read_text(encoding="utf8")
    say(d, budget_eur={"max": 750})
    assert "was searched" not in report.write(con(), cli.load("h"), "h", d)[0].read_text(encoding="utf8")


@pytest.mark.parametrize("text,label", [
    ("Speicher 256 GB, Netzbindung: A1", "carrier lock"), ("Simlock: A1", "carrier lock"), ("Telefón má SIM lock na Orange", "carrier lock"),
    ("Bildschirm wurde ausgetauscht", "display"), ("v minulosti menený display za soft oled", "display"),
    ("bol vymenený displej", "display"), ("displej menený v servise (neoriginálny)", "display"), ("hat ein neues Display", "display"),
    ("Face id geht nicht", "Face ID"), ("lediglich Face ID funktioniert nicht", "Face ID"), ("nefunguje Face ID", "Face ID"),
    ("telefón bol zakúpený na paušál v Orange", "paid off"), ("ešte sa spláca, 12 splátok", "paid off"), ("Ratenzahlung läuft noch", "paid off"),
    ("Face ID funktioniert leider nicht", "Face ID"), ("Face ID geht leider nicht", "Face ID"), ("Face ID sa nedá nastaviť", "Face ID"),
    ("nejde mi Face ID", "Face ID"), ("Mám po výmene displeja", "display"), ("Displej po výmene", "display"), ("vymenil som displej", "display"),
    ("menil sa displej", "display"), ("výměna displeje", "display"), ("Display nicht original", "display"), ("displej nie je originál", "display"),
    ("mit neuem Display", "display"), ("se simlockem", "carrier lock"), ("simlockovaný", "carrier lock"), ("SIM locked", "carrier lock"),
    ("blokovaný na O2", "carrier lock"), ("kúpený k paušálu", "paid off"), ("ještě nesplacený", "paid off"), ("splácí se", "paid off"),
    ("Vertrag läuft noch", "paid off"),
])
def test_a_phone_problem_written_in_the_text_becomes_a_question(text, label):
    assert any(label in f for f in asks(text)), asks(text)


@pytest.mark.parametrize("text", [
    "kein Simlock", "ohne Simlock", "hat somit keinen SIM-Lock", "SIM-Lock: frei für alle Netze", "Sim-Lock-frei", "simlockfrei",
    "SIM-Lock: Werksoffen (für alle Netze)", "bez SIM locku", "Netzbindung: keine", "SIM lock: žiadny",
    "Displej nebol menený", "Display wurde nie getauscht", "Display ohne Kratzer", "displej bez škrabancov", "originálny displej",
    "Face ID funguje", "Face ID funktioniert einwandfrei", "Gerät vollständig abbezahlt", "telefón je splatený", "Bez paušálu, voľný",
    "Nosený v puzdre, ako nový\n\ndisplej bez škrabancov", "Hülle und zwei neue Display Folien", "neue Displayschutzfolie",
    "Rechnung, Tausch, Ratenzahlung, versicherter Versand!", "viem zabezpečiť aj financovanie na splátky",
    "ako nový displej bez škrabancov", "SIM lock nemá", "SIM lock není", "simlock odstránený", "frei von Simlock",
    "Face ID ist nicht defekt", "Kein Face ID Problem", "všetky splátky zaplatené", "možnosť nákupu na splátky",
    "Displej originál, batéria vymenená", "Face ID funguje, výmena displeja nebola",
])
def test_a_healthy_phone_raises_no_question(text):
    assert not asks(text)


def test_the_questions_live_in_the_checklist_not_in_the_code():
    assert not [f for f in filters.check(row(description="Face ID nefunguje"), hunt())[1] if f.startswith("ask about")]
    h = hunt(ask={"hlučné ložisko": r"huc\w*"})
    assert "ask about: hlučné ložisko" in filters.check(row(description="trochu hučí"), h)[1]
    with pytest.raises(Exception):
        hunt(ask={"x": "("})
    with pytest.raises(ValueError):
        hunt(ask=["x"])


def test_an_answered_question_can_be_closed(world, call):  # noqa: F811
    _, run, con, d = world
    say(d, ask={"stav": "pro"})
    run()
    assert "ask about: stav" in db.get(con(), "bazos_sk:1")["flags"]
    call("verdict", "h", "bazos_sk:1", "candidate", "--confirm", "ask")
    assert "ask about" not in db.get(cli.opened("h")[1], "bazos_sk:1")["flags"]


@pytest.mark.parametrize("title,text", [
    ("Xiaomi 17 Global 512GB", "Verkaufe/ Tausche gegen Iphone 17 oder 16/17 Pro mein neuwertiges Xiaomi 17"),
    ("iPhone Air", "iPhone Air 256 gb oder tauschen mit iPhone 17 pro"),
    ("iPhone Air", "Mám záujem o výmenu za iPhone 17 Pro"),
    ("Samsung S26", "Tausch nur mit iPhone 17 Pro"),
    ("iPhone", "Vymením za iPhone 18 môj iPhone 17 Pro 256 GB"),
    ("iPhone", "Predám/vymením za Samsung S26 / iPhone 17 Pro 256 GB"),
])
def test_a_model_named_beside_a_swap_is_a_question_never_a_rejection(title, text):
    bad, flags = filters.check(row(title=title, description=text), hunt(**PHONE))
    assert not bad and any("about a swap" in f for f in flags)


def test_a_swap_sentence_does_not_hide_an_unwanted_size():
    _, flags = filters.check(row(title="iPhone 17 Pro", description="Tausch mit Samsung möglich 128 GB"),
                           hunt(**PHONE | {"expect": [r"256\s*gb"], "reject": [r"128\s*gb"]}))
    assert r"text contains a rejected word: 128\s*gb" in flags


@pytest.mark.parametrize("text", ["Bez škrabancov\nSIM lock Orange", "Ohne Kratzer\nDisplay wurde ausgetauscht",
                                  "Predávam bez nabíjačky\nMenený displej", "Ohne OVP\nFace ID geht nicht"])
def test_a_denial_ends_with_its_line(text):
    assert asks(text)


def test_a_denial_split_by_a_line_break_still_counts():
    assert not filters.check(row(description="Telefón nie je\npoškodený"), hunt())[1]


@pytest.fixture
def portal(world):  # noqa: F811
    """A site that gives coordinates in its result list, as Willhaben does: one ad 5 km past the edge."""
    p, run, con, d = world
    p.ads = {"1": ("iPhone 16 Pro 256GB", 700, "EUR")}
    make = p.make
    p.make = lambda i, full=True: dataclasses.replace(make(i, full), **north(95))
    say(d, zones=ZONES, allow_shipping_private=False)
    return p, run, con, d


def test_a_near_ad_is_read_and_leaves_when_it_is_deleted(portal):
    p, run, con, _ = portal
    run()
    assert db.get(con(), "bazos_sk:1")["detail_at"]
    assert [r["id"] for r in report.build(con(), cli.load("h"))["near"]] == ["bazos_sk:1"]
    n = p.details
    run()
    assert p.details == n  # nothing changed, nothing fetched
    p.hidden.add("1")
    p.deleted.add("1")
    run()
    assert not report.build(con(), cli.load("h"))["near"]


def test_a_near_ad_that_could_not_be_read_yet_says_so(portal, call):  # noqa: F811
    _, run, con, d = portal
    say(d, max_details=0)
    run()
    assert "unread" in call("list", "h")
    assert "unread" in report.write(con(), cli.load("h"), "h", d)[0].read_text(encoding="utf8")


def test_near_ads_wait_until_the_ads_inside_the_zone_are_read(portal):
    p, run, con, d = portal
    p.ads = {"2": ("iPhone 16 Pro 256GB druhý", 710, "EUR"), "1": ("iPhone 16 Pro 256GB", 700, "EUR")}  # the near one is newest, so read first
    make = p.make
    p.make = lambda i, full=True: dataclasses.replace(make(i, full), **north(95 if i == "1" else 0))
    say(d, max_details=1)
    run()
    assert db.get(con(), "bazos_sk:2")["detail_at"] and not db.get(con(), "bazos_sk:1")["detail_at"]


def test_a_near_repost_of_an_ad_the_agent_turned_down_stays_hidden(places, call):  # noqa: F811
    con, _ = places
    call("verdict", "h", "bazos_sk:2", "rejected", "--note", "x")
    c = con()
    db.update(c, "bazos_sk:1", title="iPhone 16 Pro 256GB 2", seller_key="s2", price=602, price_eur=602)
    c.commit()
    assert not report.build(cli.opened("h")[1], cli.load("h"))["near"]


def test_a_near_ad_without_a_price_is_still_listed(places, call):  # noqa: F811
    con, d = places
    c = con()
    db.update(c, "bazos_sk:2", price=None, price_eur=None)
    c.commit()
    assert "bazos_sk:2" in call("list", "h") and "no price" in report.write(con(), cli.load("h"), "h", d)[0].read_text(encoding="utf8")


def test_zones_removed_while_the_database_is_locked_do_not_crash_the_list(places):
    cli.opened("h")
    report.build(places[0](), cli.load("h") | {"zones": []})


def test_every_view_of_a_near_ad_shows_the_distance_and_its_warnings(places, call):  # noqa: F811
    con, d = places
    say(d, ask={"stav": "pro"})
    near = call("list", "h").split("JUST PAST THE ZONE")[1]
    assert "5 km past the edge" in near and "ask about: stav" in near
    for f in report.write(con(), cli.load("h"), "h", d)[:2]:
        part = f.read_text(encoding="utf8").split("Just past a zone")[1]
        assert "ask about: stav" in part and "1 more are farther than 30 km" in part
    assert "5 km past zone Veľká" in call("show", "h", "bazos_sk:2")


def test_an_unjudged_ad_without_a_price_keeps_the_report_provisional(world):  # noqa: F811
    p, run, con, d = world
    p.ads = {"1": ("iPhone 16 Pro 256GB", None, "EUR")}
    run()
    assert "PRELIMINARY: nobody has judged 1 " in report.write(con(), cli.load("h"), "h", d)[0].read_text(encoding="utf8")


@pytest.mark.parametrize("bad", ["(", None, 5, ["a"]])
def test_a_broken_question_is_reported_by_name(bad):
    with pytest.raises(ValueError, match="hluk"):
        hunt(ask={"hluk": bad})


def test_missing_photos_of_an_unread_ad_say_what_to_do(world):  # noqa: F811
    _, run, con, d = world
    run()
    c = con()
    db.update(c, "bazos_sk:1", detail_at=None)
    c.execute("DELETE FROM images")
    _, problems = images.download(c, d, ["bazos_sk:1", "bazos_sk:2"], "full", {})
    assert "--details" in problems[0] and problems[1].endswith("no photo")


def test_sites_only_a_person_may_open_come_with_a_search_link(world):  # noqa: F811
    _, _, con, d = world
    todo = dict(shops.table(con(), hunt(markets=["de", "dk"], queries=["iphone 17"]))[1])
    for name, host in (("Idealo", "https://www.idealo.de/"), ("PriceRunner", "https://www.pricerunner.dk/")):
        head, links = next((h, x) for h, x in todo.items() if h.startswith(name))
        assert "open it by hand" in head and links[0][1].startswith(host) and "iphone%2017" in links[0][1]


def test_checklist_questions_stay_fast_on_a_hostile_text():
    import time
    start = time.time()
    for junk in ("displej " * 1000, "display nie " * 700, "sim lock " * 900, "face id " * 1000, "tausche gegen a/" * 500):
        asks(junk)
    assert time.time() - start < 2
