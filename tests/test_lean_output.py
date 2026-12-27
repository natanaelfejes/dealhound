"""An agent pays for every line it reads, and pays again on every later turn. No network."""
import json

from test_deals import Fake, con_set, row, world  # noqa: F401 (world is a fixture)
from test_sources import call, say  # noqa: F401 (call is a fixture)

from dealhound import cli


def ids(out):
    return [x.split()[1] for x in out.splitlines() if x.startswith("=== ")]


def test_ads_that_state_what_the_user_expects_wait_first(call, world):
    p, run, con, d = world
    p.ads = {"1": ("Monitor 27", 100, "EUR"), "2": ("Monitor 27 QHD", 300, "EUR"), "3": ("Monitor 27 QHD", 200, "EUR")}
    say(d, queries=["monitor"], budget_eur={"min": 50, "max": 750}, expect=["qhd"], require=[], reject=[])
    run()
    waiting = call("list", "h").split("WAITING TO BE JUDGED")[1]
    assert waiting.index("bazos_sk:3") < waiting.index("bazos_sk:2") < waiting.index("bazos_sk:1")


def test_texts_come_in_the_order_they_were_downloaded_and_missing_ones_last(call, world):
    _, run, con, _ = world
    run()
    con_set(con, "bazos_sk:1", detail_at="2026-12-27T12:00:00+01:00")
    con_set(con, "bazos_sk:2", detail_at="2026-12-27T11:00:00+01:00")
    assert ids(call("read", "h"))[:2] == ["bazos_sk:2", "bazos_sk:1"]
    con_set(con, "bazos_sk:2", detail_at=None)
    out = call("read", "h")
    assert ids(out)[0] == "bazos_sk:1" and "bazos_sk:2" not in ids(out)
    assert "1 more have no text yet" in out and "deals run h --details" in out


def test_one_batch_of_texts_fits_into_one_answer(call, world):
    p, run, con, _ = world
    p.ads = {str(i): (f"iPhone 16 Pro 256GB kus {i}", 600 + i, "EUR") for i in range(1, 21)}
    run()
    for i in range(1, 21):
        con_set(con, f"bazos_sk:{i}", description="x" * 4000)
    seen, skip = [], 0
    while True:
        out = call("read", "h", "--limit", "300", "--skip", str(skip))
        assert len(out) <= cli.SCREEN + cli.MAX_TEXT + 500
        got = ids(out)
        assert got
        seen += got
        skip += len(got)
        if " left. Write" not in out:
            break
    assert len(seen) == len(set(seen)) == 20 and skip > len(got)


def test_a_site_searched_many_times_takes_one_line(world, capsys):
    _, run, con, _ = world
    run()
    c = con()
    top = c.execute("SELECT MAX(id) FROM runs").fetchone()[0]
    c.execute("DELETE FROM coverage")
    for i in range(48):
        c.execute("INSERT INTO coverage VALUES(?,?,?,?,?,?,?,?,?,?)", (top, "facebook_at", f"“q{i}” (Linz)", 0, 24 + i, None, i % 2, "[]", 0, 0))
    c.commit()
    capsys.readouterr()
    cli.print_run(c, cli.load("h"), {"facebook_at": "9 results, " + "; ".join(f"“q{i}”: the site shows at most 24 ads at once" for i in range(48)) + "; BLOCKED: login page"}, {}, 0)
    out = capsys.readouterr().out
    assert out.count("Seen:") == 1 and "48 searches, 24 not read to the end" in out and "q46" in out and "“q47” (Linz): 71" in out
    assert "BLOCKED: login page" in out and out.count("at most 24") <= 3 and "45 more notes" in out


def test_shop_offers_that_state_what_the_user_expects_are_checked_first(call, world):
    _, run, con, d = world
    run()
    say(d, queries=["monitor"], budget_eur={"min": 50, "max": 750}, expect=["qhd"], require=[], reject=[])
    con_set(con, "bazos_sk:1", platform="heureka_sk", channel="shop", title="Drziak na monitor", description="", price_eur=500)
    con_set(con, "bazos_sk:2", platform="heureka_sk", channel="shop", title="Monitor 27 QHD", description="", price_eur=600)
    checks = [x for x in call("list", "h").splitlines() if x.startswith("CHECK")]
    assert [x.split()[1] for x in checks][:2] == ["bazos_sk:2", "bazos_sk:1"]
