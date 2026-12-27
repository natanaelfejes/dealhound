"""How much of a site one run saw, and how it narrows the search. No network."""
import json
import sqlite3
from argparse import Namespace

import httpx
import pytest
from test_deals import FIX, RATES, Fake, hunt, served, world  # noqa: F401 (world is a fixture)

from dealhound import cli, db, http, report
from dealhound.providers.bazos import Bazos
from dealhound.providers.dba import Dba
from dealhound.providers.kleinanzeigen import Kleinanzeigen
from dealhound.providers.willhaben import Willhaben
from dealhound.providers.base import Listing, Page


class Site(Fake):
    """A site that reports its total, honours the price band and may hold ads its filter misses."""
    page_size = 10

    def __init__(self, prices, untagged=(), total=True):
        super().__init__({str(i): ("iPhone 16 Pro 256GB", p, "EUR") for i, p in enumerate(prices)})
        self.untagged, self.total, self.asked, self.left = set(map(str, untagged)), total, [], None

    def search(self, query, hunt, lo, hi, page, zone=None):
        narrow = bool(hunt["portal_filters"].get(self.name))
        self.asked.append((int(lo), int(hi), page, narrow))
        if self.left is not None:
            self.left -= 1
            if self.left < 0:
                raise http.CapReached("strop")
        found = [i for i, (_, p, _) in self.ads.items() if int(lo) <= p <= int(hi) and not (narrow and i in self.untagged)]
        part = found[page * self.page_size:(page + 1) * self.page_size]
        return Page([self.make(i, full=False) for i in part], total=len(found) if self.total else None)


def search(site, lo=400, hi=800, **kw):
    """(ids found, coverage rows) of one search."""
    events = list(cli.search_job(site, hunt(**kw), lo, hi))
    return {x.ad_id for k, v in events if k == "found" for x in v}, [v for k, v in events if k == "cover"]


# --- request cap and settings ------------------------------------------------

@pytest.mark.parametrize("bad", [
    {"max_requests": 0}, {"max_requests": True}, {"price_split": "yes"},
    {"portal_filters": {"bazos_sk": {"x": 1}}}, {"portal_filters": {"willhaben": {"PRICE_TO": 9}}},
    {"portal_filters": {"willhaben": {"keyword": "x"}}}, {"portal_filters": {"willhaben": {"rows": 9}}},
    {"portal_filters": {"dba": {"q": "x"}}}, {"portal_filters": {"dba": {"mobile_model": "7&price_to=1"}}},
    {"portal_filters": {"dba": {"a b": 1}}}, {"portal_filters": {"dba": {"mobile_model": {"x": 1}}}},
    {"portal_filters": {"kleinanzeigen": {"preis": "1:2"}}},
    {"portal_filters": {"kleinanzeigen": {"category": "../x/c1"}}},
    {"portal_filters": {"kleinanzeigen": {"category": "handy/c173", "attributes": ["a.b:c/preis:1:2"]}}},
    {"portal_filters": {"kleinanzeigen": {"attributes": ["handy_telekom.storage_s:256gb"]}}},
    {"portal_filters": ["willhaben"]}])
def test_unsafe_settings_are_refused(bad):
    with pytest.raises(ValueError):
        hunt(**bad)


def asked(cls, fixture, filters, **kw):
    """The address a provider asks for."""
    urls = []
    def answer(req):
        urls.append(req.url)
        return httpx.Response(200, content=(FIX / fixture).read_bytes())
    p = cls()
    p.http = http.Http(p.hosts, (0, 0), transport=httpx.MockTransport(answer))
    p.search("iPhone 16 Pro", hunt(portal_filters={p.name: filters} if filters else {}), 400, 800, 1)
    return urls[0]


def test_filters_reach_the_address_beside_query_price_and_page():
    q = asked(Willhaben, "willhaben_search.html", {"ATTRIBUTE_TREE": 2691, "treeAttributes": [7216, 22], "paylivery": True}).params
    assert q["ATTRIBUTE_TREE"] == "2691" and q.get_list("treeAttributes") == ["7216", "22"] and q["paylivery"] == "true"
    assert (q["keyword"], q["PRICE_FROM"], q["PRICE_TO"], q["page"], q["rows"]) == ("iPhone 16 Pro", "400", "800", "2", "200")
    q = asked(Dba, "dba_search.html", {"mobile_model": 7}).params
    assert (q["mobile_model"], q["q"], q["price_from"], q["price_to"], q["page"]) == ("7", "iPhone 16 Pro", "400", "800", "2")
    u = asked(Kleinanzeigen, "kleinanzeigen_search.html", {"category": "handy-telekom/c173", "attributes": ["handy_telekom.storage_s:256gb"]})
    assert u.path == "/s-handy-telekom/anzeige:angebote/preis:400:800/seite:2/iphone-16-pro/k0c173+handy_telekom.storage_s:256gb"
    assert asked(Kleinanzeigen, "kleinanzeigen_search.html", None).path == "/s-anzeige:angebote/preis:400:800/seite:2/iphone-16-pro/k0"


def test_portals_state_their_total():
    wh = (FIX / "willhaben_search.html").read_text(encoding="utf8").replace('"searchResult": {', '"searchResult": {"rowsFound": 1244, ', 1)
    ka = '<html><span>1 - 25 von 6.443 Ergebnissen</span>' + (FIX / "kleinanzeigen_search.html").read_text(encoding="utf8")[6:]
    for cls, html, total in ((Willhaben, wh, 1244), (Kleinanzeigen, ka, 6443), (Kleinanzeigen, ka.replace("6.443", "x"), None)):
        p = cls()
        p.http = http.Http(p.hosts, (0, 0), transport=httpx.MockTransport(lambda r: httpx.Response(200, text=html)))
        assert p.search("x", hunt(), 0, 1, 0).total == total
    page = served(Dba, dba="dba_search.html").search("x", hunt(), 0, 1, 0)
    assert len(page) == 3 and len(page.ids) == 4                             # a wanted ad is seen, but not offered


def test_an_ad_cannot_fake_the_total():
    html = (FIX / "kleinanzeigen_search.html").read_text(encoding="utf8").replace("iPhone 16 Pro vzorka 0", "1 - 25 von 26")
    p = Kleinanzeigen()
    p.http = http.Http(p.hosts, (0, 0), transport=httpx.MockTransport(lambda r: httpx.Response(200, text=html)))
    assert p.search("x", hunt(), 0, 1, 0).total is None


def test_bazos_asks_for_a_hundred():
    urls = []
    p = Bazos("sk")
    p.http = http.Http(p.hosts, (0, 0), transport=httpx.MockTransport(lambda r: urls.append(r.url) or httpx.Response(200, text="[]")))
    p.search("x", hunt(), 0, 1, 2)
    assert (urls[0].params["limit"], urls[0].params["offset"]) == ("100", "200")


# --- reading depth and price split -------------------------------------------

def test_reading_stops_at_the_total():
    s = Site([500] * 20)
    ids, [c] = search(s)
    assert len(ids) == 20 and [a[2] for a in s.asked] == [0, 1]
    assert (c["seen"], c["total"], c["complete"]) == (20, 20, True)


def test_page_limit_leaves_the_rest_unseen():
    _, [c] = search(Site([500] * 45), max_pages=2)
    assert (c["seen"], c["total"], c["complete"]) == (20, 45, False)


def test_split_finds_everything_the_page_limit_hid():
    s = Site(range(400, 800, 4))
    ids, [c] = search(s, max_pages=3, price_split=True)
    assert len(ids) == 100 and (c["seen"], c["total"], c["complete"]) == (100, 100, True)
    bands = sorted((b["lo"], b["hi"]) for b in c["bands"])
    assert bands[0][0] == 400 and bands[-1][1] == 800 and all(a[1] + 1 == b[0] for a, b in zip(bands, bands[1:]))  # a round price is not read twice


def test_split_is_off_by_default_and_needs_a_total():
    assert len(search(Site(range(400, 800, 4)), max_pages=3)[0]) == 30
    s = Site(range(400, 800, 4), total=False)
    _, [c] = search(s, max_pages=3, price_split=True)
    assert {a[:2] for a in s.asked} == {(400, 800)} and c["total"] is None and not c["complete"]


def test_split_has_a_floor_and_a_limit():
    s = Site([600] * 100)                                                     # one price cannot be split
    _, [c] = search(s, max_pages=1, price_split=True)
    assert len(c["bands"]) <= 8 and min(b["hi"] - b["lo"] for b in c["bands"]) >= 10 and not c["complete"]
    assert len(s.asked) <= 15
    s = Site(range(400, 800))
    assert len(search(s, max_pages=1, price_split=True)[1][0]["bands"]) == 8


def test_used_up_cap_is_reported_as_unseen():
    s = Site(range(400, 800, 4))
    s.left, events = 3, []
    with pytest.raises(http.CapReached):
        for e in cli.search_job(s, hunt(max_pages=3, price_split=True), 400, 800):
            events.append(e)
    [c] = [v for k, v in events if k == "cover"]
    assert c["total"] == 100 and 0 < c["seen"] < 100 and not c["complete"]


def test_unknown_total_with_a_short_last_page_is_a_whole_list():
    _, [c] = search(Site([500] * 23, total=False))
    assert (c["seen"], c["total"], c["complete"]) == (23, None, True)


# --- control query -----------------------------------------------------------

FILTER = {"willhaben": {"treeAttributes": 7216}}


def site_run(tmp_path, monkeypatch, site, **kw):
    monkeypatch.setenv("DEALS_HOME", str(tmp_path))
    d = tmp_path / "h"
    d.mkdir(exist_ok=True)
    site.name, site.market = "willhaben", "at"
    (d / "hunt.yaml").write_text(json.dumps({"queries": ["q"], "markets": ["at"], "budget_eur": {"min": 400, "max": 800},
                                             "require": ["16 pro"]} | kw), encoding="utf8")
    cli.cmd_run(Namespace(slug="h"), {"willhaben": site}, RATES)
    return db.connect(d / "hunt.sqlite"), d


def test_control_query_counts_what_the_filter_missed(tmp_path, monkeypatch, capsys):
    s = Site([500] * 8, untagged=(2, 5))
    con, d = site_run(tmp_path, monkeypatch, s, portal_filters=FILTER)
    assert sorted({a[3] for a in s.asked}) == [False, True]
    assert con.execute("SELECT COUNT(*) FROM listings").fetchone()[0] == 8   # the missed ones are saved too
    for text in (capsys.readouterr().out, report.write(con, cli.load("h"), "h", d)[0].read_text(encoding="utf8")):
        assert "6 of 6" in text and "left out 2" in text
        assert "Incomplete" not in text                                  # one control page is never meant to be complete


def test_many_searches_on_one_line_still_say_what_the_filter_missed(tmp_path, monkeypatch, capsys):
    site_run(tmp_path, monkeypatch, Site([500] * 8, untagged=(2, 5)), portal_filters=FILTER, queries=["a", "b"])
    out = capsys.readouterr().out
    assert "4 searches" in out and "it left out 4" in out and ": 6 of 6" in out  # 6 with the filter, 8 on the page without


def test_no_filter_no_control_query():
    s = Site([500] * 8)
    assert len(search(s)[1]) == 1 and len(s.asked) == 1


def test_seen_of_total_is_shown_and_an_unknown_total_is_not_invented(tmp_path, monkeypatch, capsys):
    con, d = site_run(tmp_path, monkeypatch, Site([500] * 45), max_pages=2)
    out, md = capsys.readouterr().out, report.write(con, cli.load("h"), "h", d)[0].read_text(encoding="utf8")
    assert "20 of 45" in out and "20 of 45" in md and "Incomplete" in md
    con, d = site_run(tmp_path, monkeypatch, Site([500] * 23, total=False))
    out = capsys.readouterr().out
    assert "23, the whole" in out and "Incomplete" not in report.write(con, cli.load("h"), "h", d)[0].read_text(encoding="utf8")
    site_run(tmp_path, monkeypatch, Site([500] * 45, total=False), max_pages=2)
    assert "20, end of the list not reached" in capsys.readouterr().out


def test_a_total_far_above_what_was_read_is_incomplete(tmp_path, monkeypatch):
    s = Site([500] * 20)
    good = s.search
    def short(*a, **k):
        page = good(*a, **k)
        return Page(page, total=60) if a[4] < 2 else Page([], total=60)       # the site stops handing out pages
    s.search = short
    con, d = site_run(tmp_path, monkeypatch, s)
    assert "Incomplete" in report.write(con, cli.load("h"), "h", d)[0].read_text(encoding="utf8")


def test_blocked_first_page_replaces_older_numbers(tmp_path, monkeypatch):
    s = Site([500] * 5)
    con, d = site_run(tmp_path, monkeypatch, s)
    s.block, s.search = True, lambda *a, **k: (_ for _ in ()).throw(http.Blocked("403"))
    con, d = site_run(tmp_path, monkeypatch, s)
    assert "5 z 5" not in report.write(con, cli.load("h"), "h", d)[0].read_text(encoding="utf8")


def test_run_can_switch_the_split_on(world):
    seen = []
    p, run, _, _ = world
    old = p.search
    p.search = lambda q, h, *a, **k: (seen.append(h["price_split"]), old(q, h, *a, **k))[1]
    run(price_split=True)
    run()
    assert seen == [True, False]


def test_old_database_gets_the_new_tables(tmp_path):
    f = tmp_path / "hunt.sqlite"
    con = sqlite3.connect(f)
    con.executescript(db.SCHEMA)
    for t in ("coverage", "shop_checks"):
        con.execute(f"DROP TABLE {t}")
    con.commit()
    con.close()
    con = db.connect(f)
    assert not con.execute("SELECT * FROM coverage").fetchall() and not con.execute("SELECT * FROM shop_checks").fetchall()


# --- what the last review found ----------------------------------------------

def test_kleinanzeigen_page_without_ads_must_say_so():
    def answer(html):
        p = Kleinanzeigen()
        p.http = http.Http(p.hosts, (0, 0), transport=httpx.MockTransport(lambda r: httpx.Response(200, text=html)))
        return p
    page = answer("<html><h1>Es wurden leider keine Ergebnisse für „x“ gefunden.</h1></html>").search("x", hunt(), 0, 1, 0)
    assert page == [] and page.total == 0
    robot = answer("<html><h1>Bitte bestätige, dass du kein Roboter bist</h1></html>")
    with pytest.raises(http.Blocked):
        robot.search("x", hunt(), 0, 1, 0)
    with pytest.raises(http.Blocked):
        robot.by_seller(Listing("kleinanzeigen", "1", "", "", seller_key="kleinanzeigen:7"))


def test_filter_loss_is_an_upper_bound_when_the_filtered_list_was_cut(tmp_path, monkeypatch, capsys):
    s = Site([500] * 45)
    good = s.search
    s.search = lambda q, h, lo, hi, page, zone=None: (lambda p: p if h["portal_filters"] else Page(good(q, h, lo, hi, 4), total=45))(good(q, h, lo, hi, page))
    site_run(tmp_path, monkeypatch, s, portal_filters=FILTER, max_pages=2)
    assert "left out at most 5" in capsys.readouterr().out


def test_queries_never_reached_are_listed(tmp_path, monkeypatch, capsys):
    s = Site([500] * 45)
    s.left = 2
    site_run(tmp_path, monkeypatch, s, queries=["prvý", "druhý"])
    out = capsys.readouterr().out
    assert "“prvý”: 20 of 45" in out and "“druhý”: unread" in out


def test_split_never_hides_a_price_between_two_bands():
    s = Site([*range(400, 800, 4), 600.5])
    s.search = (lambda q, h, lo, hi, page, zone=None, plain=s.search: Page(
        [x for x in plain(q, h, lo, hi, page) if x.price <= hi], total=101 if (int(lo), int(hi)) == (400, 800) else plain(q, h, lo, hi, page).total))
    ids, [c] = search(s, max_pages=3, price_split=True)
    assert (len(ids), c["total"], c["complete"]) == (100, 101, False)


@pytest.mark.parametrize("bad", [{"max_details": -1}, {"max_details": 2.5}, {"max_details": True}])
def test_details_cannot_lift_the_request_cap(bad):
    with pytest.raises(ValueError):
        hunt(**bad)


def test_queries_and_zones_lose_control_codes():
    h = hunt(queries=["a\x1b]0;x\x07b"], zones=[{"name": "B\x1b[2J", "lat": 1, "lon": 1, "radius_km": 1}])
    assert "\x1b" not in h["queries"][0] + h["zones"][0]["name"] and "\x07" not in h["queries"][0]


def test_new_hunt_can_ask_for_the_split(tmp_path, monkeypatch):
    monkeypatch.setenv("DEALS_HOME", str(tmp_path))
    args = cli.parser().parse_args(["new", "h", "--markets", "sk,cz,at", "--query", "x", "--max", "100", "--price-split"])
    args.fn(args)
    assert cli.load("h")["price_split"] is True


def test_a_second_word_that_finds_the_same_list_is_not_read_to_the_end_again():
    """„gravel bike“ and „gravelbike“ gave one list on Kleinanzeigen: three pages asked for nothing."""
    site = Site([500 + i for i in range(35)])
    found, rows = search(site, queries=["gravel bike", "gravelbike"])
    assert [a[2] for a in site.asked] == [0, 1, 2, 3, 0] and len(found) == 35
    assert [(r["seen"], r["total"], r["complete"]) for r in rows] == [(35, 35, True)] * 2 and rows[1]["query"] == "“gravelbike”"
    site = Site([500 + i for i in range(35)], total=False)  # without a total one equal page proves nothing
    search(site, queries=["gravel bike", "gravelbike"])
    assert [a[2] for a in site.asked] == [0, 1, 2, 3] * 2
