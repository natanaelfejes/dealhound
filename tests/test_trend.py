"""Wait or buy: rates and price trends from what the runs remembered. No network."""
import datetime as dt
import random

import pytest
from test_deals import world  # noqa: F401 (world is a fixture)
from test_sources import call, say  # noqa: F401 (call is a fixture)

from dealhound import db, trend

START = dt.datetime(2026, 11, 1, 12, tzinfo=dt.timezone.utc)
day = lambda n: (START + dt.timedelta(days=n)).isoformat()


# --- the formulas, checked against simulated markets --------------------------

def events(rnd, rate, days):
    n, at = 0, rnd.expovariate(rate)
    while at < days:
        n, at = n + 1, at + rnd.expovariate(rate)
    return n


@pytest.mark.parametrize("price", [lambda r: r.gauss(600, 80), lambda r: 400 + r.expovariate(1 / 90)])
@pytest.mark.parametrize("rank", [0, 1, 3])
def test_the_chance_of_a_better_one_matches_simulated_markets(price, rank):
    """The offer in hand is the best, second or fourth best of what came; how often does the next week match it?"""
    rnd, said, happened = random.Random(1), 0, 0
    for _ in range(4000):
        rate, watched = rnd.uniform(1, 5), 14
        seen = sorted(price(rnd) for _ in range(events(rnd, rate, watched)))
        if len(seen) <= rank:
            continue
        said += trend.chance(rank, watched, 7)
        happened += any(price(rnd) <= seen[rank] for _ in range(events(rnd, rate, 7)))
    assert abs(said - happened) / 4000 < 0.03


def test_nothing_seen_yet_is_not_a_zero_chance_and_longer_watching_lowers_it():
    assert 0 < trend.chance(0, 60, 7) < trend.chance(0, 5, 7) < trend.chance(3, 5, 7) < 1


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


def test_the_flow_of_ads_and_both_chances_are_told(watched, call):  # noqa: F811
    fill, _, _ = watched
    fill(gone=[(f"bazos_sk:n{n}", n + 1) for n in range(1, 11)])
    out = call("trend", "h")
    assert "watched for 20 days" in out and "1.0 new" in out and "a day" in out
    assert "10 of" in out and "gone" in out
    assert "at least as good" in out and "%" in out
    assert "no clear trend" in out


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


def test_a_cheap_ad_with_open_questions_is_no_better_offer(watched, call):  # noqa: F811
    fill, con, _ = watched
    fill(price=lambda n: 700)
    c = con()
    db.update(c, "bazos_sk:n5", price=300, price_eur=300)
    c.commit()
    assert "(0 came" in call("trend", "h")


def test_no_advice_rests_on_ads_nobody_judged(watched, call):  # noqa: F811
    fill, con, _ = watched
    fill(price=lambda n: 500 if n % 4 == 0 else 700)
    c = con()
    db.update(c, "bazos_sk:0", verdict="candidate", verdict_by="agent")
    c.commit()
    out = call("trend", "h")
    assert "judge" in out and "5 " in out and "Waiting" not in out and "about 9" not in out
    c.execute("UPDATE listings SET verdict='rejected', verdict_by='agent' WHERE price=500")
    c.commit()
    assert "at least as good within a week: about" in call("trend", "h")


def test_too_little_history_gives_no_advice(watched, call):  # noqa: F811
    fill, _, _ = watched
    fill(days=1)
    out = call("trend", "h")
    assert "too early" in out and "%" not in out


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
    assert "0.0 new" in call("trend", "h")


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
