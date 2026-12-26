"""One run reads as many texts as the limits allow and says plainly what it did not read."""
import json

import httpx
import pytest
import yaml

from dealhound import cli, http, hunt
from tests.test_deals import world  # noqa: F401


def many(p, n):
    """The site shows n ads that all pass the words."""
    p.ads = {str(100 + i): (f"iPhone 16 Pro 256GB no {i}", 600 + i, "EUR") for i in range(n)}


def status(con):
    return json.loads(con().execute("SELECT status FROM runs ORDER BY id DESC").fetchone()[0])["bazos_sk"]


def test_one_run_reads_every_text_not_only_the_first_sixty(world):  # noqa: F811
    p, run, con, d = world
    many(p, 75)
    run()
    assert con().execute("SELECT count(*) FROM listings WHERE detail_at IS NULL").fetchone()[0] == 0
    assert "left for the next run" not in status(con)


def test_a_run_ended_by_a_limit_says_how_many_texts_are_unread(world, capsys):  # noqa: F811
    p, run, con, d = world
    many(p, 75)
    read, good = [], p.detail

    def detail(x):
        if len(read) == 50:
            raise http.CapReached("the limit of 150 requests an hour is used up, go on after 26. 12. 21:00")
        read.append(x)
        return good(x)
    p.detail = detail
    capsys.readouterr()
    run()
    assert "25 details left for the next run" in status(con)
    out = capsys.readouterr().out
    assert "25 texts are still unread" in out and "deals run h --details --wait" in out


def test_nothing_unread_no_advice(world, capsys):  # noqa: F811
    p, run, con, d = world
    run()
    assert "still unread" not in capsys.readouterr().out


def test_the_user_may_still_ask_for_fewer(world):  # noqa: F811
    p, run, con, d = world
    many(p, 5)
    f = d / "hunt.yaml"
    f.write_text(yaml.safe_dump(yaml.safe_load(f.read_text(encoding="utf8")) | {"max_details": 2}), encoding="utf8")
    run()
    assert "3 details left for the next run" in status(con)


def test_a_site_that_refuses_the_search_does_not_claim_everything_was_read(world):  # noqa: F811
    p, run, con, d = world
    many(p, 4)

    def refuse(x):
        raise http.Blocked("HTTP 403")
    p.detail = refuse
    run()
    assert "4 details left for the next run" in status(con) and "BLOCKED" in status(con)


def test_the_old_setting_stays_valid():
    base = {"queries": ["lamp"], "budget_eur": {"max": 10}}
    assert hunt.validate(dict(base))["max_details"] is None
    assert hunt.validate(base | {"max_details": 60})["max_details"] == 60


def clock(monkeypatch, start=1_800_000_000.0):
    now = [start]
    monkeypatch.setattr(http.time, "time", lambda: now[0])
    monkeypatch.setattr(http.time, "sleep", lambda s: now.__setitem__(0, now[0] + s))
    return now


def client(wait):
    c = http.Http(("a.sk",), (0, 0), cap=10_000, transport=httpx.MockTransport(lambda r: httpx.Response(200)), name="shop")
    c.wait = wait
    return c


def test_waiting_goes_on_after_the_hour(monkeypatch):
    monkeypatch.setenv("DEALS_PER_HOUR", "2")
    now = clock(monkeypatch)
    c = client(True)
    for _ in range(3):
        c.get("https://a.sk/")
    assert 3600 <= now[0] - 1_800_000_000 < 3700


def test_waiting_does_not_sit_out_a_whole_day(monkeypatch):
    monkeypatch.setenv("DEALS_PER_DAY", "2")
    now = clock(monkeypatch)
    c = client(True)
    c.get("https://a.sk/"), c.get("https://a.sk/")
    with pytest.raises(http.CapReached, match="a day"):
        c.get("https://a.sk/")
    assert now[0] - 1_800_000_000 < 60


def test_without_the_switch_the_limit_ends_the_run(monkeypatch):
    monkeypatch.setenv("DEALS_PER_HOUR", "1")
    clock(monkeypatch)
    c = client(False)
    c.get("https://a.sk/")
    with pytest.raises(http.CapReached, match="an hour"):
        c.get("https://a.sk/")


def test_the_switch_reaches_the_site(world):  # noqa: F811
    p, run, con, d = world
    p.http = client(False)
    run(wait=True)
    assert p.http.wait is True


def test_a_trial_gives_no_advice_about_texts(world, capsys):  # noqa: F811
    p, run, con, d = world
    run(trial=True)
    assert "still unread" not in capsys.readouterr().out


# --- a quick answer ----------------------------------------------------------

def test_a_quick_run_reads_one_page_and_the_cheapest_texts(world, capsys):  # noqa: F811
    p, run, con, d = world
    many(p, 30)
    p.ads = dict(reversed(p.ads.items()))  # the site shows the dearest first
    pages, search = [], p.search
    p.search = lambda q, h, lo, hi, page, zone=None: pages.append(page) or search(q, h, lo, hi, page, zone)
    p.page_size = 1
    capsys.readouterr()
    run(quick=True)
    assert set(pages) == {0}
    read = [r[0] for r in con().execute("SELECT price FROM listings WHERE detail_at IS NOT NULL ORDER BY price")]
    assert read == [600 + i for i in range(cli.QUICK)]
    out = capsys.readouterr().out
    assert f"{30 - cli.QUICK} texts are still unread" in out and "`deals run h` reads everything" in out and "--details" not in out


def test_after_a_quick_run_the_full_run_reads_the_rest(world):  # noqa: F811
    p, run, con, d = world
    many(p, 30)
    run(quick=True)
    run()
    assert con().execute("SELECT count(*) FROM listings WHERE detail_at IS NULL").fetchone()[0] == 0


@pytest.mark.parametrize("other", ["--trial", "--details"])
def test_quick_excludes_the_other_short_runs(other):
    with pytest.raises(SystemExit):
        cli.parser().parse_args(["run", "h", "--quick", other])
    assert cli.parser().parse_args(["run", "h", "--quick"]).quick
