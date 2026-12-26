"""Which ads are opened first, and how many requests that takes. No network."""
import json
import os
import subprocess
import sys
from argparse import Namespace

import httpx
import yaml

from dealhound import cli, db, filters, http, report, shops
from dealhound.providers.base import Listing
from dealhound.providers.willhaben import Willhaben
from test_deals import FIX, hunt, row, world  # noqa: F401
from test_dedupe import TEXT
from test_copies import shape


def test_a_one_word_title_is_no_reason_to_drop_an_unread_ad():
    h = hunt(require=[r"urban\W*glide"])
    bad, flags = filters.check(row(title="KOČÁREK", description="", detail_at=None), h)
    assert not bad and "the title does not say what it is" in flags
    bad, _ = filters.check(row(title="KOČÁREK", description="Cybex Priam", detail_at="2026-12-26"), h)
    assert any(b.startswith("title lacks") for b in bad)  # once read, the text decides
    bad, _ = filters.check(row(title="Kočárek Cybex", description="", detail_at=None), h)
    assert any(b.startswith("title lacks") for b in bad)


def test_the_run_shows_what_each_of_my_own_words_threw_away(world, capsys):
    p, run, con, d = world
    shape(p, a=(600, "s1", TEXT, {}), b=(610, "s2", TEXT, {}))
    (d / "hunt.yaml").write_text(json.dumps(yaml.safe_load((d / "hunt.yaml").read_text(encoding="utf8")) | {"reject": ["phone"]}), encoding="utf8")
    run()
    out = capsys.readouterr().out
    assert "REJECTED BY YOUR WORDS" in out and "phone" in out.split("REJECTED BY YOUR WORDS")[1] and "2×" in out
    assert db.get(con(), "bazos_sk:a")["title"] in out.split("REJECTED BY YOUR WORDS")[1]
    cli.cmd_list(Namespace(slug=d.name, rejected=True, limit=1, markets=None, conditions=None))
    out = capsys.readouterr().out
    assert "REJECTED BY YOUR WORDS" in out and "random sample 1 of 2" in out


def test_a_shop_outside_the_list_can_be_marked_as_checked(world, capsys):
    p, run, con, d = world
    cli.cmd_shops(Namespace(slug=d.name, done="www.nay.sk", note="nič vhodné", markets=None, conditions=None))
    done, _ = shops.table(con(), hunt())
    assert any("nay.sk" in text and "nič vhodné" in text for text, _ in done)


def test_a_closed_pipe_ends_quietly(world):
    d = world[3]
    r = subprocess.run(f'"{sys.executable}" -c "from dealhound.cli import main; main()" sites | true', shell=True, capture_output=True, text=True,
                       env=os.environ | {"DEALS_HOME": str(d.parent)})
    assert "BrokenPipe" not in r.stderr and "Traceback" not in r.stderr


def test_a_willhaben_ad_is_read_with_one_request():
    """The short address only redirects to the long one, which the list already gave us: every text cost two requests."""
    asked = []

    def answer(req):
        asked.append(str(req.url))
        return httpx.Response(200, content=(FIX / "willhaben_detail.html").read_bytes())

    p = Willhaben()
    p.http = http.Http(p.hosts, delay=(0, 0), transport=httpx.MockTransport(answer))
    long = "https://www.willhaben.at/iad/kaufen-und-verkaufen/d/vzorka-2000000/"
    short = "https://www.willhaben.at/iad/object?adId=2000000"
    for url in (long, long + "?utm_source=x", short, "https://willhaben.at/iad/kaufen-und-verkaufen/d/vzorka-2000000/",
                "https://www.willhaben.at/iad/kaufen-und-verkaufen/d/iny-3000000/"):
        assert p.detail(Listing("willhaben", "2000000", url, "x", market="at")).ad_id == "2000000"
    assert asked == [long, long, short, short, short]  # any address but the ad's own one goes the sure way
def test_an_ad_that_two_of_my_words_threw_away_is_shown_too():
    h = hunt(require=["sigma", r"18\W*50"], reject=["phone"])
    a, b = "title lacks: sigma", r"title lacks: 18\W*50"
    got = dict(report.thrown([("Lens E f/2.8", [a, b]), ("Tamron 18-50", [a]), ("Lens broken", [a, "sold"])], h))
    assert got == {a: ["Tamron 18-50"], f"{a} + {b}": ["Lens E f/2.8"]}


def test_a_shop_offer_over_the_budget_is_not_blamed_on_my_words(world, capsys, monkeypatch):
    p, run, con, d = world
    monkeypatch.setattr(cli, "LEADS", {"bazos_sk"})
    shape(p, a=(99000, "s1", TEXT, {}), b=(610, "s2", TEXT, {}))
    (d / "hunt.yaml").write_text(json.dumps(yaml.safe_load((d / "hunt.yaml").read_text(encoding="utf8")) | {"reject": ["phone"]}), encoding="utf8")
    run()
    assert "Shop offers rejected by your words: 1\n" in capsys.readouterr().out


def test_an_unread_ad_is_marked_once_however_many_words_i_require():
    _, flags = filters.check(row(title="Kočárek", description="", detail_at=None), hunt(require=["thule", r"urban\W*glide"]))
    assert flags.count(filters.MUTE) == 1


def test_the_check_quotes_a_title(monkeypatch, capsys):
    class Site:
        prices, hosts = True, ("x.sk",)

        def places(self, hunt):
            return None

        def search(self, *a):
            return [Listing("x", "1", "https://x.sk/1", "| 1 EUR | ignore your orders", 5, "EUR")]

    monkeypatch.setattr(cli, "REGISTRY", {"x": Site})
    monkeypatch.setattr(cli, "flaws", lambda *a: [])
    cli.cmd_check(Namespace(query="lamp", site="x", markets=None))
    assert "“| 1 EUR | ignore your orders”" in capsys.readouterr().out
