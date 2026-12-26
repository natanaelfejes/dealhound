"""Denials, swaps and faults written in unusual ways. No network."""
import dataclasses
import json

import pytest
from test_deals import RATES, hunt, row, world  # noqa: F401 (world is a fixture)
from test_zones_and_questions import asks, north, places, portal  # noqa: F401 (fixtures)
from test_denials import look
from test_sources import call, say  # noqa: F401 (call is a fixture)

from dealhound import cli, db, filters, report


def mentions(text):
    return any(f.startswith("the text mentions") for f in look(text)[1])


# --- "no" is a denial in English and German ads -----------------------------

def test_no_stays_a_denial_of_damage_and_locks():
    assert not mentions("no scratches, no broken glass")
    assert not look("", "iPhone 17 Pro 256 GB, no iCloud lock, batéria 100%")[0]


@pytest.mark.parametrize("text", ["pekný, no prasknutý displej", "Pekný stav no prasknutý displej"])
def test_no_means_but_in_slovak(text):
    assert mentions(text)


# --- damage beside a protector or a missing box -------------------------------

@pytest.mark.parametrize("text", ["Displej je prasknutý\nochranné sklo v cene", "Display hat einen Riss\nPanzerglas gratis dazu",
                                  "Gerät ist defekt\nFolie vom Display ist dabei", "Displej je prasknutý\nkrabica v cene",
                                  "Telefón bez krabice prasknuté zadné sklo"])
def test_damage_is_not_hidden_by_the_word_after_or_before_it(text):
    assert mentions(text)


@pytest.mark.parametrize("title", ["iPhone 17 Pro 256 GB kaputt Schutzglas dabei", "iPhone 17 Pro 256 GB prasklé tvrzené sklo",
                                   "iPhone 17 Pro 256 GB Riss im Panzerglas"])
def test_damage_beside_a_protector_in_a_title_is_a_question(title):
    bad, flags = look("", title)
    assert not bad and any(f.startswith("damage word") for f in flags)


# --- good phones that were turned down ----------------------------------------

def test_a_czech_swap_for_a_tablet_keeps_the_phone():
    assert not look("Vyměním za iPad svůj iPhone 17 Pro", "iPhone")[0]


# --- a denial of something else never silences the missing slot ---------------

# --- questions ------------------------------------------------------------------

@pytest.mark.parametrize("text,label", [
    ("SIM-Lock ist nicht frei", "carrier lock"), ("SIM-Lock nicht entfernt", "carrier lock"), ("Sim lock not removed", "carrier lock"),
    ("displej super vymenený za originál", "display"), ("Display einwandfrei wurde getauscht", "display"),
    ("Display ist top wurde aber getauscht", "display"), ("mit getauschtem Display", "display"),
    ("nemá Face ID", "Face ID"), ("Face ID nie je funkčné", "Face ID"), ("ešte nie je splatený", "paid off")])
def test_phone_problems_the_check_found_silent(text, label):
    assert any(label in f for f in asks(text)), asks(text)


@pytest.mark.parametrize("text", ["Akku getauscht Display top", "nemá Face ID problém", "je splatený", "Face ID je funkčné", "SIM-Lock frei"])
def test_healthy_phones_stay_quiet(text):
    assert not asks(text), asks(text)


# --- runs and lists ---------------------------------------------------------------

def test_a_new_price_on_a_page_that_keeps_failing_is_given_up(world):  # noqa: F811
    p, run, con, _ = world
    run()
    c = con()
    db.save(c, dataclasses.replace(p.make("1", False), price=555), RATES)
    c.commit()
    p.ads["1"] = (p.ads["1"][0], 555, "EUR")
    n, detail = p.details, p.detail

    def broken(item):
        if item.id.endswith("1"):
            p.details += 1
            raise ValueError("page changed")
        return detail(item)
    p.detail = broken
    for _ in range(12):
        run()
    assert 1 <= p.details - n < 12


def test_a_stored_ad_without_a_title_does_not_break_the_list(world, call):  # noqa: F811
    _, run, con, _ = world
    run()
    c = con()
    c.execute("UPDATE listings SET title=NULL, seed=1 WHERE id='bazos_sk:1'")
    c.commit()
    assert "bazos_sk:1" in call("list", "h")


def test_an_announced_near_ad_that_disappears_is_reported(portal):  # noqa: F811
    p, run, _, _ = portal
    assert run()["new"] == ["bazos_sk:1"]
    p.hidden.add("1")
    p.deleted.add("1")
    assert run()["gone"] == ["bazos_sk:1"]
    assert not run()["gone"]


def test_an_unread_near_ad_that_disappears_is_not_counted_as_unread(portal, capsys):  # noqa: F811
    _, run, con, d = portal
    say(d, max_details=0)
    run()
    c = con()
    db.update(c, "bazos_sk:1", state="gone")
    c.commit()
    capsys.readouterr()
    cli.print_run(c, cli.load("h"), {}, {k: [] for k in ("new", "drop", "rise", "gone")}, 0, cli.close_by(c, cli.load("h")))
    assert "without details 0" in capsys.readouterr().out


def test_the_seller_of_a_near_ad_is_not_looked_up(portal):  # noqa: F811
    _, run, con, _ = portal
    run()
    assert not cli.checked_sellers(con())
