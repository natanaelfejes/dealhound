"""Deterministic pre-filter: costs no tokens and records a reason for every rejection."""
import functools
import json
import math
import re
import unicodedata
from pathlib import Path

import regex
import yaml
from rapidfuzz import fuzz
from rapidfuzz.distance import OSA

from .db import quote


TERMS = {k: re.compile(v) for k, v in
         yaml.safe_load((Path(__file__).parent / "rules" / "terms.yaml").read_text(encoding="utf8")).items()}


GUESSED = "maybe a misspelled name"
FROM_TEXT = "text of the ad"  # warranty_source when only the ad claims it
HARD = ("outside your zones", "place unknown", "shop:", "above the ceiling")  # the user's own limits: they bind agent verdicts too
CONFIRM = {"place": ("outside your zones", "place unknown"),  # what an agent can settle, and what it clears
           "variant": ("not stated", "model only in the text", "text contains a rejected word", "rejected word in the title", "mistyped capacity", "other capacity", GUESSED),
           "ask": ("ask about",), "copy": ("maybe the same ad",)}
SIZES = [f"{n} gb" for n in (64, 128, 256, 512, 1024, 2048)] + ["1 tb", "2 tb"]
OPENING = 120  # an ad names what it sells in its first words; later on it names swaps, chips and the seller's next phone
# Slovak "no" means "but": known by the Slovak word after it, since ads mix languages ("som ny, no SIM tray" is Danish and English)
BUT = re.compile(r"(,\s*|\w )no (?=\w*[áčďéěíĺľňóôŕřšťúůýž]|(?:na|ma|je|uz|iba|len|bez|treba)\b|praskn|praskl|rozbit|poskod|poskoz|pokaz|puknut|nef|nej|neda|nema|displej|bateri|zadn|predn|skl|kryt|chyb)", re.I)
NEAR_KM = 30  # how far past a zone an ad is still worth showing
WORTH = 0.2  # farther only when it saves this part of the usual price with the drive paid
SLOW = 2  # seconds a pattern may take on one ad
LIMIT = 8000  # rules read this much of an ad; the agent still sees all of it


@functools.cache
def norm(s):
    s = unicodedata.normalize("NFC", (s or "")[:LIMIT])
    s = re.sub(r"ž[áa]dn|zádn", "ziadn", s, flags=re.I)  # Czech "none"; without accents it reads like "rear"
    s = BUT.sub(r"\1ale ", s)
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s[:2 * LIMIT] if not unicodedata.combining(c)).lower().replace("ø", "o").replace("æ", "ae")
    return re.sub(r"[ \t\u00a0]+", " ", s)


def negated(before, term="negation"):
    """A denial reaches to the end of its line: 'bez škrabancov' says nothing about the next one. A line broken
    in the middle of a phrase ('nie je to', '… ani') goes on; after any other word only a denial that ends it does."""
    head, _, line = before.rpartition("\n")
    if line.strip() and not TERMS["filler"].match(line):
        return TERMS[term].search(line)
    head = head.rstrip(" ")
    if head.endswith("\n") or re.search(r":\s*\w+$", head):  # a blank line, or an answered field such as "Rechnung: keine"
        return None
    return TERMS[term].search(f"{head} " if TERMS["unfinished"].search(head) else f"{head} x x ")


def hits(term, text):
    """Matches of a term that are not negated just before it ('bez poškodenia')."""
    for m in TERMS[term].finditer(text):
        before = text[max(0, m.start() - 40):m.start()]
        if (not (negated(before) and not (term == "broken" and TERMS["lacks_extra"].search(before)))
                and not (term == "broken" and TERMS["packaging"].match(text, m.end()))):
            yield m


def find(term, text):
    """The first hit as words that may be quoted outside the untrusted block, so they are kept short."""
    m = next(hits(term, text), None)
    return m and " ".join(w[:14] for w in m[0].split("_")[0].split())[:30]


class SlowPattern(ValueError):
    """A pattern met a text that keeps it busy for too long."""


def scan(pattern, text):
    """Matches of a pattern from hunt.yaml or a checklist. One that would run for hours is named instead."""
    try:
        yield from regex.finditer(norm_pattern(pattern), text, regex.I, timeout=SLOW)
    except TimeoutError:
        raise SlowPattern(f"pattern {pattern!r} takes more than {SLOW} s on one ad; simplify it") from None


class Slow(dict):
    """Lets the odd text of a stranger be too much for a pattern. The third one, or the last of all, refuses the pattern."""
    def __init__(self, total=3):
        self.most = min(3, total)

    def guard(self, key, look):
        """What look() finds, or None when a pattern was too slow; self[key] then says which. The same key is not tried again."""
        if key in self:
            return None
        try:
            return look()
        except SlowPattern as e:
            self[key] = e
            if len(self) >= self.most:
                raise


UNREAD = {"require": [], "reject": [], "expect": [], "ask": {}}  # without the user's patterns price and place still count


def user(pattern, text):
    return next(scan(pattern, text), None) or ("gb" in pattern.lower() and next(scan(pattern, TERMS["gb_typo"].sub(r"\1 gb", text)), None)) or None


def denied(pattern, text):
    """Every mention is negated or wanted in exchange: 'nie je to 128 GB'."""
    return every(pattern, text, lambda before: negated(before) or TERMS["swap"].search(before))


def every(pattern, text, says):
    """Is there a mention, and does the text just before each one say so?"""
    if "gb" in pattern.lower():
        text = TERMS["gb_typo"].sub(r"\1 gb", text)
    spots = [text[max(0, m.start() - 80):m.start()] for m in scan(pattern, text)]
    return bool(spots) and all(says(s) for s in spots)


def names(pattern, text):
    """The opening words name the model, for real and not as a chip ('A17 Pro')."""
    text = text[:OPENING]
    return not denied(pattern, text) and any(
        not re.search(r"\b[a-z]$", text[:m.start()]) for m in scan(pattern, text))


def norm_pattern(p):  # strip diacritics but keep regex classes such as \S intact
    return "".join(c for c in unicodedata.normalize("NFKD", p) if not unicodedata.combining(c))


def infer_condition(title, desc):
    t, d = norm(title), norm(desc)
    if find("refurb", t) or find("refurb", d):
        return "refurb"
    if find("new", t):
        return "new"
    for m in TERMS["new_title"].finditer(t):
        if not any(TERMS[k].search(t[max(0, m.start() - 80):m.start()]) for k in ("not_new", "part_before", "negation")):
            return "new"
    if find("open_box", t):
        return "open_box"
    return "used"


def only_text_says_refurb(row):
    return infer_condition(row["title"], row["description"]) == "refurb" != infer_condition(row["title"], "")


def warranty_months(text):
    """Months stated in the same clause as the word warranty; None when expired, denied or already running."""
    for clause in re.split(r"[,;!?\n]|(?<!mes)\.(?=\s|$)", norm(text)):
        if not (word := next(hits("warranty_any", clause), None)) or TERMS["warranty_not"].search(clause):
            continue
        for m in TERMS["warranty_unit"].finditer(clause):
            gap = clause[m.end():word.start()] if m.end() <= word.start() else clause[word.end():m.start()]
            n = int(m[1]) * (12 if re.match("rok|roc|jahr|year|ar", m[2]) else 1)
            if len(gap.split()) <= 3 and 1 <= n <= 120:
                return n
    return None


def distance_km(a, b, c, d):
    a, b, c, d = map(math.radians, (a, b, c, d))
    h = math.sin((c - a) / 2) ** 2 + math.cos(a) * math.cos(c) * math.sin((d - b) / 2) ** 2
    return 12742 * math.asin(math.sqrt(h))


def zone_distance(row, hunt):
    """(km past the edge of the zone nearest to reach, inside any zone, that zone's name); all None when unknown."""
    if not hunt["zones"] or row["lat"] is None or row["lon"] is None:
        return None, None, None
    km, name = min((distance_km(row["lat"], row["lon"], z["lat"], z["lon"]) - z["radius_km"], z["name"]) for z in hunt["zones"])
    return km, km <= 0, name


def trip(row, hunt):
    """Km past the zone's edge for an ad the program turned down for its distance alone, else None."""
    if (row["verdict"], row["verdict_by"]) == ("rejected", "filter") and [w.startswith("outside your zones") for w in json.loads(row["reasons"])] == [True]:
        return zone_distance(row, hunt)[0]


def drive(row, hunt):
    """Euros for the drive there and back from the nearest zone's centre, None when the place is unknown."""
    if not hunt["zones"] or row["lat"] is None or row["lon"] is None:
        return None
    # ponytail: roads taken as 1.3 times the straight line; ask a route planner if that ever misleads
    return 2 * 1.3 * hunt["value"]["drive_eur_km"] * min(distance_km(row["lat"], row["lon"], z["lat"], z["lon"]) for z in hunt["zones"])


def facts(row, hunt):
    text = norm(f"{row['title']}\n{row['description']}")
    out = {}
    for name, pattern in hunt["facts"].items():
        try:
            m = next(scan(pattern, text), None)
        except SlowPattern:
            out[name] = "pattern too slow"
            continue
        if m:
            out[name] = next((g for g in m.groups() if g), m[0])[:24]  # shown outside the untrusted block
    return out


def corrected(title, hunt):
    """(title, words changed): words one letter away from a search word get its spelling. Numbers and short words mean what they say."""
    q = hunt["queries"]
    known = {w for x in (q if isinstance(q, list) else [x for xs in q.values() for x in xs]) for w in re.findall(r"[^\W\d_]{4,}", norm(x))}
    changed = []

    def fix(m):
        near = [] if m[0] in known else [w for w in sorted(known) if OSA.distance(m[0], w, score_cutoff=1) == 1]
        changed.extend(near[:1])
        return near[0] if near else m[0]
    return re.sub(r"[^\W\d_]{4,}", fix, title), changed


def variant(title, desc, hunt):
    """Is it the wanted variant? Takes normalised text, returns (reject reasons, flags). Only the title can reject."""
    bad, text = [], f"{title}\n{desc}"
    flags = [f"not stated: {p}" for p in hunt["expect"] if not user(p, text)]
    for p in hunt["reject"]:
        if user(p, title):
            (flags if denied(p, title) else bad).append(f"rejected word in the title: {p}")
        elif user(p, desc):
            flags.append(f"text contains a rejected word: {p}")
    if any("gb" in p.lower() for p in hunt["expect"] + hunt["reject"]) and (
            m := next((m for m in TERMS["gb_typo"].finditer(text) if not m[2].startswith("giga")), None)):
        flags.append(f"mistyped capacity: {' '.join(m[0].split())}")
    wanted = [p for p in hunt["expect"] if any(user(p, s) for s in SIZES)]
    sizes = [f"{n} gb" for n in TERMS["storage"].findall(title)] + [f"{n} tb" for n in re.findall(r"\b([12])\s?tb\b", title)]
    same = {"1024 gb": "1 tb", "2048 gb": "2 tb", "1 tb": "1024 gb", "2 tb": "2048 gb"}
    if wanted and sizes and not any(user(p, s) or user(p, same.get(s, s)) for p in wanted for s in sizes):
        flags.append(f"other capacity in the title: {sizes[0]}")
    return bad, flags


def ceiling(hunt):
    return hunt["budget_eur"]["max"] * (1 + hunt["budget_eur"]["stretch_pct"] / 100)


def above(row, hunt):
    return f"above the ceiling {ceiling(hunt):.0f} €: {row['price_eur']:.0f} €"


def shop(row, hunt):
    """The rules that also bind shop offers, read from the title and the note saved with the offer."""
    bad, flags = variant(norm(row["title"]), norm(row["description"]), hunt)
    if row["price_eur"] and row["price_eur"] > ceiling(hunt):
        bad.append(above(row, hunt))
    if not hunt["allow_shipping_shop"]:
        bad.append("shop: delivery from shops is not allowed")
    return [b for b in bad if b.startswith(HARD)], flags + [b for b in bad if not b.startswith(HARD)]


MUTE = "the title does not say what it is"
UNCHECKED = "not checked, read it"


def check(row, hunt, median=None):
    """row: dict with the listing's columns. Returns (reject reasons, flags)."""
    bad, flags = [], []
    title, desc = norm(row["title"]), norm(row["description"])
    b, price = hunt["budget_eur"], row["price_eur"]
    groups = hunt["exclude_groups"]

    whole = bool(row.get("detail_at", True))
    for p in hunt["require"]:
        if user(p, title):
            continue
        better, words = corrected(title, hunt)
        if words and user(p, better):
            flags.append(f"{GUESSED}, check: {', '.join(words)}")
        elif names(p, desc):
            swap = every(p, desc[:OPENING], TERMS["swap_near"].search)
            flags.append(f"model only in the text{' about a swap, the seller may only be looking for it' if swap else ', check'}: {p}")
        elif not whole and not desc and (sum(bool(re.search(r"\w", w)) for w in title.split()) < 2 or re.search(r"\d", p) and not re.search(r"\d", title)):
            flags += [MUTE] if MUTE not in flags else []  # some lists carry no text, so only the detail can tell
        else:
            bad.append(f"title lacks: {p}")
    for out, found in zip((bad, flags), variant(title, desc, hunt)):
        out += found
    if find("sold", title):
        bad.append("the title says sold")

    if price is None:
        flags.append("no price given")
    elif price < b["min"]:
        bad.append(f"price {price:.0f} € below the minimum")
    elif price > ceiling(hunt):
        bad.append(above(row, hunt))
    elif price > b["max"]:
        flags.append(f"over budget by {price - b['max']:.0f} €")
    if price is not None and median and price < 0.6 * median:
        flags.append("suspiciously cheap")

    if row["condition"] not in hunt["conditions"] and row.get("detail_at"):  # before the detail it is only a guess
        bad.append(f"condition {row['condition']} not wanted")
    if row["condition"] != "refurb" and "refurb" not in hunt["conditions"] and only_text_says_refurb(row):
        flags.append("the text mentions a refurbished item, check the condition")
    if "wanted" in groups and TERMS["wanted"].search(title):
        bad.append("wanted, not for sale")
    elif "wanted" in groups and TERMS["wanted"].search(desc):
        flags.append("maybe wanted, not for sale")
    if "accessories" in groups and (w := find("accessories", title)):
        flags.append(f"accessory word in the title: {w}")
    if "broken" in groups:
        if row["broken"]:
            bad.append("the seller marks it as broken")
        elif w := find("broken", title):  # words cannot tell "defekt" from "nicht nur defekt", so a reader decides
            flags.append(f"damage word in the title: {w}")
        elif w := find("broken", desc):
            flags.append(f"the text mentions: {w}")
    if w := find("scam", f"{title}\n{desc}"):
        flags.append(f"scam pattern: {w}")
    if w := find("off_site", f"{title}\n{desc}"):
        flags.append(f"contact outside the site: {w}")
    if row["warranty_months"] is None and find("warranty_any", f"{title}\n{desc}"):
        flags.append("mentions a warranty, check how long")
    if row["state"] == "reserved":
        flags.append("reserved")

    for label, p in hunt["ask"].items():
        if user(p, f"{title}\n{desc}") and not every(p, f"{title}\n{desc}", lambda before: negated(before, "denies_next")):
            flags.append(f"ask about: {label}")

    km, inside, zone = zone_distance(row, hunt)
    if inside is False:
        if hunt["allow_shipping_private"] and row["ships"] != 0:  # NULL = unknown
            flags.append(f"outside your zones, {max(1, round(km))} km past the edge ({zone})")
        else:
            bad.append(f"outside your zones, {max(1, round(km))} km past the edge ({zone}), no delivery")
    elif inside is None and not hunt["allow_shipping_private"] and row.get("detail_at"):
        bad.append(f"place unknown, check it: {quote(row['location'], 40)}" if row.get("location") else
                   "place unknown, pickup inside a zone cannot be confirmed")
    if row["protected_payment"] and row["market"] != hunt["home"] and not inside:
        flags.append("protected payment: check that it works across the border")
    return bad, flags


def queries(hunt, market=None):
    """The words to search with: the ones for that country, or all of them. A plain list serves every country."""
    q = hunt["queries"]
    if isinstance(q, list):
        return q
    if market and market not in q:
        raise ValueError(f"queries: no words for the market {market}")
    return q[market] if market else list(dict.fromkeys(w for ws in q.values() for w in ws))


def similar(titles, hunt):
    """How many of a seller's titles are the thing we hunt for."""
    ts = [norm(t) for t in titles]
    if hunt["require"]:
        return sum(all(user(p, t) for p in hunt["require"]) for t in ts)
    return sum(any(all(w in t for w in norm(q).split()) for q in queries(hunt)) for t in ts)


def words_match(a, b):
    """The titles say the same in any order. One word more, such as another colour, makes it another piece."""
    a, b = (re.findall(r"\d+|[^\W\d_]+", t) for t in (a, b))
    if sorted(w for w in a if w.isdigit()) != sorted(w for w in b if w.isdigit()):
        return False
    return all(any(fuzz.ratio(w, v) >= 85 and not opposite(w, v) for v in ys) for xs, ys in ((a, b), (b, a)) for w in xs)


def opposite(a, b):
    """funkčný and nefunkčný, used and unused"""
    return any(x[:2] in ("ne", "un", "in") and not y.startswith(x[:2]) and fuzz.ratio(x[2:], y) >= 85 for x, y in ((a, b), (b, a)))


# at most two digits before the thousands: in "410 650 eur" the 410 may count something else
AMOUNT = r"(?<!\d)(?:\d{1,2}(?:[ .]\d{3})+|\d+)(?:,\d{1,2})?(?!\d)"
PRICED = re.compile(rf"\b(?:cena|preis|pris|vb)\W{{0,3}}{AMOUNT}|{AMOUNT} ?(?:€|eur\b|euro?\b|kc\b|czk\b|kr\b|dkk\b)|{AMOUNT},-")


@functools.cache
def digits(s):
    """The numbers that tell two items apart. A price in the text changes with every repost."""
    return sorted(re.findall(r"\d+", PRICED.sub(" ", s)))


@functools.cache
def in_order(s):
    return " ".join(sorted(s.split()))


def alike(a, b, least):
    """Two normalised texts say the same in any order."""
    return fuzz.ratio(in_order(a), in_order(b), score_cutoff=least) > 0


@functools.cache
def wording(s, price):
    """The whole text without its price, which changes with every repost. In "bateria 85 500 eur" of an ad for 500 the 85 stays."""
    def cut(m):
        lead, _, rest = re.search(r"\d[\d .]*", m[0])[0].strip().partition(" ")
        return f" {lead} " if rest and float(re.sub(r"\D", "", lead + rest)) > 3 * price else " "
    return " ".join(PRICED.sub(cut, norm(s)).split())


def alike_but_text(a, b):
    """The same title, numbers in it and price."""
    pa, pb = a["price_eur"], b["price_eur"]
    return pa is not None and pb is not None and abs(pa - pb) <= 0.05 * max(pa, pb) and words_match(norm(a["title"]), norm(b["title"]))


def one_seller(a, b):
    return a["seller_key"] == b["seller_key"] != ""


def own_words(r):
    return wording(r["description"], max(r["price"] or 0, r["price_eur"] or 0))


def same_offer(a, b):
    """One item advertised twice, beyond doubt: everything matches, to the last word of the text. The rest is for maybe_same."""
    ta, tb = own_words(a), own_words(b)
    return ta == tb != "" and (len(ta) >= 80 or one_seller(a, b)) and alike_but_text(a, b)


def covers(a, b):
    """May the reader see only the ad a, or its verdict, instead of the ad b?"""
    if a["market"] != b["market"] or a["condition"] != b["condition"] or not same_offer(a, b):
        return False
    return one_seller(a, b) or a["verdict"] in ("scam", "new", "candidate", "top")  # another seller's copy of a refused ad may be nearer


def clash(a, b):
    """Each names a number the other does not: 128 and 256 GB, 410 and 980 cycles."""
    a, b = set(digits(a)), set(digits(b))
    return bool(a - b and b - a)


def maybe_same(a, b, photos=0):
    """Much matches, but something does not. Somebody has to compare the two."""
    pa, pb = a["price_eur"], b["price_eur"]
    if pa is None or pb is None or abs(pa - pb) > 0.25 * max(pa, pb):
        return False
    ta, tb = norm(a["description"]), norm(b["description"])
    short, own = min(len(ta), len(tb)) < 80, one_seller(a, b)
    if (own or photos >= 2 or short and ta and tb and alike(ta, tb, 90)) and not clash(ta, tb) and alike_but_text(a, b):
        return True
    if own and not words_match(norm(a["title"]), norm(b["title"])):
        return False  # a dealer writes one text under many items
    return not short and not clash(norm(a["title"]), norm(b["title"])) and alike(ta, tb, 75)
