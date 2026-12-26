"""Sentences an earlier version of the rules read correctly. No network."""
import json

import pytest
from test_deals import world  # noqa: F401 (world is a fixture)
from test_zones_and_questions import asks
from test_denials import look
from test_sources import call, say  # noqa: F401 (call is a fixture)

from dealhound import cli, db, filters

NAME = "iPhone 17 Pro 256 GB"


def flagged(text, start, title=NAME):
    return any(f.startswith(start) for f in look(text, title)[1])


# --- "no" is Slovak only in front of a Slovak word ----------------------------

@pytest.mark.parametrize("end", ["no 128GB", "no dents or broken glass", "no faulty buttons"])
def test_english_no_keeps_a_good_mixed_title(end):
    assert not look("", f"{NAME}, som ny telefon, {end}", reject=[r"128\s*gb"])[0]


def test_no_warranty_is_not_a_warranty():
    assert filters.warranty_months("Som ny telefon, no 24 month warranty") is None


@pytest.mark.parametrize("text", ["pekný, no prasknutý displej", "pekny stav, no prasknuty displej", "Telefón ok, no displej je prasknutý",
                                  "super stav, no ma prasknute sklo"])
def test_slovak_no_still_means_but(text):
    assert flagged(text, "the text mentions")


# --- denials of a card, a tool or an American model ----------------------------

# --- Czech "none" without its accents -------------------------------------------

@pytest.mark.parametrize("title", ["zadne poskozeni, top stav", "žadne poskozeni", "zádné poškození"])
def test_czech_none_without_accents(title):
    assert not look("", f"{NAME}, {title}")[0]


def test_rear_glass_is_still_damage():
    assert all(any(f.startswith("damage word") for f in look("", f"{NAME} {t}")[1]) for t in ("zadny kryt prasknuty", "zadne poskodene"))


# --- a line break inside a denial -------------------------------------------------

def test_a_denial_goes_on_over_a_small_word():
    assert not look("Predám iPhone 17 Pro, nie je\nto 128 GB", "iPhone 17 Pro", reject=[r"128\s*gb"])[0]
    assert not flagged("bez\nakéhokoľvek poškodenia", "the text mentions")


# --- damage beside a missing or an included extra ------------------------------------

@pytest.mark.parametrize("text", ["Displej je prasknutý krabica v cene", "Telefón bez originálnej krabice prasknuté zadné sklo",
                                  "Nabíjačku nemám\nprasknutý displej", "OVP habe ich nicht\nDisplaybruch"])
def test_damage_beside_an_extra_is_mentioned(text):
    assert flagged(text, "the text mentions")


@pytest.mark.parametrize("end", ["defekt OVP dabei", "rozbitý krabica v cene", "broken box included", "ohne OVP ist defekt", "ohne Zubehör defekt"])
def test_damage_beside_an_extra_in_a_title_is_never_silent(end):
    bad, flags = look("", f"{NAME} {end}")
    assert any(x.startswith("damage word") for x in bad + flags)


def test_a_damaged_box_in_the_text_stays_quiet():
    assert not flagged("poškodená krabica, telefón ako nový", "the text mentions")


# --- checklist questions ---------------------------------------------------------------

@pytest.mark.parametrize("text", ["Displej bez škrabancov a batéria vymenená", "Display ohne Kratzer und Akku getauscht", "Display top Akku getauscht"])
def test_a_replaced_battery_is_not_a_replaced_display(text):
    assert not any("replaced display" in q for q in asks(text))


@pytest.mark.parametrize("text", ["Das getauschte Display funktioniert einwandfrei", "Display ist top und wurde getauscht",
                                  "Displej a batéria vymenené", "zadny displej menený"])
def test_a_replaced_display_is_asked_about(text):
    assert any("replaced display" in q for q in asks(text))


@pytest.mark.parametrize("text", ["SIM lock is not free", "SIM-Lock nie je voľný"])
def test_a_lock_that_is_not_free_is_asked_about(text):
    assert any("carrier lock" in q for q in asks(text))


# --- a confirmed place says nothing about the phone ----------------------------------------

@pytest.mark.parametrize("change,word", [({"title": "iPhone 16 Pro 256GB rozbitý"}, "damage word"), ({"price_eur": 900}, "above the ceiling")])
def test_an_ad_waiting_with_a_confirmed_place_still_shows_what_turned_bad(world, call, change, word):  # noqa: F811
    _, run, con, _ = world
    run()
    call("verdict", "h", "bazos_sk:1", "new", "--confirm", "place")
    c = con()
    db.update(c, "bazos_sk:1", **change)
    c.commit()
    call("list", "h")
    r = db.get(con(), "bazos_sk:1")
    assert r["verdict"] == "new" and any(f.startswith(word) for f in json.loads(r["flags"]))
