"""The ruler for duplicates: pairs are drawn from every degree of likeness and judged by the program's own path. No network."""
import importlib.util
import json
import sqlite3
from pathlib import Path

import pytest

from dealhound import db

TEXT = "Predám práčku Bosch, kúpená v roku 2023, najazdených 410 cyklov. Plne funkčná, bez škrabancov, doklad o kúpe mám. Osobný odber."


@pytest.fixture
def pairs(tmp_path, monkeypatch):
    monkeypatch.setenv("BENCH_DATA", str(tmp_path / "data"))
    spec = importlib.util.spec_from_file_location("pairs", Path(__file__).parents[1] / "bench/pairs.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    con = db.connect(tmp_path / "hunt.sqlite")
    for id, title, text, price, verdict in (("a:1", "Práčka Bosch 6", TEXT, 300, "rejected"), ("b:2", "Práčka Bosch 6", TEXT, 300, "new"), ("b:3", "Bosch pracka seria", TEXT.replace("Plne funkčná", "Ide výborne"), 270, "new"),
                                            ("b:4", "Sušička Beko", "Sušička na predaj, " * 8, 310, "new"), ("b:5", "Práčka Bosch 6", TEXT, 900, "new")):
        con.execute("INSERT INTO listings(id,platform,ad_id,title,description,price,currency,price_eur,channel,state,condition,verdict,verdict_by,seller_key,location,detail_at,first_seen,flags,reasons,seed,market) "
                    "VALUES(?,?,?,?,?,?,'EUR',?,'private','active','used',?,'filter','','','2026-12-25','2026-12-25','[]','[]',0,'sk')", (id, id[0], id[2:], title, text, price, price, verdict))
    con.commit()
    m.OUT = tmp_path / "pairs"
    m.make(tmp_path / "hunt.sqlite", "t")
    return m, tmp_path


def test_pairs_come_from_all_bands_within_the_price_and_the_source_stays_as_it_was(pairs):
    m, tmp = pairs
    got = {tuple(x["id"].split(" + ")) for x in m.lines(m.OUT / "t/pairs.jsonl")}
    assert got == {("a:1", "b:2"), ("a:1", "b:3"), ("a:1", "b:4"), ("b:2", "b:3"), ("b:2", "b:4"), ("b:3", "b:4")}  # b:5 costs three times as much
    assert all("ratio" not in x for x in m.lines(m.OUT / "t/pairs.jsonl"))
    assert sqlite3.connect(tmp / "hunt.sqlite").execute("SELECT verdict FROM listings WHERE id='a:1'").fetchone()[0] == "rejected"


def test_the_score_goes_through_the_programs_own_path(pairs):
    m, _ = pairs
    truth = {"a:1 + b:2": "same", "a:1 + b:3": "same", "b:2 + b:3": "same", "a:1 + b:4": "different", "b:2 + b:4": "different", "b:3 + b:4": "different"}
    for who in ("judge_a", "judge_b"):
        (m.OUT / f"t/{who}.jsonl").write_text("\n".join(json.dumps({"id": i, "label": v}) for i, v in truth.items()), encoding="utf8")
    r = m.score("t", "text")
    assert r["same"] == {"same": 1, "maybe": 2, "different": 0} and r["different"] == {"same": 0, "maybe": 0, "different": 3}
    (m.OUT / "t/judge_b.jsonl").write_text("", encoding="utf8")
    with pytest.raises(SystemExit):
        m.score("t", "text")


def test_the_pool_adds_what_any_method_or_the_place_points_at_and_keeps_the_rest(pairs):
    m, _ = pairs
    con = sqlite3.connect(m.OUT / "t/ads.sqlite")
    con.execute("UPDATE listings SET location='Nitra'")
    con.execute("UPDATE listings SET price_eur=301 WHERE id='b:4'")
    con.commit()
    (m.OUT / "t/pairs.jsonl").write_text("", encoding="utf8")  # as if chance had drawn none of them
    m.pool("t", methods=("text",))
    got = {x["id"] for x in m.lines(m.OUT / "t/pairs.jsonl")}
    assert got == {"a:1 + b:2", "a:1 + b:3", "b:2 + b:4", "a:1 + b:4"}  # joined, asked about, and the same town with the same price
    m.pool("t", methods=("text",))
    assert len(m.lines(m.OUT / "t/pairs.jsonl")) == 4


def test_altered_copies_know_their_answer(pairs):
    m, tmp = pairs
    r = m.altered("t")
    assert r["the same text"]["should be"] == "same" and r["the same text"]["same"] == r["the same text"]["pairs"] > 0
    assert r["another number in the title"]["should be"] == "different" and r["another number in the title"]["same"] == 0
    assert {x["should be"] for x in r.values()} == {"same", "different"}


def test_a_warning_about_photos_is_no_question_about_copies(pairs, monkeypatch):
    m, _ = pairs
    monkeypatch.setattr(m.cli, "refilter", lambda con, h: con.execute("""UPDATE listings SET flags='["same photos at another seller: b:2"]' WHERE id='a:1'"""))
    assert m.decided("t", "text") == ({}, set())


def test_joined_twins_are_named_and_copies_found_without_the_methods_are_counted_apart(pairs):
    m, _ = pairs
    truth = {"a:1 + b:2": "twin", "a:1 + b:3": "same", "b:2 + b:3": "same", "a:1 + b:4": "different", "b:2 + b:4": "different", "b:3 + b:4": "different"}
    for who in ("judge_a", "judge_b"):
        (m.OUT / f"t/{who}.jsonl").write_text("\n".join(json.dumps({"id": i, "label": v}) for i, v in truth.items()), encoding="utf8")
    bands = json.loads((m.OUT / "t/bands.json").read_text(encoding="utf8"))
    del bands["drawn"]["b:2 + b:3"]
    (m.OUT / "t/bands.json").write_text(json.dumps(bands), encoding="utf8")
    r = m.score("t")
    assert any("twin" in x for x in r["wrong"]) and r["kappa"] == 1
    assert r["copies_found_without_the_methods"] == {"recognised": 1, "of": 1}


def test_judges_learn_whether_the_seller_is_the_same(pairs):
    m, _ = pairs
    assert all(x["same_seller"] is None for x in m.lines(m.OUT / "t/pairs.jsonl"))  # nobody knows these sellers


def test_a_colour_inside_another_word_stays(pairs):
    m, _ = pairs
    assert m.recolour("Masívny stôl, sortiment") is None and m.recolour("Čierna práčka") == "modra práčka"
