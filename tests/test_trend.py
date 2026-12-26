"""How the market moved while a hunt was watched. No network."""
import datetime as dt
import random

import pytest
from test_deals import world  # noqa: F401 (world is a fixture)
from test_sources import call, say  # noqa: F401 (call is a fixture)

from dealhound import db, trend
from dealhound.providers.base import Listing

START = dt.datetime(2026, 11, 1, 12, tzinfo=dt.timezone.utc)
day = lambda n: (START + dt.timedelta(days=n)).isoformat()


# --- the formulas, checked against simulated markets --------------------------

def market(rnd, per_day, n=40, days=30):
    return [(x := rnd.uniform(0, days), 500 * (1 + per_day * x) * rnd.uniform(0.8, 1.2)) for _ in range(n)]


def test_a_steady_market_rarely_looks_like_a_trend():
    rnd = random.Random(2)
    assert sum(trend.slope(market(rnd, 0)) is not None for _ in range(400)) / 400 < 0.08


def test_a_falling_market_is_found_with_about_the_right_speed():
    rnd = random.Random(3)
    found = [trend.slope(market(rnd, -0.01)) for _ in range(200)]
    hits = [s for s in found if s is not None]
    assert len(hits) > 180 and -6 < sum(hits) / len(hits) < -4  # 1 % of 500 a day


def test_one_absurd_price_makes_no_trend():
    assert trend.slope([(d, 500) for d in range(30)] + [(30, 90000)]) is None


# --- the command -------------------------------------------------------------

@pytest.fixture
def watched(world):  # noqa: F811
    """A hunt watched for 20 days: five ads from the start, then one a day at a given price."""
    p, run, con, d = world
    p.ads = {str(i): (f"iPhone 16 Pro 256GB {i}", 600 + i, "EUR") for i in range(5)}
    say(d, budget_eur={"min": 100, "max": 750})
    run()

    def fill(price=lambda n: 620, days=20, gone=()):
        c = con()
        c.execute("DELETE FROM runs")
        for n in range(days + 1):
            c.execute("INSERT INTO runs(started,finished,status,changes) VALUES(?,?,'{}','{}')", (day(n), day(n)))
        c.execute("UPDATE listings SET first_seen=?, last_seen=?, published=?", (day(0), day(days), day(-9)))
        cols = [x[1] for x in c.execute("PRAGMA table_info(listings)") if x[1] != "id"]
        for n in range(1, days + 1):
            c.execute(f"INSERT INTO listings(id,{','.join(cols)}) SELECT ?,{','.join(cols)} FROM listings WHERE id='bazos_sk:0'", (f"bazos_sk:n{n}",))
            db.update(c, f"bazos_sk:n{n}", first_seen=day(n - .5), published=day(n - .6), price=price(n), price_eur=price(n), seller_key=f"s{n}", title=f"iPhone 16 Pro 256GB kus {n}")
        for id, at in gone:
            db.update(c, id, state="gone", gone_at=day(at))
        c.commit()
    return fill, con, d


def test_the_flow_of_ads_is_told_in_counts(watched, call):  # noqa: F811
    fill, _, _ = watched
    fill(gone=[(f"bazos_sk:n{n}", n + 1) for n in range(1, 11)])
    out = call("trend", "h")
    assert "20 days" in out and "21 runs" in out and "New ads: 1.0 a day" in out
    assert "Gone: 10 of 25" in out and "no clear trend" in out


def test_good_ads_that_go_fast_are_counted_apart_from_the_dear_ones(watched, call):  # noqa: F811
    """Pooled with the others they would look as if there were time."""
    fill, con, _ = watched
    fill(price=lambda n: 500 if n % 5 == 0 else 700, gone=[(f"bazos_sk:n{n}", n) for n in (5, 10, 15)])
    c = con()
    c.execute("UPDATE listings SET verdict='candidate', verdict_by='agent' WHERE id LIKE 'bazos_sk:n%'")
    c.commit()
    out = call("trend", "h")
    assert "3 others at least as good" in out and "3 of them are gone, typically within 14 hours" in out


def test_no_probability_and_no_advice(watched, call):  # noqa: F811
    fill, _, _ = watched
    fill()
    out = call("trend", "h")
    assert "%" not in out and "aiting" not in out


def test_ads_nobody_judged_are_named_as_such(watched, call):  # noqa: F811
    fill, con, _ = watched
    fill(price=lambda n: 500 if n % 5 == 0 else 700)
    c = con()
    db.update(c, "bazos_sk:0", verdict="candidate", verdict_by="agent")
    c.commit()
    assert "4 of them nobody has judged" in call("trend", "h")


def test_a_long_gap_between_runs_is_told(watched, call):  # noqa: F811
    fill, con, _ = watched
    fill()
    c = con()
    c.execute("DELETE FROM runs WHERE id NOT IN (SELECT min(id) FROM runs UNION SELECT max(id) FROM runs)")
    c.commit()
    out = call("trend", "h")
    assert "2 runs" in out and "longest gap 20 days" in out


def test_sellers_cutting_their_prices_do_not_fake_a_rising_market(watched, call):  # noqa: F811
    fill, con, _ = watched
    fill(price=lambda n: 700 - 7 * (20 - n))
    c = con()
    c.execute("DELETE FROM price_history")
    for n in range(1, 21):
        c.execute("INSERT INTO price_history VALUES(?,?,700,'EUR',700,1)", (f"bazos_sk:n{n}", day(n - .5)))
    c.commit()
    assert "no clear trend" in call("trend", "h")


def test_falling_prices_are_told_per_week(watched, call):  # noqa: F811
    fill, _, _ = watched
    fill(price=lambda n: 700 - 5 * n)
    out = call("trend", "h")
    assert "falling" in out and "35 €" in out


def test_ads_that_were_there_before_do_not_make_a_trend(watched, call):  # noqa: F811
    """What is still for sale after weeks is what nobody wanted for that price."""
    fill, con, _ = watched
    fill()
    c = con()
    for i in range(5):
        db.update(c, f"bazos_sk:{i}", price=740, price_eur=740)
    c.commit()
    assert "no clear trend" in call("trend", "h")


def test_too_little_history_gives_no_advice(watched, call):  # noqa: F811
    fill, _, _ = watched
    fill(days=1)
    out = call("trend", "h")
    assert "Too early" in out and "%" not in out


def test_a_hunt_without_a_run_says_so(watched, call):  # noqa: F811
    _, con, _ = watched
    c = con()
    c.execute("DELETE FROM runs")
    c.commit()
    with pytest.raises(ValueError, match="deals run h"):
        call("trend", "h")


def test_a_republished_old_ad_is_not_a_new_one(watched, call):  # noqa: F811
    fill, con, _ = watched
    fill()
    c = con()
    c.execute("UPDATE listings SET published=? WHERE id LIKE 'bazos_sk:n%'", (day(-3),))
    c.commit()
    assert "New ads: 0.0 a day" in call("trend", "h")


def test_the_lowest_price_a_shop_had_is_remembered(watched, call):  # noqa: F811
    fill, con, _ = watched
    fill()
    c = con()
    db.update(c, "bazos_sk:1", platform="heureka_sk", channel="shop", price=700, price_eur=700, last_seen=dt.datetime.now().astimezone().isoformat())
    c.execute("DELETE FROM price_history WHERE id='bazos_sk:1'")
    for n, eur in ((0, 720), (5, 649), (12, 700)):
        c.execute("INSERT INTO price_history VALUES('bazos_sk:1',?,?,'EUR',?,1)", (day(n), eur, eur))
    c.commit()
    out = call("trend", "h")
    assert "649" in out and "2026-11-06" in out and "700" in out


def test_the_program_remembers_when_an_ad_went(world):  # noqa: F811
    p, run, con, _ = world
    run()
    p.hidden.add("1")
    p.deleted.add("1")
    run()
    assert db.get(con(), "bazos_sk:1")["gone_at"]
    p.hidden.clear()
    p.deleted.clear()
    run()
    assert db.get(con(), "bazos_sk:1")["gone_at"] is None


def test_ads_the_hunt_no_longer_wants_do_not_count(watched, call):  # noqa: F811
    fill, con, d = watched
    fill(gone=[("bazos_sk:n3", 9), ("bazos_sk:n4", 9)])
    c = con()
    db.update(c, "bazos_sk:n3", title="iPhone 14 128GB")
    db.update(c, "bazos_sk:n5", market="cz")
    c.commit()
    out = call("trend", "h")
    assert "23 fitting ads seen" in out and "Gone: 1 of 23" in out


def test_refused_runs_are_not_watching(watched, call):  # noqa: F811
    fill, con, _ = watched
    fill()
    c = con()
    c.execute("UPDATE runs SET status='{\"bazos_sk\": \"0 results, BLOCKED: 403\"}' WHERE id NOT IN (SELECT id FROM runs ORDER BY id LIMIT 2)")
    c.commit()
    out = call("trend", "h")
    assert "2 runs" in out and "19 more runs" in out and "Too early" in out
    c.execute("UPDATE runs SET status='{\"bazos_sk\": \"0 results, ERROR: ConnectionError\"}'")
    c.commit()
    assert "no site answered" in call("trend", "h")
    c.execute("UPDATE runs SET status='{\"bazos_sk\": \"0 results, CAP: 300 a day\"}'")
    c.commit()
    assert "no site answered" in call("trend", "h")
    c.execute("UPDATE runs SET status='{\"bazos_sk\": \"25 results, ERROR: one page\"}'")
    c.commit()
    assert "21 runs" in call("trend", "h")


def test_a_rise_of_nothing_is_no_trend(watched, call):  # noqa: F811
    fill, _, _ = watched
    fill(price=lambda n: 500 if n < 10 else 500.5)
    out = call("trend", "h")
    assert "about 0 €" not in out and "within your budget: no clear trend" in out


def test_an_ad_saved_as_gone_keeps_the_day_it_went(watched):
    fill, con, _ = watched
    fill(gone=[("bazos_sk:0", 5)])
    c = con()
    db.save(c, Listing("bazos_sk", "0", "https://www.bazos.sk/0", None, market="sk", state="gone"), {"EUR": 1})
    assert db.get(c, "bazos_sk:0")["gone_at"] == day(5)


def test_a_german_date_is_a_date():
    """Kleinanzeigen writes 06.12.2026; read as no date, a 40 days old ad would seem to sell in two."""
    ad = {"published": "06.12.2026", "first_seen": day(60)}
    assert trend.born(ad).startswith("2026-12-06T00:00")
    assert trend.born(ad | {"published": "31.02.2026"}) == day(60)


def test_a_trial_is_no_day_of_watching(watched, call):  # noqa: F811
    fill, con, _ = watched
    fill()
    c = con()
    c.execute("INSERT INTO runs(started,finished,status,changes,scope) VALUES(?,?,'{}','{}','{\"trial\": true}')", (day(-10), day(-10)))
    c.commit()
    out = call("trend", "h")
    assert "20 days" in out and "21 runs" in out


def test_an_edited_ad_is_no_new_ad():
    """DBA gives the last edit and Bazos the promotion; an ad cannot be younger than our first sight of it."""
    assert trend.born({"published": day(19), "first_seen": day(0)}) == day(0)
    assert trend.born({"published": day(-3), "first_seen": day(0)}).startswith("2026-10-29")


def test_after_a_trial_alone_trend_asks_for_a_search(watched, call):  # noqa: F811
    _, con, _ = watched
    c = con()
    c.execute("DELETE FROM runs")
    c.execute("INSERT INTO runs(started,finished,status,changes,scope) VALUES(?,?,'{}','{}','{\"trial\": true}')", (day(0), day(0)))
    c.commit()
    with pytest.raises(ValueError, match="deals run h"):
        call("trend", "h")
