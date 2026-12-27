"""Runs nobody watches, and a bargain so good that a long drive pays off. No network."""
import dataclasses
import datetime as dt
import json
import shlex

import pytest
from test_deals import hunt, row, world  # noqa: F401 (world is a fixture)
from test_sources import call, say  # noqa: F401 (call is a fixture)
from test_zones_and_questions import KM, ZONES, north

from dealhound import cli, db, filters, report
from dealhound.hunt import MARKETS


@pytest.fixture(autouse=True)
def only_bazos(request):
    """The fake world answers for one site; the hunt must not wait for the others."""
    if "world" in request.fixturenames:
        say(request.getfixturevalue("world")[3], skip=OTHERS)


OTHERS = [n for m in ("sk", "cz") for n in MARKETS[m] if not n.startswith("bazos_")]


# --- a run started by a timer ------------------------------------------------

def test_news_of_unattended_runs_wait_for_the_user(world, call, capsys):  # noqa: F811
    p, run, con, _ = world
    run(unattended=True)
    assert "2 new, 0 cheaper, 0 dearer, 0 reserved or free again, 0 gone, 0 came and went" in capsys.readouterr().out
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


def test_a_favourite_that_gets_reserved_and_free_again_is_news(world, call):  # noqa: F811
    p, run, con, _ = world
    run()
    c = con()
    for state, word in (("reserved", "now reserved"), ("active", "free again")):
        db.update(c, "bazos_sk:1", state=state)
        c.commit()
        out = call("news", "h")
        assert "RESERVED OR FREE AGAIN (1)" in out and word in out
        assert "RESERVED OR FREE AGAIN (0)" in call("news", "h")


def shop(c, price=700, **kw):
    row = dict(db.get(c, "bazos_sk:1")) | {"id": "alza_sk:9", "platform": "alza_sk", "ad_id": "9", "channel": "shop", "price": price,
                                           "price_eur": price, "detail_at": None, "told_at": None, "url": "https://www.alza.sk/x-d9.htm"} | kw
    c.execute(f"INSERT INTO listings({','.join(row)}) VALUES({','.join('?' * len(row))})", (*row.values(),))
    c.commit()


def test_a_shop_that_cuts_its_price_is_news(world, call):  # noqa: F811
    _, run, con, _ = world
    run()
    c = con()
    shop(c)
    assert "CHEAPER (0)" in call("news", "h")  # the first look only remembers the price
    db.update(c, "alza_sk:9", price=450, price_eur=450)
    c.commit()
    out = call("news", "h")
    assert "CHEAPER (1)" in out and "alza_sk:9" in out and "(was 700 EUR)" in out
    db.update(c, "alza_sk:9", price=460, price_eur=460)
    c.commit()
    assert "DEARER (0)" in call("news", "h")


def test_what_came_and_went_between_two_looks_is_told_once(world, call):  # noqa: F811
    p, run, _, _ = world
    run(unattended=True)
    p.hidden.add("1")
    p.deleted.add("1")
    run(unattended=True)
    out = call("news", "h")
    assert "CAME AND WENT (1)" in out and "bazos_sk:1" in out and "NEW (1)" in out
    assert "CAME AND WENT (0)" in call("news", "h")


def test_news_carry_the_link(world, call):  # noqa: F811
    _, run, con, _ = world
    run(unattended=True)
    assert db.get(con(), "bazos_sk:1")["url"] in call("news", "h")


def check(call, *args):
    with pytest.raises(SystemExit) as e:
        call("news", "h", *args)
    return e.value.code


def test_an_alert_only_for_ads_under_a_price(world, call):  # noqa: F811
    _, run, _, _ = world
    run(unattended=True)  # 700 EUR and about 600 EUR
    assert check(call, "--below", "650") == 0 and check(call, "--below", "300") == 1


def test_a_dearer_ad_is_no_alert(world, call):  # noqa: F811
    p, run, _, _ = world
    run()
    p.ads["1"] = ("iPhone 16 Pro 256GB", 720, "EUR")
    run(unattended=True)
    assert check(call, "--check") == 1


def test_silence_because_of_a_dead_timer_or_a_refusal_is_no_quiet_market(world, call, capsys):  # noqa: F811
    p, run, con, _ = world
    run()
    c = con()
    c.execute("UPDATE runs SET finished='2026-01-01T10:00:00+01:00'")
    c.commit()
    assert check(call, "--check") == 3 and "2026-01-01" in capsys.readouterr().out
    p.block = True
    run(unattended=True)
    assert check(call, "--check") == 3 and "BLOCKED" in capsys.readouterr().out


def test_the_timer_entry_is_printed_and_nothing_is_installed(world, call, monkeypatch):  # noqa: F811
    _, _, _, d = world
    monkeypatch.setattr(cli.shutil, "which", lambda x: "/opt/my tools/deals")
    monkeypatch.setattr(cli.sys, "platform", "darwin")
    out = call("schedule", "h")
    assert "'/opt/my tools/deals' run h --unattended" in out and "crontab -e" in out and f"DEALS_HOME={shlex.quote(str(d.parent))}" in out
    monkeypatch.setattr(cli.sys, "platform", "win32")
    assert "schtasks /create" in call("schedule", "h")


def test_a_finished_hunt_asks_the_sites_no_more(world, call, capsys):  # noqa: F811
    p, run, con, _ = world
    run()
    call("done", "h")
    p.search = None
    assert not any((run(unattended=True) or {}).values()) and "done" in capsys.readouterr().out
    assert con().execute("SELECT count(*) FROM runs").fetchone()[0] == 1 and "done" in call("hunts")
    call("done", "h", "--undo")
    assert "done" not in call("hunts")


class Down:
    """A computer without network."""
    def __call__(self, *a, **k):
        raise ConnectionError("dns")


def test_no_network_is_no_quiet_market(world, call, capsys, monkeypatch):  # noqa: F811
    p, run, _, _ = world
    run()
    monkeypatch.setattr(p, "search", Down())
    run(unattended=True)
    assert check(call, "--check") == 3 and "ConnectionError" in capsys.readouterr().out


def test_unread_texts_are_no_quiet_market(world, call, capsys):  # noqa: F811
    p, run, con, _ = world
    run()
    c = con()
    c.execute("UPDATE runs SET status=?", (json.dumps({"bazos_sk": f"3 results, ok, 1 {report.UNREAD}"}),))
    c.commit()
    assert check(call, "--below", "500") == 3 and report.UNREAD in capsys.readouterr().out


def test_reading_details_does_not_hide_a_refused_search(world, call):  # noqa: F811
    p, run, _, _ = world
    run()
    p.block = True
    run(unattended=True)
    p.block = False
    run(unattended=True, details=True)
    assert check(call, "--check") == 3


def test_an_error_is_not_the_code_for_nothing_new(world, monkeypatch, capsys):  # noqa: F811
    monkeypatch.setattr(cli.sys, "argv", ["deals", "news", "nohunt", "--check"])
    with pytest.raises(SystemExit) as e:
        cli.command()
    assert e.value.code == 3 and "error:" in capsys.readouterr().err


def test_a_finished_hunt_does_not_nag(world, call, capsys):  # noqa: F811
    _, run, con, _ = world
    run()
    c = con()
    c.execute("UPDATE runs SET finished='2026-01-01T10:00:00+01:00'")
    c.commit()
    call("done", "h")
    assert check(call, "--check") == 1 and "timer" not in capsys.readouterr().out


def test_a_reservation_only_the_ad_itself_shows_is_noticed_within_a_day(world, call, monkeypatch):  # noqa: F811
    p, run, con, _ = world
    run()
    c = con()
    old = (dt.datetime.now().astimezone() - dt.timedelta(days=2)).isoformat()
    db.update(c, "bazos_sk:1", verdict="candidate", verdict_by="agent", detail_at=old)
    c.execute("UPDATE price_history SET at=?", (old,))
    c.commit()
    make = p.make
    monkeypatch.setattr(p, "make", lambda i, full=True: dataclasses.replace(make(i, full), state="reserved" if full else None))
    run(unattended=True)
    assert "RESERVED OR FREE AGAIN (1)" in call("news", "h")


@pytest.mark.parametrize("price,kind", [(650, "CHEAPER (1)"), (720, "RESERVED OR FREE AGAIN (1)")])
def test_a_reservation_is_told_with_a_new_price(world, call, price, kind):  # noqa: F811
    _, run, con, _ = world
    run()
    c = con()
    db.update(c, "bazos_sk:1", state="reserved", price=price, price_eur=price)
    c.commit()
    out = call("news", "h")
    assert kind in out and "now reserved" in out and "was 700 EUR" in out


def test_a_new_shop_offer_is_news_when_it_beats_the_known_ones(world, call):  # noqa: F811
    _, run, con, _ = world
    run()
    c = con()
    shop(c)
    call("news", "h")
    shop(c, 720, id="alza_sk:10", ad_id="10")
    assert check(call, "--check") == 1
    call("news", "h")
    shop(c, 450, id="alza_sk:11", ad_id="11")
    assert check(call, "--below", "500") == 0 and "alza_sk:11" in call("news", "h")
    assert check(call, "--check") == 1


def test_a_copy_that_got_cheaper_counts(world, call):  # noqa: F811
    p, run, con, _ = world
    p.ads["5"] = ("iPhone 16 Pro 256GB", 720, "EUR")
    run()
    call("verdict", "h", "bazos_sk:5", "duplicate", "--of", "bazos_sk:1")
    p.ads["5"] = ("iPhone 16 Pro 256GB", 500, "EUR")
    run(unattended=True)
    assert check(call, "--below", "550") == 0
    assert "copy returned" in call("news", "h")
    assert check(call, "--check") == 1 and check(call, "--below", "550") == 1  # told once is enough
    p.ads["5"] = ("iPhone 16 Pro 256GB", 730, "EUR")
    run()
    call("verdict", "h", "bazos_sk:5", "duplicate", "--of", "bazos_sk:1")
    call("news", "h")
    p.ads["5"] = ("iPhone 16 Pro 256GB", 480, "EUR")
    run(unattended=True)
    assert check(call, "--below", "550") == 0


def test_the_timer_entry_names_settings_it_does_not_carry(world, call, monkeypatch):  # noqa: F811
    monkeypatch.setenv("DEALS_PROXY", "http://user:secret@example.test:1")
    out = call("schedule", "h")
    assert "DEALS_PROXY" in out and "secret" not in out


# --- third review ------------------------------------------------------------

@pytest.mark.parametrize("sold_out", [{"last_seen": "2026-01-01T10:00:00+01:00"}, {"price": 20, "price_eur": 20}, {"title": "Case for iPhone 16 Pro"}])
def test_an_offer_the_report_hides_does_not_silence_a_new_one(world, call, sold_out):  # noqa: F811
    _, run, con, d = world
    run()
    c = con()
    f = d / "hunt.yaml"
    f.write_text(json.dumps(json.loads(f.read_text(encoding="utf8")) | {"reject": ["case"]}), encoding="utf8")
    shop(c, **{"price": 450, "price_eur": 450} | sold_out)
    call("news", "h")
    shop(c, 500, id="alza_sk:10", ad_id="10")
    assert check(call, "--check") == 0 and "alza_sk:10" in call("news", "h")


def test_a_run_in_one_country_leaves_the_others_news_alone(world, call):  # noqa: F811
    p, run, con, d = world
    say(d, markets=["sk", "cz"])
    run()
    c = con()
    shop(c, 500, id="alza_cz:9", platform="alza_cz", market="cz")
    c.execute("UPDATE listings SET told_state='returned' WHERE id='bazos_sk:1'")
    c.commit()
    run(markets="cz")
    assert db.get(con(), "bazos_sk:1")["told_state"] == "returned"
    c.execute("UPDATE listings SET told_at=NULL WHERE channel='shop'")
    c.commit()
    run(markets="sk")
    assert not db.get(con(), "alza_cz:9")["told_at"] and "alza_cz:9" in call("news", "h")


def test_an_expired_offer_is_not_announced(world, call):  # noqa: F811
    _, run, con, _ = world
    run()
    shop(con(), 450, last_seen="2026-01-01T10:00:00+01:00")
    assert check(call, "--check") == 1


def test_a_new_ad_that_could_not_be_read_is_no_quiet_market(world, call, capsys, monkeypatch):  # noqa: F811
    p, run, con, _ = world
    run()
    p.ads["7"] = ("iPhone 16 Pro 256GB", 500, "EUR")
    monkeypatch.setattr(p, "detail", Down())
    for _ in range(cli.MAX_FAILS + 1):  # later its status says only "failed repeatedly"
        run(unattended=True)
        assert "1 new ad could not be read" in capsys.readouterr().out
        assert check(call, "--check") == 3 and "could not be read" in capsys.readouterr().out
    p.hidden.add("7")  # no longer offered: nothing left to wait for
    run(unattended=True)
    capsys.readouterr()
    check(call, "--check")
    assert "could not be read" not in capsys.readouterr().out


def test_the_first_offer_ever_is_news_after_looks_that_found_nothing(world, call):  # noqa: F811
    p, run, con, _ = world
    ads, p.ads = p.ads, {}
    run()
    assert check(call, "--check") == 1
    p.ads = ads
    run(unattended=True)
    c = con()
    shop(c, 450)
    c.execute("DELETE FROM listings WHERE channel!='shop'")
    c.commit()
    assert check(call, "--check") == 0 and check(call, "--below", "460") == 0
    assert "NEW (1)" in call("news", "h") and check(call, "--check") == 1


def test_an_alert_needs_no_earlier_look(world, call):  # noqa: F811
    p, run, con, _ = world
    p.ads = {}
    run(unattended=True)
    shop(con_with_ad(con), 450)
    assert check(call, "--below", "460") == 0 and check(call, "--check") == 0
    assert check(call, "--below", "440") == 1
    assert "alza_sk:9" in call("news", "h")  # what the alert counted is what the news then name
    assert check(call, "--check") == 1


def con_with_ad(con):
    """shop() copies an ad; this one is rejected, so only the offer counts."""
    c = con()
    c.execute("INSERT INTO listings(id,platform,ad_id,title,market,condition,channel,state,currency,verdict,first_seen,last_seen) "
              "VALUES('bazos_sk:1','bazos_sk','1','iPhone 16 Pro 256GB','sk','used','private','active','EUR','new',?,?)", (db.now(), db.now()))
    row = db.get(c, "bazos_sk:1")
    assert row["detail_at"] is None  # never read, so no news of its own
    return c


def test_a_site_never_searched_is_no_quiet_market(world, call, capsys):  # noqa: F811
    _, run, _, d = world
    run()
    assert check(call, "--check") == 1
    say(d, markets=["sk", "cz"])
    capsys.readouterr()
    assert check(call, "--check") == 3 and "never searched: bazos_cz" in capsys.readouterr().out


def test_a_trial_is_no_search(world, call):  # noqa: F811
    p, run, _, _ = world
    run()
    p.block = True
    run()
    p.block = False
    run(trial=True)
    assert check(call, "--check") == 3
    run()
    assert check(call, "--check") == 1


def test_news_name_a_new_ad_that_could_not_be_read(world, call, monkeypatch):  # noqa: F811
    p, run, _, _ = world
    run()
    p.ads["7"] = ("iPhone 16 Pro 256GB", 500, "EUR")
    monkeypatch.setattr(p, "detail", Down())
    run(unattended=True)
    assert "1 new ad could not be read" in call("news", "h")


def searched(c, site, market, status="3 results, ok", hours=0):
    """A later search of one country only."""
    at = (dt.datetime.now().astimezone() + dt.timedelta(minutes=1) - dt.timedelta(hours=hours)).isoformat(timespec="seconds")
    c.execute("INSERT INTO runs(started,finished,scope,status,changes) VALUES(?,?,?,?,'{}')",
              (at, at, json.dumps({"markets": [market], "conditions": ["used"]}), json.dumps({site: status})))
    c.commit()


@pytest.mark.parametrize("trouble", ["refused", "unread", "old"])
def test_a_search_of_one_country_does_not_hide_trouble_in_another(world, call, capsys, monkeypatch, trouble):  # noqa: F811
    p, run, con, d = world
    say(d, markets=["sk", "cz"])
    run()
    c = con()
    if trouble == "old":
        long_ago = (dt.datetime.now().astimezone() - dt.timedelta(hours=cli.STALE + 1)).isoformat(timespec="seconds")
        c.execute("UPDATE runs SET started=?, finished=?", (long_ago, long_ago))
    elif trouble == "refused":
        p.block = True
        run()
    else:
        p.ads["7"] = ("iPhone 16 Pro 256GB", 500, "EUR")
        monkeypatch.setattr(p, "detail", Down())
        run()
    c.commit()
    searched(c, "bazos_cz", "cz")
    capsys.readouterr()
    assert check(call, "--check") == 3
    assert {"refused": "bazos_sk: ", "unread": "could not be read", "old": "the last search of bazos_sk ended"}[trouble] in capsys.readouterr().out
    say(d, markets=["sk", "cz"], skip=["bazos_sk", *OTHERS])  # a site the user gave up is no doubt any more
    assert check(call, "--check") == 1


def test_news_after_weeks_leave_nothing_out(world, call):  # noqa: F811
    p, run, _, _ = world
    run()
    p.ads |= {str(n): (f"iPhone 16 Pro 256GB n{n}", 500 + n, "EUR") for n in range(100, 145)}
    run(unattended=True)
    out = call("news", "h")
    assert "NEW (45)" in out and "5 more" in out
    out += call("news", "h")  # what had no room is still news
    assert "NEW (5)" in out and all(f"bazos_sk:{n}" in out for n in range(100, 145))


@pytest.mark.parametrize("found", [None, "/Users/x/.cache/uv/archive-v0/Ab1/bin/deals"])
def test_a_timer_needs_an_installed_program(world, call, monkeypatch, found):  # noqa: F811
    monkeypatch.setattr(cli.shutil, "which", lambda x: found)
    monkeypatch.setattr(cli.sys, "argv", ["-c"])
    with pytest.raises((SystemExit, ValueError), match="uv tool install"):
        call("schedule", "h")


def test_a_price_limit_must_be_a_number():
    with pytest.raises(SystemExit):
        cli.parser().parse_args(["news", "h", "--below", "nan"])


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


def test_a_far_bargain_the_user_knows_about_is_followed_when_prices_fall(market):
    far, p, run, _ = market
    far(300)
    for n in range(6):  # now the drive no longer pays off
        p.ads[str(n)] = (f"iPhone 16 Pro 256GB {n}", 600 + n, "EUR")
    p.hidden.add("far")
    p.deleted.add("far")
    assert run()["gone"] == ["bazos_sk:far"]
