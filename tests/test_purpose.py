"""What the tool is for: the agent's work is kept, and only what changes the user's decision counts as news. No network."""
import sqlite3
import threading

import pytest
from test_deals import con_set, hunt, world  # noqa: F401 (world is a fixture)
from test_sources import call  # noqa: F401 (call is a fixture)
from test_watching import only_bazos, shop  # noqa: F401 (every test here searches one site)

from dealhound import cli, db, mcp
from dealhound.providers import REGISTRY


def crowd(n, start=1):
    return {str(i): (f"iPhone 16 Pro 256GB kus {i}", 600 + i, "EUR") for i in range(start, start + n)}


def code(call, *args):
    with pytest.raises(SystemExit) as e:
        call("news", "h", *args)
    return e.value.code


def test_one_command_judges_many_ads(call, world):
    p, run, con, _ = world
    p.ads = crowd(4)
    run()
    call("verdict", "h", "bazos_sk:1", "bazos_sk:2", "bazos_sk:3", "rejected", "--note", "bez krabice")
    assert [db.get(con(), f"bazos_sk:{i}")["verdict"] for i in range(1, 5)] == ["rejected"] * 3 + ["new"]
    with pytest.raises(ValueError):
        call("verdict", "h", "bazos_sk:4", "bazos_sk:99", "rejected")
    assert db.get(con(), "bazos_sk:4")["verdict"] == "new"  # all of them or none


def test_a_run_does_not_mark_as_seen_what_it_did_not_print(call, world, capsys):
    p, run, con, _ = world
    p.ads = crowd(2)
    run()
    p.ads |= crowd(61, 100)
    capsys.readouterr()
    run()
    out = capsys.readouterr().out
    assert "NEW (61)" in out and "21 more, the next `deals news`" in out
    assert "NEW (21)" in call("news", "h") and "NEW (0)" in call("news", "h")


def test_the_first_pile_is_a_list_to_work_through_not_news(call, world):
    p, run, con, _ = world
    p.ads = crowd(61)
    run()
    assert "NEW (0)" in call("news", "h")


def test_judging_during_the_first_run_does_not_turn_the_rest_into_news(call, world):
    p, run, con, _ = world
    p.ads = crowd(61)
    run()
    # as the first run leaves it when the agent judged one ad while the others were still being read
    con_set(con, "bazos_sk:1", verdict="rejected", verdict_by="agent")
    c = con()
    c.execute("UPDATE listings SET told_at=NULL, told_state=NULL WHERE id!='bazos_sk:1'")
    c.commit()
    assert "ranked in `deals list`" in call("news", "h") and "NEW (0)" in call("news", "h")


def test_a_trial_is_not_the_first_look(call, world):
    p, run, con, _ = world
    p.ads = crowd(61)
    run(trial=True)
    run()
    assert "NEW (0)" in call("news", "h")


def test_ads_nobody_judged_may_disappear_without_waking_the_agent(call, world):
    p, run, con, _ = world
    run()
    con_set(con, "bazos_sk:1", state="gone")
    assert code(call, "--check") == 1
    con_set(con, "bazos_sk:2", verdict="candidate", verdict_by="agent", state="gone")
    assert code(call, "--check") == 0


def test_an_alert_names_the_ad_and_its_address(call, world, capsys):
    p, run, con, _ = world
    run()
    p.ads["3"] = ("iPhone 16 Pro 256GB lacno", 500, "EUR")
    run(unattended=True)
    capsys.readouterr()
    assert code(call, "--below", "550") == 0
    out = capsys.readouterr().out
    assert "bazos_sk:3" in out and "https://" in out and "bazos_sk:1 " not in out


def test_the_reader_sees_address_place_and_yearly_cost_at_once(call, world):
    _, run, con, _ = world
    run()
    con_set(con, "bazos_sk:1", location="Nitra")
    head = call("read", "h").split("bazos_sk:1 ")[1].split("===")[0]
    assert "€/year" in head and "| https://" in head and "Nitra" in head


def test_facebook_stays_around_the_zones_even_when_posting_is_allowed():
    zone = {"name": "Bratislava", "lat": 48.15, "lon": 17.11, "radius_km": 50}
    names = lambda **kw: [t["name"] for t in REGISTRY["facebook_at"]().places(hunt(**kw))]
    assert names(zones=[zone]) == ["Vienna"] and len(names(zones=[])) > 4


def test_an_app_can_read_while_a_search_goes_on(monkeypatch, tmp_path):
    monkeypatch.setenv("DEALS_HOME", str(tmp_path))
    mcp.deals(["new", "bike", "--query", "bike", "--max", "300", "--markets", "sk"])
    monkeypatch.setattr(mcp, "WAIT", 0)
    assert mcp.deals(["sites"]).startswith("still running")
    monkeypatch.setattr(mcp, "WAIT", 45)
    try:
        assert "WAITING TO BE JUDGED" in mcp.deals(["list", "bike"])
        with pytest.raises(ValueError):
            mcp.deals(["run", "bike"])
    finally:
        mcp.stop()


def test_a_shop_offer_that_is_news_is_always_printed(call, world):
    p, run, con, _ = world
    run()
    p.ads |= crowd(61, 100)
    run(unattended=True)
    c = con()
    shop(c, 745)
    assert "alza_sk:9" in call("news", "h").split("NEW (")[1].split("CHEAPER")[0]


def test_a_refused_batch_does_not_look_saved(call, world, capsys):
    _, run, con, _ = world
    run()
    capsys.readouterr()
    with pytest.raises(ValueError, match="nothing was saved"):
        call("verdict", "h", "bazos_sk:1", "bazos_sk:99", "rejected")
    assert "bazos_sk:1 rejected" not in capsys.readouterr().out


def test_read_does_not_send_the_agent_into_a_second_run(call, world):
    _, run, con, _ = world
    run(max_pages=1)
    con_set(con, "bazos_sk:1", detail_at=None)
    assert "still running" in call("read", "h")


def test_a_site_that_was_not_searched_loses_no_ads(world, monkeypatch):
    p, run, con, _ = world
    run()
    before = p.details
    monkeypatch.setattr(cli, "search_job", lambda *a, **kw: iter([("note", "no town near your zones")]))
    run()
    assert p.details == before


def test_show_stops_before_the_answer_gets_too_long(call, world):
    p, run, con, _ = world
    p.ads = crowd(12)
    run()
    for i in range(1, 13):
        con_set(con, f"bazos_sk:{i}", description="x" * 3900)
    out = call("show", "h", *(f"bazos_sk:{i}" for i in range(1, 13)))
    assert len(out) < 40_000 and "bazos_sk:12" in out.split("not shown yet")[1]


def test_an_alert_warns_about_titles_and_lists_returned_copies(call, world, capsys):
    p, run, con, _ = world
    run()
    p.ads["3"] = ("iPhone 16 Pro 256GB lacno", 500, "EUR")
    run(unattended=True)
    capsys.readouterr()
    code(call, "--below", "550")
    assert cli.FOREIGN in capsys.readouterr().out


def test_an_app_judges_and_sees_progress_while_a_search_goes_on(monkeypatch, tmp_path):
    monkeypatch.setenv("DEALS_HOME", str(tmp_path))
    mcp.deals(["new", "bike", "--query", "bike", "--max", "300", "--markets", "sk"])
    monkeypatch.setattr(mcp, "CHILD", "import sys, time; print('Search done', flush=True); time.sleep(60)")
    monkeypatch.setattr(mcp, "WAIT", 3)
    try:
        assert "Search done" in mcp.deals(["run", "bike"])
        assert "Search done" not in mcp.wait()  # each line once
        monkeypatch.undo()
        monkeypatch.setenv("DEALS_HOME", str(tmp_path))
        assert "unknown ID x:1" in mcp.deals(["verdict", "bike", "x:1", "rejected"])
    finally:
        mcp.stop()


def test_a_first_run_without_an_answer_is_not_the_first_search(call, world):
    p, run, con, _ = world
    p.ads, p.block = crowd(61), True
    run()
    p.block = False
    run()
    assert "NEW (0)" in call("news", "h")


def test_real_news_goes_before_what_is_left_of_the_first_search(call, world):
    p, run, con, _ = world
    p.ads = crowd(61)
    run()
    c = con()
    c.execute("UPDATE listings SET told_at=NULL, told_state=NULL")  # texts of the first search, read only later
    c.commit()
    p.ads["99"] = ("iPhone 16 Pro 256GB kus 99", 749, "EUR")
    run(unattended=True)
    assert "bazos_sk:99" in call("news", "h")


def test_many_vanished_ads_are_counted_and_the_picked_one_is_named(call, world):
    p, run, con, _ = world
    p.ads = crowd(61)
    run()
    con_set(con, "bazos_sk:61", verdict="candidate", verdict_by="agent")
    c = con()
    c.execute("UPDATE listings SET state='gone'")
    c.commit()
    out = call("news", "h").split("DELETED/SOLD (61)")[1]
    assert "bazos_sk:61" in out and "21 more that nobody picked" in out


def test_an_app_loses_no_line_of_a_long_output(monkeypatch, tmp_path):
    monkeypatch.setenv("DEALS_HOME", str(tmp_path))
    monkeypatch.setattr(mcp, "CHILD", "import time\nfor i in range(300): print(f'line {i}.', flush=True)\ntime.sleep(60)")
    monkeypatch.setattr(mcp, "WAIT", 3)
    monkeypatch.setattr(mcp, "MOST", 2000)
    try:
        out = mcp.deals(["run", "bike"]) + mcp.wait()
        assert all(f"line {i}." in out for i in range(300))
    finally:
        mcp.stop()


def test_a_mark_for_a_far_ad_does_not_depend_on_its_verdict(world, capsys):
    _, run, con, _ = world
    run()
    ad = "bazos_sk:1"
    cli.print_run(con(), cli.load("h"), {}, {"new": [ad]}, 0, {ad: "saves 146 €"})
    assert "WORTH THE DRIVE: saves 146 €" in capsys.readouterr().out


def test_the_ads_that_came_and_went_have_a_limit_too(world, capsys):
    p, run, con, _ = world
    p.ads = crowd(61)
    run()
    c = con()
    c.execute("UPDATE listings SET state='gone', gone_at=last_seen")
    c.commit()
    capsys.readouterr()
    cli.print_run(c, cli.load("h"), {}, {"missed": [f"bazos_sk:{i}" for i in range(1, 62)]}, 0)
    out = capsys.readouterr().out
    assert "CAME AND WENT (61)" in out and "21 more that nobody picked" in out


def test_a_search_without_a_new_text_also_says_that_it_is_done(world, capsys):
    _, run, _, _ = world
    run()
    capsys.readouterr()
    run()
    assert "Search done, no new ad texts" in capsys.readouterr().out


def test_a_text_is_saved_although_the_agent_is_writing_at_that_moment(world):
    p, run, con, _ = world
    make, held = p.make, []

    def busy(ad, full=True):
        if full and not held:
            other = sqlite3.connect(con().execute("PRAGMA database_list").fetchone()[2], check_same_thread=False, isolation_level=None)
            other.execute("BEGIN IMMEDIATE")
            held.append(threading.Timer(0.5, other.close))
            held[0].start()
        return make(ad, full)
    p.make = busy
    run()
    held[0].join()
    assert all(r["detail_at"] and not r["fails"] for r in (db.get(con(), f"bazos_sk:{i}") for i in (1, 2)))


def test_a_trial_does_not_promise_texts(world, capsys):
    _, run, _, _ = world
    run(trial=True)
    assert "Search done" not in capsys.readouterr().out


def test_the_cheap_ads_of_a_daily_check_have_a_limit(call, world, capsys):
    p, run, con, _ = world
    p.ads = crowd(61)
    run(unattended=True)
    capsys.readouterr()
    code(call, "--below", "2000")
    assert "21 more" in capsys.readouterr().out
