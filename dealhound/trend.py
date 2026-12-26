"""Wait or buy: how fast ads come and go and where the prices head, from what the runs remembered.

Everything here is counted from ads that fit the hunt. A run sees only what is online at that moment, so ads that came
and went between two runs are missing: the true flow is at least what we say."""
import datetime as dt
import math
import statistics
from collections import Counter

from . import filters, report, value
from .providers import LEADS

WEEK = 7
LEAST_DAYS = 3  # below this a rate says more about the hour of the run than about the market
TREND_DAYS, TREND_ADS = 14, 20


def chance(events, exposure, horizon):
    """Probability of at least one more event within the horizon, after `events` in `exposure` (same unit of time).

    For "will something at least as good come" this is the rule of records: when nothing in T days matched the best one,
    the next h days hold a new best with probability h / (T + h), whatever the prices look like. For ads that go it is a
    Poisson rate with a flat prior. Nothing seen so far never means zero."""
    return 1 - (exposure / (exposure + horizon)) ** (events + 1)


def slope(points):
    """Median change of price per day (Theil-Sen), or None when chance alone could explain it (Mann-Kendall, 5 %)."""
    pts, n = sorted(points), len(points)
    steps = [((p2 > p1) - (p2 < p1), (p2 - p1) / (d2 - d1)) for i, (d1, p1) in enumerate(pts) for d2, p2 in pts[i + 1:] if d2 > d1]
    if not steps:
        return None
    same = Counter(p for _, p in pts).values()
    spread = (n * (n - 1) * (2 * n + 5) - sum(t * (t - 1) * (2 * t + 5) for t in same)) / 18
    s = sum(sign for sign, _ in steps)
    if spread <= 0 or (abs(s) - 1) / math.sqrt(spread) < 1.96:
        return None
    return statistics.median(x for _, x in steps)


def days(a, b):
    a, b = (dt.datetime.fromisoformat(x) for x in (a, b))
    return (b.astimezone() - a.astimezone()).total_seconds() / 86400


def born(ad):
    """When it was published, or when we first saw it if the site gave no usable date."""
    try:
        return dt.datetime.fromisoformat(ad["published"]).astimezone().isoformat()
    except (TypeError, ValueError):
        return ad["first_seen"]


def measure(con, hunt):
    """The numbers behind `deals trend`, None when no run has finished."""
    start, end = con.execute("SELECT min(finished), max(finished) FROM runs WHERE finished IS NOT NULL").fetchone()
    if not start:
        return None
    watched = days(start, end)
    ads = [dict(r) for r in con.execute("SELECT * FROM listings WHERE channel!='shop' AND verdict IN ('new','candidate','top')")]
    ads = [r for r in ads if r["price_eur"] and not any(f in r["flags"] for f in (filters.MUTE, filters.UNCHECKED, filters.GUESSED))]
    came = [r for r in ads if days(start, r["first_seen"]) > 0 and days(start, born(r)) > 0]
    gone = [r for r in ads if r["state"] == "gone"]
    up = sum(max(0, days(r["first_seen"], (r["gone_at"] or r["last_seen"]) if r["state"] == "gone" else end)) for r in ads)
    data = report.build(con, hunt)
    best = min(data["ranked"] or data["pending"], key=lambda i: i["value"]["annual"], default=None)
    market = hunt["value"].get("market_price_eur") or data["market"] or hunt["budget_eur"]["max"]
    cost = lambda r: value.assess(r, data["sellers"].get(r["seller_key"], {}), hunt, market)["annual"]
    # a cheap ad nobody has judged and with open questions is mostly another thing, not a better offer
    rivals = [r for r in came if best and r["id"] != best["row"]["id"] and cost(r) <= best["value"]["annual"]
              and (r["verdict"] != "new" or not value.doubts(r))]
    cuts = []
    history = {}
    for h in con.execute("SELECT id, at, price, currency, price_eur FROM price_history ORDER BY at, rowid"):
        history.setdefault(h["id"], []).append(h)
    for r in ads:
        h = history.get(r["id"], [])
        if len(h) > 1 and h[0]["price"] and h[-1]["price"] and h[0]["currency"] == h[-1]["currency"] and h[-1]["price"] < h[0]["price"]:
            cuts.append(1 - h[-1]["price"] / h[0]["price"])
    shops = []
    for r in con.execute("SELECT * FROM listings WHERE channel='shop' AND state!='gone' AND verdict IN ('new','candidate','top')"):
        h = [x for x in history.get(r["id"], []) if x["price_eur"]]
        if len(h) > 1 and r["price_eur"] and (r["platform"] in LEADS or r["platform"] == "shop"):
            shops.append((dict(r), min(h, key=lambda x: x["price_eur"])))
    enough = watched >= TREND_DAYS and len(came) >= TREND_ADS
    return {"watched": watched, "ads": ads, "came": came, "gone": gone, "up": up, "best": best, "rivals": rivals, "cuts": cuts,
            "shops": sorted(shops, key=lambda x: x[0]["price_eur"]), "enough": enough,
            "slope": slope([(days(start, born(r)), r["price_eur"]) for r in came]) if enough else None}


def lines(m):
    """The same in words."""
    w = m["watched"]
    yield f"watched for {w:.0f} days, {len(m['ads'])} fitting ads seen"
    if w < LEAST_DAYS:
        yield f"too early to say more: rates need at least {LEAST_DAYS} days between the first and the last run"
    else:
        yield f"New ads: {len(m['came']) / w:.1f} new a day, counted by their date on the site"
        yield f"Gone: {len(m['gone'])} of {len(m['ads'])} are gone (sold or withdrawn, the site does not say which)"
        if m["cuts"]:
            yield f"Discounts: {len(m['cuts'])} of {len(m['ads'])} were made cheaper, typically by {statistics.median(m['cuts']):.0%}"
        if not m["enough"]:
            yield f"Prices: a trend needs {TREND_DAYS} days and {TREND_ADS} new ads, so far {w:.0f} days and {len(m['came'])}"
        elif m["slope"] is None:
            yield "Prices: no clear trend among new ads"
        else:
            yield f"Prices: {'falling' if m['slope'] < 0 else 'rising'} by about {abs(m['slope']) * WEEK:.0f} € a week among new ads"
        if m["best"]:
            better, lost = chance(len(m["rivals"]), w, WEEK), chance(len(m["gone"]), m["up"], WEEK) if m["up"] else None
            yield f"Best now: {m['best']['row']['id']}, {report.money(m['best']['row'])}"
            unjudged = sum(r["verdict"] == "new" for r in m["rivals"]) if m["best"]["row"]["verdict"] != "new" else 0
            if unjudged:
                yield f"  {unjudged} newer ads look at least as good and nobody has judged them: judge them first, then ask again"
            else:
                yield f"  a new ad at least as good within a week: about {better:.0%} ({len(m['rivals'])} came in {w:.0f} days, by yearly cost)"
            if lost is not None:
                yield f"  this one gone within a week: about {lost:.0%}, if it goes like the others"
            if lost is not None and not unjudged:
                yield ("  Waiting looks cheap: a match is more likely to come than this one is to go." if better > lost + 0.15 else
                       "  Waiting is a risk: this one is more likely to go than a match is to come." if lost > better + 0.15 else
                       "  Neither waiting nor buying is clearly better by these numbers.")
    for r, low in m["shops"][:10]:
        yield f"Shop price: {r['id']} now {r['price_eur']:.0f} €, lowest seen {low['price_eur']:.0f} € on {low['at'][:10]}"
