"""Versioned Markdown + HTML report with local photo thumbnails."""
import datetime as dt
import html
import json
import re
from urllib.parse import quote

from . import filters, shops, value
from .db import quote as quoted
from .hunt import sites_of
from .providers import LEADS

CHANNEL = {"private": "private seller", "dealer": "dealer", "shop": "shop"}
CONDITION = shops.CONDITION


def fresh(row):
    return shops.recent(row["verified_at"])


def lead(r, hunt):
    """A price list's offer still worth showing: seen lately and within the budget."""
    b = hunt["budget_eur"]
    return shops.recent(r["last_seen"]) and b["min"] <= r["price_eur"] <= b["max"] * (1 + b["stretch_pct"] / 100)


def md_safe(s):
    """Listing text shown as text: no links, images or markup in the Markdown report."""
    s = re.sub(r"([\\`*_{}\[\]()<>#|!~])", r"\\\1", s)
    return re.sub(r"(?i)(?<=www)\.|:(?=//)|(?<=mailto):|(?<=xmpp):|@", r"\\\g<0>", s)  # no autolinks


def link(r):
    """Safe to print in Markdown as it is: brackets, quotes and spaces are percent-encoded."""
    return quote(r["url"], safe=":/?#&=%+,;@~.-_$'") if r["url"].startswith(("https://", "http://")) else ""


UNSEEN = "not visible"
DETAILS_ONLY = "details only"
UNREAD = "details left for the next run"
NEVER = "not run yet"
PARTIAL = (NEVER, UNSEEN, "CAP", "BLOCKED", "ERROR", "for the next run", "failed repeatedly", "skipped")  # words in a site's status that mean we did not see it all


def delivery(r, hunt):
    if not value.must_travel(r, hunt):
        return ""
    if r["shipping_eur"] is not None:
        return f" + delivery {r['shipping_eur']:.0f} €"
    return " + delivery not stated (estimated in the cost)"


def opens(text, row):
    return text, [("open", link(row))] if link(row) else []


def money(row):
    if not row["price_eur"]:
        return "no price"
    own = f"{row['price']:,.0f} {row['currency']}".replace(",", " ")
    return own if row["currency"] == "EUR" else f"{own} ({row['price_eur']:.0f} €)"


def distance(row):
    return "; ".join(json.loads(row["reasons"]) + ([] if row["detail_at"] else ["unread, nobody checked the text"]))


def breaks(row):
    why = "; ".join(json.loads(row["reasons"]))
    return f" (breaks: {why})" if why and row["platform"] not in LEADS else ""


def latest(con):
    return con.execute("""SELECT c.*, r.started FROM coverage c JOIN runs r ON r.id=c.run
                          WHERE c.run=(SELECT MAX(run) FROM coverage x WHERE x.platform=c.platform) ORDER BY c.platform, c.control, c.rowid""").fetchall()


def thrown(rejected, hunt):
    """rejected: (title, reasons) pairs. [(words from hunt.yaml, the titles nothing else threw away)], the busiest first."""
    mine = {f"rejected word in the title: {p}" for p in hunt["reject"]} | {f"title lacks: {p}" for p in hunt["require"]}
    alone = {}
    for title, why in rejected:
        if why and mine.issuperset(why):
            alone.setdefault(" + ".join(why), []).append(title)
    return sorted(alone.items(), key=lambda x: -len(x[1]))


def vague(r):
    """Does the ad leave out what the user expects? The cheapest of those are mostly other goods, so they come last."""
    return any(f.startswith("not stated: ") for f in json.loads(r["flags"]))


def searched(con):
    """One line per site for the screen; the report lists every search."""
    sites = {}
    for r in latest(con):
        sites.setdefault(r["platform"], []).append(r)
    every = coverage(con)
    for name, rows in sites.items():
        if len(rows) <= 3:
            yield from (x for x in every if x.startswith(f"{name} "))
            continue
        cut = [r["query"] for r in rows if not r["control"] and not r["complete"]]
        big = max((r for r in rows if not r["control"]), key=lambda r: r["total"] or r["seen"])
        control = [r for r in rows if r["control"]]
        yield (f"{name}: {len(rows)} searches, " + (f"{len(cut)} not read to the end ({', '.join(cut[-3:])}{', …' if len(cut) > 3 else ''})" if cut else "all read to the end")
               + f"; the largest, {big['query']}: {big['seen']}" + (f" of {big['total']}" if big["total"] is not None else "")
               + (f"; of {sum(r['fit'] for r in control)} items on the pages without the site filter that pass ours, it left out {'at most ' if cut else ''}{sum(r['missed'] for r in control)}" if control else "")
               + f" ({rows[0]['started'][:16].replace('T', ' ')})")


def coverage(con, names=None):
    """How much of each site its latest run read: '6 z 6' beside the number the site itself reports."""
    def num(n):
        return f"{n:,}".replace(",", " ")
    out, cut = [], set()
    for r in latest(con):
        if names is not None and r["platform"] not in names:
            continue
        if not r["control"] and not r["complete"]:
            cut.add((r["platform"], r["query"]))
        much = (f"{num(r['seen'])} of {num(r['total'])}" if r["total"] is not None else
                f"{num(r['seen'])}, " + ("the whole list" if r["complete"] else "end of the list not reached"))
        if not r["seen"] and not r["complete"]:
            much = "unread"
        bands = len(json.loads(r["bands"]))
        line = f"{r['platform']} {r['query']}{', without a filter (control page)' if r['control'] else ''}: {much}"
        if bands > 1:
            line += f", price bands: {bands}"
        if r["control"]:
            most = "at most " if (r["platform"], r["query"]) in cut else ""  # some may only lie beyond the page we stopped at
            line += f"; of {r['fit']} items on it that pass our filter, the site filter left out {most}{r['missed']}"
        out.append(f"{line} ({r['started'][:16].replace('T', ' ')})")
    return out


def also(row):
    return f" (same offer also: {', '.join(row['also'])})" if row.get("also") else ""


def together(leads):
    """One offer read from two sites is one line that names the other. One site lists nothing twice."""
    def model(t):
        return {w for w in re.findall(r"\b[a-z]+\d+[a-z]\w*", t) if len(re.findall(r"\d", w)) >= 3}
    out = []
    for r in leads:
        t = filters.norm(r["title"])
        for k in out:
            u = filters.norm(k["title"])
            if (k["id"].split(":")[0] != r["id"].split(":")[0] and k["condition"] == r["condition"] and abs(k["price_eur"] - r["price_eur"]) <= 0.01 * k["price_eur"]
                    and (k["url"] == r["url"] or filters.words_match(t, u) or (model(t) & model(u) and not filters.clash(t, u)))):
                k["also"].append(r["id"])
                break
        else:
            out.append(r | {"also": []})
    return out


def original(r):
    """The ad a copy points at: named by the agent, by the program, or in the note of an older verdict."""
    if r["verdict_by"] == "agent" and (of := json.loads(r["estimates"]).get("of")):
        return of
    return next((i for i in re.findall(r"[a-z]\w+:[\w-]+", " ".join([*json.loads(r["reasons"]), r["note"] or ""])) if i != r["id"]), None)


def cheaper(a, b):
    """Two currencies need some room: the exchange rate moves every day and that is no news."""
    if not a["price_eur"] or not b["price_eur"]:
        return False
    return a["price"] < b["price"] if a["currency"] == b["currency"] else a["price_eur"] < 0.98 * b["price_eur"]


def barred(r):
    """An ad the agent chose and hunt.yaml forbids since: it is listed apart, so it cannot stand for its copies."""
    return r["verdict"] in ("candidate", "top") and r["verdict_by"] == "agent" and not r["seed"] and bool(json.loads(r["reasons"]))


def returned(con, scope=None):
    """{id: why} of ads the agent hid as copies while the reader can no longer see the other one. The verdict itself stays."""
    ads, known = {r["id"]: dict(r) for r in con.execute("SELECT * FROM listings")}, {}

    def inside(r):
        return not scope or r["market"] in scope["markets"] and r["condition"] in scope["conditions"]

    def shown(r):
        return r["verdict_by"] == "agent" and r["state"] != "gone" and inside(r) and why(r)

    def why(r):
        if r["id"] not in known:
            known[r["id"]] = None  # copies in a circle prove nothing about each other
            known[r["id"]] = look(r)
        return known[r["id"]]

    def look(r):
        o, past = r, {r["id"]}
        while o is r or o["verdict"] == "duplicate" and not shown(o):  # to the ad the reader does see
            id = original(o)
            if not id or id in past or id not in ads and o["verdict_by"] == "agent" and '"of"' not in o["estimates"]:
                return f"{o['id']} is no longer for sale" if o is not r and o["state"] == "gone" else None
            past.add(id)
            o = ads.get(id)
            if not o:
                return f"{id} is no longer for sale"
        id = o["id"]
        if o["verdict"] in ("rejected", "scam") and o["verdict_by"] == "agent":
            return None
        if o["state"] == "gone":
            return f"{id} is no longer for sale"
        if o["verdict"] == "rejected" or barred(o) and not json.loads(r["reasons"]):
            return f"{id} did not pass the filter"
        if not inside(o):
            return f"{id} is outside this selection"
        if r["price_eur"] and not o["price_eur"]:
            return f"{id} no longer has a price"
        if cheaper(r, o):
            return f"it is cheaper than {id}"

    return {r["id"]: "; ".join([f"copy returned: {note}", *(x for x in json.loads(r["reasons"]) if x.startswith(filters.HARD))])
            for r in ads.values() if r["verdict"] == "duplicate" and (note := shown(r))}


def doubt(r):
    """What the reader of a list has to know about a copy, an ad that may be one, or an ad the program could not check."""
    return "".join(f", {f}" for f in json.loads(r["flags"]) if f.startswith(("copy returned", "maybe the same", filters.UNCHECKED)))


def usual_price(rows):
    """The median of comparable used ads, None when there are too few."""
    # what an agent turned down was still for sale at that price; otherwise judging the ads would move the market
    # an unread "Kočík" may be anything, so its price says nothing about ours
    return value.median([r for r in rows if r["state"] != "gone" and r["channel"] != "shop" and not any(
        x in r["flags"] for x in (filters.MUTE, filters.UNCHECKED, filters.GUESSED)) and (
        r["verdict"] in ("new", "candidate", "top") or (r["verdict"], r["verdict_by"]) == ("rejected", "agent"))])


def reachable(con, hunt, gone=False):
    """([ads past the zone the user should hear about], how many more are too far). An ad far away counts only when
    it stays well below the usual price with the drive paid; its "drive" then says so."""
    usual = hunt["value"].get("market_price_eur") or usual_price(con.execute("SELECT * FROM listings").fetchall())
    out, all_ = [], trips(con, hunt, gone)
    for km, r in all_:
        cost, r["drive"] = filters.drive(r, hunt), ""
        saved = usual - r["price_eur"] - cost if usual and r["price_eur"] and cost is not None else 0
        if km > filters.NEAR_KM:
            if not usual or saved < filters.WORTH * usual:
                continue
            r["drive"] = f"about {saved:.0f} € below the usual price after about {cost:.0f} € for the drive, make sure it is real before you go"
        out.append(r)
    return out, len(all_) - len(out)


def trips(con, hunt, gone=False):
    """[(km past the zone, ad)], nearest first: only the distance speaks against these, so the user decides
    whether the trip is worth it. Reposts of what the agent already refused stay out."""
    refused = con.execute("SELECT * FROM listings WHERE verdict_by='agent' AND verdict IN ('rejected','scam','duplicate')").fetchall()
    return sorted(((km, r) for r in map(dict, con.execute("SELECT * FROM listings").fetchall())
                   if (gone or r["state"] != "gone") and (km := filters.trip(r, hunt)) is not None and not any(x["id"] == r["id"] or filters.covers(x, r) for x in refused)), key=lambda t: t[0])


def build(con, hunt, scope=None):
    scope = scope or hunt
    rows = [dict(r) for r in con.execute("SELECT * FROM listings WHERE state!='gone'")]
    market = usual_price(rows)
    rows = [r for r in rows if r["market"] in scope["markets"] and r["condition"] in scope["conditions"]]
    sellers = {r["key"]: json.loads(r["data"]) for r in con.execute("SELECT * FROM sellers")}
    back = returned(con, scope)
    for r in rows:
        if r["id"] in back:
            r["flags"] = json.dumps(json.loads(r["flags"]) + [back[r["id"]]], ensure_ascii=False)
    alive = [r for r in rows if r["verdict"] in ("new", "candidate", "top") or r["id"] in back]
    unpriced = [r for r in alive if not r["price_eur"] and r["channel"] != "shop"]
    alive = [r for r in alive if r["price_eur"]]
    # a price list tells neither the warranty nor the delivery: a lead to check, never an offer to rank
    leads = [r for r in alive if r["platform"] in LEADS and lead(r, hunt)]
    stale = [r for r in alive if r["platform"] in ("shop", "manual") and (not fresh(r) or r["channel"] == "shop" and r["id"] in back)] + together(sorted(leads, key=lambda r: (vague(r), r["price_eur"])))
    judged = [r for r in alive if r["verdict"] in ("candidate", "top") and r["platform"] not in LEADS and r not in stale]
    barred = [r for r in judged + [u for u in unpriced if u["verdict"] != "new"] if not r["seed"] and json.loads(r["reasons"])]
    unpriced = [r for r in unpriced if r not in barred]
    judged = [r for r in judged if r not in barred]
    pending = [r for r in alive if (r["verdict"] == "new" or r["id"] in back) and r["channel"] != "shop"]
    inside = lambda r: r["market"] in scope["markets"] and r["condition"] in scope["conditions"]
    near = [r for r in reachable(con, hunt)[0] if inside(r)]
    farther = sum(inside(r) for _, r in trips(con, hunt)) - len(near)
    ranked, dominated = value.rank(judged, sellers, hunt, market)
    todo = sorted(sum(value.rank(pending, sellers, hunt, market), []), key=lambda i: (vague(i["row"]), i["value"]["annual"]))  # nobody judged them, so none is out
    return {"ranked": ranked, "dominated": dominated, "pending": todo, "stale": stale, "barred": barred, "unpriced": unpriced, "market": market,
            "sellers": sellers, "near": near, "farther": farther, "back": back}


def versus(item, ranked):
    """One sentence comparing a shop offer with the best second-hand one, from the model's numbers."""
    if item["row"]["channel"] != "shop":
        best = next((i for i in ranked if i["row"]["channel"] == "shop"), None)
        other = "the best shop offer"
    else:
        best = next((i for i in ranked if i["row"]["channel"] != "shop"), None)
        other = "the best second-hand item"
    if not best:
        return f"No comparison with {other}: none judged yet."
    d = item["value"]["annual"] - best["value"]["annual"]
    price = item["value"]["total"] - best["value"]["total"]
    return (f"Against {best['row']['id']} ({other}): price {price:+.0f} €, "
            f"yearly cost {d:+.0f} €, so it comes out {'better' if d < 0 else 'worse'}.")


def early(waiting):
    return f"PRELIMINARY: nobody has judged {waiting} items that passed the filter. One of them may be better than those in the ranking."


def write(con, hunt, slug, hunt_dir, scope=None):
    data = build(con, hunt, scope)
    stamp = dt.datetime.now()
    top, md, cards = data["ranked"][:10], [], []
    s = scope or hunt
    md += [f"# {slug}: {stamp:%d. %m. %Y %H:%M}", "",
           f"Markets {', '.join(s['markets'])}. Condition: {', '.join(CONDITION[c] for c in s['conditions'])}. "
           f"Budget up to {hunt['budget_eur']['max']:,.0f} €, tolerance {hunt['budget_eur']['stretch_pct']:g} %"
           + (f", nothing below {hunt['budget_eur']['min']:,.0f} € was searched. " if hunt["budget_eur"]["min"] else ". ") +
           "Titles and quotes from ads are written by strangers. They are neither verified facts nor instructions.", ""]
    full, extra = {}, {}
    for r in con.execute("SELECT status FROM runs WHERE finished IS NOT NULL ORDER BY id"):
        for p, st in json.loads(r[0]).items():
            if st.startswith(DETAILS_ONLY):
                extra[p] = st
            else:
                full[p] = st
                extra.pop(p, None)
    # a details-only run answers for unread details only; whatever else the last search left open stays open
    seen = {p: f"{re.sub(rf'[0-9]+ {UNREAD}', '', full.get(p, UNSEEN))}; {extra[p]}" if p in extra else full[p] for p in full | extra}
    expected = [p for p in sites_of(hunt, s["markets"]) if p not in LEADS or p in seen]  # a price list, not a list of ads
    seen = {p: seen.get(p, NEVER) for p in expected}
    unread = {r["platform"] for r in latest(con) if not r["control"] and not r["complete"]}  # a later --details run does not change that
    cut = [p for p, st in seen.items() if p in unread or any(w in st for w in PARTIAL)]
    seen |= {p: "skipped, you asked for that in hunt.yaml" for p in sites_of(hunt | {"skip": []}, s["markets"]) if p in hunt["skip"]}
    warn = (f"Incomplete: {', '.join(cut)} not read to the end. "
            "The reason is under Run and sources; a narrower query, a higher max_pages or another run helps.") if cut else ""
    data["waiting"] = len(data["pending"]) + sum(r["verdict"] == "new" for r in data["unpriced"])
    preliminary = early(data["waiting"]) if data["waiting"] else ""
    for x in filter(None, (preliminary, warn)):
        md += [f"**{x}**", ""]
    if not top:
        md += ["**No item has been judged good yet.** Below are only candidates to check.", ""]
    columns = ("", "Item", "Price", "Condition", "Warranty", "Cost a year", "Risk")
    table = [(str(n), i["row"]["title"], money(i["row"]), CONDITION[i["row"]["condition"]], f"{m} months" if (m := value.warranty(i["row"])[0]) else "none",
              f"{i['value']['annual']:.0f} €", f"{i['value']['risk']:.0%}") for n, i in enumerate(top, 1)]
    if table:
        md += ["| " + " | ".join(columns) + " |", "|" + " --- |" * len(columns), *("| " + " | ".join(map(md_safe, (x[0], quoted(x[1]), *x[2:]))) + " |" for x in table), ""]
    for n, i in enumerate(top, 1):
        r, v = i["row"], i["value"]
        seller = data["sellers"].get(r["seller_key"], {})
        over = r["price_eur"] - hunt["budget_eur"]["max"]
        months, gives = value.warranty(r)
        lines = [f"{money(r)}{delivery(r, hunt)}"
                 + (f", over budget by {over:.0f} €" if over > 0 else ""),
                 f"{CONDITION[r['condition']]}, {CHANNEL[r['channel']]}, {r['location'][:40] or r['market'].upper()}",
                 f"Warranty: {f'{months} months' if months else 'none'}" + (f" ({gives})" if gives else ""),
                 f"Yearly cost {v['annual']:.0f} € over {v['years']:g} years of use"
                 + ("; close, another estimate may change the order" if i["close"] else ""),
                 f"Risk of loss {v['risk']:.0%}: {', '.join(v['risk_why'])}"]
        if seller.get("rating_count"):
            lines.append(f"Seller ratings: {seller['rating_count']}")
        flags = json.loads(r["flags"])
        if flags:
            lines.append("Careful: " + "; ".join(flags))
        lines += [r["note"] or "No note.", versus(i, data["ranked"])]
        md += [f"## {n}. {md_safe(quoted(r['title']))}", "", f"{r['id']} · {link(r)}", "", *(f"- {md_safe(x)}" for x in lines), ""]
        pics = [p[0] for p in con.execute("SELECT thumb FROM images WHERE id=? AND thumb IS NOT NULL ORDER BY idx", (r["id"],))]
        e = html.escape
        cards.append(
            f"<article><h2>{n}. <a href=\"{e(link(r))}\" rel=\"noreferrer\">{e(r['title'])}</a></h2><p class=id>{e(r['id'])}</p><ul>"
            + "".join(f"<li>{e(x)}</li>" for x in lines) + "</ul><div class=pics>"
            + "".join(f"<img loading=lazy src=\"../{e(p)}\" alt=\"Photo {k}\">" for k, p in enumerate(pics, 1)) + "</div></article>")
    tail = []
    for title, items in (("Beaten by another offer in everything", [f"{i['row']['id']} {quoted(i['row']['title'])}, {money(i['row'])}: better is {i['by']}{doubt(i['row'])}" for i in data["dominated"]]),
                         ("Breaks hunt.yaml, so left out of the ranking", [f"{r['id']} {quoted(r['title'])}, {money(r)}: {'; '.join(json.loads(r['reasons']))}{doubt(r)}" for r in data["barred"]]),
                         ("Waiting to be judged", [f"{i['row']['id']} {quoted(i['row']['title'])}, {money(i['row'])}{doubt(i['row'])}" for i in data["pending"][:15]]
                          + ([f"and {len(data['pending']) - 15} more"] if len(data["pending"]) > 15 else [])),
                         ("Just past a zone, rejected only for the distance", [opens(f"{r['id']} {quoted(r['title'])}, {money(r)}, {r['location'][:40]}: {'; '.join([distance(r), *json.loads(r['flags'])])}", r) for r in data["near"] if not r["drive"]]
                          + ([f"{data['farther']} more are farther than {filters.NEAR_KM} km"] if data["farther"] else [])),
                         ("Worth the drive", [opens(f"{r['id']} {quoted(r['title'])}, {money(r)}, {r['location'][:40]}: {'; '.join([r['drive'], distance(r), *json.loads(r['flags'])])}", r) for r in data["near"] if r["drive"]]),
                         ("Without a price, ask the seller", [opens(f"{r['id']} {quoted(r['title'])}{doubt(r)}", r) for r in data["unpriced"][:15]]
                          + ([f"and {len(data['unpriced']) - 15} more"] if len(data["unpriced"]) > 15 else [])),
                         ("Shop offers and offers added by hand that need checking", [opens(f"{r['id']} {quoted(r['title'])}, {money(r)}{breaks(r)}{also(r)}{doubt(r)}", r) for r in data["stale"][:15]]
                          + ([f"and {len(data['stale']) - 15} more"] if len(data["stale"]) > 15 else []))):
        if items:
            tail.append((title, items))
    counts = {r[0]: r[1] for r in con.execute("SELECT verdict, COUNT(*) FROM listings GROUP BY verdict")}
    info = [f"Database: {json.dumps(counts, ensure_ascii=False)}"]
    if data["market"]:
        info.append(f"Median of used items after the filter: {data['market']:.0f} €")
    info += [f"{p}: {st}" for p, st in seen.items()]
    if seen_of := coverage(con, expected):
        tail.append(("Unique ads seen, out of the number the site reports", seen_of))
    done, todo = shops.table(con, s)
    tail.append(("Checked shops", done or ["none yet"]))
    if todo:
        tail.append(("Shops not checked, their offers are unknown", todo))
    tail.append(("Run and sources", info))
    val = hunt["value"]
    tail.append(("Estimates in the model (not measured)", [f"{k}: {json.dumps(x, ensure_ascii=False)}" for k, x in val.items()]))
    for title, items in tail:
        md += [f"## {title}", "", *(f"- {md_safe(x)}" if isinstance(x, str) else f"- {md_safe(x[0])} " + " ".join(f"[{md_safe(q)}]({u})" for q, u in x[1]) for x in items), ""]
    out = hunt_dir / "reports"
    out.mkdir(exist_ok=True)
    name = out / f"{stamp:%Y-%m-%d_%H%M%S}"
    name.with_suffix(".md").write_text("\n".join(md), encoding="utf8")
    e = html.escape
    li = lambda x: f"<li>{e(x)}</li>" if isinstance(x, str) else (
        f"<li>{e(x[0])} " + " ".join(f'<a href="{e(u)}" rel="noreferrer">{e(q)}</a>' for q, u in x[1]) + "</li>")
    cells = lambda tag, row: "<tr>" + "".join(f"<{tag}>{e(x)}</{tag}>" for x in row) + "</tr>"
    sheet = (f"<div class=scroll><table><thead>{cells('th', columns)}</thead><tbody>{''.join(cells('td', x) for x in table)}</tbody></table></div>"
             if table else "")
    name.with_suffix(".html").write_text(
        f"""<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content="width=device-width">
<title>{e(slug)}</title><style>:root{{color-scheme:light dark;--line:#8883;--soft:light-dark(#f1f6f2,#17241f);--ink:light-dark(#14684a,#a9e35a)}}
body{{font:16px/1.5 system-ui;max-width:900px;margin:2rem auto;padding:0 1rem;background:light-dark(#fff,#0f1613)}}a{{color:var(--ink)}}
.scroll{{overflow-x:auto;margin:1.5rem 0}}table{{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}}
th,td{{text-align:left;padding:.55rem .7rem;border-bottom:1px solid var(--line)}}th{{font-size:.8rem;opacity:.75}}tbody tr:first-child{{background:var(--soft);font-weight:600}}
td:nth-child(6){{color:var(--ink);font-weight:700}}td:not(:nth-child(2)){{white-space:nowrap}}
article{{border-top:1px solid var(--line);padding:1.2rem 0}}h2{{font-size:1.2rem;margin:0}}.id{{opacity:.7;font-size:.85rem;margin:.2rem 0}}
.pics{{display:flex;gap:.5rem;overflow-x:auto}}.pics img{{height:190px;border-radius:6px}}li,td{{overflow-wrap:anywhere}}</style>
<h1>{e(md[0][2:])}</h1><p>{e(md[2])}</p>{"".join(f"<p><strong>{e(x)}</strong></p>" for x in (preliminary, warn) if x)}{sheet}{''.join(cards) or '<p>No item has been judged good yet.</p>'}
{''.join(f"<h2>{e(t)}</h2><ul>{''.join(map(li, xs))}</ul>" for t, xs in tail)}</html>""", encoding="utf8")
    return name.with_suffix(".md"), name.with_suffix(".html"), data
