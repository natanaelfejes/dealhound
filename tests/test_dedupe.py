"""Only what is certain is shown once: the same title, numbers, price and whole text. Anything less is a question for the agent."""
import json
from dataclasses import replace

import pytest

from dealhound import cli, db, filters, images, report, value
from test_deals import con_set, world  # noqa: F401

TEXT = ("Predám práčku Bosch, kúpená v roku 2023, najazdených 410 cyklov. Plne funkčná, bez škrabancov, "
        "k dispozícii doklad o kúpe. Osobný odber po dohode, volajte poobede.")


def ad(title="Práčka Bosch Serie 6 biela", text=TEXT, price=300, seller="a"):
    return {"title": title, "description": text, "price": price, "price_eur": price, "seller_key": seller}


@pytest.mark.parametrize("other,same", [
    (ad(seller="b"), True),                                                    # copied to another site
    (ad(seller=""), True),                                                     # that site does not name its sellers
    (ad(seller="b", price=310), True),
    (ad(text=TEXT.upper().replace(". ", ".\n"), seller="b"), True),            # typed the same, laid out another way
    (ad(text=TEXT.replace("volajte poobede", "volajte po obede"), seller="b"), False),    # nobody can be sure, so somebody compares them
    (ad(text=TEXT.replace("bez škrabancov", "prasknuté sklo")), False),        # a dealer's standard text around another piece
    (ad(text=TEXT.replace("Plne funkčná", "Plne nefunkčná")), False),
    (ad(title="Biela práčka BOSCH Serie6", seller="b"), True),                 # word order, spacing, case
    (ad(title="Práčka Bosch Serie 6 čierna", seller="b"), False),              # another colour is another piece
    (ad(title="Práčka Bosch Serie 8 biela", seller="b"), False),
    (ad(seller="b", price=350), False),
    (ad(seller="b", price=None), False),
    (ad(text=TEXT.replace("410", "980"), seller="b"), False),                  # same words, another machine
    (ad(text="Práčka, volajte.", seller="b"), False),                          # too short to prove anything
    (ad(text="Úplne iný opis tej istej značky. " * 5, seller="b"), False),
    (ad(text="", seller="a"), False),                                          # the title alone proves nothing, not even at one seller
    (ad(title="Práčka Bosch Serie 6 čierna", seller="a"), False),              # but not when the title differs in a word
])
def test_same_offer(other, same):
    assert filters.same_offer(ad(), other) is same and filters.same_offer(other, ad()) is same


def copies(p, **texts):
    """Every ad gets its own seller and the same long text."""
    make = p.make
    p.make = lambda i, full=True: replace(make(i, full), seller_key=f"s{i}" if full else "", location=f"Mesto {i}",
                                          description=TEXT if full else "")
    p.ads = {i: ("iPhone 16 Pro 256GB", 700, "EUR") for i in ("1", "2")}


def test_a_copy_is_named_at_the_one_that_stays(world):
    p, run, con, _ = world
    copies(p)
    assert len(run()["new"]) == 1
    rows = {r["verdict"]: r for r in con().execute("SELECT * FROM listings")}
    kept, copy = rows["new"], rows["duplicate"]
    note = next(f for f in json.loads(kept["flags"]) if copy["id"] in f)
    assert copy["location"] not in note and kept["id"] in copy["reasons"]           # a stranger wrote it, so it stays inside `deals show`
    assert note not in value.doubts(kept)                                      # a second address is no doubt about the goods


def test_the_copy_returns_when_the_first_ad_is_gone(world):
    p, run, con, _ = world
    copies(p)
    first = run()["new"][0]
    p.hidden.add(first.split(":")[1])
    p.deleted.add(first.split(":")[1])
    other = ({"bazos_sk:1", "bazos_sk:2"} - {first}).pop()
    assert other in run()["new"] and db.get(con(), other)["verdict"] == "new"


@pytest.mark.parametrize("verdict,hidden", [("scam", True), ("rejected", False), ("candidate", True)])
def test_a_verdict_on_one_sellers_ad_and_another_sellers_copy(world, verdict, hidden):
    p, run, con, _ = world
    copies(p)
    late = {"2": p.ads.pop("2")}
    run()
    con_set(con, "bazos_sk:1", verdict=verdict, verdict_by="agent")
    p.ads |= late
    run()
    assert (db.get(con(), "bazos_sk:2")["verdict"] == "duplicate") is hidden   # turned down for its place says nothing about the other place
    assert db.get(con(), "bazos_sk:1")["verdict"] == verdict


# --- photos ------------------------------------------------------------------

OTHER = "Dobrý deň, ponúkam spoľahlivú pračku po babke, sťahujeme sa a do nového bytu sa nám nezmestí. Treba prísť s dodávkou."


@pytest.mark.parametrize("change,photos,asked", [
    ({"text": OTHER}, 2, True),                                                # rewritten text, the same two photos
    ({"text": ""}, 2, True),                                                   # a site that shows no text
    ({"text": OTHER}, 1, False),                                               # one photo may be the maker's picture
    ({"text": OTHER, "price": 200}, 2, False),                                 # much cheaper with foreign photos smells of a scam
    ({"text": OTHER, "title": "Práčka Bosch Serie 8 biela"}, 2, False),
    ({"text": OTHER + " Má 980 cyklov."}, 2, False),                           # one shop, one set of photos, two machines
    ({"text": OTHER, "seller": "a"}, 0, True),                                 # one seller, one title, one price: a repost or a second piece
    ({"text": OTHER + " Má 980 cyklov.", "seller": "a"}, 0, False),
])
def test_photos_or_the_seller_only_ask(change, photos, asked):
    a, b = ad(), ad(**{"seller": "b"} | change)
    assert not filters.same_offer(a, b) and not filters.same_offer(b, a)
    assert filters.maybe_same(a, b, photos) is asked and filters.maybe_same(b, a, photos) is asked


@pytest.mark.parametrize("text,seller,joined,asked", [
    ("Volajte poobede.", "a", True, False), ("Volajte poobede.", "b", False, True),        # a few words anybody may write
    ("", "a", False, True), ("", "b", False, False)])
def test_a_short_text_proves_little(text, seller, joined, asked):
    a, b = ad(text=text), ad(text=text, seller=seller)
    assert filters.same_offer(a, b) is joined and (joined or filters.maybe_same(a, b) is asked)


@pytest.mark.parametrize("a,b,price,same", [
    ("Batéria 85 500 eur", "Batéria 97 500 eur", 500, False),                  # the number before the price is not a part of it
    ("Cena 12 500 Kč", "Cena 11 900 Kč", 12200, True), ("Cena 500 €", "Cena 490 €", 500, True)])
def test_the_price_in_the_text_may_differ_and_nothing_else(a, b, price, same):
    assert filters.same_offer(ad(text=TEXT + " " + a, price=price), ad(text=TEXT + " " + b, price=price)) is same


def photos(con, **sets):
    """Gives ads photos by hash; hashes that share a letter are the same picture."""
    c = con()
    for id, letters in sets.items():
        for n, x in enumerate(letters, 1):
            c.execute("INSERT INTO images(id,idx,dhash) VALUES(?,?,?)", (id.replace("bazos_sk_", "bazos_sk:"), n, x * 16))
    c.commit()
    cli.refilter(c, cli.load("h"))
    return c


def test_shared_photos_are_counted_once_each(world):
    p, run, con, _ = world
    copies(p)
    run()
    c = photos(con, bazos_sk_1="159", bazos_sk_2="1115")
    assert images.shared(c) == {"bazos_sk:1": {"bazos_sk:2": 2}, "bazos_sk:2": {"bazos_sk:1": 2}}


def two(p, second, texts=(TEXT, OTHER)):
    copies(p)
    make = p.make
    p.make = lambda i, full=True: replace(make(i, full), description=texts[int(i) - 1] if full else "")
    p.ads["2"] = second


def flags(c, i):
    return [f for f in json.loads(db.get(c, f"bazos_sk:{i}")["flags"]) if "same ad" in f or "same photos" in f]


def test_photos_downloaded_later_ask_about_the_copies(world):
    p, run, con, _ = world
    two(p, ("iPhone 16 Pro 256GB", 700, "EUR"))
    assert len(run()["new"]) == 2
    c = photos(con, bazos_sk_1="159", bazos_sk_2="159")
    assert [db.get(c, f"bazos_sk:{i}")["verdict"] for i in "12"] == ["new", "new"]
    assert "same photos at another seller" in flags(c, 1)[0]                  # two accounts on one site stay suspicious


def test_the_same_photos_at_another_price_stay_a_warning(world):
    p, run, con, _ = world
    two(p, ("iPhone 16 Pro 256GB", 500, "EUR"))
    run()
    c = photos(con, bazos_sk_1="159", bazos_sk_2="159")
    assert [db.get(c, f"bazos_sk:{i}")["verdict"] for i in "12"] == ["new", "new"]
    assert all("same photos at another seller" in flags(c, i)[0] for i in "12")


# --- maybe -------------------------------------------------------------------

EDITED = TEXT.replace("Predám práčku", "Ponúkam na predaj práčku").replace("Osobný odber po dohode, volajte poobede.", "Odber osobne, volať večer.")


@pytest.mark.parametrize("other,maybe", [
    (ad(text=EDITED, seller="b"), True),
    (ad(text=TEXT, seller="b", price=350), True),                              # the price moved on one site only
    (ad(text=TEXT, seller="b", title="Automatická práčka, málo používaná"), True),
    (ad(text=EDITED, seller="b", price=150), False),
    (ad(text=TEXT, seller="b", title="Práčka Bosch Serie 8 biela"), False),    # another number is another item
    (ad(text=TEXT, seller="a", title="Práčka Bosch čierna"), False),           # one shop's boilerplate
    (ad(text=OTHER, seller="b"), False),
])
def test_an_edited_copy_is_a_question(other, maybe):
    assert filters.maybe_same(ad(), other) is maybe and filters.maybe_same(other, ad()) is maybe


def test_the_question_names_the_other_ad_and_hides_neither(world):
    p, run, con, _ = world
    two(p, ("iPhone 16 Pro 256GB", 700, "EUR"), (TEXT, EDITED))
    assert len(run()["new"]) == 2
    c = con()
    for i, other in ("12", "21"):
        note = flags(c, i)
        assert note == [f"maybe the same ad as bazos_sk:{other}, compare them"] and not [f for f in value.doubts(db.get(c, f"bazos_sk:{i}")) if f in note]


def test_many_alike_are_still_a_question(world):
    p, run, con, _ = world
    copies(p)
    make = p.make
    p.make = lambda i, full=True: replace(make(i, full), description=EDITED + f" Volať po {'xabcdefgh'[int(i)] * 4} hodine." if full else "")
    p.ads = {str(i): ("iPhone 16 Pro 256GB", 700, "EUR") for i in range(1, 8)}
    run()
    assert all("maybe the same ad as" in flags(con(), i)[0] and "and 2 more" in flags(con(), i)[0] for i in range(1, 8))


def test_the_agents_answer_closes_the_question(world):
    p, run, con, _ = world
    two(p, ("iPhone 16 Pro 256GB", 700, "EUR"), (TEXT, EDITED))
    run()
    con_set(con, "bazos_sk:1", verdict="candidate", verdict_by="agent", estimates=json.dumps({"confirm": ["copy"]}))
    run()
    assert flags(con(), 1) == [] and "bazos_sk:1" in flags(con(), 2)[0]


# --- shop offers -------------------------------------------------------------

def lead(id, title, price, condition="new"):
    return {"id": id, "title": title, "price_eur": price, "condition": condition, "url": f"https://x/{id}"}


def test_one_shop_offer_seen_through_two_price_lists_is_one_line():
    rows = [lead("alza_cz:1", "Bosch WUU28T62BY", 400), lead("heureka_cz:2", "Pračka Bosch Serie 6 WUU28T62BY", 401), lead("zbozi:3", "BOSCH wuu28t62by", 440),
            lead("allegro_cz:4", "Bosch WUU28T62BY", 400, "used"), lead("alza_cz:5", "Bosch WAN28263BY", 400),
            lead("alza_sk:6", "iPhone 17 Pro 256GB čierny", 900), lead("heureka_sk:7", "iPhone 17 Pro 256GB biely", 900)]
    kept = report.together(rows)
    assert {r["id"]: r["also"] for r in kept} == {"alza_cz:1": ["heureka_cz:2"], "zbozi:3": [], "allegro_cz:4": [], "alza_cz:5": [], "alza_sk:6": [], "heureka_sk:7": []}


def test_the_same_seller_with_other_numbers_is_a_question_not_a_copy():
    a, b = ad(), ad(text=TEXT.replace("410", "980"))
    assert not filters.same_offer(a, b) and filters.maybe_same(a, b)
    assert not filters.maybe_same(a, ad(title="Práčka Bosch Serie 6 čierna", text=TEXT.replace("410", "980")))   # a dealer's next item


def test_the_cheaper_copy_is_the_one_that_stays(world):
    p, run, con, _ = world
    copies(p)
    p.ads["2"] = (p.ads["1"][0], p.ads["1"][1] - 20, "EUR")
    run()
    a, b = (db.get(con(), f"bazos_sk:{i}") for i in "12")
    assert (a["verdict"], b["verdict"]) == ("duplicate", "new")


def test_a_cheaper_copy_of_a_judged_ad_shows_its_price(world):
    p, run, con, _ = world
    copies(p)
    second = p.ads.pop("2")
    run()
    c = con()
    c.execute("UPDATE listings SET verdict='top', verdict_by='agent' WHERE id='bazos_sk:1'")
    c.commit()
    p.ads["2"] = (second[0], p.ads["1"][1] - 20, "EUR")
    run()
    a = db.get(con(), "bazos_sk:1")
    assert a["verdict"] == "top" and f"(at {p.ads['1'][1] - 20} EUR)" in a["flags"]


@pytest.mark.parametrize("a, b", [("Cena 18,500 Kč", "Cena 18490"), ("Cena 849€.-", "cena: 819 eur"), ("Predám za 300 €", "Predám za 285,-"), ("Pris 2.000 kr", "Pris 1.900 kr")])
def test_a_price_written_in_the_text_is_no_difference_between_two_items(a, b):
    assert filters.same_offer(ad(text=TEXT + " " + a.replace("cena", "Cena")), ad(text=TEXT + " " + a.replace("Cena", "cena"), seller="b"))
    assert filters.digits(filters.norm(a)) == filters.digits(filters.norm(b)) == []


def test_a_range_is_not_a_price():
    assert filters.digits("bateria 88 - 90 %, 200-300 cm") == ["200", "300", "88", "90"]


def test_a_question_about_a_hidden_copy_reaches_the_one_that_stays(world):
    """s1 posted the same ad twice; s3 posted it changed. The dearer one is hidden, its likeness to s3 must not be."""
    p, run, con, _ = world
    make = p.make
    p.make = lambda i, full=True: replace(make(i, full), seller_key={"3": "s2"}.get(i, "s1") if full else "", description={"3": EDITED}.get(i, TEXT) if full else "")
    p.ads = {"1": ("iPhone 16 Pro 256GB", 620, "EUR"), "2": ("iPhone 16 Pro 256GB", 600, "EUR"), "3": ("iPhone 16 Pro 256GB", 815, "EUR")}
    run()
    c = con()
    assert [db.get(c, f"bazos_sk:{i}")["verdict"] for i in "123"] == ["duplicate", "new", "new"]                 # 815 is within 25 % of 620, not of 600
    assert "maybe the same ad as bazos_sk:3" in db.get(c, "bazos_sk:2")["flags"] and "maybe the same ad as bazos_sk:2" in db.get(c, "bazos_sk:3")["flags"]
