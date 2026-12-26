"""What a stranger's first run depends on: where data lives, how it is deleted, which sites are asked. No network."""
import importlib.metadata
import json
import re
from pathlib import Path

import pytest

from dealhound import cli, db, report
from dealhound.hunt import checklist

ROOT = Path(__file__).parents[1]


def do(*argv):
    args = cli.parser().parse_args(argv)
    return args.fn(args)


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("DEALS_HOME", str(tmp_path / "data"))
    return tmp_path / "data"


def test_data_live_in_the_users_home_unless_an_older_checkout_already_has_hunts(tmp_path, monkeypatch):
    monkeypatch.delenv("DEALS_HOME", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "me"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "me"))
    monkeypatch.setattr(db, "ROOT", tmp_path / "code")
    assert db.home() == tmp_path / "me" / ".dealhound"
    (tmp_path / "code" / "hunts" / "bike").mkdir(parents=True)
    assert db.home() == tmp_path / "me" / ".dealhound"
    (tmp_path / "code" / "hunts" / "bike" / "hunt.yaml").touch()
    assert db.home() == tmp_path / "code" / "hunts"


def test_checklists_are_part_of_the_package():
    from pathlib import Path

    import dealhound
    assert (Path(dealhound.__file__).parent / "checklists" / "generic.md").exists() and checklist("generic")[1]


def test_a_new_hunt_must_name_its_countries_and_home_is_the_first_one(home, capsys):
    with pytest.raises(SystemExit):
        do("new", "a", "--query", "x", "--max", "9")
    assert "--markets" in capsys.readouterr().err
    do("new", "a", "--query", "x", "--max", "9", "--markets", "cz,at")
    assert cli.load("a")["home"] == "cz"


def test_a_skipped_site_is_never_asked_nor_reported_as_missing(home):
    do("new", "a", "--query", "x", "--max", "9", "--markets", "at,de", "--skip", "willhaben")
    h = cli.load("a")
    names = cli.sites_of(h, h["markets"])
    assert "willhaben" not in names and "kleinanzeigen" in names
    con = db.connect(home / "a" / "hunt.sqlite")
    path = report.write(con, h, "a", home / "a")
    text = "".join(p.read_text(encoding="utf8") for p in (home / "a" / "reports").glob("*.md"))
    assert path and "willhaben: skipped" in text.replace("**", "") and "willhaben" not in text.split("Incomplete:")[1].split("not read")[0]
    with pytest.raises(ValueError, match="skip"):
        do("new", "b", "--query", "x", "--max", "9", "--markets", "at", "--skip", "wilhaben")


def test_forget_shows_first_and_deletes_only_with_yes(home, capsys):
    for slug in ("a", "b"):
        do("new", slug, "--query", "x", "--max", "9", "--markets", "sk")
    do("forget", "a")
    assert (home / "a" / "hunt.yaml").exists() and "--yes" in capsys.readouterr().out
    do("forget", "a", "--yes")
    assert not (home / "a").exists() and (home / "b" / "hunt.yaml").exists()
    for bad in ("a", "sites", "..", "a/../b"):
        with pytest.raises(ValueError):
            do("forget", bad, "--yes")


def test_forget_does_not_follow_a_link(home, tmp_path):
    (tmp_path / "other").mkdir()
    (tmp_path / "other" / "hunt.yaml").touch()
    home.mkdir()
    (home / "a").symlink_to(tmp_path / "other")
    with pytest.raises(ValueError):
        do("forget", "a", "--yes")
    assert (tmp_path / "other" / "hunt.yaml").exists()


def test_checklists_are_listed_and_printed(capsys):
    do("checklist")
    names = capsys.readouterr().out.split()
    assert "generic" in names and "apple_iphone" in names
    for name in names:  # every one loads as part of a hunt and is written in English
        from dealhound.hunt import validate
        validate({"queries": ["x"], "budget_eur": {"max": 9}, "checklist": name})
        do("checklist", name)
        text = capsys.readouterr().out
        assert "**Photos" in text and not set("ľščťžýáíéúäňôďŕ") & set(text.lower())
    with pytest.raises(ValueError):
        do("checklist", "../../secret")


def test_a_cut_list_says_how_much_is_left_and_who_is_a_dealer(home, capsys):
    do("new", "a", "--query", "x", "--max", "900", "--markets", "sk")
    con = db.connect(home / "a" / "hunt.sqlite")
    for i in range(3):
        con.execute("INSERT INTO listings(id,platform,ad_id,url,title,market,channel,price,currency,price_eur,condition,state,description,first_seen,last_seen) "
                    "VALUES(?,'bazos_sk',?,'https://x.bazos.sk/1','bike','sk',?,100,'EUR',100,'used','active','','2026-01-01','2026-01-01')", (f"bazos_sk:{i}", str(i), "dealer" if i else "private"))
    con.commit()
    do("list", "a", "--limit", "2")
    out = capsys.readouterr().out
    assert "1 more, --limit shows them" in out
    do("list", "a")
    out = capsys.readouterr().out
    assert "more, --limit" not in out and out.count("[dealer]") == 2


def test_every_package_says_the_same():
    """A plugin is updated by its version, so one forgotten file would leave some users with the old skill."""
    pytest.importorskip("mcp")
    from dealhound import mcp
    version = importlib.metadata.version("dealhound")
    read = lambda name: json.loads((ROOT / name).read_text(encoding="utf8"))
    plugin, bundle = read(".claude-plugin/plugin.json"), read("packaging/manifest.json")
    others = [read(".antigravity-plugin/plugin.json"), bundle, read(".claude-plugin/marketplace.json")["plugins"][0] | {"version": version}]
    assert plugin["version"] == version
    assert all((x["name"], x["version"], x["description"]) == (plugin["name"], plugin["version"], plugin["description"]) for x in others)
    assert {t["name"] for t in bundle["tools"]} == {t.__name__ for t in mcp.TOOLS}


def test_links_between_the_documents_lead_somewhere():
    pages = [*ROOT.glob("*.md"), *ROOT.glob("docs/*.md"), *ROOT.glob("skills/*/*.md"), ROOT / "bench/README.md"]
    broken = [(p.name, to) for p in pages for to in re.findall(r"\]\(([^)#\s]+)", p.read_text(encoding="utf8"))
              if "://" not in to and not (p.parent / to).exists()]
    texts = "".join(p.read_text(encoding="utf8") for p in [*pages, ROOT / "docs/index.html", ROOT / "docs/llms.txt"])
    raw = re.findall(r"natanaelfejes/dealhound/(?:blob/)?main/([\w./-]+\w)", texts)
    assert raw and not broken and not [x for x in raw if not (ROOT / x).exists()]
