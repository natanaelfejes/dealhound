"""hunt.sqlite: the hunt's memory between runs.

told_* is what the user last heard about an item. News is the difference between that and the present,
so a run that was interrupted or narrowed loses nothing."""
import datetime as dt
import json
import os
import re
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SCHEMA = """
CREATE TABLE IF NOT EXISTS listings(
  id TEXT PRIMARY KEY, platform TEXT, ad_id TEXT, url TEXT, title TEXT, market TEXT, channel TEXT,
  price REAL, currency TEXT, price_eur REAL, fx REAL, condition TEXT, state TEXT, description TEXT,
  location TEXT, lat REAL, lon REAL, ships INTEGER, protected_payment INTEGER, shipping_eur REAL,
  published TEXT, seller_key TEXT, warranty_months INTEGER, warranty_source TEXT, return_days INTEGER,
  broken INTEGER DEFAULT 0, seed INTEGER DEFAULT 0,
  first_seen TEXT, last_seen TEXT, gone_at TEXT, detail_at TEXT, verified_at TEXT,
  verdict TEXT DEFAULT 'new', verdict_by TEXT DEFAULT 'filter', fails INTEGER DEFAULT 0, guessed INTEGER DEFAULT 0, told_at TEXT, told_state TEXT, told_price REAL, told_currency TEXT, told_eur REAL,
  reasons TEXT DEFAULT '[]', flags TEXT DEFAULT '[]', note TEXT DEFAULT '', estimates TEXT DEFAULT '{}');
CREATE TABLE IF NOT EXISTS price_history(id TEXT, at TEXT, price REAL, currency TEXT, price_eur REAL, fx REAL);
CREATE TABLE IF NOT EXISTS sellers(key TEXT PRIMARY KEY, data TEXT, fetched_at TEXT);
CREATE TABLE IF NOT EXISTS images(
  id TEXT, idx INTEGER, url_thumb TEXT, url_full TEXT, thumb TEXT, full TEXT, dhash TEXT, PRIMARY KEY(id, idx));
CREATE TABLE IF NOT EXISTS coverage(run INTEGER, platform TEXT, query TEXT, control INTEGER, seen INTEGER, total INTEGER,
  complete INTEGER, bands TEXT, fit INTEGER, missed INTEGER);
CREATE TABLE IF NOT EXISTS shop_checks(shop TEXT PRIMARY KEY, at TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS runs(id INTEGER PRIMARY KEY, started TEXT, finished TEXT, scope TEXT, status TEXT, changes TEXT);
"""
BASIC = ("url", "title", "market", "channel", "price", "currency", "state", "location", "lat", "lon")
DETAIL = ("description", "condition", "ships", "protected_payment", "published", "seller_key", "broken",
          "warranty_months", "warranty_source", "return_days")


SLOVAK = {"iba detaily": "details only", "detailov ostáva na ďalší beh": "details left for the next run", "nevidno": "not visible",
          "detailov opakovane zlyhali, skúsia sa neskôr": "details failed repeatedly, they will be tried later",
          "STROP:": "CAP:", "BLOK:": "BLOCKED:", "CHYBA:": "ERROR:", "preskočené": "skipped", "výsledkov": "results",
          "opakovaných kontrol ostáva na ďalší beh": "re-checks left for the next run"}
SLOVAK_WHY = {"mimo zóny": "outside your zones", "poloha neznáma": "place unknown", "obchod:": "shop:", "nad stropom": "above the ceiling",
              "nad budgetom": "over budget", "spomína záruku": "mentions a warranty", "v titulku príslušenstvo": "accessory word in the title",
              "chránená platba": "protected payment", "súkromník ponúka": "private seller offers", "ten istý inzerát": "same ad",
              "možno ten istý inzerát": "maybe the same ad", "titulok nehovorí, čo to je": "the title does not say what it is", "spýtaj sa": "ask about"}

# control characters, every "format" character (category Cf) and the blanks that look like nothing
CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u00ad\u034f\u0600-\u0605\u061c\u06dd\u070f\u0890\u0891\u08e2\u115f\u1160\u17b4\u17b5\u180b-\u180f\u200b-\u200f\u2028-\u202e\u2060-\u206f\u2800\u3164\ufe00-\ufe0f"
                     r"\ufeff\uffa0\ufff9-\ufffb\ud800-\udfff\U000110bd\U000110cd\U00013430-\U0001343f\U0001bca0-\U0001bca3"
                     r"\U0001d173-\U0001d17a\U000e0000-\U000e01ef]")


def one_line(s):
    """Listing text without line breaks, terminal codes or invisible characters."""
    return re.sub(r"\s+", " ", CONTROL.sub(" ", s or "")).strip()


def quote(s, most=60):
    """Somebody else's words in our own line: short, and unable to close the quotes and speak for us."""
    return "“" + one_line(s)[:most].translate({ord(c): '"' for c in "„“”"}) + "”"


def tidy(v):
    """one_line for every string inside a JSON-like value."""
    if isinstance(v, dict):
        return {k: tidy(x) for k, x in v.items()}
    return [tidy(x) for x in v] if isinstance(v, list) else one_line(v)[:500] if isinstance(v, str) else v


def now():
    return dt.datetime.now().astimezone().isoformat()


def home(create=False):
    old = ROOT / "hunts"  # an older checkout kept them beside the code; they stay readable where they are
    p = Path(os.environ.get("DEALS_HOME") or (old if any(old.glob("*/hunt.yaml")) else "~/.dealhound")).expanduser()
    if not p.is_absolute():  # its site files run as code, so it must not depend on where we stand
        raise SystemExit("DEALS_HOME must be a full path, e.g. /Users/me/hunts")
    if create:
        try:
            p.mkdir(mode=0o700, parents=True, exist_ok=True)
        except OSError:
            raise SystemExit(f"error: {locked_out(p)}")
    return p


def locked_out(folder):
    return f"cannot write to {folder}; allow this program to write there, or set DEALS_HOME to a folder where it may"


def connect(path):
    con = sqlite3.connect(path, timeout=30)  # the agent reads and judges while a run saves
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    known = {r["name"] for r in con.execute("PRAGMA table_info(listings)")}
    for name in {"fails", "guessed"} - known:  # created by an older version; guessed = the condition is our reading, the site named none
        con.execute(f"ALTER TABLE listings ADD COLUMN {name} INTEGER DEFAULT 0")
    if "gone_at" not in known:
        con.execute("ALTER TABLE listings ADD COLUMN gone_at TEXT")
    if con.execute("PRAGMA user_version").fetchone()[0] < 1:  # offers kept their text only in the note
        con.execute("UPDATE listings SET description=note WHERE platform IN ('shop','manual') AND description=''")
        con.execute("PRAGMA user_version=1")
        con.commit()
    if con.execute("PRAGMA user_version").fetchone()[0] < 2:  # the program spoke Slovak, and it reads these words back
        con.execute("UPDATE listings SET warranty_source='text of the ad' WHERE warranty_source='text inzerátu'")
        for old, new in SLOVAK.items():
            con.execute("UPDATE runs SET status=replace(status,?,?)", (old, new))
        for id, *why in con.execute("SELECT id,reasons,flags FROM listings WHERE state='gone'").fetchall():  # the others are filtered again anyway
            update(con, id, **{c: json.dumps([next((new + w[len(old):] for old, new in SLOVAK_WHY.items() if w.startswith(old)), w)
                                              for w in json.loads(v)], ensure_ascii=False) for c, v in zip(("reasons", "flags"), why)})
        con.execute("PRAGMA user_version=2")
        con.commit()
    return con


def get(con, id):
    r = con.execute("SELECT * FROM listings WHERE id=?", (id,)).fetchone()
    return dict(r) if r else None


def update(con, id, **cols):
    con.execute(f"UPDATE listings SET {','.join(f'{c}=?' for c in cols)} WHERE id=?", (*cols.values(), id))


def tell(con, *ids):
    """Remembers that the user has now seen these items as they are."""
    con.executemany("UPDATE listings SET told_at=?, told_state=state, told_price=price, told_currency=currency, "
                    "told_eur=price_eur WHERE id=?", [(now(), i) for i in ids])


def seller(con, key):
    r = con.execute("SELECT data FROM sellers WHERE key=?", (key,)).fetchone()
    return json.loads(r[0]) if r else {}


def degrees(v, most):
    """A coordinate as a number, None when the site sent anything else."""
    try:
        return float(v) if abs(float(v)) <= most else None
    except (TypeError, ValueError, OverflowError):
        return None


def save(con, item, rates, *, detailed=False, seed=False):
    """Insert or update a Listing. Returns True when it is new, has another price or came back from the dead."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", item.ad_id):  # shown and used as a command argument
        raise ValueError("invalid ad number")
    old, t = get(con, item.id), now()
    fx = rates[item.currency]
    eur = round(item.price / fx, 2) if item.price is not None else None
    vals = {k: getattr(item, k) for k in BASIC}
    vals |= {k: one_line(vals[k])[:most] for k, most in (("title", 300), ("location", 100), ("url", 2000))}
    vals["lat"], vals["lon"] = degrees(item.lat, 90), degrees(item.lon, 180)
    if None in (vals["lat"], vals["lon"]):
        vals["lat"] = vals["lon"] = None
    text = CONTROL.sub(" ", (item.description or "").replace("\r\n", "\n"))
    if detailed:
        vals |= {k: getattr(item, k) for k in DETAIL}
        vals |= {"description": text, "published": one_line(item.published)}
        vals |= {"state": item.state or "active", "guessed": 0}
        if vals["lat"] is None and old:  # the result list may know the place when the detail does not
            del vals["lat"], vals["lon"]
        vals |= {"detail_at": t, "shipping_eur": round(item.shipping / fx, 2) if item.shipping is not None else None}
        if old and item.warranty_months is None and old["verdict_by"] == "agent":
            del vals["warranty_months"], vals["warranty_source"]  # keep what the audit established
    else:
        vals = {k: v for k, v in vals.items() if v not in (None, "") or k == "price" or not old and k in ("title", "location")}
        if not old or not old["detail_at"]:
            vals |= {"description": text, "condition": item.condition, "guessed": 0}
        elif old["detail_at"]:  # the detail page knows these better than the result list
            for k in ("url", "title", "location", "channel", *(("lat", "lon") if old["lat"] is not None else ())):
                vals.pop(k, None)
    if not old or old["state"] == "gone":
        vals["state"] = item.state or "active"
    if vals.get("state") != "gone":
        vals["gone_at"] = None
    vals |= {"price_eur": eur, "fx": fx, "last_seen": t}
    if seed:
        vals["seed"] = 1
    if old:
        update(con, item.id, **vals)
    else:
        vals |= {"id": item.id, "platform": item.platform, "ad_id": item.ad_id, "first_seen": t}
        con.execute(f"INSERT INTO listings({','.join(vals)}) VALUES({','.join('?' * len(vals))})", (*vals.values(),))
    changed = not old or old["price"] != item.price or old["currency"] != item.currency
    if changed:
        con.execute("INSERT INTO price_history VALUES(?,?,?,?,?,?)", (item.id, t, item.price, item.currency, eur, fx))
    if detailed:
        if item.seller_key:
            data = seller(con, item.seller_key) | {k: tidy(v) for k, v in item.seller.items() if v is not None}
            con.execute("INSERT OR REPLACE INTO sellers VALUES(?,?,?)",
                        (item.seller_key, json.dumps(data, ensure_ascii=False), t))
        if item.images:
            urls = [(i["thumb"], i["full"]) for i in item.images]
            had = [tuple(r) for r in con.execute(
                "SELECT url_thumb,url_full FROM images WHERE id=? ORDER BY idx", (item.id,))]
            if urls != had:
                con.execute("DELETE FROM images WHERE id=?", (item.id,))
                con.executemany("INSERT INTO images(id,idx,url_thumb,url_full) VALUES(?,?,?,?)",
                                [(item.id, n, *u) for n, u in enumerate(urls, 1)])
    return changed or old["state"] == "gone"
