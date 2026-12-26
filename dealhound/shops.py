"""Which shops were checked for a hunt, and the research prompt for expensive purchases."""
import datetime as dt
import json
import re
from pathlib import Path
from urllib.parse import quote, urlsplit

import yaml

from .hunt import queries

SHOPS = yaml.safe_load((Path(__file__).parent / "rules" / "shops.yaml").read_text(encoding="utf8"))
FRESH_HOURS = 48
CONDITION = {"new": "new", "open_box": "open box", "refurb": "refurbished", "used": "used"}
COUNTRY = {"sk": "Slovakia", "cz": "Czechia", "at": "Austria", "dk": "Denmark", "de": "Germany"}


def recent(at):
    return bool(at) and dt.datetime.now().astimezone() - dt.datetime.fromisoformat(at) < dt.timedelta(hours=FRESH_HOURS)


def name(text):
    """Our name of the shop, or the address of one we do not list (nay.sk)."""
    text = text.casefold().removeprefix("www.")
    known = [s["name"] for s in SHOPS if s["name"].casefold() == text] or [s["name"] for s in SHOPS if s["host"] == text]
    if len(known) > 1:
        raise ValueError(f"{text} is in the list more than once, write the name: {', '.join(known)}")
    if not known and not re.fullmatch(r"([a-z0-9-]+\.)+[a-z]{2,}", text):
        raise ValueError(f"unknown shop {text}; write its address (nay.sk) or a name from the list: {', '.join(s['name'] for s in SHOPS)}")
    return known[0] if known else text


def table(con, hunt):
    """([(what we know, [(query, address)])] checked in the last two days, the same for the others)."""
    marks = {r["shop"]: r for r in con.execute("SELECT * FROM shop_checks")}
    offers = [(f".{urlsplit(r['url']).hostname or ''}", r["verified_at"], r["market"], r["condition"]) for r in con.execute("SELECT url, verified_at, market, condition FROM listings WHERE platform IN ('shop','manual')")]
    runs = [(json.loads(r["status"]), r["finished"]) for r in con.execute("SELECT status, finished FROM runs WHERE finished IS NOT NULL")]
    done, todo = [], []
    for s in SHOPS:
        if s.get("provider") in hunt["skip"] or s["market"] not in hunt["markets"] or not set(s["conditions"]) & set(hunt["conditions"]):
            continue
        links = [(q, s["url"].replace("{q}", quote(q, safe=""))) for q in queries(hunt, s["market"])][:None if "{q}" in s["url"] else 1]
        shared = sum(x["host"] == s["host"] for x in SHOPS) > 1  # one site, several countries or conditions
        head = f"{s['name']} ({', '.join(CONDITION[c] for c in s['conditions'])}{'; mostly ' + s['sells'] if 'sells' in s else ''})"
        seen = [(at, f"verified offer ({CONDITION[c]})") for h, at, m, c in offers if h.endswith("." + s["host"]) and (not shared or m == s["market"] and c in s["conditions"])]
        if m := marks.get(s["name"]):
            seen.append((m["at"], m["note"] or "no note"))
        seen = [(dt.datetime.fromisoformat(at), why) for at, why in seen if recent(at)]
        if seen:
            at, why = max(seen)
            done.append((f"{head}: {at:%d. %m. %H:%M}, {why}", links))
        else:
            read = [at for st, at in runs if st.get(s.get("provider"), "").endswith(", ok") and recent(at)]
            todo.append((f"{head}, " + (f"prices read by the program {dt.datetime.fromisoformat(max(read)):%d. %m. %H:%M}, only leads, check them on the page" if read else
                                        "open it by hand" if s["check"] == "manual" else "an agent may try it"), links))
    ours = {s["name"] for s in SHOPS}
    done += [(f"{n}: {dt.datetime.fromisoformat(m['at']):%d. %m. %H:%M}, {m['note'] or 'no note'}", []) for n, m in marks.items() if n not in ours and recent(m["at"])]
    return done, todo


def brief(hunt):
    """A prompt for a deep research tool, filled in from hunt.yaml."""
    b, years = hunt["budget_eur"], hunt["value"]["horizon_years"]
    span = f"{years:g} {'year' if years == 1 else 'years'}"
    return f"""I am buying: {' or '.join(queries(hunt))}. Budget up to {b['max']:g} €, I want to use it for {span}.
Countries: {', '.join(COUNTRY.get(m, m.upper()) for m in hunt['markets'])}; I live in: {COUNTRY.get(hunt['home'], hunt['home'].upper())}. Condition: {', '.join(CONDITION[c] for c in hunt['conditions'])}.

Find out the following and give a link and a date with every claim:
1. Usual prices of a new, open-box, refurbished and used one in these countries.
2. Known faults, how to spot them on a photo and at pickup, and what repairs cost.
3. Lifetime, end of support by the maker and availability of parts.
4. The resale value after the time I want to use it.
5. Solid sellers of refurbished and open-box items, their warranty and home delivery.
6. Typical scams with this product.
7. Better alternatives at the same price, other models included.

Keep measured data apart from opinions. Write down what cannot be verified as unknown."""
