"""Hunts made before the output was English. No network."""
import json
import re
from pathlib import Path

import pytest

from dealhound import db, filters, report, value

ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.parametrize("old, partial", [
    ("85 výsledkov, ok", False),
    ("85 výsledkov, „vec“: limit 6 strán dosiahnutý, ďalšie výsledky nevidno", True),
    ("85 výsledkov, 3 detailov ostáva na ďalší beh", True),
    ("85 výsledkov, STROP: strop 300 požiadaviek na beh", True),
    ("BLOK: HTTP 403 www.a.sk", True),
    ("CHYBA: ValueError: x", True),
    ("preskočené (HTTP 403)", True),
    ("85 výsledkov, 2 detailov opakovane zlyhali, skúsia sa neskôr", True)])
def test_a_site_not_read_to_the_end_stays_so_in_an_older_hunt(tmp_path, old, partial):
    f = tmp_path / "hunt.sqlite"
    con = db.connect(f)
    con.execute("INSERT INTO runs(started,finished,scope,status) VALUES('a','b','{}',?)", (json.dumps({"bazos_sk": old}, ensure_ascii=False),))
    con.execute("PRAGMA user_version=1")
    con.commit()
    new = json.loads(db.connect(f).execute("SELECT status FROM runs").fetchone()[0])["bazos_sk"]
    assert any(w in new for w in report.PARTIAL) == partial
    if "ostáva" in old:
        assert re.search(rf"3 {report.UNREAD}", new)


def test_a_claim_read_from_an_ad_is_no_verified_warranty_in_an_older_hunt(tmp_path):
    f = tmp_path / "hunt.sqlite"
    con = db.connect(f)
    con.execute("INSERT INTO listings(id,warranty_months,warranty_source,verdict_by) VALUES('a:1',24,'text inzerátu','agent'),('a:2',12,'MP.cz','agent')")
    con.execute("PRAGMA user_version=1")
    con.commit()
    assert [r[0] for r in db.connect(f).execute("SELECT warranty_source FROM listings ORDER BY id")] == [filters.FROM_TEXT, "MP.cz"]


def test_the_note_of_a_run_that_read_only_details_is_known_in_an_older_hunt(tmp_path):
    f = tmp_path / "hunt.sqlite"
    con = db.connect(f)
    con.execute("INSERT INTO runs(started,finished,scope,status) VALUES('a','b','{}',?)", (json.dumps({"dba": "iba detaily, ok"}),))
    con.execute("PRAGMA user_version=1")
    con.commit()
    assert json.loads(db.connect(f).execute("SELECT status FROM runs").fetchone()[0])["dba"].startswith(report.DETAILS_ONLY)


def test_a_deleted_ad_keeps_its_meaning_in_an_older_hunt(tmp_path):
    """Nobody filters a deleted ad again, so its stored words must be moved once."""
    f = tmp_path / "hunt.sqlite"
    con = db.connect(f)
    con.execute("INSERT INTO listings(id,state,verdict,verdict_by,reasons,flags,title) VALUES('a:1','gone','rejected','filter',?,?,'nad budgetom')", (
        json.dumps(["mimo zóny, 5 km za okrajom (Žilina) bez zásielky"], ensure_ascii=False), json.dumps(["nad budgetom o 49 €", "možno ten istý inzerát ako b:2", "spýtaj sa: nad budgetom"], ensure_ascii=False)))
    con.execute("PRAGMA user_version=1")
    con.commit()
    r = db.connect(f).execute("SELECT * FROM listings").fetchone()
    assert json.loads(r["reasons"])[0].startswith("outside your zones, 5 km") and r["title"] == "nad budgetom"
    assert value.doubts(dict(r)) == ["ask about: nad budgetom"]
