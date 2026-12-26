"""What an ad's text says against its title: damage, wanted ads, other models. No network."""
import pytest
from test_deals import BA, hunt, offer, row, world  # noqa: F401 (world is a fixture)
from test_sources import call, say  # noqa: F401 (call is a fixture)

from dealhound import cli, db, filters, report, value
from dealhound.providers.base import Page

PHONE = {"require": [r"1[67]\W*(max\W*)?pro"], "expect": [r"256\s*gb"], "reject": [r"128\s*gb"]}


def check(title, desc, **kw):
    return filters.check(row(title=title, description=desc, **kw), hunt(**PHONE))


def missed(bad):
    return [b for b in bad if b.startswith("title lacks")]


@pytest.mark.parametrize("title,desc", [
    ("Iphone 16 max", "Ich verkaufe mein Weißes neuwertiges iPhone 16 pro max 256gb ohne Kratzer"),
    ("iPhone", "Verkaufe mein iPhon 16Pro Max in der Farbe Titan"),
])
def test_a_vague_title_is_no_reason_to_drop_an_ad_whose_text_opens_with_the_model(title, desc):
    bad, flags = check(title, desc)
    assert not missed(bad) and any(f.startswith("model only in the text") for f in flags)


@pytest.mark.parametrize("title,desc", [
    ("iPhone 15 Pro 256 GB", "Super Retina XDR Display, ProMotion bis 120 Hz, Keramikglas vorne, Titanrahmen und dazu noch der sehr schnelle Prozessor: Apple A17 Pro Chip"),
    ("Samsung S25 Ultra", "Tausche gegen iPhone 17 Pro"),
    ("iPhone 15", "Top stav, ako nový"),
])
def test_a_model_named_only_in_passing_does_not_save_the_ad(title, desc):
    assert missed(check(title, desc)[0])


def test_a_title_that_names_nothing_waits_for_the_text():
    bad, flags = check("Predám", "", detail_at=None)
    assert not missed(bad) and any(f.startswith("the title does not say") for f in flags)
    assert missed(check("Predám", "Predám bicykel")[0])
    assert missed(check("iPhone 15", "", detail_at=None)[0])


@pytest.mark.parametrize("text", [
    "Všetko funguje. Zadné sklo je rozbité a na ráme sú škrabance", "Zadná strana je rozbitá", "Rückseite beschädigt",
    "Das Rückglas ist gesprungen", "hat einen kleinen Riss", "Display zwar zebrochen", "Telefón je blokovaný na operátora Verizon",
    "Bez škrabancov, displej a sklo prasknuté", "Keine Kratzer, Display gebrochen",
])
def test_damage_in_the_text_is_flagged(text):
    assert any(f.startswith("the text mentions") for f in check("iPhone 16 Pro 256 GB", text)[1])


@pytest.mark.parametrize("text", [
    "Žádné poškození", "bez škrabancov, preliačin alebo poškodenia", "Keine Kratzer, Dellen oder sonstige Beschädigungen",
    "neblokovaný", "ohne Kratzer oder Risse", "Riesiger Akku",
])
def test_denied_damage_is_not_flagged(text):
    assert not any(f.startswith("the text mentions") for f in check("iPhone 16 Pro 256 GB", text)[1])


def test_a_request_dressed_as_an_offer_raises_a_question():
    for text in ("Kúpim iPhone 17 Pro 256 GB. Batéria 100 %", "kúpim nový alebo zánovný"):
        assert any(f.startswith("maybe wanted") for f in check("iPhone 17 Pro 256 GB", text)[1])
    assert not any(f.startswith("maybe wanted") for f in check("iPhone 17 Pro 256 GB", "Predám, kúpim si nový")[1])


@pytest.mark.parametrize("text", ["Prozessor: Apple A17 Pro Chip, 256 GB", "Funktioniert mit dem A17 Pro"])
def test_a_chip_name_is_not_the_model(text):
    assert missed(check("iPhone 15 Pro Max 256GB", text)[0])


@pytest.mark.parametrize("channel", ["private", "shop"])
def test_a_verdict_note_neither_clears_nor_creates_a_warning(call, world, channel):  # noqa: F811
    _, _, con, d = world
    say(d, reject=[r"128\s*gb"])

    def add(n, *note):
        return call("offer", "h", "--channel", channel, "--url", f"https://x.sk/{n}", "--title", "iPhone 16 Pro 256GB", "--price", "600",
                    "--market", "sk", "--condition", "used", "--verified", *note).split()[0]
    bad, good = add(1, "--note", "na fotke 128 GB"), add(2, "--note", "pekný stav")
    call("verdict", "h", bad, "candidate", "--grade", "4", "--note", "pekny stav, doklad ma")
    call("verdict", "h", good, "candidate", "--grade", "4", "--note", "opytat sa, ci to nie je 128 GB")
    add(1)                                                                  # verified again without a note
    call("list", "h")
    assert "rejected word" in db.get(con(), bad)["flags"] and "rejected word" not in db.get(con(), good)["flags"]


def test_notes_of_offers_saved_by_an_older_version_still_count(call, world):  # noqa: F811
    _, _, con, d = world
    say(d, reject=[r"128\s*gb"])
    id = call("offer", "h", "--url", "https://x.sk/1", "--title", "iPhone 16 Pro 256GB", "--price", "600", "--market", "sk",
              "--condition", "used", "--verified", "--note", "na fotke 128 GB").split()[0]
    c = con()
    c.execute("UPDATE listings SET description=''")
    c.execute("PRAGMA user_version=0")
    c.commit()
    call("verdict", "h", id, "candidate", "--note", "ok")
    call("list", "h")
    assert "rejected word" in db.get(con(), id)["flags"]


def test_an_unpriced_offer_still_shows_what_it_breaks(call, world):  # noqa: F811
    p, run, con, d = world
    run()
    say(d, **BA, allow_shipping_private=False)
    c = con()
    c.execute("UPDATE listings SET price=NULL, price_eur=NULL, verdict='candidate', verdict_by='agent', lat=47.07, lon=15.44 WHERE id='bazos_sk:1'")
    c.commit()
    assert "BREAKS HUNT.YAML bazos_sk:1" in call("list", "h")
    call("report", "h")
    assert "no price: outside your zones" in next((d / "reports").glob("*.md")).read_text(encoding="utf8")


def test_reserved_ads_do_not_keep_the_details_loop_alive(world):  # noqa: F811
    p, run, con, _ = world
    run()
    c = con()
    c.execute("UPDATE listings SET state='reserved'")
    c.commit()
    n = p.details
    run(details=True)
    assert p.details == n


def test_a_dealers_unverified_claim_cannot_push_out_a_verified_offer():
    dealer = offer("d", 700, "dealer", grade=4) | {"warranty_months": 24, "warranty_source": filters.FROM_TEXT}
    checked = offer("c", 710, "shop", grade=4, warranty=12) | {"warranty_source": "predajca X"}
    assert value.rank([dealer, checked], {}, hunt(), 700)[1] == []


def test_denied_variants_with_a_typo_or_in_the_title_are_questions():
    h = hunt(reject=[r"128\s*gb", r"pro\s*max"])
    for title, text in (("iPhone 16 Pro", "nie je to 128 giga"), ("iPhone 16 Pro", "nie je to 128g verzia"),
                        ("iPhone 16 Pro 256GB, nie Pro Max", ""), ("iPhone 16 Pro 256GB vymenim za 16 Pro Max", "")):
        bad, flags = filters.check(row(title, text), h)
        assert not bad and any("rejected word" in f for f in flags), (title, text)
    assert filters.check(row("iPhone 16 Pro Max 256GB", "nie je to Pro Max"), h)[0]


def test_resale_is_not_steep_just_below_the_life():
    h = hunt(value={"horizon_years": 3.99})
    resale = lambda life: value.assess(offer("a", 600, life=life), {}, h, 600)["resale"]
    assert resale(4) < 0.1 * resale(5)


def test_a_details_run_keeps_the_warning_of_the_search_before_it(world):  # noqa: F811
    p, run, con, d = world
    run()
    say(d, max_details=1)
    p.hidden = p.deleted = {"1", "2"}
    run()                                                                   # two vanished ads, room to check one
    run(details=True)
    text = lambda: report.write(con(), cli.load("h"), "h", d)[0].read_text(encoding="utf8")
    assert "Incomplete: bazos_sk" in text()
    run()
    assert "Incomplete" not in text()


def test_details_after_an_interrupted_first_search_are_no_overview(world):  # noqa: F811
    p, run, con, d = world
    run(details=True)
    assert "Incomplete: bazos_sk" in report.write(con(), cli.load("h"), "h", d)[0].read_text(encoding="utf8")


def test_judged_ads_missing_from_a_cut_list_are_always_rechecked(world):  # noqa: F811
    p, run, con, _ = world
    run()
    c = con()
    c.execute("UPDATE listings SET verdict='candidate', verdict_by='agent' WHERE id='bazos_sk:1'")
    c.commit()
    before, search_, p.hidden = p.details, p.search, {"1"}
    p.search = lambda *a, **k: Page(search_(*a, **k), total=5000)
    run()
    assert p.details == before + 1


def test_an_unverified_offer_shows_what_it_breaks(call, world):  # noqa: F811
    _, _, _, d = world
    call("offer", "h", "--url", "https://x.sk/a", "--title", "iPhone 16 Pro 256GB", "--price", "1200", "--market", "sk", "--condition", "new")
    assert "BREAKS" in next(x for x in call("list", "h").splitlines() if x.startswith("CHECK"))
    call("report", "h")
    assert "breaks: above the ceiling" in next((d / "reports").glob("*.md")).read_text(encoding="utf8")


@pytest.mark.parametrize("text", ["Bez nabíjačky, displej alebo sklo prasknuté", "No returns or refunds\nCracked screen",
                                  "Zadná šošovka je rozbitá", "Zadný rám poškodený"])
def test_a_list_of_missing_things_does_not_hide_damage(text):
    assert any(f.startswith("the text mentions") for f in check("iPhone 16 Pro 256 GB", text)[1])


@pytest.mark.parametrize("title", ["iPhone 16 Pro 256GB, OVP beschädigt", "iPhone 16 Pro 256GB Schutzglas gerissen"])
def test_a_damaged_box_or_screen_protector_is_no_rejection(title):
    assert not check(title, "")[0]


def test_reading_the_missing_details_clears_only_their_own_warning(world):  # noqa: F811
    _, run, con, d = world
    say(d, max_details=1)
    text = lambda: report.write(con(), cli.load("h"), "h", d)[0].read_text(encoding="utf8")
    run()
    assert "Incomplete: bazos_sk" in text()
    run(details=True)
    assert "Incomplete" not in text()


@pytest.mark.parametrize("title", ["iPhone 16 Pro 256GB mit OVP defekt", "iPhone 16 Pro 256GB OVP Display gebrochen",
                                   "iPhone 16 Pro 256GB + krabica nefunkčný"])
def test_damage_after_a_box_in_the_title_stays_visible(title):
    bad, flags = check(title, "")
    assert not bad and any(f.startswith("damage word") for f in flags)


@pytest.mark.parametrize("text", ["Pridám obal\nPrasknutý displej", "Mit OVP\nDisplay gebrochen", "mit Hülle gebrochen", "obal ok, sklo prasknuté"])
def test_damage_after_a_box_in_the_text_stays_visible(text):
    assert any(f.startswith("the text mentions") for f in check("iPhone 16 Pro 256 GB", text)[1])


def test_an_ad_that_failed_to_load_keeps_the_warning():
    assert any(w in "iba detaily, bazos_sk:1 skipped (ValueError: x)" for w in report.PARTIAL)
