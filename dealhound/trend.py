"""How fast ads come and go and where asking prices head, counted from what the runs remembered."""
import datetime as dt
import json
import math
import re
import statistics
from collections import Counter

from . import filters, report, value

LEAST_DAYS = 3  # below this a rate says more about the hour of the run than about the market
TREND_DAYS, TREND_ADS = 14, 20
SILENT = ("BLOCKED", "ERROR", "CAP:")  # in the status of a site that did not tell us everything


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


# reading more texts is no search, and a trial reads one page
SEARCHED = "finished IS NOT NULL AND coalesce(scope, '') NOT LIKE '%\"details\"%' AND coalesce(scope, '') NOT LIKE '%\"trial\"%'"


def born(ad):
    """When it was published, or when we first saw it: some sites give the last edit, others no usable date."""
    try:  # Kleinanzeigen writes 06.12.2026
        at = dt.datetime.fromisoformat(re.sub(r"^(\d\d)\.(\d\d)\.(\d{4})$", r"\3-\2-\1", ad["published"])).astimezone().isoformat()
    except (TypeError, ValueError):
        return ad["first_seen"]
    return at if days(at, ad["first_seen"]) > 0 else ad["first_seen"]


def span(d):
    return f"{d * 24:.0f} hours" if d < 2 else f"{d:.0f} days"


def went(ads):
    """Typical time from the date of an ad until a run found it gone; None when none of them went."""
    return statistics.median(max(0, days(born(r), r["gone_at"] or r["last_seen"])) for r in ads) if ads else None


def fits(ads, hunt):
    """The ads this hunt wants today. Those that are gone kept the verdict of an older hunt.yaml."""
    slow = filters.Slow(len(ads))
    for r in ads:
        if r["market"] not in hunt["markets"] or r["condition"] not in hunt["conditions"]:
            continue
        found = r["state"] == "gone" and r["verdict_by"] == "filter" and slow.guard(r["id"], lambda: filters.check(r, hunt))
        if found is None:  # a pattern too slow for this ad: nobody knows whether it fits
            continue
        if not found or all(b.startswith("place unknown") for b in found[0]):
            yield r


def lines(con, hunt):
    """What the runs saw, in counts. No probability and no advice: that would need more than these numbers hold."""
    every = [(r[0], json.loads(r[1]).values()) for r in con.execute(
        f"SELECT finished, status FROM runs WHERE {SEARCHED} ORDER BY finished")]
    runs = [at for at, sites in every if not sites or not all(s.startswith("0 results") and any(b in s for b in SILENT) for s in sites)]
    if not runs:
        yield f"Nothing to count: no site answered in {len(every)} runs."
        return
    start, end = runs[0], runs[-1]
    watched = days(start, end)
    ads = [dict(r) for r in con.execute("SELECT * FROM listings WHERE channel!='shop' AND verdict IN ('new','candidate','top')")]
    ads = [r for r in ads if r["price_eur"] and not any(f in r["flags"] for f in (filters.MUTE, filters.UNCHECKED, filters.GUESSED))]
    ads = list(fits(ads, hunt))
    first, last = {}, {}
    lowest = {}
    for h in con.execute("SELECT id, at, price, currency, price_eur FROM price_history WHERE price_eur IS NOT NULL ORDER BY at, rowid"):
        first.setdefault(h["id"], h)
        last[h["id"]] = h
        if h["id"] not in lowest or h["price_eur"] < lowest[h["id"]]["price_eur"]:
            lowest[h["id"]] = h
    gap = max((days(x, y) for x, y in zip(runs, runs[1:])), default=0)
    yield f"Watched for {span(watched)}: {len(runs)} runs, longest gap {span(gap)}, {len(ads)} fitting ads seen. Ads that came and went between two runs are missing."
    if len(every) > len(runs):
        yield f"In {len(every) - len(runs)} more runs no site answered; they are not counted."
    if watched < LEAST_DAYS:
        yield f"Too early to say more: that needs at least {LEAST_DAYS} days between the first and the last run."
    else:
        came = [r for r in ads if days(start, r["first_seen"]) > 0 and days(start, born(r)) > 0]
        gone = [r for r in ads if r["state"] == "gone"]
        yield f"New ads: {len(came) / watched:.1f} a day, by their date on the site"
        yield f"Gone: {len(gone)} of {len(ads)}" + (f", those typically within {span(went(gone))}" if gone else "") + " (sold, withdrawn or posted again, the site does not say)"
        cuts = [1 - y["price"] / x["price"] for x, y in ((first[r["id"]], last[r["id"]]) for r in ads if r["id"] in first)
                if x["price"] and x["currency"] == y["currency"] and y["price"] < x["price"]]
        if cuts:
            yield f"Made cheaper: {len(cuts)} of {len(ads)}, typically by {statistics.median(cuts):.0%}"
        if watched < TREND_DAYS or len(came) < TREND_ADS:
            yield f"Asking prices of new ads within your budget: a trend needs {TREND_DAYS} days and {TREND_ADS} new ads, so far {watched:.0f} days and {len(came)} ads"
        else:  # the price each one started with: later cuts would make old ads look cheap and the market rising
            move = slope([(days(start, born(r)), first.get(r["id"], r)["price_eur"]) for r in came])
            yield "Asking prices of new ads within your budget: " + ("no clear trend" if move is None or abs(move) * 7 < 1 else f"{'falling' if move < 0 else 'rising'} by about {abs(move) * 7:.0f} € a week")
        yield from rivals(con, hunt, ads)
    for r in con.execute("SELECT * FROM listings WHERE channel='shop' AND state!='gone' AND verdict IN ('new','candidate','top') ORDER BY price_eur").fetchall():
        low = lowest.get(r["id"])
        if low and r["price_eur"] and low["price_eur"] < last[r["id"]]["price_eur"]:
            yield f"Shop price: {r['id']} now {r['price_eur']:.0f} €, lowest seen {low['price_eur']:.0f} € on {low['at'][:10]}"


def rivals(con, hunt, ads):
    """How often something as good as the best offer turned up, and how long that lasted."""
    data = report.build(con, hunt)
    best = min(data["ranked"] or data["pending"], key=lambda i: i["value"]["annual"], default=None)
    if not best:
        return
    market = hunt["value"].get("market_price_eur") or data["market"] or hunt["budget_eur"]["max"]
    good = [r for r in ads if r["id"] != best["row"]["id"]
            and value.assess(r, data["sellers"].get(r["seller_key"], {}), hunt, market)["annual"] <= best["value"]["annual"]]
    gone, unjudged = [r for r in good if r["state"] == "gone"], sum(r["verdict"] == "new" for r in good)
    yield f"Best now: {best['row']['id']}, {report.money(best['row'])}. Seen so far: {len(good)} others at least as good by yearly cost"
    if gone:
        yield f"  {len(gone)} of them are gone, typically within {span(went(gone))}"
    if unjudged:
        yield f"  {unjudged} of them nobody has judged, so they may be something else"
