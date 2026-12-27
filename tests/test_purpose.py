"""What the tool is for: the agent's work is kept, and only what changes the user's decision counts as news. No network."""
import pytest
from test_deals import con_set, hunt, world  # noqa: F401 (world is a fixture)
from test_sources import call  # noqa: F401 (call is a fixture)
from test_watching import only_bazos  # noqa: F401 (every test here searches one site)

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


def test_a_trial_is_not_the_first_look(call, world):
    p, run, con, _ = world
    p.ads = crowd(61)
    run(trial=True)
    assert not cli.looked_before(con())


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
