"""Price bands, claimed warranties, resale value and offers without a price. No network."""
import json

import pytest
from test_coverage import Site, search
from test_deals import BA, RATES, hunt, offer, row, world  # noqa: F401 (world is a fixture)
from test_sources import call, say  # noqa: F401 (call is a fixture)

from dealhound import cli, db, filters, images, report, shops, value


def test_a_price_band_never_asks_past_its_end():
    class Counting(Site):
        empty = 0

        def search(self, query, hunt, lo, hi, page, zone=None):
            found = super().search(query, hunt, lo, hi, page, zone)
            self.empty += page > 0 and not found
            return found
    s = Counting([400 + i for i in range(200)])
    ids, [c] = search(s, max_pages=5, price_split=True)
    assert len(ids) == 200 and c["complete"] and len(c["bands"]) > 1 and s.empty == 0


def test_a_dealers_claimed_warranty_counts_only_up_to_the_law():
    dealer = offer("d", 600, "dealer", grade=4) | {"market": "at", "warranty_source": filters.FROM_TEXT}
    months, why = value.warranty(dealer | {"warranty_months": 24})
    assert months == 12 and "24 months" in why and "not verified" in why
    assert value.warranty(dealer | {"warranty_months": 6})[0] == 12  # a trader cannot promise less than the law
    assert value.warranty(dealer | {"warranty_months": 24, "warranty_source": "overené v inzeráte"})[0] == 24
    checked = offer("c", 590, "dealer", grade=4, warranty=12) | {"market": "at", "warranty_source": "predajca X"}
    assert value.rank([dealer | {"warranty_months": 24}, checked], {}, hunt(), 600)[1] == []   # the claim may still be true


def test_resale_value_has_no_cliff_when_the_horizon_equals_the_life():
    h = hunt(value={"horizon_years": 4})
    resale = lambda life: value.assess(offer("a", 600, life=life), {}, h, 600)["resale"]
    assert resale(4) == 0 and 0 < resale(4.1) < 0.2 * resale(6)


def test_a_private_offer_is_filtered_by_its_note_and_the_ceiling(call, world):
    _, _, con, d = world
    say(d, expect=[r"256\s*gb"], reject=[r"128\s*gb"])
    add = lambda n, price, note: call("offer", "h", "--channel", "private", "--url", f"https://x.sk/{n}", "--title", "iPhone 16 Pro",
                                      "--price", str(price), "--market", "sk", "--condition", "used", "--verified", "--note", note).split()[0]
    small, dear, fine = add(2, 600, "128 GB"), add(3, 1200, "256 GB"), add(4, 600, "256 GB")
    out = call("list", "h")
    assert f"BREAKS HUNT.YAML {dear}" in out and f"BREAKS HUNT.YAML {fine}" not in out
    assert "rejected word" in db.get(con(), small)["flags"]
    assert json.loads(db.get(con(), fine)["flags"]) == []


def test_a_shop_offer_above_the_ceiling_is_not_ranked(call, world):
    id = call("offer", "h", "--url", "https://x.sk/a", "--title", "iPhone 16 Pro 256GB", "--price", "1200", "--market", "sk",
              "--condition", "new", "--verified").split()[0]
    assert f"BREAKS HUNT.YAML {id}" in call("list", "h")


def test_ads_without_a_price_are_listed(call, world):
    p, run, con, d = world
    p.ads["9"] = ("iPhone 16 Pro 256GB dohodou", None, "EUR")
    run()
    assert "WITHOUT A PRICE" in (out := call("list", "h")) and "bazos_sk:9" in out
    call("report", "h")
    assert "bazos\\_sk:9" in next((d / "reports").glob("*.md")).read_text(encoding="utf8")


@pytest.mark.parametrize("desc", ["nie je to 128 GB verzia", "vymením za 128 GB", "má 128 GB", "nie je to 128 GB verzia. Oprava: 128 GB"])
def test_an_unwanted_variant_in_the_text_is_a_question(desc):
    bad, flags = filters.check(row("iPhone 16 Pro", desc), hunt(reject=[r"128\s*gb"]))
    assert not bad and any("rejected word" in f for f in flags)


def test_giga_is_a_word_not_a_typo():
    assert not any("mistyped" in f for f in filters.check(row("iPhone 16 Pro 256 giga"), hunt())[1])
    assert any("mistyped" in f for f in filters.check(row("iPhone 16 Pro 256 giga, 128h"), hunt())[1])


def test_shop_links_cover_every_query_and_amazon_counts_per_country(call, world):
    _, _, con, d = world
    say(d, queries=["iphone 17 pro", "iphone 16 pro"], markets=["at", "de"])
    out = call("shops", "h")
    assert "refurbed.at/search?query=iphone%2017%20pro" in out and "refurbed.at/search?query=iphone%2016%20pro" in out
    assert out.count("apple.com/at/shop/refurbished") == 1
    call("offer", "h", "--url", "https://www.amazon.de/dp/1", "--title", "iPhone 16 Pro 256GB", "--price", "600", "--market", "de",
         "--condition", "open_box", "--verified")
    done, todo = call("shops", "h").split("NOT CHECKED")
    assert "Amazon Resale (DE)" in done and "open box" in done and "Amazon Resale (AT)" in todo
    call("report", "h")
    assert "query=iphone%2016%20pro" in next((d / "reports").glob("*.html")).read_text(encoding="utf8")


def test_the_warning_names_only_portals_of_the_chosen_markets(call, world):
    _, _, con, d = world
    say(d, markets=["sk", "at"])
    c = con()
    c.execute("INSERT INTO runs(started,finished,status,scope,changes) VALUES('2026-01-01','2026-01-01',?,'{}','{}')",
              (json.dumps({"willhaben": "BLOK: 403", "bazos_sk": "1 výsledkov, ok"}),))
    c.commit()
    call("report", "h", "--markets", "sk")
    call("report", "h", "--markets", "sk")
    assert not any("Incomplete" in f.read_text(encoding="utf8") for f in (d / "reports").glob("*.md"))
    con_, h = cli.opened("h")[1], cli.load("h")
    assert "willhaben" in report.write(con_, h, "h", d)[0].read_text(encoding="utf8")


def test_unknown_places_do_not_use_up_the_photo_slots(call, world, monkeypatch):
    p, run, con, d = world
    say(d, **BA, allow_shipping_private=False)
    make = p.make
    p.make = lambda i, full=True: (lambda x: [setattr(x, "location", "Wien" if i == "1" else "BA"), i == "2" and (
        setattr(x, "lat", 48.15), setattr(x, "lon", 17.11))] and x)(make(i, full))
    run()
    asked = []
    monkeypatch.setattr(images, "download", lambda con, d, ids, tier, hosts: asked.extend(ids) or ({}, []))
    out = call("images", "h", "--top", "15")
    assert asked == ["bazos_sk:2"] and "1" in out and "place" in out
    call("images", "h", "bazos_sk:1")
    assert asked[-1] == "bazos_sk:1"


def test_ads_beyond_an_unfinished_list_are_rechecked_once_a_day(world):
    p, run, con, d = world
    run()
    before = p.details
    p.hidden = {"1"}
    search_ = p.search
    from dealhound.providers.base import Page
    p.search = lambda *a, **k: Page(search_(*a, **k), total=5000)      # the list was cut, so a missing ad proves nothing
    run()
    assert p.details == before
    c = con()
    c.execute("UPDATE listings SET detail_at='2026-01-01T00:00:00+01:00' WHERE id='bazos_sk:1'")
    c.commit()
    run()
    assert p.details == before + 1


def test_details_only_run_neither_searches_nor_reads_profiles(world):
    p, run, con, d = world
    say(d, max_details=1)
    p.search_, profiles = p.search, []
    from dealhound.providers.base import Page
    p.search = lambda *a, **k: Page(p.search_(*a, **k), total=5000)
    p.seller = lambda x: profiles.append(x.ad_id) or {}
    run()
    assert p.details == 1 and len(profiles) == 1
    def never(*a, **k):
        raise AssertionError("searched")
    p.search = never
    out = run(details=True)
    assert p.details == 2 and len(profiles) == 1 and len(out["new"]) == 1
    run(details=True)
    assert p.details == 2                                              # nothing is mistaken for a vanished ad
    c = con()
    assert "results" not in c.execute("SELECT status FROM runs ORDER BY id DESC").fetchone()[0]
    assert "Incomplete: bazos_sk" in report.write(c, cli.load("h"), "h", d)[0].read_text(encoding="utf8")   # the search before was cut


def test_details_only_run_leaves_geizhals_unchecked(world, monkeypatch):
    _, _, con, d = world
    say(d, markets=["at"])
    monkeypatch.setattr(cli.fx, "rates", lambda *a: RATES)
    args = cli.parser().parse_args(["run", "h", "--details"])
    args.fn(args)
    assert "geizhals" not in con().execute("SELECT status FROM runs").fetchone()[0]
