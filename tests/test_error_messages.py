"""Messages for a mistake in hunt.yaml, a hunt's name or a site's file. No network."""
import os
import sqlite3
import subprocess
import sys

import pytest

from dealhound import cli, hunt
from dealhound.providers.base import Listing


@pytest.fixture
def lamp(tmp_path, monkeypatch):
    monkeypatch.setenv("DEALS_HOME", str(tmp_path))
    (tmp_path / "lamp").mkdir()
    return tmp_path / "lamp" / "hunt.yaml"


@pytest.mark.parametrize("text, says", [
    ("queries: [lamp\nbudget_eur: {max: 5}\n", "line 2"),
    ("just words", "hunt.yaml"),
    ("queries: [lamp]\nbudget_eur: {max: 5}\nrequire: ['(lamp']\n", "require: (lamp"),
    ("queries: [lamp]\nbudget_eur: {max: 5}\nreject: [5]\n", "reject: 5"),
    ("queries: [lamp]\nbudget_eur: {max: '500'}\n", "budget_eur: max"),
    ("queries: [lamp]\nbudget_eur: 500\n", "budget_eur"),
    ("queries: [lamp]\nbudget_eur: {max: 5}\nzones: 5\n", "wrong type"),
    ("", "queries"),
    ("queries: [lamp]\nbudget_eur: {max: .nan}\n", "budget_eur"),
    ("queries: [lamp]\nbudget_eur: {max: .inf}\n", "budget_eur"),
    ("queries: [lamp]\nbudget_eur: {max: 5, min: -1}\n", "budget_eur"),
    ("queries: [{a: b}]\nbudget_eur: {max: 5}\n", "queries"),
    ("queries: [lamp]\nbudget_eur: {max: 5}\nvalue: {horizon_years: 0}\n", "horizon_years"),
    ("queries: [lamp]\nbudget_eur: {max: 5}\nvalue: {life_years: 5}\n", "life_years"),
    ("queries: [lamp]\nbudget_eur: {max: 5}\nvalue: {life_years: {used: 0}}\n", "life_years"),
    ("queries: [lamp]\nbudget_eur: {max: 5}\nvalue: {shipping_eur: .nan}\n", "shipping_eur"),
    ("queries: [lamp]\nbudget_eur: {max: 5}\nzones: [{name: A, lat: .nan, lon: 17, radius_km: 5}]\n", "zones"),
    ("queries: [lamp]\nbudget_eur: {max: 5}\nzones: [{name: A, lat: 48, lon: 17, radius_km: -5}]\n", "zones"),
    ("queries: [lamp]\nbudget_eur: {max: 5}\nchecklist: 5\n", "checklist"),
    ("queries: [lamp]\nbudget_eur: {max: 5}\nchecklist: car\n", "generic"),
    ("queries: &q [lamp]\nreject: *q\nbudget_eur: {max: 5}\n", "alias"),
])
def test_a_broken_hunt_file_says_what_and_where(lamp, text, says):
    lamp.write_text(text, encoding="utf8")
    with pytest.raises(ValueError) as e:
        hunt.load("lamp")
    assert "hunt.yaml" in str(e.value) and says in str(e.value)


def test_a_mistyped_name_gets_the_list_of_hunts(lamp):
    lamp.write_text("queries: [lamp]\nbudget_eur: {max: 5}\n", encoding="utf8")
    with pytest.raises(ValueError, match="your hunts: lamp"):
        hunt.load("lmap")


def test_an_ad_number_that_is_too_long_is_named():
    class Site:
        name, market, prices, hosts, image_hosts = "x", "sk", True, ("x.sk",), ()
    said = " ".join(cli.flaws(Listing("x", "a" * 95, "https://x.sk/1", "Lamp", 5, "EUR"), Site))
    assert "64" in said and "aaaa" in said


def test_a_folder_we_cannot_write_to_is_named(tmp_path):
    (tmp_path / "file").write_text("", encoding="utf8")
    r = subprocess.run([sys.executable, "-c", "from dealhound.cli import main; main()", "sites"], capture_output=True, text=True,
                       env=os.environ | {"DEALS_HOME": str(tmp_path / "file" / "hunts")})
    assert r.returncode and "DEALS_HOME" in r.stderr and "Traceback" not in r.stderr


@pytest.mark.parametrize("error", [PermissionError(13, "denied", "/x/hunt.yaml"), sqlite3.OperationalError("unable to open database file"),
                                   sqlite3.OperationalError("attempt to write a readonly database")])
def test_a_refused_write_is_one_sentence(lamp, monkeypatch, error):
    def refuse(args):
        raise error
    monkeypatch.setattr(cli, "cmd_sites", refuse)
    monkeypatch.setattr(sys, "argv", ["deals", "sites"])
    with pytest.raises(SystemExit) as e:
        cli.command()
    assert "DEALS_HOME" in str(e.value) and str(lamp.parent.parent) in str(e.value)


def test_a_link_is_added_to_the_hunt(lamp, monkeypatch, capsys):
    lamp.write_text("queries: [lamp]\nbudget_eur: {max: 5}\n", encoding="utf8")
    ad = "https://www.bazos.sk/inzerat/123456789/lampa.php"
    for _ in range(2):
        monkeypatch.setattr(sys, "argv", ["deals", "link", "lamp", ad])
        cli.command()
    assert (lamp.parent / "seed_links.txt").read_text(encoding="utf8") == ad + "\n"
    assert "deals run lamp --details" in capsys.readouterr().out
    monkeypatch.setattr(sys, "argv", ["deals", "link", "lamp", "https://example.com/lamp"])
    with pytest.raises(SystemExit) as e:
        cli.command()
    assert "deals offer" in str(e.value)


def test_one_word_stands_for_a_list_of_one(lamp):
    lamp.write_text("queries: [lamp]\nbudget_eur: {max: 5}\nmarkets: at\nskip: willhaben\nconditions: used\nrequire: bosch\n", encoding="utf8")
    h = hunt.load("lamp")
    assert (h["markets"], h["skip"], h["conditions"], h["require"]) == (["at"], ["willhaben"], ["used"], ["bosch"])


def command(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["deals", *args])
    cli.command()


def test_every_repeated_skip_counts(lamp, monkeypatch):
    command(monkeypatch, "new", "desk", "--query", "x", "--max", "5", "--markets", "at,dk", "--skip", "willhaben", "--skip", "dba,geizhals")
    assert hunt.load("desk")["skip"] == ["willhaben", "dba", "geizhals"]


def test_an_empty_folder_can_become_a_hunt(lamp, monkeypatch):
    command(monkeypatch, "new", "lamp", "--query", "x", "--max", "5", "--markets", "sk")
    assert lamp.exists()


def test_help_and_version_write_nothing(tmp_path):
    for flag in ("--help", "--version"):
        r = subprocess.run([sys.executable, "-c", "from dealhound.cli import main; main()", flag], capture_output=True, text=True, encoding="utf8",
                           env=os.environ | {"DEALS_HOME": str(tmp_path / "none")})
        assert r.returncode == 0 and not (tmp_path / "none").exists()
    assert r.stdout.startswith("deals 0.")


def test_a_deletion_cut_short_can_be_repeated(lamp, monkeypatch):
    lamp.write_text("queries: [lamp]\nbudget_eur: {max: 5}\n", encoding="utf8")
    (lamp.parent / "images").mkdir()
    real = cli.shutil.rmtree

    def fails(path, *a, **kw):
        if path == lamp.parent:
            lamp.unlink()
        raise OSError("busy")
    monkeypatch.setattr(cli.shutil, "rmtree", fails)
    with pytest.raises(OSError):
        cli.cmd_forget(cli.parser().parse_args(["forget", "lamp", "--yes"]))
    monkeypatch.setattr(cli.shutil, "rmtree", real)
    command(monkeypatch, "forget", "lamp", "--yes")
    assert not lamp.parent.exists()


@pytest.mark.skipif(os.name == "nt", reason="no owner and mode on Windows")
def test_a_sites_folder_others_can_write_to_is_not_run(tmp_path):
    from dealhound.providers import load
    folder = tmp_path / "sites"
    folder.mkdir()
    (folder / "x.py").write_text("raise SystemExit('ran')", encoding="utf8")
    folder.chmod(0o777)
    found, problems = load(folder)
    assert not found and "chmod" in problems[0]


def test_hunts_are_listed(lamp, monkeypatch, capsys):
    lamp.write_text("queries: [lamp]\nbudget_eur: {max: 5}\nmarkets: [sk]\n", encoding="utf8")
    command(monkeypatch, "hunts")
    assert capsys.readouterr().out == "lamp: up to 5 €, sk; 0 good, 0 waiting; not run yet\n"


def test_the_report_can_be_printed(lamp, monkeypatch, capsys):
    lamp.write_text("queries: [lamp]\nbudget_eur: {max: 5}\nmarkets: [sk]\n", encoding="utf8")
    command(monkeypatch, "report", "lamp", "--print")
    assert capsys.readouterr().out.startswith("# lamp")
