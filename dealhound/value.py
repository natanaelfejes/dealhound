"""Ranks private, refurbished and new offers on one scale: expected cost per year of use.

All percentages are estimates. They come from hunt.VALUE, the checklist, hunt.yaml or a verdict,
in that order, and the report prints them."""
import datetime as dt
import json
import statistics
from pathlib import Path

import yaml

from .filters import FROM_TEXT, zone_distance

LAW = yaml.safe_load((Path(__file__).parent / "rules" / "warranty.yaml").read_text(encoding="utf8"))
ORDER = {"used": 0, "refurb": 1, "open_box": 2, "new": 3}
BASE_RISK = {"shop": 0.01, "dealer": 0.03, "private": 0.08}
ABROAD = 0.05  # least risk of paying a stranger abroad: the portal's protection may not apply there
# Flags that leave no doubt about what is being sold. Any other flag, also a future one, counts as a doubt.
MINOR = ("outside your zones", "over budget", "mentions a warranty", "accessory word in the title", "protected payment", "private seller offers", "same ad", "maybe the same ad")


def doubts(row):
    """Open questions about what is being sold."""
    return [f for f in json.loads(row["flags"]) if not f.startswith(MINOR)]


def claimed(row):
    """Months only the ad speaks of, above what the law gives anyway; counted once somebody has seen the document."""
    months = row["warranty_months"] if row["warranty_source"] == FROM_TEXT else None
    return months if months and months > legal(row) else None


def legal(row):
    return 0 if row["channel"] == "private" else LAW["countries"].get(row["market"], {"new": 0, "used": 0})["new" if row["condition"] == "new" else "used"]


def warranty(row):
    """(months, who gives it): what the offer states, otherwise what the law gives in the seller's country."""
    if claimed(row):
        by = "" if row["channel"] == "private" else f"{LAW['trader']}; "
        return legal(row), f"{by}the ad claims {claimed(row)} months, not verified"
    if row["warranty_months"] is not None and row["warranty_source"] != FROM_TEXT:
        return row["warranty_months"], row["warranty_source"] or ""
    if row["channel"] == "private":
        return 0, LAW["private"]
    return legal(row), LAW["trader"] if row["market"] in LAW["countries"] else LAW["unknown"]


def risk(row, seller, hunt):
    """(probability of losing the money, [why])."""
    est = json.loads(row["estimates"])
    if "risk" in est:
        return est["risk"], ["judged by the agent"]
    r, why = BASE_RISK[row["channel"]], [row["channel"]]
    if row["channel"] != "shop":
        since = seller.get("since")
        if since:
            years = (dt.date.today() - dt.date.fromisoformat(since)).days / 365
            if years >= 3:
                r *= 0.6
                why.append(f"account {years:.0f} years old")
            elif years < 0.25:
                r *= 2
                why.append("new account")
        n, score = seller.get("rating_count"), seller.get("rating_score")
        of = f" of {n}" if n else ""
        if n != 0 and score is not None:  # n is None where the site shows only a badge
            if score < 0.7:
                r = r * 2 + 0.1
                why.append(f"bad ratings {score:.0%}{of}")
            elif n is None or n >= 3:
                r *= 0.5
                why.append(f"good ratings {score:.0%}{of}")
        abroad = row["market"] != hunt["home"]
        if row["protected_payment"] and not abroad:
            r *= 0.7
            why.append("protected payment")
        if abroad and r < ABROAD and must_travel(row, hunt):
            r = ABROAD
            why.append("delivery from abroad")
        for f in json.loads(row["flags"]):
            if f.startswith(("scam pattern", "suspiciously cheap", "same photos")):
                r += 0.15
                why.append(f)
    return min(r, 0.9), why


def must_travel(row, hunt):
    if row["channel"] == "shop":
        return True
    if (not hunt["allow_shipping_private"] or zone_distance(row, hunt)[1] or row["ships"] == 0
            or "place" in json.loads(row["estimates"]).get("confirm", [])):
        return False  # picked up in person
    return bool(row["ships"] or row["shipping_eur"] or row["market"] != hunt["home"]
                or any(f.startswith("outside your zones") for f in json.loads(row["flags"])))


def assess(row, seller, hunt, market, scale=1.0):
    """Cost model for one offer; market = typical used price. scale stresses the risk and repair guesses."""
    v, est, cond = hunt["value"], json.loads(row["estimates"]), row["condition"]
    ship = row["shipping_eur"]
    if not must_travel(row, hunt):
        ship = 0
    price = row["price_eur"] + (ship if ship is not None else v["shipping_eur"])
    # "new" from a private seller is a claim: without a verified warranty it lives, breaks and sells like a used one
    backed = row["channel"] != "private" or (row["warranty_months"] and row["warranty_source"] != FROM_TEXT)
    wear = cond if backed or cond == "refurb" else "used"
    life = est.get("life", v["life_years"][wear])
    years = min(v["horizon_years"], life)
    p, why = risk(row, seller, hunt)
    months = warranty(row)[0]
    uncovered = max(0.0, years - months / 12)
    repair = (v["repair_pct_year"][wear] * market * uncovered + est.get("repair", 0)) * scale  # a known repair comes on top
    loss = min(p * scale, 0.95) * price
    spare = v["life_years"][wear] - v["horizon_years"]  # years a typical item still has left when sold
    left = min(1.0, (life - years) / max(spare, 1))
    resale = v["resale_pct"][wear] * market * left
    grade = est.get("grade", 5 if cond == "new" and backed else None)
    return {"total": price, "grade": grade, "life": life, "years": years, "risk": p, "risk_why": why, "repair": repair,
            "loss": loss, "resale": resale, "warranty": months, "annual": (price + loss + repair - resale) / years}


def dominates(a, b):
    """a, b = (row, assessment). True when a is at least as good everywhere and better somewhere.
    Unknown facts block the comparison instead of counting as bad: a warranty a business did not
    state, or the physical grade of a non-new item nobody has inspected yet."""
    (ra, xa), (rb, xb) = a, b
    if doubts(ra):
        return False  # it may not even be the wanted thing
    if any(r["channel"] != "private" and (r["warranty_months"] is None or r["warranty_source"] == FROM_TEXT) for r in (ra, rb)):
        return False
    if (claimed(rb) or 0) > xa["warranty"]:
        return False  # it may turn out to be true
    if xa["grade"] is None or xb["grade"] is None:
        return False
    pairs = [(xa["grade"], xb["grade"]), (-xa["total"], -xb["total"]), (xa["warranty"], xb["warranty"]),
             (ORDER[ra["condition"]], ORDER[rb["condition"]]), (xa["life"], xb["life"]), (-xa["risk"], -xb["risk"]),
             (-xa["annual"], -xb["annual"])]
    return all(x >= y for x, y in pairs) and any(x > y for x, y in pairs)


def median(rows):
    p = [r["price_eur"] for r in rows if r["price_eur"] and r["condition"] == "used"]
    return statistics.median(p) if len(p) >= 5 else None


def rank(rows, sellers, hunt, market):
    """Returns (ranked, dominated); each item is a dict with row, value, close, by."""
    market = hunt["value"].get("market_price_eur") or market or hunt["budget_eur"]["max"]
    items = [(r, assess(r, sellers.get(r["seller_key"], {}), hunt, market)) for r in rows if r["price_eur"]]
    kept, lost = [], []
    for it in items:
        by = None if it[0]["verdict"] == "top" else next((o for o in items if o is not it and dominates(o, it)), None)
        (lost if by else kept).append({"row": it[0], "value": it[1], "by": by[0]["id"] if by else None, "close": False})
    kept.sort(key=lambda i: i["value"]["annual"])
    for a, b in zip(kept, kept[1:]):
        # guesses off by half against the leader and in favour of the runner-up
        x, y = (assess(i["row"], sellers.get(i["row"]["seller_key"], {}), hunt, market, s)["annual"] for i, s in ((a, 1.5), (b, 0.5)))
        if x > y:
            a["close"] = b["close"] = True
    return kept, sorted(lost, key=lambda i: i["value"]["annual"])
