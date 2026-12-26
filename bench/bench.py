"""Measures the tool on frozen pages. Method and limits: bench/README.md. Real ads stay in BENCH_DATA, never in the repository.

  limits <category>    the price limits in each currency, for whoever searches by hand
  trial <category>     one page per search word, as the skill recommends before a hunt; counted, not kept
  record <category>    run the hunt live, keep every answer of every site (counts against LIMIT and SITE_LIMIT)
  rest <category>      later, once: read the texts the collection left unread; the first result stays in replay-first
  replay <category>    the same hunt from the kept answers, no network
  tolabel <category>   what the two judges get: ads found by hand and by the tool, mixed, without saying by whom
  disputes <category>  ads the two judges see differently, for the owner, without saying who said what
  score <category>     what reached the user, what was lost and where
"""
import argparse
import base64
import collections
import gc
import hashlib
import json
import math
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import unicodedata
import zlib
from pathlib import Path
from types import SimpleNamespace

import httpx
import yaml

HERE, DATA = Path(__file__).parent, Path(os.environ.get("BENCH_DATA") or sys.exit("set BENCH_DATA to the folder with the collected ads, see bench/README.md"))
sys.path.insert(0, str(HERE.parent))
LIMIT, SITE_LIMIT, LOCK = 4000, 1000, threading.RLock()
SITE_LIMITS = {"willhaben.at": 1300}  # reached 1000 in the ninth category; raised to read the texts it had left
SAMPLE = 3  # rejected ads read per site
# first the search, then the texts, as with `deals run` and `deals run --details`; sellers' profiles are not measured, so nobody asks for them
STEPS = {"max_pages": 6, "max_details": 0, "max_requests": 10}, {"max_details": 12, "max_requests": 22}
ORIGINAL = []


def lines(path):
    return [json.loads(s) for s in path.read_text(encoding="utf8").split("\n") if s.strip()] if path.exists() else []


def add(path, row):
    with LOCK, path.open("a", encoding="utf8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def brief(cat):
    return yaml.safe_load((HERE / "categories" / f"{cat}.yaml").read_text(encoding="utf8"))


def key(url, params):
    return f"{url} {json.dumps(params, sort_keys=True, ensure_ascii=False)}"


def recording(http, pages):
    """Every request goes to the ledger first; one over the limit is never sent."""
    ORIGINAL[:] = ORIGINAL or (http.Http.get, http.Http._check)  # a second category must not wrap the first one's recorder
    (get, check), ledger = ORIGINAL, DATA / "ledger.jsonl"
    for k in ("DEALS_PER_HOUR", "DEALS_PER_DAY"):  # the ledger has its own, for all categories together
        os.environ.setdefault(k, "0")

    def room(site):
        sent = collections.Counter(x["site"] for x in lines(ledger))
        if sum(sent.values()) >= LIMIT or sent[site] >= SITE_LIMITS.get(site, SITE_LIMIT):
            raise http.CapReached(f"the benchmark's limit ({sum(sent.values())} in total, {site} {sent[site]})")

    def counted(self, request):
        site = ".".join(request.url.host.split(".")[-2:])
        room(site)
        check(self, request)
        with LOCK:  # the pause in check() let other sites send meanwhile
            room(site)  # one process at a time; a file lock when two should run together
            add(ledger, {"at": time.strftime("%F %T"), "site": site, "url": str(request.url)})

    def kept(self, url, params=None, headers=None, ok=(200,)):
        row = {"key": key(url, params)}
        try:
            r = get(self, url, params, headers, ok)
        except Exception as e:
            if pages:
                add(pages, row | {"error": type(e).__name__, "text": str(e)})
            raise
        if pages:
            add(pages, row | {"status": r.status_code, "url": str(r.url), "type": r.headers.get("content-type", ""),
                              "body": base64.b64encode(zlib.compress(r.content)).decode()})
        return r

    http.Http.get, http.Http._check = kept, counted


def replaying(http, pages):
    kept, missing = collections.defaultdict(list), []
    for row in lines(pages):
        kept[row["key"]].append(row)

    def get(self, url, params=None, headers=None, ok=(200,)):
        with LOCK:
            rows = kept[key(url, params)]
            row = rows.pop(0) if len(rows) > 1 else rows[0] if rows else None
        if not row:
            missing.append(key(url, params))
            raise LookupError("this answer was not recorded")
        if "error" in row:
            raise getattr(http, row["error"], RuntimeError)(row["text"])
        return httpx.Response(row["status"], headers={"content-type": row["type"]}, content=zlib.decompress(base64.b64decode(row["body"])),
                              request=httpx.Request("GET", row["url"]))

    http.Http.get = get
    return missing


def rates():
    """One table for the program, the replay and the person."""
    path = DATA / "rates.json"
    if not path.exists():
        from dealhound import fx
        path.write_text(json.dumps(fx.rates(DATA, {})), encoding="utf8")
    return json.loads(path.read_text(encoding="utf8"))


def limits(cat):
    return {c: [int(eur * rate) for eur in brief(cat)["window"]] for c, rate in rates().items() if c in ("EUR", "CZK", "DKK")}


def hunt(cat, live, trial=False):
    """Runs one category in its own home. The hunt's settings come from hunts/<category>.yaml, written before anything was collected;
    only the price window and the number of requests are the benchmark's."""
    base = DATA / cat
    base.mkdir(parents=True, exist_ok=True)
    home = base / "trial" if trial else DATA / "live" if live else base / "replay"
    if not live and (base / "replay-first").exists():
        sys.exit(f"{cat} was read twice; a replay knows only the first reading and would erase the second")
    if (trial or not live) and home.exists():
        gc.collect()  # Windows cannot delete a database that the previous hunt still holds open
        shutil.rmtree(home)
    (home / cat).mkdir(parents=True, exist_ok=True)
    settings, (lo, hi) = yaml.safe_load((HERE / "hunts" / f"{cat}.yaml").read_text(encoding="utf8")), brief(cat)["window"]
    os.environ["DEALS_HOME"] = str(home)
    from dealhound import cli, http
    from dealhound.providers import REGISTRY
    pages = None if trial else base / "pages.jsonl"
    if live and pages and pages.exists():
        sys.exit(f"{pages} exists; a second collection would mix two moments")
    missing = recording(http, pages) if live else replaying(http, pages)
    sites = {n: REGISTRY[n]() for n in brief(cat)["sites"]}
    for n, step in enumerate(STEPS[:1] if trial else STEPS):
        if n and (texts := brief(cat).get("details")):
            step = {"max_details": texts, "max_requests": texts + 10}
        if not n and (asks := brief(cat).get("search")):
            step = {"max_details": 0, "max_requests": asks}
        settings |= step | {"budget_eur": {"min": lo, "max": hi, "stretch_pct": 0}}
        (home / cat / "hunt.yaml").write_text(yaml.safe_dump(settings, allow_unicode=True), encoding="utf8")
        cli.cmd_run(SimpleNamespace(slug=cat, trial=trial, details=n > 0), sites, rates())
    if live:
        if not trial:
            sample(home / cat / "hunt.sqlite", sites, base / "samples.jsonl")
        sent = collections.Counter(x["site"] for x in lines(DATA / "ledger.jsonl"))
        print(f"\nsent so far: {sum(sent.values())} of {LIMIT}", dict(sent))
    else:
        print(f"\nnot recorded: {len(missing)}")
        if missing:  # a changed rule asks for pages nobody kept; what came out of that is no measurement
            shutil.rmtree(home)
            sys.exit(f"{cat}: {len(missing)} answers were not recorded, e.g. {missing[0]}")
    return home / cat / "hunt.sqlite"


def rest(cat):
    """Reads the texts the collection left unread. No search and no new sample. The answers are kept apart, so the first run still replays."""
    live, shown, first = DATA / "live" / cat, DATA / cat / "replay", DATA / cat / "replay-first"
    unread = collections.Counter(r["platform"] for r in table(live / "hunt.sqlite").values() if fate(r) == "unread")
    if not unread:
        sys.exit(f"{cat}: nothing is left unread")
    os.environ["DEALS_HOME"] = str(DATA / "live")
    from dealhound import cli, http
    from dealhound.providers import REGISTRY
    recording(http, DATA / cat / "rest.jsonl")
    settings = yaml.safe_load((live / "hunt.yaml").read_text(encoding="utf8"))
    settings |= {"max_details": max(unread.values()), "max_requests": min(300, max(unread.values()) + 10)}  # a deleted ad costs two, a renamed one three; 300 is the most a run may have, repeat for more
    (live / "hunt.yaml").write_text(yaml.safe_dump(settings, allow_unicode=True), encoding="utf8")
    if not first.exists():  # a reading that was cut short goes on
        shutil.copytree(shown, first)
    cli.cmd_run(SimpleNamespace(slug=cat, trial=False, details=True), {n: REGISTRY[n]() for n in unread}, rates())
    shutil.copy(live / "hunt.sqlite", shown / cat / "hunt.sqlite")
    print("unread before:", dict(unread), "now:", sum(fate(r) == "unread" for r in stored(cat).values()))


def mixed(ids):
    return sorted(ids, key=lambda i: hashlib.sha256(i.encode()).hexdigest())  # no order to read anything from, yet the same every time


def sample(database, sites, out):
    """Reads some of the ads the tool threw away. Nobody can say that a title alone was thrown away rightly."""
    from dealhound.http import Blocked, CapReached
    rows = table(database)
    for name, p in sites.items():
        p.http.cap += 2 * SAMPLE
        got = 0
        for i in mixed(i for i, r in rows.items() if r["platform"] == name and r["verdict"] == "rejected")[:2 * SAMPLE]:
            try:
                x = p.detail(p.parse_url(rows[i]["url"]))
            except Exception as e:
                print(f"sample {i}: {type(e).__name__} {str(e)[:80]}")
                if isinstance(e, (Blocked, CapReached)):
                    break
                continue  # another one takes its place
            add(out, {"id": i, "title": x.title, "price": x.price, "currency": x.currency, "place": x.location, "text": x.description,
                      "condition": x.condition, "marked_broken": x.broken})
            got += 1
            if got == SAMPLE:
                break


def table(database):
    con = sqlite3.connect(database)
    con.row_factory = sqlite3.Row
    return {r["id"]: dict(r) for r in con.execute("SELECT * FROM listings")}


def stored(cat):
    return table(DATA / cat / "replay" / cat / "hunt.sqlite")


def by_hand(cat):
    """The ads somebody found by reading the sites, under the same ids the tool uses."""
    from dealhound.providers import REGISTRY
    out, odd = {}, []
    for x in lines(DATA / cat / "manual.jsonl"):
        stub = REGISTRY[x["site"]]().parse_url(x["url"]) if x["site"] in REGISTRY else None
        out[stub.id if stub else f"{x['site']}:{x['url']}"] = x
        odd += [] if stub else [x["url"]]
    return out, odd


def needed(cat):
    """Everything found by hand, everything the tool kept and read, and the sample of what it threw away. An unread ad that nobody found by hand enters no number."""
    return {*by_hand(cat)[0], *(i for i, r in stored(cat).items() if r["verdict"] != "rejected" and fate(r) != "unread"), *(x["id"] for x in lines(DATA / cat / "samples.jsonl"))}


def shown(cat, ids):
    """What a judge sees of each ad: the facts, not who found it or what the program decided."""
    rows, (hand, _), read, out = stored(cat), by_hand(cat), {x["id"]: x for x in lines(DATA / cat / "samples.jsonl")}, []
    for i in mixed(ids):
        r, h, s = rows.get(i, {}), hand.get(i, {}), read.get(i, {})
        out.append({"id": i, "title": h.get("title") or s.get("title") or r.get("title"),  # the tool's own reading comes last: it may be the mistake
                    **{k: h.get(k) or s.get(k) or r.get(k) for k in ("price", "currency")}, "place": h.get("place") or s.get("place") or r.get("location"),
                    "condition": s.get("condition") or (None if r.get("guessed") else r.get("condition")),  # only what the site states
                    "marked_broken": bool(s.get("marked_broken") or r.get("broken")),
                    "text": max(r.get("description") or "", h.get("text") or "", s.get("text") or "", key=len)[:8000]})
    return out


def write(path, out):
    path.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in out), encoding="utf8")


def tolabel(cat):
    (hand, odd), out = by_hand(cat), shown(cat, needed(cat) - (set(labels(cat, "judge_a")) & set(labels(cat, "judge_b"))))
    write(DATA / cat / "tolabel.jsonl", out)
    print(cat, len(out), "ads to judge;", len(hand), "found by hand, by site:", dict(collections.Counter(x["site"] for x in hand.values())), "; links nobody can match:", odd)


def labels(cat, who):
    return {x["id"]: x["label"] for x in lines(DATA / cat / f"{who}.jsonl") if x["label"] in ("yes", "no", "unclear")}


def truth(cat):
    """(label of every ad that needs one, agreement of the judges, Cohen's kappa). Stops when anything is left open."""
    a, b, owner = (labels(cat, who) for who in ("judge_a", "judge_b", "owner"))
    ids = needed(cat)
    both = [i for i in ids if i in a and i in b]
    settled = {i: a[i] if a[i] == b[i] else owner.get(i) for i in both}  # the owner has no say where both judges agree
    if gap := sorted(i for i in ids if not settled.get(i)):
        sys.exit(f"{cat}: {len(gap)} ads without a final label: {', '.join(gap)}")
    agree = sum(a[i] == b[i] for i in both) / len(both) if both else 0
    chance = sum(sum(a[i] == v for i in both) / len(both) * (sum(b[i] == v for i in both) / len(both)) for v in ("yes", "no", "unclear")) if both else 0
    return settled, agree, (agree - chance) / (1 - chance) if chance < 1 else 1.0


def disputes(cat):
    a, b, owner = (labels(cat, who) for who in ("judge_a", "judge_b", "owner"))
    out = shown(cat, [i for i in needed(cat) if i in a and i in b and a[i] != b[i] and i not in owner])
    write(DATA / cat / "disputes.jsonl", out)
    print(cat, len(out), "disputed")


def at_most(k, n):
    """The highest share that k cases in n still allow, with 95 % confidence (Clopper-Pearson, one side)."""
    if k >= n:
        return 1.0
    low, high = 0.0, 1.0
    for _ in range(40):
        p = (low + high) / 2
        low, high = (p, high) if sum(math.comb(n, j) * p ** j * (1 - p) ** (n - j) for j in range(k + 1)) > 0.05 else (low, p)
    return round(high, 4)


ABROAD = {"vienna": "wien", "vieden": "wien", "prague": "praha", "copenhagen": "københavn"}  # Facebook answers in English


def same_place(a, b):
    """One town: equal postcodes when both have one, otherwise the words of one name all stand in the other. "Nitra, NI" is Nitra."""
    plain = ["".join(c for c in unicodedata.normalize("NFKD", s or "") if not unicodedata.combining(c)).lower() for s in (a, b)]
    codes = [re.sub(r"\D", "", m[0]) if (m := re.search(r"\b\d{3} ?\d{2}\b|(?:^|,) *\d{4}\b", s)) else "" for s in plain]  # a number after a street is a house
    if all(codes):
        return codes[0] == codes[1]
    x, y = ({ABROAD.get(w, w) for w in re.findall(r"[^\W\d]+", s.split(",")[0])} for s in plain)
    return bool(x and y) and (x <= y or y <= x)


def fate(row):
    """Where an ad ended, as the user sees it."""
    if not row:
        return "never seen"
    if row["state"] == "gone":
        return "gone"
    # an ad whose text was not read has passed only half of the rules
    return {"duplicate": "joined", "rejected": "rejected"}.get(row["verdict"], "kept" if row["detail_at"] else "unread")


def score(cat):
    rows, (hand, odd), (label, agree, kappa) = stored(cat), by_hand(cat), truth(cat)
    ends = {i: fate(rows.get(i)) for i in {*hand, *rows}}
    right = [i for i in hand if label[i] == "yes"]
    twin = {i: json.loads(rows[i]["reasons"])[0].rsplit(" ", 1)[-1] for i in right if ends[i] == "joined"}
    # a copy is no loss when the user sees the right ad it points to; the pairs are printed, somebody has to look
    copy = {i for i, t in twin.items() if ends.get(t) == "kept" and label.get(t) == "yes"}
    reached = {i for i in right if ends[i] == "kept"} | copy
    lost = {k: sorted(i for i in right if ends[i] == k and i not in reached) for k in ("never seen", "rejected", "gone", "unread", "joined")}
    lost["joined"] = [f"{i} = {twin[i]}" for i in lost["joined"]]
    unclear = collections.defaultdict(list)
    for i in sorted(hand):
        if label[i] == "unclear":
            unclear[ends[i]].append(i)
    kept = [i for i in rows if ends[i] == "kept" and label[i] != "unclear"]
    read = [x["id"] for x in lines(DATA / cat / "samples.jsonl") if label[x["id"]] != "unclear" and ends.get(x["id"]) == "rejected"]
    facts = {f: {"checked": 0, "wrong": []} for f in ("price", "currency", "place")}
    for i in sorted(hand.keys() & rows.keys()):
        for field, ok in (("price", lambda h, r: r is None if h in (None, "none", "") else r is not None and float(h) == r), ("currency", lambda h, r: h == r), ("place", same_place)):
            if field not in hand[i] or field != "price" and not hand[i][field]:
                continue
            ours = rows[i]["location" if field == "place" else field]
            facts[field]["checked"] += 1
            if not ok(hand[i][field], ours):
                facts[field]["wrong"].append(f"{i} page {hand[i][field]!r}, tool {ours!r}")
    first = DATA / cat / "replay-first" / cat / "hunt.sqlite"  # there only when the texts were read in two goes
    then = {i: fate(r) for i, r in table(first).items()} if first.exists() else {}
    con = sqlite3.connect(DATA / cat / "replay" / cat / "hunt.sqlite")
    cut = [f"{p}: {seen} of {total or '?'} ({q})" for p, q, seen, total in con.execute("SELECT platform,query,seen,total FROM coverage WHERE control=0 AND complete=0")]
    program = subprocess.run(["git", "describe", "--always", "--dirty"], cwd=HERE, capture_output=True, text=True).stdout.strip()
    return {"category": cat, "program": program, "split": brief(cat)["split"], "by_hand": len(right), "reached_the_user": len(reached), **({"first_reading": {"reached_the_user": sum(then.get(i) == "kept" for i in right), "unread": sum(e == "unread" for e in then.values())}} if then else {}),
            "reached_as_a_copy": sorted(f"{i} = {twin[i]}" for i in copy),
            "missed_at_most": at_most(len(right) - len(reached), len(right)), "lost": lost, "unclear": dict(unclear),
            "by_site": {s: [sum(hand[i]["site"] == s for i in reached), sum(hand[i]["site"] == s for i in right)] for s in brief(cat)["sites"]},
            "nothing_found_by_hand_on": [s for s in brief(cat)["sites"] if not any(x["site"] == s for x in hand.values())],
            "lists_not_read_to_the_end": cut, "sites_said": [json.loads(s or "{}") for s, in con.execute("SELECT status FROM runs ORDER BY id")],  # the search first, then each reading of texts
            "only_the_tool_found": sum(label[i] == "yes" and i not in hand for i in kept),
            "right_among_kept": [sum(label[i] == "yes" for i in kept), len(kept)], "unread": sum(e == "unread" for e in ends.values()),
            "right_in_sample_of_rejected": [sum(label[i] == "yes" for i in read), len(read), sum(e == "rejected" for e in ends.values())],
            "rejected_wrongly_at_most": at_most(sum(label[i] == "yes" for i in read), len(read)),
            "facts": facts, "agreement": round(agree, 3), "kappa": round(kappa, 3), "links_nobody_can_match": odd}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=["limits", "trial", "record", "rest", "replay", "tolabel", "disputes", "score"])
    ap.add_argument("category", nargs="+")
    ap.add_argument("--held-out", action="store_true", help="open the goods kept for the final numbers; only once the program is frozen")
    args = ap.parse_args()
    for cat in args.category:
        if brief(cat)["split"] == "held_out" and not args.held_out:
            sys.exit(f"{cat} is held out")
        if args.what in ("trial", "record", "replay"):
            hunt(cat, args.what != "replay", args.what == "trial")
        elif args.what in ("rest", "tolabel", "disputes"):
            globals()[args.what](cat)
        else:
            print(json.dumps(globals()[args.what](cat), ensure_ascii=False, indent=1))
