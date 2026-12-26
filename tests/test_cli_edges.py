"""Closed pipes, exit codes, missing photos and names of shops. No network."""
import json
import os
import subprocess
import sys
from argparse import Namespace

import httpx
import pytest
import yaml

from dealhound import cli, filters, http, images, report, shops
from dealhound.providers.base import Listing, Page
from dealhound.providers.willhaben import Willhaben
from test_deals import FIX, RATES, Fake, hunt, row, world  # noqa: F401
from test_dedupe import TEXT
from test_copies import shape, verdict


def edit(d, **kw):
    f = d / "hunt.yaml"
    f.write_text(json.dumps(yaml.safe_load(f.read_text(encoding="utf8")) | kw), encoding="utf8")


def test_an_ad_nobody_can_name_yet_does_not_move_the_market(world):
    p, run, con, d = world
    edit(d, budget_eur={"min": 10, "max": 750}, max_details=6)
    good = {f"g{i}": (600, f"s{i}", f"{TEXT} Kus {i}.", {}) for i in range(5)}
    shape(p, **good)
    run()
    before = report.build(con(), cli.load("h"))["market"]
    mute = {f"m{i}": (40 + i, f"t{i}", "", {"title": "Mobil"}) for i in range(9)}
    shape(p, **good, **mute)
    edit(d, budget_eur={"min": 10, "max": 750}, max_details=0)
    run()
    c = con()
    assert c.execute("SELECT count(*) FROM listings WHERE title='Mobil' AND verdict='new'").fetchone()[0] == 9
    assert before == 600 and report.build(c, cli.load("h"))["market"] == 600


def test_a_word_that_drops_shop_offers_is_shown_too(world, capsys):
    _, _, con, d = world

    class Alza(Fake):
        name = "alza_sk"

        def make(self, i, full=True):
            x = super().make(i, full)
            x.platform, x.channel = "alza_sk", "shop"
            return x
    edit(d, require=[], reject=[r"na\W+prac", "obal"])
    cli.cmd_run(Namespace(slug="h", markets=None), {"alza_sk": Alza({"1": ("Úplná práčka", 500, "EUR"), "2": ("Predná práčka", 600, "EUR"), "3": ("Obal na práčku", 500, "EUR")})}, RATES)
    out = capsys.readouterr().out
    assert "Shop offers rejected by your words: 3" in out
    assert "2×" in out and "Úplná práčka" in out and "SHOP OFFERS" in out.split("REJECTED BY YOUR WORDS")[1].splitlines()[0]


@pytest.mark.parametrize("text", ["www.alza.sk", "ALZA.sk", "alza.sk"])
def test_an_address_of_a_listed_shop_marks_that_shop(text):
    assert shops.name(text) == "Alza.sk"


def test_an_address_marks_the_shop_whose_name_differs_and_a_shared_one_asks_which():
    assert shops.name("backmarket.sk") == shops.name("www.backmarket.sk") == "Back Market SK"
    with pytest.raises(ValueError, match="Amazon Resale"):
        shops.name("amazon.de")


def test_a_missing_photo_is_fetched_again_but_after_the_ads_that_have_none(world, monkeypatch, capsys):
    p, run, con, d = world
    two = {"images": [{"thumb": f"https://x.sk/{i}.jpg", "full": f"https://x.sk/{i}.jpg"} for i in range(2)]}
    shape(p, a=(500, "s1", f"{TEXT} Jeden.", two), b=(600, "s2", f"{TEXT} Druhý.", two), c=(700, "s3", f"{TEXT} Tretí.", two))
    run()
    c = con()

    def have(ad, *which):
        f = images.folder(d, f"bazos_sk:{ad}")
        (f / "thumb").mkdir(parents=True), (f / "sheet.jpg").touch()
        for i in which:
            (f / "thumb" / f"{i}.jpg").touch()
            c.execute("UPDATE images SET thumb=? WHERE id=? AND idx=?", ((f / "thumb" / f"{i}.jpg").relative_to(d).as_posix(), f"bazos_sk:{ad}", i))
        c.commit()
    have("a", 1), have("b", 1, 2)
    asked = []
    monkeypatch.setattr(images, "download", lambda con, d, ids, *a, **kw: asked.append(ids) or ({}, []))
    args = cli.parser().parse_args(["images", "h", "--top", "5"])
    args.fn(args)
    assert asked == [["bazos_sk:c", "bazos_sk:a"]] and "1 items already have photos" in capsys.readouterr().out


@pytest.mark.parametrize("title", ["KOČÁREK !", "KOČÁREK 🙂", "- Kočárek -", "E-bike", "Kočík-trojkombinácia"])
def test_a_sign_is_not_a_second_word(title):
    bad, flags = filters.check(row(title=title, description="", detail_at=None), hunt(require=[r"urban\W*glide"]))
    assert not bad and "the title does not say what it is" in flags


def test_the_check_prints_no_terminal_codes_from_a_site(monkeypatch, capsys):
    class Bad(Fake):
        name, image_hosts = "zly", ("x.sk",)

        def __init__(self):
            super().__init__({})

        def search(self, *a, **kw):
            return Page([Listing("zly", "1\x1b[31m", "https://zly.sk/1", "Práčka", market="sk", price=5.0, currency="E\x1b[2J",
                                 images=[{"thumb": "https://a\x07.sk/1", "full": "https://x.sk/1"}])])

        def detail(self, x):
            return self.search()[0]
    monkeypatch.setattr(cli, "REGISTRY", {"zly": Bad})
    with pytest.raises(SystemExit):
        cli.cmd_check(cli.parser().parse_args(["check", "--site", "zly"]))
    out = capsys.readouterr().out
    assert "the currency must be" in out and not {"\x1b", "\x07"} & set(out)


@pytest.mark.skipif(sys.platform == "win32", reason="bash pipes")
@pytest.mark.parametrize("command,code", [("--help", 0), ("show h bazos_sk:1 nic:1", 1)])
def test_a_closed_pipe_is_quiet_for_help_and_keeps_the_code_of_an_error(world, command, code):
    world[1]()
    r = subprocess.run(f'"{sys.executable}" -c "import time; from dealhound.cli import main; time.sleep(.5); main()" {command} | true; exit ${{PIPESTATUS[0]}}',
                       shell=True, executable="/bin/bash", capture_output=True, text=True, env=os.environ | {"DEALS_HOME": str(world[3].parent)})
    assert "BrokenPipe" not in r.stderr and r.returncode == code and ("unknown ID" in r.stderr) == bool(code)


@pytest.mark.skipif(sys.platform == "win32", reason="bash pipes")
@pytest.mark.parametrize("error,code", [("KeyboardInterrupt", (130, -2)), ("KeyError", (1,))])
def test_a_closed_pipe_does_not_hide_a_crash_or_ctrl_c(error, code):
    r = subprocess.run(f"""{sys.executable} -c 'import time; from dealhound import cli
def broken(args): time.sleep(.5); print(1); raise {error}
cli.cmd_sites = broken; cli.main()' sites | true; exit ${{PIPESTATUS[0]}}""", shell=True, executable="/bin/bash", capture_output=True, text=True)
    assert r.returncode in code and error in r.stderr and "BrokenPipe" not in r.stderr


@pytest.mark.skipif(sys.platform == "win32", reason="bash pipes")
def test_a_command_cut_short_by_a_closed_pipe_does_not_report_success():
    """`deals check` had failed and `deals offer` had not saved yet, both ended with 0."""
    r = subprocess.run(f"""{sys.executable} -u -c 'import time; from dealhound import cli
def broken(args): time.sleep(.5); print(1); print("saved", file=__import__("sys").stderr)
cli.cmd_sites = broken; cli.main()' sites | true; exit ${{PIPESTATUS[0]}}""", shell=True, executable="/bin/bash", capture_output=True, text=True)
    assert r.returncode == 141 and r.stderr == ""


@pytest.mark.skipif(sys.platform == "win32", reason="bash redirection")
def test_a_command_works_without_any_output():
    r = subprocess.run(f"{sys.executable} -c 'from dealhound import cli; cli.cmd_sites = lambda args: None; cli.main()' sites >&-",
                       shell=True, executable="/bin/bash", capture_output=True, text=True)
    assert r.returncode == 0 and r.stderr == ""


def test_a_renamed_willhaben_ad_is_not_taken_for_a_deleted_one():
    asked = []

    def answer(req):
        asked.append(str(req.url))
        return httpx.Response(200, content=(FIX / "willhaben_detail.html").read_bytes()) if "adId" in str(req.url) and alive else httpx.Response(404)
    p = Willhaben()
    p.http = http.Http(p.hosts, delay=(0, 0), transport=httpx.MockTransport(answer))
    ad = Listing("willhaben", "2000000", "https://www.willhaben.at/iad/kaufen-und-verkaufen/d/stary-nazov-2000000/", "x", market="at")
    alive = True
    assert p.detail(ad).ad_id == "2000000" and len(asked) == 2
    alive = False
    with pytest.raises(http.Gone):
        p.detail(ad)
