"""Does the program recognise one item advertised twice? Method: README.md, part "Pairs".

  make <hunt.sqlite> <name>     draws pairs for the judges from a copy of a hunt; the hunt itself is only read
  pool <name>                   adds pairs of one seller, pairs of one town and price, and the pairs any method points at; chance alone hardly ever draws a copy
  altered <name>                real ads changed on purpose: shorter, reordered, cheaper; and another number or colour
  score <name> [method]         text (default), photos or meaning, against the judges' labels

Labels in judge_a.jsonl, judge_b.jsonl and owner.jsonl: same (one physical piece), twin (equal pieces of one seller), different, unclear.
"""
import argparse
import collections
import hashlib
import json
import os
import re
import sqlite3
import sys
from pathlib import Path

from rapidfuzz import fuzz

from dealhound import cli, db, filters

HERE, OUT = Path(__file__).parent, Path(os.environ.get("BENCH_DATA") or sys.exit("set BENCH_DATA to the folder with the collected ads, see bench/README.md")) / "pairs"
BANDS, PER_BAND = (0, 40, 55, 65, 75, 85, 101), 25
HUNT = {"queries": ["x"], "budget_eur": {"min": 0, "max": 10 ** 9, "stretch_pct": 0}, "require": [], "reject": [], "expect": [], "exclude_groups": [],
        "conditions": ["new", "open_box", "refurb", "used", "unknown"], "zones": [], "allow_shipping_private": True, "allow_shipping_shop": True, "home": "sk"}


def lines(path):
    return [json.loads(x) for x in path.read_text(encoding="utf8").split("\n") if x.strip()] if path.exists() else []


def show(r):
    return {k: r[k] for k in ("title", "price", "currency", "location", "description", "published")} | {"site": r["platform"]}


def pair(id, a, b):
    known = a["seller_key"] and b["seller_key"] and a["platform"] == b["platform"]
    return json.dumps({"id": id, "same_seller": a["seller_key"] == b["seller_key"] if known else None, "a": show(a), "b": show(b)}, ensure_ascii=False) + "\n"


def make(source, name):
    out = OUT / name
    out.mkdir(parents=True)
    src, dst = sqlite3.connect(f"file:{source}?mode=ro", uri=True), db.connect(out / "ads.sqlite")
    src.backup(dst)
    # what somebody decided about an ad must not decide what the judges get to see
    dst.execute("UPDATE listings SET verdict='new', verdict_by='filter', reasons='[]', flags='[]', state='active', seed=0")
    dst.execute("DELETE FROM listings WHERE detail_at IS NULL OR channel='shop' OR price_eur IS NULL")
    dst.commit()
    dst.row_factory = sqlite3.Row
    ads = [dict(r) for r in dst.execute("SELECT * FROM listings ORDER BY price_eur, id")]
    texts = [filters.norm(f"{a['title']} {a['description']}") for a in ads]
    bands = collections.defaultdict(list)
    for n, a in enumerate(ads):
        for k in range(n + 1, len(ads)):
            if ads[k]["price_eur"] * 0.75 > a["price_eur"]:
                break
            ratio = fuzz.token_sort_ratio(texts[n], texts[k])
            x, y = sorted((a, ads[k]), key=lambda r: r["id"])
            bands[next(i for i, top in enumerate(BANDS[1:]) if ratio < top)].append((f"{x['id']} + {y['id']}", x, y))
    code, drawn = lambda s: hashlib.sha256(s.encode()).hexdigest(), {}
    for i, found in bands.items():
        for p in sorted(found, key=lambda p: code(p[0]))[:PER_BAND]:
            drawn[p[0]] = (i, p)
    with (out / "pairs.jsonl").open("w", encoding="utf8") as f:
        for id in sorted(drawn, key=code):  # mixed; nothing tells the judges how alike the pair is by our count
            f.write(pair(*drawn[id][1]))
    (out / "bands.json").write_text(json.dumps({"drawn": {id: i for id, (i, _) in drawn.items()}, "all": {i: len(v) for i, v in bands.items()}}), encoding="utf8")
    print(name, len(ads), "ads,", len(drawn), "pairs drawn; pairs in each band:", {f"{BANDS[i]}-{BANDS[i + 1]}": len(v) for i, v in sorted(bands.items())})


def decided(name, method):
    """{ad: ad it was joined to}, {(ad, ad) marked as maybe}: by the program's own path, on a copy."""
    con = sqlite3.connect(":memory:")
    sqlite3.connect(OUT / name / "ads.sqlite").backup(con)
    con.row_factory = sqlite3.Row
    if method == "text":
        con.execute("DELETE FROM images")
    # every ad gets this far: whether it fits a hunt is measured elsewhere
    check, maybe = filters.check, filters.maybe_same
    filters.check = lambda *a, **k: ([], [])
    if method == "meaning":
        from model2vec import StaticModel
        model, seen = StaticModel.from_pretrained("minishlab/potion-multilingual-128M"), {}

        def vector(r):
            if r["id"] not in seen:
                v = model.encode(r["description"] or "")
                seen[r["id"]] = v / ((v @ v) ** 0.5 or 1)
            return seen[r["id"]]
        filters.maybe_same = lambda a, b, photos=0: maybe(a, b, photos) or (
            min(len(a["description"] or ""), len(b["description"] or "")) >= 80 and abs(a["price_eur"] - b["price_eur"]) <= 0.25 * max(a["price_eur"], b["price_eur"])
            and not (a["seller_key"] and a["seller_key"] == b["seller_key"]) and not filters.clash(filters.norm(a["title"]), filters.norm(b["title"])) and float(vector(a) @ vector(b)) >= 0.9)
    try:
        cli.refilter(con, HUNT)
    finally:
        filters.check, filters.maybe_same = check, maybe
    joined, asked = {}, set()
    for r in con.execute("SELECT * FROM listings"):
        if r["verdict"] == "duplicate":
            joined[r["id"]] = json.loads(r["reasons"])[0].rsplit(" ", 1)[-1]
        for f in json.loads(r["flags"]):
            # the program's other note about photos is a warning about a scam, not a question about a copy
            if f.startswith("maybe the same ad as "):
                asked |= {frozenset((r["id"], o)) for o in re.findall(r"\w+:[\w-]+", f[len("maybe the same ad as "):])}
    return joined, asked


def pool(name, methods=("text", "photos", "meaning")):
    con = sqlite3.connect(OUT / name / "ads.sqlite")
    con.row_factory = sqlite3.Row
    ads = {r["id"]: r for r in con.execute("SELECT * FROM listings")}
    found = set()
    for m in methods:
        joined, asked = decided(name, m)
        found |= {frozenset(x) for x in joined.items()} | asked
    towns = collections.defaultdict(list)
    for r in ads.values():
        if town := " ".join(w for w in filters.norm(r["location"] or "").split() if not w.isdigit()):
            towns[town].append(r)
    sellers = collections.defaultdict(list)
    for r in ads.values():
        if r["seller_key"]:
            sellers[r["seller_key"]].append(r)
    own = [frozenset((a["id"], b["id"])) for rs in sellers.values() for n, a in enumerate(rs) for b in rs[n + 1:]
           if abs(a["price_eur"] - b["price_eur"]) <= 0.25 * max(a["price_eur"], b["price_eur"])]
    near = [frozenset((a["id"], b["id"])) for rs in towns.values() for n, a in enumerate(rs) for b in rs[n + 1:]
            if abs(a["price_eur"] - b["price_eur"]) <= 0.02 * a["price_eur"] and not (a["seller_key"] and a["seller_key"] == b["seller_key"])]
    code, have = lambda s: hashlib.sha256(s.encode()).hexdigest(), {x["id"] for x in lines(OUT / name / "pairs.jsonl")}
    blind = {i: why for why, some in (("near", near), ("own", own)) for i in sorted((" + ".join(sorted(p)) for p in some), key=code)[:2 * PER_BAND]}
    ids = {" + ".join(sorted(p)) for p in found if len(p) == 2 and p <= ads.keys()} | blind.keys()
    bands = json.loads((OUT / name / "bands.json").read_text(encoding="utf8"))
    bands["drawn"] = blind | bands["drawn"]  # chosen without asking any method
    (OUT / name / "bands.json").write_text(json.dumps(bands), encoding="utf8")
    with (OUT / name / "pairs.jsonl").open("a", encoding="utf8") as f:
        for id in sorted(ids - have, key=code):
            a, b = id.split(" + ")
            f.write(pair(id, ads[a], ads[b]))
    print(name, len(found), "pairs pointed at,", len(near), "in one town at one price,", len(own), "of one seller,", len(ids - have), "added")


def score(name, method="text"):
    a, b, owner = ({x["id"]: x["label"] for x in lines(OUT / name / f"{who}.jsonl")} for who in ("judge_a", "judge_b", "owner"))
    label = {i: a[i] if a[i] == b[i] else owner.get(i) for i in a if i in b}
    ids = [x["id"] for x in lines(OUT / name / "pairs.jsonl")]
    if gap := [i for i in ids if not label.get(i)]:
        sys.exit(f"{name}: {len(gap)} pairs without a final label: {'; '.join(gap)}")
    joined, asked = decided(name, method)
    drawn, alone = json.loads((OUT / name / "bands.json").read_text(encoding="utf8"))["drawn"], []
    out, wrong = {v: {"same": 0, "maybe": 0, "different": 0} for v in ("same", "twin", "different", "unclear")}, []
    for i in ids:
        x, y = i.split(" + ")
        ours = "same" if joined.get(x, x) == joined.get(y, y) else "maybe" if {joined.get(x, x), joined.get(y, y)} in asked else "different"
        out[label[i]][ours] += 1
        if (label[i], ours) in (("same", "different"), ("different", "same"), ("twin", "same")):
            wrong.append(f"{i}: judges {label[i]}, program {ours}")
        if label[i] == "same" and i in drawn:
            alone.append(ours != "different")
    agree = sum(a[i] == b[i] for i in ids) / max(1, len(ids))
    chance = sum(sum(a[i] == v for i in ids) * sum(b[i] == v for i in ids) for v in out) / max(1, len(ids)) ** 2
    return out | {"wrong": wrong, "agreement": round(agree, 3), "kappa": round((agree - chance) / (1 - chance), 3) if chance < 1 else 1.0,
                  "copies_found_without_the_methods": {"recognised": sum(alone), "of": len(alone)}}


COLOUR = re.compile(r"\b(?:(?:čiern|čern|biel|bíl|modr|červen|zelen|strieborn|stříbrn|siv|šed|zlat)(?:a|á|y|ý|e|é|ej|ou|o|í)|(?:schwarz|weiß|blau|grau|silber|hvid|sort)(?:e|er|es|en)?)\b")


def recolour(s):
    low = s.lower()
    m = COLOUR.search(low)
    return low[:m.start()] + ("zelena" if m[0].startswith("modr") else "modra") + low[m.end():] if m else None


def altered(name):
    """Real ads changed on purpose, so the answer is known. Every copy has another seller; reported apart from the real pairs."""
    con = sqlite3.connect(OUT / name / "ads.sqlite")
    con.row_factory = sqlite3.Row
    ads = [dict(r) for r in con.execute("SELECT * FROM listings ORDER BY id") if len(filters.norm(r["description"])) >= 100 and len(r["title"].split()) >= 3]

    def parts(s):
        return re.split(r"(?<=[.!?\n])\s+", s.strip())

    def bump(s, last=False):  # another number: 98 % becomes 99 %, 128 becomes 129
        found = [m for m in re.finditer(r"\d+", s) if m[0] in filters.digits(filters.norm(s))]
        m = found[-1 if last else 0] if found else None
        new = s[:m.start()] + str(int(m[0]) + 1) + s[m.end():] if m else s
        return new if filters.digits(filters.norm(new)) != filters.digits(filters.norm(s)) else None  # a price in the text is no other item

    def drop(s):
        p = parts(s)
        return " ".join(p[:-1]) if len(p) >= 4 else None

    def shuffle(s):
        p = parts(s)
        return " ".join(p[1:] + p[:1]) if len(p) >= 3 else None

    kinds = {  # name: (right answer, change of the title, change of the text, factor of the price)
        "the same text": ("same", None, None, 1), "the last sentence left out": ("same", None, drop, 1), "sentences in another order": ("same", None, shuffle, 1),
        "the title without its last word": ("same", lambda s: s.rsplit(" ", 1)[0], None, 1), "8 % cheaper": ("same", None, None, 0.92),
        "8 % cheaper, last sentence left out": ("same", None, drop, 0.92),
        "another number in the title": ("different", bump, None, 1), "another number in the text": ("different", None, bump, 1),
        "another last number in the text": ("different", None, lambda s: bump(s, True), 1), "another colour in the title": ("different", recolour, None, 1)}
    out = {}
    for kind, (truth, title, text, price) in kinds.items():
        n = collections.Counter({"same": 0, "maybe": 0, "different": 0})
        for a in ads:
            t, d = title(a["title"]) if title else a["title"], text(a["description"]) if text else a["description"]
            if t and d:
                b = a | {"id": a["id"] + "+", "title": t, "description": d, "price_eur": a["price_eur"] * price, "seller_key": "somebody else"}
                n["same" if filters.covers(a, b) else "maybe" if filters.maybe_same(a, b) else "different"] += 1
        out[kind] = {"should be": truth, "pairs": n.total()} | n
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=["make", "pool", "altered", "score"])
    ap.add_argument("args", nargs="+", metavar="arg")
    ap.add_argument("--held-out", action="store_true", help="as in bench.py; the name of the pairs starts with the category")
    args = ap.parse_args()
    for brief in (HERE / "categories").glob("*.yaml"):
        if args.args[args.what == "make"].startswith(brief.stem) and "split: held_out" in brief.read_text(encoding="utf8") and not args.held_out:
            sys.exit(f"{brief.stem} is held out")
    if args.what == "make":
        make(*args.args)
    elif args.what == "pool":
        pool(*args.args)
    elif args.what == "altered":
        for kind, row in altered(*args.args).items():
            print(f"{kind}: {row}")
    else:
        print(json.dumps(score(*args.args), ensure_ascii=False, indent=1))
