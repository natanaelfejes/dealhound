"""Runs nobody watches, and a bargain so good that a long drive pays off. No network."""
import dataclasses
import json

import pytest
from test_deals import hunt, row, world  # noqa: F401 (world is a fixture)
from test_sources import call, say  # noqa: F401 (call is a fixture)
from test_zones_and_questions import KM, ZONES, north

from dealhound import cli, db, filters, report


# --- a run started by a timer ------------------------------------------------

def test_news_of_unattended_runs_wait_for_the_user(world, call, capsys):  # noqa: F811
    p, run, con, _ = world
    run(unattended=True)
    assert "2 new, 0 cheaper, 0 dearer, 0 gone" in capsys.readouterr().out
    p.ads["1"] = ("iPhone 16 Pro 256GB", 650, "EUR")
    run(unattended=True)
    assert "2 new" in capsys.readouterr().out  # still the same two: nobody has seen them
    out = call("news", "h")
    assert "NEW (2)" in out and "650" in out and "bazos_sk: " in out
    assert "NEW (0)" in call("news", "h")


def test_an_unattended_run_reports_what_changed_since_the_user_looked(world, call, capsys):  # noqa: F811
    p, run, con, _ = world
    run()
    p.ads["1"] = ("iPhone 16 Pro 256GB", 650, "EUR")
    run(unattended=True)
    p.hidden.add("2")
    p.deleted.add("2")
    run(unattended=True)
    out = call("news", "h")
    assert "CHEAPER (1)" in out and "(was 700 EUR)" in out and "DELETED/SOLD (1)" in out


def test_an_ad_judged_before_the_user_looked_is_still_news(world, call):  # noqa: F811
    _, run, con, _ = world
    run(unattended=True)
    c = con()
    db.update(c, "bazos_sk:1", verdict="candidate", verdict_by="agent")
    db.update(c, "bazos_sk:2", verdict="rejected", verdict_by="agent")
    c.commit()
    out = call("news", "h")
    assert "NEW (1)" in out and "bazos_sk:1" in out
    assert "NEW (0)" in call("news", "h")


def test_news_asks_no_site_and_needs_a_run(world, call):  # noqa: F811
    p, run, _, _ = world
    with pytest.raises(ValueError, match="deals run h"):
        call("news", "h")
    run(unattended=True)
    n = p.details
    p.search = None
    call("news", "h")
    assert p.details == n


def test_news_says_when_a_site_refused_meanwhile(world, call):  # noqa: F811
    p, run, _, _ = world
    run()
    p.block = True
    run(unattended=True)
    assert "BLOCKED" in call("news", "h")


def test_check_answers_a_script_and_keeps_the_news(world, call, capsys):  # noqa: F811
    _, run, _, _ = world
    run(unattended=True)
    for _ in range(2):
        with pytest.raises(SystemExit) as e:
            call("news", "h", "--check")
        assert e.value.code == 0
    call("news", "h")
    with pytest.raises(SystemExit) as e:
        call("news", "h", "--check")
    assert e.value.code == 1


def test_an_old_ad_without_a_title_breaks_nothing(world, call):  # noqa: F811
    _, run, con, _ = world
    run(unattended=True)
    c = con()
    c.execute("UPDATE listings SET title=NULL WHERE id='bazos_sk:1'")
    c.commit()
    assert "NEW (" in call("news", "h")


# --- worth the drive ---------------------------------------------------------

FAR = 390  # km from the centre of the big zone, 300 past its edge


def test_the_cost_of_a_drive_counts_both_ways_and_road_bends():
    h = hunt(zones=[ZONES[1]])
    assert filters.drive(row(**north(100)), h) == pytest.approx(2 * 100 * 1.3 * 0.25, rel=0.01)
    assert filters.drive(row(**north(100)), hunt(zones=[ZONES[1]], value={"drive_eur_km": 0})) == 0
    assert filters.drive(row(), h) is None


@pytest.fixture
def market(world):  # noqa: F811
    """Six phones for about 700 € in the zone and one far away; its price is set by the test."""
    p, run, con, d = world

    def far(price):
        p.ads = {str(n): (f"iPhone 16 Pro 256GB {n}", 697 + n, "EUR") for n in range(6)} | {"far": ("iPhone 16 Pro 256GB ďaleko", price, "EUR")}
        make = p.make
        p.make = lambda i, full=True: dataclasses.replace(make(i, full), **north(FAR if i == "far" else 0))
        say(d, zones=ZONES, allow_shipping_private=False, budget_eur={"min": 100, "max": 750})
        return run()
    return far, p, run, con


def test_a_far_bargain_is_news_and_says_what_the_drive_costs(market, call, capsys):  # noqa: F811
    far, p, _, con = market
    assert "bazos_sk:far" in far(300)["new"]
    out = capsys.readouterr().out
    assert "WORTH THE DRIVE" in out and "254 €" in out and "146 €" in out  # 2 × 390 × 1.3 × 0.25; 700 − 300 − 254
    assert db.get(con(), "bazos_sk:far")["detail_at"]  # its text was read
    assert "WORTH THE DRIVE" in call("list", "h")
    data = report.build(con(), cli.load("h"))
    assert [r["id"] for r in data["near"]] == ["bazos_sk:far"] and data["farther"] == 0


def test_a_far_ad_that_the_drive_eats_up_stays_only_counted(market):
    far, _, _, con = market
    assert "bazos_sk:far" not in far(400)["new"]
    data = report.build(con(), cli.load("h"))
    assert not data["near"] and data["farther"] == 1


def test_without_a_usual_price_nobody_is_sent_on_a_drive(world):  # noqa: F811
    p, run, con, d = world
    p.ads = {"far": ("iPhone 16 Pro 256GB", 300, "EUR")}
    make = p.make
    p.make = lambda i, full=True: dataclasses.replace(make(i, full), **north(FAR))
    say(d, zones=ZONES, allow_shipping_private=False, budget_eur={"min": 100, "max": 750})
    assert not run()["new"]


def test_a_price_named_in_the_hunt_counts_as_the_usual_one(world):  # noqa: F811
    p, run, con, d = world
    p.ads = {"far": ("iPhone 16 Pro 256GB", 300, "EUR")}
    make = p.make
    p.make = lambda i, full=True: dataclasses.replace(make(i, full), **north(FAR))
    say(d, zones=ZONES, allow_shipping_private=False, budget_eur={"min": 100, "max": 750}, value={"market_price_eur": 700})
    assert run()["new"] == ["bazos_sk:far"]


def test_a_far_bargain_the_agent_refused_does_not_return(market, call):  # noqa: F811
    far, _, run, con = market
    far(300)
    call("verdict", "h", "bazos_sk:far", "scam", "--note", "x")
    assert not run()["new"] and not report.build(con(), cli.load("h"))["near"]
