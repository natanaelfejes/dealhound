"""Loads and validates hunts/<slug>/hunt.yaml merged over its checklist's defaults."""
import os
import re
from pathlib import Path

import regex
import yaml

from .db import home, one_line
from .filters import queries
from .providers import MARKETS, REGISTRY

CONDITIONS = ["new", "open_box", "refurb", "used"]
CHECKLISTS = Path(__file__).parent / "checklists"
GROUPS = ["accessories", "broken", "wanted"]
DEFAULTS = {
    "markets": ["sk", "cz", "at"], "skip": [], "conditions": CONDITIONS, "zones": [], "home": "sk",
    "allow_shipping_private": True, "allow_shipping_shop": True,  # private = every seller on a classifieds site
    "require": [], "reject": [], "expect": [], "exclude_groups": GROUPS, "checklist": "generic",
    "max_pages": 6, "max_details": None, "max_requests": None,  # None = as many as the hourly and daily limits allow
    "price_split": False, "portal_filters": {},
    "fx": {}, "facts": {}, "ask": {}, "value": {},
}
VALUE = {
    "horizon_years": 3,
    "shipping_eur": 20,  # stands in for a delivery price nobody stated
    "drive_eur_km": 0.25,  # what a kilometre by car costs, to tell when a far bargain is worth the trip
    "life_years": {"new": 6, "open_box": 5.5, "refurb": 4.5, "used": 4},
    "repair_pct_year": {"new": 0.02, "open_box": 0.03, "refurb": 0.05, "used": 0.07},
    "resale_pct": {"new": 0.5, "open_box": 0.48, "refurb": 0.42, "used": 0.4},
}


def hunt_dir(slug):
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,60}", slug):
        raise ValueError("slug: only small letters, digits and hyphens")
    if slug == "sites":
        raise ValueError("slug: the folder sites is for your own sites")
    return home() / slug


def checklists():
    return sorted(f.stem for f in CHECKLISTS.glob("*.md"))


def checklist(name):
    """Returns (front matter, markdown body)."""
    if name not in checklists():
        raise ValueError(f"no checklist {name}; there are: {', '.join(checklists())}")
    text = (CHECKLISTS / f"{name}.md").read_text(encoding="utf8")
    m = re.match(r"---\n(.*?)\n---\n(.*)", text, re.S)
    return (yaml.safe_load(m[1]) or {}, m[2]) if m else ({}, text)


def several(v):
    """One word may stand for a list of one."""
    return [v] if isinstance(v, str) else list(v or [])


def number(v, least=0, most=1e12):
    return type(v) in (int, float) and least <= v <= most


def pick(values, allowed, what):
    values = several(values)
    bad = [v for v in values if v not in allowed]
    if bad or not values:
        raise ValueError(f"{what}: {bad or 'empty'}; allowed {list(allowed)}")
    return values


def sites_of(hunt, markets):
    """Names of the sites this hunt asks in these countries."""
    return [n for m in markets for n in MARKETS[m] if n not in hunt.get("skip", ())]


def pages(n):
    if type(n) is not int or not 1 <= n <= 50:
        raise ValueError("max_pages must be a whole number 1 to 50")
    return n


def portal_filters(raw):
    """The site's own filter codes, limited to characters that cannot reach another part of the address."""
    if not isinstance(raw, dict):
        raise ValueError("portal_filters: a site and its filters are needed")
    for name, f in raw.items():
        site = REGISTRY[name]() if name in REGISTRY else None
        if not site or site.own is None or not isinstance(f, dict):
            raise ValueError(f"portal_filters: {name} has no filters or they are written wrong; possible {[n for n in REGISTRY if REGISTRY[n]().own is not None]}")
        good = site.accepts(f)
        if not good:
            raise ValueError(f"portal_filters: invalid filter for {name}: {f}")


def parse(text):
    try:
        if any(isinstance(e, yaml.AliasEvent) for e in yaml.parse(text, yaml.SafeLoader)):  # a few nested ones fill the whole memory
            raise ValueError("hunt.yaml: write the value out, an alias (*name) is not supported")
        raw = yaml.safe_load(text)
    except yaml.YAMLError as e:
        raise ValueError(f"hunt.yaml is not valid YAML: {' '.join(str(e).split())}")
    if not isinstance(raw, dict):
        raise ValueError("hunt.yaml: lines such as `queries: [lamp]` are needed")
    return raw


def validate(raw):
    try:
        return checked(raw)
    except (TypeError, AttributeError, OverflowError) as e:
        raise ValueError(f"hunt.yaml: a value has the wrong type ({e})")


def checked(raw):
    if "allow_shipping" in raw:  # the older single switch only ever applied to classifieds
        raw = {"allow_shipping_private": raw["allow_shipping"]} | {k: v for k, v in raw.items() if k != "allow_shipping"}
    if groups := raw.get("exclude_groups"):  # "esim_only" was a phone rule; older files still name it
        raw = raw | {"exclude_groups": [g for g in ([groups] if isinstance(groups, str) else groups) if g != "esim_only"]}
    unknown = set(raw) - set(DEFAULTS) - {"queries", "budget_eur"}
    if unknown:
        raise ValueError(f"hunt.yaml: unknown keys {sorted(unknown)}")
    front, _ = checklist(raw.get("checklist", "generic"))
    h = DEFAULTS | raw
    h["facts"] = front.get("facts", {}) | (raw.get("facts") or {})
    ask = raw.get("ask") or {}
    if not isinstance(ask, dict):
        raise ValueError("ask: a name of the question and a regex are needed")
    h["ask"] = {one_line(str(k)): p for k, p in ((front.get("ask") or {}) | ask).items()}
    for what, k, p in [(w, k, p) for w in ("ask", "facts") for k, p in h[w].items()]:
        try:
            regex.compile(p if isinstance(p, str) else "(")
        except regex.error:
            raise ValueError(f"{what}: {k} has no valid regex")
    if not isinstance(h["fx"], dict) or not all(number(v, 1e-6) for v in h["fx"].values()):
        raise ValueError("fx: a currency and a number above 0 are needed, e.g. {CZK: 24.5}")
    value = dict(VALUE)
    for layer in (front.get("value") or {}, raw.get("value") or {}):
        for k, v in layer.items():
            if k not in VALUE and k != "market_price_eur":
                raise ValueError(f"value: unknown key {k}")
            by_condition = isinstance(VALUE.get(k), dict)
            least = 0.1 if k in ("horizon_years", "life_years") else 0
            if isinstance(v, dict) != by_condition or by_condition and not set(v) <= set(CONDITIONS) or not all(number(x, least) for x in (v.values() if by_condition else [v])):
                raise ValueError(f"value: {k} must be " + (f"numbers from {least} by condition, e.g. {{used: 4}}" if by_condition else f"a number from {least}"))
            value[k] = value[k] | v if by_condition else v
    h["value"] = value
    if not h.get("queries"):
        raise ValueError("hunt.yaml: queries are missing")
    b = h.get("budget_eur") or {}
    if not isinstance(b, dict):
        raise ValueError("hunt.yaml: budget_eur needs max, e.g. {max: 400}")
    b = {"min": 0, "stretch_pct": 10} | b
    if set(b) - {"min", "max", "stretch_pct"}:
        raise ValueError("hunt.yaml: budget_eur knows only max, min and stretch_pct")
    if bad := [k for k, v in b.items() if not number(v)]:
        raise ValueError(f"hunt.yaml: budget_eur: {', '.join(bad)} must be a number from 0")
    if not b.get("max") or b["min"] >= b["max"]:
        raise ValueError("hunt.yaml: budget_eur needs max greater than min")
    h["budget_eur"] = b
    pages(h["max_pages"])
    if h["max_requests"] is not None and (type(h["max_requests"]) is not int or h["max_requests"] < 1):
        raise ValueError("max_requests must be a whole number from 1")
    if h["max_details"] is not None and (type(h["max_details"]) is not int or h["max_details"] < 0):
        raise ValueError("max_details must be a whole number from 0")
    each = h["queries"] if isinstance(h["queries"], dict) else {"sk": h["queries"]}
    if not set(each) <= set(MARKETS) or not all(isinstance(ws, list) and ws and all(isinstance(q, (str, int, float)) and not isinstance(q, bool) and str(q).strip() for q in ws) for ws in each.values()):
        raise ValueError("queries: a list of words is needed, or a list for each market (sk: [...], at: [...])")
    each = {m: [one_line(str(q)) for q in ws] for m, ws in each.items()}
    h["queries"] = each if isinstance(h["queries"], dict) else each["sk"]
    portal_filters(h["portal_filters"])
    for k in ("allow_shipping_private", "allow_shipping_shop", "price_split"):
        if not isinstance(h[k], bool):
            raise ValueError(f"{k} must be true or false")
    if not h["allow_shipping_private"] and not h["zones"]:
        raise ValueError("allow_shipping_private: false needs at least one zone in zones")
    pick([h["home"]], MARKETS, "home")
    h["markets"] = pick(h["markets"], MARKETS, "markets")
    for m in h["markets"]:
        queries(h, m)
    h["skip"] = pick(h["skip"], REGISTRY, "skip") if h["skip"] else []
    h["conditions"] = pick(h["conditions"], CONDITIONS, "conditions")
    h["exclude_groups"] = pick(h["exclude_groups"], GROUPS, "exclude_groups") if h["exclude_groups"] else []
    for k in ("require", "reject", "expect"):
        h[k] = several(h[k])
        for p in h[k]:
            try:
                regex.compile(p if isinstance(p, str) else "(")
            except regex.error as e:
                raise ValueError(f"hunt.yaml: {k}: {p} is not a valid regex" + (f" ({e})" if isinstance(p, str) else ", put it in quotes"))
    for z in h["zones"]:
        if not {"name", "lat", "lon", "radius_km"} <= set(z):
            raise ValueError("zones: name, lat, lon, radius_km are needed")
        if not (number(z["lat"], -90, 90) and number(z["lon"], -180, 180) and number(z["radius_km"])):
            raise ValueError(f"zones: lat, lon and radius_km of {one_line(str(z['name']))} must be numbers, lat up to 90 and lon up to 180")
    h["zones"] = [z | {"name": one_line(str(z["name"]))} for z in h["zones"]]
    return h


def load(slug):
    f = hunt_dir(slug) / "hunt.yaml"
    if not f.exists():
        mine = sorted(p.parent.name for p in home().glob("*/hunt.yaml"))
        raise ValueError(f"hunt {slug} does not exist; start it with `deals new`" + (f"; your hunts: {', '.join(mine)}" if mine else ""))
    if f.is_dir():  # Windows calls reading it a missing permission
        raise ValueError("hunt.yaml: is a folder, not a file")
    try:
        return validate(parse(f.read_text(encoding="utf8")))
    except (ValueError, OSError) as e:
        raise ValueError(str(e) if str(e).startswith("hunt.yaml") else f"hunt.yaml: {e}")
