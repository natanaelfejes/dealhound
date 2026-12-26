"""What the second reviews of version 0.2.0 found: waiting, limits, honest advice, and a benchmark runner that keeps contestants apart."""
import json
import sqlite3
import time
from pathlib import Path

import pytest

from dealhound import cli, filters, http, mcp, report
from tests.test_bench_compare import compare
from tests.test_deals import world  # noqa: F401
from tests.test_unread import client, clock, many


def test_the_search_waits_too(world):  # noqa: F811
    p, run, con, d = world
    p.http, seen, good = client(False), [], p.search

    def search(*a, **kw):
        seen.append(p.http.wait)
        return good(*a, **kw)
    p.search = search
    run(wait=True)
    assert seen and all(seen)


def test_nobody_sleeps_an_hour_when_the_day_is_used_up(monkeypatch):
    monkeypatch.setenv("DEALS_PER_HOUR", "2")
    monkeypatch.setenv("DEALS_PER_DAY", "2")
    now = clock(monkeypatch)
    c = client(True)
    c.get("https://a.sk/"), c.get("https://a.sk/")
    with pytest.raises(http.CapReached, match="a day"):
        c.get("https://a.sk/")
    assert now[0] - 1_800_000_000 < 60


@pytest.mark.parametrize("flag", ["--wait", "--wai"])
def test_an_app_with_one_command_at_a_time_is_not_blocked_for_an_hour(flag):
    with pytest.raises(ValueError, match="without --wait"):
        mcp.deals(["run", "bike", "--details", flag])
    assert mcp.job is None


def test_an_ad_the_program_choked_on_carries_the_known_mark(world, monkeypatch):  # noqa: F811
    p, run, con, _ = world
    run()
    c = con()
    monkeypatch.setattr(filters, "check", lambda *a: 1 / 0)
    cli.refilter(c, cli.load("h"))
    flags = json.loads(c.execute("SELECT flags FROM listings WHERE id='bazos_sk:1'").fetchone()[0])
    assert any(f.startswith(filters.UNCHECKED) for f in flags)


def test_a_damaged_log_stops_the_site_and_blames_no_ad(world, monkeypatch):  # noqa: F811
    p, run, con, _ = world
    many(p, 5)

    def detail(x):
        with monkeypatch.context() as m:
            m.setattr(http.sqlite3, "connect", lambda *a, **kw: (_ for _ in ()).throw(sqlite3.OperationalError("database is locked")))
            http.Log("a.sk", {}).add()
    p.detail = detail
    run()
    c = con()
    assert c.execute("SELECT max(fails) FROM listings").fetchone()[0] == 0
    assert "database is locked" in c.execute("SELECT status FROM runs ORDER BY id DESC").fetchone()[0]


def test_switching_off_rest_or_pauses_brings_a_warning(monkeypatch):
    monkeypatch.setenv("DEALS_REST", "off")
    monkeypatch.setenv("DEALS_PAUSE_SHOP", "0")
    told = cli.above_recommended(["shop", "other"])
    assert "DEALS_REST=off" in told and "DEALS_PAUSE_SHOP=0" in told and "block" in told
    monkeypatch.setenv("DEALS_REST", "on")
    monkeypatch.setenv("DEALS_PAUSE_SHOP", "2")
    assert not cli.above_recommended(["shop", "other"])


def test_the_resting_message_leaves_the_decision_to_the_user(tmp_path, monkeypatch):
    monkeypatch.setenv("DEALS_HOME", str(tmp_path))
    c = client(False)
    http.remember(c.site, {"n": 1, "until": time.time() + 999})
    with pytest.raises(http.Resting, match="the user may"):
        c.get("https://a.sk/")


@pytest.mark.parametrize("setting, says", [("max_details", "max_details"), ("max_requests", "max_requests"), (None, "--details --wait")])
def test_the_advice_about_unread_texts_fits_the_cause(world, capsys, monkeypatch, setting, says):  # noqa: F811
    p, run, con, d = world
    many(p, 5)
    good, read = p.detail, []

    def detail(x):
        if len(read) == 2:
            raise http.CapReached("used up")
        read.append(x)
        return good(x)
    p.detail = detail
    if setting:
        plain = cli.load
        monkeypatch.setattr(cli, "load", lambda *a: plain(*a) | {setting: 2})
    capsys.readouterr()
    run()
    line = next(x for x in capsys.readouterr().out.splitlines() if "still unread" in x)
    assert says in line and (setting is None or "--wait" not in line)


def test_a_site_that_refused_is_not_promised_to_be_read_by_itself(world, capsys):  # noqa: F811
    p, run, con, d = world
    many(p, 5)

    def detail(x):
        raise http.Resting("it refused us")
    p.detail = detail
    capsys.readouterr()
    run()
    line = next(x for x in capsys.readouterr().out.splitlines() if "still unread" in x)
    assert "refused" in line and "--wait" not in line


def test_a_contestant_reads_and_writes_only_its_own_folder(tmp_path):
    a, b = (compare.command(who, "a lamp", tmp_path, tmp_path / "run") for who in "AB")
    rules = {who: c[c.index("--allowedTools") + 1].split(",") for who, c in (("A", a), ("B", b))}
    for r in rules.values():
        assert not {"Read", "Write", "Edit", "Glob", "Grep"} & set(r) and "Edit(./**)" in r
    assert [r for r in rules["A"] if r.startswith("Read(")] == [f"Read(/{(tmp_path / 'skills').as_posix()}/**)", f"Read(/{(tmp_path / 'run/deals').as_posix()}/**)"]
    assert "latest" not in " ".join(a)


def test_a_contestant_gets_neither_the_owners_secrets_nor_instructions(tmp_path, monkeypatch):
    for k in ("GITHUB_TOKEN", "SSH_AUTH_SOCK", "CLAUDE_X", "DEALS_PER_HOUR"):
        monkeypatch.setenv(k, "private")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    env = compare.environment("A", tmp_path / "program", tmp_path)
    assert "private" not in env.values() and env["ANTHROPIC_API_KEY"] == "k"
    assert env["CLAUDE_CONFIG_DIR"] == str(tmp_path / "config") and env["DEALS_HOME"] == str(tmp_path / "deals")


@pytest.mark.parametrize("wait", [60, 5 * 3600, float("inf")])
def test_the_advice_fits_the_limit_that_ended_the_run(world, capsys, wait):  # noqa: F811
    p, run, con, d = world
    many(p, 5)

    def detail(x):
        e = http.CapReached("used up")
        e.until = time.time() + wait
        raise e
    p.detail = detail
    capsys.readouterr()
    run()
    line = next(x for x in capsys.readouterr().out.splitlines() if "still unread" in x)
    assert ("--wait" in line) == (wait == 60)
    assert ("run again after" in line) == (wait == 5 * 3600)
    assert ("request log" in line) == (wait == float("inf"))


def test_a_guessed_name_does_not_set_the_market_price(world):  # noqa: F811
    p, run, con, d = world
    many(p, 6)
    run()
    c = con()
    c.execute("UPDATE listings SET flags=? WHERE id='bazos_sk:100'", (json.dumps([f"{filters.GUESSED}, check: swatch"]),))
    assert report.build(c, cli.load("h"))["market"] == 603  # the middle of 601 to 605


def test_a_contestant_cannot_add_program_code(tmp_path):
    """dealhound runs every Python file in its sites folder, so that folder must stay out of reach."""
    a, b = (compare.command(who, "a lamp", tmp_path / "program", tmp_path / "run") for who in "AB")
    rules = a[a.index("--allowedTools") + 1].split(",")
    deals = Path(compare.environment("A", tmp_path / "program", tmp_path / "run")["DEALS_HOME"])
    assert not deals.is_relative_to(tmp_path / "run" / "work")
    assert [r for r in rules if r.startswith("Edit(")] == ["Edit(./**)", f"Edit(/{deals.as_posix()}/*/hunt.yaml)"]
    for c in (a, b):
        assert c[c.index("--disallowedTools") + 1] == "mcp__browser__browser_run_code_unsafe"
        assert c[c.index("--max-budget-usd") + 1] == "15"


def test_the_check_command_survives_a_used_up_limit(monkeypatch, capsys):
    class Site:
        prices, name, currency, market = (), "x", "EUR", "sk"

        def __init__(self, full):
            self.full = full

        def places(self, hunt):
            return []

        def search(self, *a):
            if self.full:
                raise http.CapReached("the hour is used up")
            return []
    monkeypatch.setattr(cli, "REGISTRY", {"full": lambda: Site(True), "free": lambda: Site(False)})
    monkeypatch.setattr(cli, "MARKETS", {"sk": ["full", "free"]})
    monkeypatch.setattr("sys.argv", ["deals", "check"])
    try:
        cli.command()
    except SystemExit:
        pass
    out = capsys.readouterr()
    assert "the hour is used up" in out.out and "free: reads" in out.out and "unpack" not in out.err


def test_sellers_left_out_by_details_do_not_reload_every_ad(world, monkeypatch):  # noqa: F811
    p, run, con, d = world
    many(p, 75)
    good, read = p.detail, []

    def detail(x):
        read.append(x)
        return good(x)
    p.detail = detail
    monkeypatch.setattr(type(p), "seller", lambda self, ad: {}, raising=False)
    run(details=True) if con().execute("SELECT count(*) FROM listings").fetchone()[0] else run()
    c = con()
    for (key,) in c.execute("SELECT key FROM sellers").fetchall():
        c.execute("UPDATE sellers SET data='{}' WHERE key=?", (key,))
    c.execute("UPDATE listings SET seller_key=id")
    c.commit()
    read.clear()
    run()
    assert len(read) <= cli.EXTRAS
    monkeypatch.setattr(type(p), "seller", cli.BaseProvider.seller)
    read.clear()
    run()
    assert not read


def test_a_full_hour_is_not_blamed_on_the_hunts_own_setting(world, capsys, monkeypatch):  # noqa: F811
    p, run, con, d = world
    many(p, 5)

    def detail(x):
        e = http.CapReached("used up")
        e.until = time.time() + 60
        raise e
    p.detail = detail
    plain = cli.load
    monkeypatch.setattr(cli, "load", lambda *a: plain(*a) | {"max_requests": 400})
    capsys.readouterr()
    run()
    line = next(x for x in capsys.readouterr().out.splitlines() if "still unread" in x)
    assert "--wait" in line and "max_requests" not in line


def test_an_agent_can_settle_a_guessed_name():
    assert f"{filters.GUESSED}, check: x".startswith(filters.CONFIRM["variant"])


def test_diff_does_not_wait_in_an_app_either():
    with pytest.raises(ValueError, match="without --wait"):
        mcp.deals(["diff", "bike", "--details", "--wait"])


def test_an_unchecked_ad_says_so_where_its_text_is_read(world, capsys, monkeypatch):  # noqa: F811
    p, run, con, d = world
    run()
    monkeypatch.setattr(cli, "refilter", lambda *a: None)  # it would set the flags anew
    c = con()
    c.execute("UPDATE listings SET flags=? WHERE id='bazos_sk:1'", (json.dumps([f"{filters.UNCHECKED}: slow"]),))
    c.commit()
    capsys.readouterr()
    cli.cmd_read(cli.argparse.Namespace(slug="h", skip=0, limit=40, markets=None, conditions=None))
    assert filters.UNCHECKED in capsys.readouterr().out


def test_a_run_is_not_started_where_a_contestant_would_read_instructions(tmp_path):
    (tmp_path / "CLAUDE.md").write_text("x", encoding="utf8")
    with pytest.raises(SystemExit, match="CLAUDE.md"):
        compare.clean(tmp_path / "runs")
