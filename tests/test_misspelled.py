"""Sellers misspell names and write them with other accents. No network."""
import json

import pytest
from test_deals import hunt, row, world  # noqa: F401 (world is a fixture)

from dealhound import cli, filters

LENS = {"queries": ["canon rf 50", "tamron 17 28"], "require": [r"canon|tamron\W*17"]}


@pytest.mark.parametrize("title, meant", [("Cannon RF 50 mm", "canon"), ("Objektív Cnaon RF 50", "canon"), ("Tamrom 17-28 f2.8", "tamron")])
def test_a_misspelled_name_is_kept_and_told(title, meant):
    bad, flags = filters.check(row(title=title), hunt(**LENS))
    assert not bad and any("misspelled" in f and meant in f for f in flags)


@pytest.mark.parametrize("title", [
    "Nikon Z 50 mm",
    "Tamrom 28-75 f2.8",       # the corrected name is still another lens
    "Can RF 50",               # too short to guess from
])
def test_another_item_is_still_rejected(title):
    bad, _ = filters.check(row(title=title), hunt(**LENS))
    assert any(b.startswith("title lacks") for b in bad)


def test_numbers_are_never_corrected():
    bad, _ = filters.check(row(title="Makita DHP485"), hunt(queries=["dhp486"], require=["dhp486"]))
    assert bad


def test_a_rejected_word_still_rejects_a_misspelled_ad():
    bad, _ = filters.check(row(title="Cannon RF 50 nefunkčný kryt"), hunt(**LENS, reject=["kryt"]))
    assert bad


def test_words_come_from_every_country():
    h = hunt(queries={"sk": ["canon rf"], "cz": ["tamron 17"]}, require=["canon|tamron"])
    assert not filters.check(row(title="Tamrn 17-28"), h)[0]


def test_another_spelling_in_the_titles_is_offered_as_a_query():
    h = hunt(queries=["fenix 7", "vivoactive"])
    assert cli.spellings(["Garmin fēnix 7X", "Fēnix 7 Pro", "Fenix 7", "FÉNIX 7"], h) == ["fēnix 7", "fénix 7"]
    assert not cli.spellings(["Garmin fēnix 7X"], hunt(queries=["fenix 7", "fēnix 7"]))
    assert not cli.spellings(["Garmin Fenix 7X"], h)
    assert cli.spellings(["Garmin fēnix 7X"], hunt(queries=["Fenix 7"])) == ["fēnix 7"]
    assert cli.spellings(["Kávovár Bosch"], hunt(queries=["kávovar bosch"])) == ["kávovár bosch"]


def test_the_run_tells_the_other_spelling(world, capsys):
    p, run, con, d = world
    f = d / "hunt.yaml"
    f.write_text(json.dumps(json.loads(f.read_text(encoding="utf8")) | {"queries": ["iphone 16"]}), encoding="utf8")
    run()
    assert "Sellers also write" not in capsys.readouterr().out
    p.ads["9"] = ("iPhōne 16 Pro 256GB", 690, "EUR")
    run()
    assert "Sellers also write “iphōne 16”" in capsys.readouterr().out
