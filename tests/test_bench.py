"""The ruler itself: what was recorded replays the same, the limit holds, the sums are right. No network."""
import importlib.util
import json
import threading
from pathlib import Path

import httpx
import pytest

from dealhound import http, providers
from dealhound.providers.base import BaseProvider, Listing, Page


class Fake(BaseProvider):
    name, market, currency, hosts, page_size = "fake", "sk", "EUR", ("api.fake.sk",), 50

    def search(self, query, hunt, lo, hi, page, zone=None):
        d = self.http.get("https://api.fake.sk/s", {"q": query, "p": page}).json()
        return Page([Listing("fake", str(i), f"https://fake.sk/{i}", t, market="sk", price=p, state="active", location="Bratislava") for i, t, p in d], len(d))

    def detail(self, x):
        return Listing("fake", x.ad_id, x.url, x.title, market="sk", price=100.0, state="active", description="funguje", location="Bratislava")

    def parse_url(self, url):
        return Listing("fake", url.rsplit("/", 1)[1], url, "") if url.startswith("https://fake.sk/") else None


@pytest.fixture
def bench(tmp_path, monkeypatch):
    monkeypatch.setenv("BENCH_DATA", str(tmp_path / "data"))
    (tmp_path / "data").mkdir()
    (tmp_path / "data/rates.json").write_text('{"EUR": 1.0, "CZK": 24.0, "DKK": 7.46}', encoding="utf8")
    for folder, text in (("categories", "split: tuning\nsites: [fake]\nwindow: [0, 200]\n"), ("hunts", "queries: [lampa]\nbudget_eur: {max: 200}\nmarkets: [sk]\nrequire: [lampa]\nreject: [kabel]\n")):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / "lamp.yaml").write_text(text, encoding="utf8")
    spec = importlib.util.spec_from_file_location("bench", Path(__file__).parents[1] / "bench/bench.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.HERE = tmp_path
    monkeypatch.setitem(providers.REGISTRY, "fake", Fake)
    monkeypatch.setattr(http.Http, "_check", http.Http._check)  # so the recorder's changes end with the test
    ads = [(1, "Lampa A", 100.0), (2, "Lampa B", 100.0), (3, "Kabel k lampe, lampa", 100.0), (4, "Lampa kabel zdarma", 100.0)]

    def get(self, url, params=None, headers=None, ok=(200,)):
        self._check(httpx.Request("GET", url))
        return httpx.Response(200, json=ads, request=httpx.Request("GET", url))

    monkeypatch.setattr(http.Http, "get", get)
    monkeypatch.setattr(http.time, "sleep", lambda s: None)
    return m


def write(bench, name, items):
    (bench.DATA / "lamp" / f"{name}.jsonl").write_text("\n".join(json.dumps(x) for x in items), encoding="utf8")


def hand(*ads):
    return [{"site": "fake", "url": f"https://fake.sk/{i}", "title": "x", "price": p, "currency": "EUR", "place": place} for i, p, place in ads]


def judged(bench, a, b=None, owner=()):
    for who, labels in (("judge_a", a), ("judge_b", b or a), ("owner", owner)):
        write(bench, who, [{"id": f"fake:{i}", "label": v} for i, v in dict(labels).items()])


def test_a_replay_gives_what_the_live_run_gave(bench, capsys):
    bench.hunt("lamp", live=True)
    bench.hunt("lamp", live=False)
    assert "not recorded: 0" in capsys.readouterr().out
    assert {i: r["verdict"] for i, r in bench.stored("lamp").items()} == {"fake:1": "new", "fake:2": "new", "fake:3": "rejected", "fake:4": "rejected"}
    # the rejected ones get their full text too, or a judge could not see that they were right
    assert {x["id"]: x["text"] for x in bench.lines(bench.DATA / "lamp/samples.jsonl")} == {"fake:3": "funguje", "fake:4": "funguje"}


def test_every_way_of_losing_a_right_ad_is_counted(bench):
    bench.hunt("lamp", live=True)
    bench.hunt("lamp", live=False)
    write(bench, "manual", hand((1, 100, "Bratislava"), (2, 90, "Bratislava"), (4, 100, "Nitra"), (9, 50, "Bratislava")))
    judged(bench, {1: "yes", 2: "yes", 3: "no", 4: "yes", 9: "yes"}, {1: "yes", 2: "no", 3: "no", 4: "yes", 9: "yes"}, {2: "yes"})
    r = bench.score("lamp")
    assert (r["by_hand"], r["reached_the_user"]) == (4, 2)
    assert {k: v for k, v in r["lost"].items() if v} == {"never seen": ["fake:9"], "rejected": ["fake:4"]}
    assert r["agreement"] == 0.8
    assert r["right_among_kept"] == [2, 2]
    assert r["right_in_sample_of_rejected"] == [1, 2, 2]  # right, sampled, rejected in all
    assert r["facts"]["price"]["wrong"] and r["facts"]["price"]["checked"] == 3
    assert [x.split()[0] for x in r["facts"]["place"]["wrong"]] == ["fake:4"]
    import sqlite3
    con = sqlite3.connect(bench.DATA / "lamp/replay/lamp/hunt.sqlite")
    con.execute("UPDATE listings SET state='gone' WHERE id='fake:1'")
    con.execute("""UPDATE listings SET verdict='duplicate', reasons='["same offer as fake:1"]' WHERE id='fake:2'""")
    con.commit()
    r = bench.score("lamp")
    assert r["reached_the_user"] == 0 and r["lost"]["gone"] == ["fake:1"] and r["lost"]["joined"] == ["fake:2 = fake:1"]


def test_an_ad_nobody_judged_stops_the_score_and_an_unclear_one_is_shown(bench):
    bench.hunt("lamp", live=True)
    bench.hunt("lamp", live=False)
    write(bench, "manual", hand((1, 100, "Bratislava"), (9, 50, "Bratislava")))
    judged(bench, {1: "yes", 2: "yes", 3: "no", 4: "no"})
    with pytest.raises(SystemExit, match="fake:9"):
        bench.score("lamp")
    judged(bench, {1: "yes", 2: "yes", 3: "no", 4: "no", 9: "unclear"})
    r = bench.score("lamp")
    assert r["unclear"] == {"never seen": ["fake:9"]} and r["by_hand"] == 1
    judged(bench, {1: "yes", 2: "yes", 3: "no", 4: "no", 9: "yes"}, {1: "yes", 2: "yes", 3: "no", 4: "no", 9: "no"})
    with pytest.raises(SystemExit, match="fake:9"):  # the owner has to settle it
        bench.score("lamp")


@pytest.mark.parametrize("a, b, same", [("1050 Wien", "Wien", True), ("Košice", "Kosice", True), ("Aš", "Aš", True), ("Nové Zámky", "Nové Mesto nad Váhom", False),
                                        ("Bad Ischl", "Bad Vöslau", False), ("1050 Wien", "1210 Wien", False), ("940 02 Nové Zámky", "94002 Nové Zámky", True),
                                        ("Bratislava, BL", "Bratislava, Slovakia", True), ("Mistelbach, NÖ", "Mistelbach, Niederösterreich, Austria", True), ("Nitra, NI", "Bratislava, Slovakia", False),
                                        ("Vienna, Austria", "1050 Wien", True), ("Copenhagen, Denmark", "København Ø", True)])
def test_places(bench, a, b, same):
    assert bench.same_place(a, b) is same


def test_two_categories_in_one_process_count_each_request_once(bench):
    for folder in ("categories", "hunts"):
        (bench.HERE / folder / "desk.yaml").write_text((bench.HERE / folder / "lamp.yaml").read_text(encoding="utf8"), encoding="utf8")
    bench.hunt("lamp", live=True)
    first = len(bench.lines(bench.DATA / "ledger.jsonl"))
    pages = len(bench.lines(bench.DATA / "lamp/pages.jsonl"))
    bench.hunt("desk", live=True)
    assert len(bench.lines(bench.DATA / "ledger.jsonl")) == 2 * first
    assert len(bench.lines(bench.DATA / "lamp/pages.jsonl")) == pages


def test_a_request_over_the_limit_is_never_sent(bench, capsys):
    bench.SITE_LIMIT = 0
    bench.hunt("lamp", live=True)
    assert not (bench.DATA / "ledger.jsonl").exists() and "the benchmark's limit" in capsys.readouterr().out


def test_sites_asked_at_the_same_moment_share_the_limit(bench, monkeypatch):
    """Each counted the requests before its pause, so eight sites sent up to seven over the limit."""
    from concurrent.futures import ThreadPoolExecutor
    from types import SimpleNamespace
    bench.LIMIT, together = 3, threading.Barrier(8)
    monkeypatch.setattr(http.Http, "_check", lambda self, request: together.wait(5))
    bench.ORIGINAL.clear()
    bench.recording(http, None)

    def ask(n):
        try:
            http.Http._check(None, SimpleNamespace(url=httpx.URL(f"https://web{n}.sk/")))
            return True
        except http.CapReached:
            return False
    with ThreadPoolExecutor(8) as pool:
        assert sum(pool.map(ask, range(8))) == 3
    assert len(bench.lines(bench.DATA / "ledger.jsonl")) == 3


def test_a_site_can_have_its_own_limit(bench, capsys):
    bench.SITE_LIMIT, bench.SITE_LIMITS = 0, {"fake.sk": 50}
    bench.hunt("lamp", True)
    assert len(bench.lines(bench.DATA / "ledger.jsonl")) > 0


def test_the_rest_reads_only_texts_left_unread(bench, monkeypatch):
    monkeypatch.setattr(bench, "STEPS", (bench.STEPS[0], {"max_details": 1, "max_requests": 9}))
    bench.hunt("lamp", True)
    bench.hunt("lamp", False)
    assert sorted(bench.fate(r) for r in bench.stored("lamp").values()).count("unread") == 1
    before, read = len(bench.lines(bench.DATA / "ledger.jsonl")), []
    monkeypatch.setattr(Fake, "detail", lambda self, x, old=Fake.detail: (read.append(x.ad_id), old(self, x))[1])
    bench.rest("lamp")
    ends = [bench.fate(r) for r in bench.stored("lamp").values()]
    assert len(read) == 1 and "unread" not in ends and ends.count("kept") == 2
    assert len(bench.lines(bench.DATA / "ledger.jsonl")) == before  # no search again
    assert (bench.DATA / "lamp/replay-first/lamp/hunt.sqlite").exists()  # the first measurement stays
    with pytest.raises(SystemExit):
        bench.rest("lamp")
    with pytest.raises(SystemExit):  # a replay knows only the first reading and would erase the second
        bench.hunt("lamp", False)
    write(bench, "manual", hand((1, 100, "Bratislava"), (2, 100, "Bratislava")))
    judged(bench, {1: "yes", 2: "yes", 3: "no", 4: "no"})
    s = bench.score("lamp")
    assert s["reached_the_user"] == 2 and s["first_reading"] == {"reached_the_user": 1, "unread": 1}
    assert len(s["sites_said"]) == 3 and "details only" not in s["sites_said"][0]["fake"]  # what the site said to the search is not lost


def test_a_rest_that_was_cut_short_can_go_on(bench, monkeypatch):
    monkeypatch.setattr(bench, "STEPS", (bench.STEPS[0], {"max_details": 1, "max_requests": 9}))
    bench.hunt("lamp", True)
    bench.hunt("lamp", False)
    first = bench.table(bench.DATA / "lamp/replay/lamp/hunt.sqlite")
    works = Fake.detail

    def stopped(self, x):
        raise http.CapReached("strop")
    monkeypatch.setattr(Fake, "detail", stopped)
    bench.rest("lamp")
    monkeypatch.setattr(Fake, "detail", works)
    bench.rest("lamp")
    assert "unread" not in [bench.fate(r) for r in bench.stored("lamp").values()]
    assert bench.table(bench.DATA / "lamp/replay-first/lamp/hunt.sqlite") == first


def test_a_second_collection_does_not_mix_with_the_first(bench):
    bench.hunt("lamp", live=True)
    with pytest.raises(SystemExit):
        bench.hunt("lamp", live=True)


def test_an_ad_text_with_a_rare_line_break_stays_one_line(bench, tmp_path):
    (tmp_path / "x.jsonl").write_text(json.dumps({"text": "a\u2028b\x85c"}, ensure_ascii=False) + "\n", encoding="utf8")
    assert len(bench.lines(tmp_path / "x.jsonl")) == 1


def collected(bench, *ads, **labels):
    bench.hunt("lamp", live=True)
    bench.hunt("lamp", live=False)
    write(bench, "manual", hand(*ads))
    judged(bench, {1: "yes", 2: "yes", 3: "no", 4: "no"} | {a[0]: "yes" for a in ads})


def change(bench, sql):
    import sqlite3
    con = sqlite3.connect(bench.DATA / "lamp/replay/lamp/hunt.sqlite")
    con.execute(sql)
    con.commit()


def test_an_ad_whose_text_was_not_read_is_not_counted_as_found(bench):
    collected(bench, (1, 100, "Bratislava"), (2, 100, "Bratislava"))
    change(bench, "UPDATE listings SET detail_at=NULL WHERE id='fake:2'")
    r = bench.score("lamp")
    assert r["reached_the_user"] == 1 and r["lost"]["unread"] == ["fake:2"] and r["right_among_kept"] == [1, 1]


def test_an_unread_ad_needs_a_label_only_when_somebody_found_it_by_hand(bench):
    collected(bench, (1, 100, "Bratislava"))
    change(bench, "UPDATE listings SET detail_at=NULL WHERE id IN ('fake:1', 'fake:2')")
    assert "fake:1" in bench.needed("lamp") and "fake:2" not in bench.needed("lamp")
    judged(bench, {1: "yes", 3: "no", 4: "no"})
    r = bench.score("lamp")
    assert r["lost"]["unread"] == ["fake:1"] and r["unread"] == 2


def test_a_copy_of_an_ad_the_user_sees_is_not_lost(bench):
    collected(bench, (1, 100, "Bratislava"), (2, 100, "Bratislava"))
    change(bench, """UPDATE listings SET verdict='duplicate', reasons='["same offer as fake:1"]' WHERE id='fake:2'""")
    r = bench.score("lamp")
    assert r["reached_the_user"] == 2 and r["reached_as_a_copy"] == ["fake:2 = fake:1"] and not r["lost"]["joined"]


def test_the_owner_settles_only_what_the_judges_dispute(bench):
    collected(bench, (1, 100, "Bratislava"))
    write(bench, "owner", [{"id": "fake:1", "label": "no"}])
    assert bench.score("lamp")["by_hand"] == 1                                 # both judges said yes
    write(bench, "judge_b", [])
    with pytest.raises(SystemExit, match="fake:1"):                           # one judge is not a trial
        bench.score("lamp")


def test_disputes_do_not_say_who_said_what(bench):
    collected(bench, (1, 100, "Bratislava"), (2, 100, "Bratislava"))
    judged(bench, {1: "yes", 2: "yes", 3: "no", 4: "no"}, {1: "yes", 2: "no", 3: "no", 4: "no"})
    bench.disputes("lamp")
    [x] = bench.lines(bench.DATA / "lamp/disputes.jsonl")
    assert x["id"] == "fake:2" and not {"label", "judge_a", "judge_b", "verdict"} & set(x)


def test_judges_see_the_condition_and_the_whole_text(bench):
    bench.hunt("lamp", live=True)
    bench.hunt("lamp", live=False)
    change(bench, "UPDATE listings SET condition='used', guessed=0, broken=1, description=" + "'" + "a" * 7000 + "' WHERE id='fake:1'")
    bench.tolabel("lamp")
    x = next(x for x in bench.lines(bench.DATA / "lamp/tolabel.jsonl") if x["id"] == "fake:1")
    assert x["condition"] == "used" and x["marked_broken"] and len(x["text"]) == 7000


def test_a_rejection_that_was_repaired_no_longer_counts(bench):
    collected(bench, (1, 100, "Bratislava"))
    change(bench, "UPDATE listings SET verdict='new', detail_at='2026-12-26' WHERE id='fake:4'")
    assert bench.score("lamp")["right_in_sample_of_rejected"][:2] == [0, 1]


def test_a_replay_that_asks_for_something_new_does_not_count(bench):
    bench.hunt("lamp", live=True)
    bench.hunt("lamp", live=False)
    f = bench.DATA / "lamp/pages.jsonl"
    f.write_text("\n".join(json.dumps(x) for x in bench.lines(f)[:-3]), encoding="utf8")
    with pytest.raises(SystemExit, match="not recorded"):
        bench.hunt("lamp", live=False)
    assert not (bench.DATA / "lamp/replay/lamp/hunt.sqlite").exists()


def test_an_ad_that_cannot_be_opened_is_replaced_by_another(bench, monkeypatch):
    ads = [Listing("fake", str(i), f"https://fake.sk/{i}", f"Lampa kabel {i}", market="sk", price=100.0, state="active") for i in range(6)]
    monkeypatch.setattr(Fake, "search", lambda self, *a, **k: Page(ads if a[4] == 0 else [], len(ads)))
    good, tried = Fake.detail, []

    def detail(self, x):
        tried.append(x.ad_id)
        if len(tried) == 1:
            raise http.Gone("x")
        return good(self, x)
    monkeypatch.setattr(Fake, "detail", detail)
    bench.hunt("lamp", live=True)
    assert len(tried) == 4 and len(bench.lines(bench.DATA / "lamp/samples.jsonl")) == 3


def test_a_trial_counts_its_requests_and_leaves_the_collection_alone(bench):
    bench.hunt("lamp", live=True, trial=True)
    assert len(bench.lines(bench.DATA / "ledger.jsonl")) == 1 and not (bench.DATA / "lamp/pages.jsonl").exists()
    bench.hunt("lamp", live=True)


def test_the_person_gets_the_same_price_limits(bench):
    assert bench.limits("lamp") == {"EUR": [0, 200], "CZK": [0, 4800], "DKK": [0, 1492]}


def test_a_site_without_ads_found_by_hand_says_so(bench):
    collected(bench)
    assert bench.score("lamp")["nothing_found_by_hand_on"] == ["fake"]


@pytest.mark.parametrize("k, n, top", [(0, 59, 0.0495), (0, 20, 0.1391), (3, 60, 0.1239), (5, 5, 1)])
def test_limits_of_a_small_sample(bench, k, n, top):
    assert bench.at_most(k, n) == pytest.approx(top, abs=0.0005)


def test_an_empty_price_and_a_street_number(bench):
    collected(bench, (1, "", "Bratislava"))
    assert bench.score("lamp")["facts"]["price"]["checked"] == 1
    assert bench.same_place("Hlavná 1234, Nitra", "Hlavná 5678, Nitra") is True


def test_agreement_is_counted_on_the_ads_that_are_scored(bench):
    collected(bench, (1, 100, "Bratislava"))
    for who, v in (("judge_a", "yes"), ("judge_b", "no")):
        write(bench, who, [*bench.lines(bench.DATA / f"lamp/{who}.jsonl"), {"id": "fake:77", "label": v}])
    assert bench.score("lamp")["agreement"] == 1


def test_a_category_can_ask_for_more_texts(bench):
    path = bench.HERE / "categories/lamp.yaml"
    path.write_text(path.read_text(encoding="utf8") + "details: 40\n", encoding="utf8")
    bench.hunt("lamp", live=True)
    s = (bench.DATA / "live/lamp/hunt.yaml").read_text(encoding="utf8")
    assert "max_details: 40" in s and "max_requests: 50" in s
