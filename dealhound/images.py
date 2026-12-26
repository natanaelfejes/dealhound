"""Downloads photos, builds one contact sheet per ad, and spots photos reused by another seller."""
import hashlib
import io
import re

from PIL import Image, ImageDraw, ImageOps

from .http import Blocked, CapReached, Http


FORMATS = ("JPEG", "PNG", "WEBP")
MAX_PIXELS = 20_000_000
TIRED = 3  # refused photos in a row, then refused ads in a row


def folder(hunt_dir, id):
    return hunt_dir / "images" / re.sub(r"[^A-Za-z0-9_-]", "_", id)


def dhash(im):
    g = im.convert("L").resize((9, 8))
    px = list(g.tobytes())
    if max(px) - min(px) < 16:  # nearly blank picture, would match anything
        return None
    return f"{sum((px[r * 9 + c] > px[r * 9 + c + 1]) << (r * 8 + c) for r in range(8) for c in range(8)):016x}"


def near(a, b):
    return bin(int(a, 16) ^ int(b, 16)).count("1") <= 4


def sheet(files, out, cell=320, cols=4):
    files = files[:200]  # a JPEG has a largest height
    rows = -(-len(files) // cols)
    canvas = Image.new("RGB", (cols * cell, rows * cell), "white")
    draw = ImageDraw.Draw(canvas)
    for n, f in enumerate(files):
        x, y = n % cols * cell, n // cols * cell
        with Image.open(f) as im:
            canvas.paste(ImageOps.contain(im.convert("RGB"), (cell - 6, cell - 6)), (x + 3, y + 3))
        draw.rectangle((x + 3, y + 3, x + 30, y + 20), fill="black")
        draw.text((x + 8, y + 5), str(n + 1), fill="white")
    canvas.save(out, quality=85)


def have(con, hunt_dir, id, tier):
    """0 = no photos yet, 1 = some are missing, 2 = all of them."""
    d = folder(hunt_dir, id)
    if not ((d / "sheet.jpg").exists() if tier == "thumb" else any((d / tier).glob("*.jpg"))):
        return 0
    return 2 if all(r[0] and (hunt_dir / r[0]).exists() for r in con.execute(f"SELECT {tier} FROM images WHERE id=?", (id,))) else 1


def download(con, hunt_dir, ids, tier, sites, http=None):
    """sites: {site: addresses of its photos}. One site that refuses does not stop the others. Returns ({id: contact sheet or folder}, [problems]). Files already on disk are not fetched again."""
    clients, failed, done, problems = {}, {}, {}, []
    for id in ids:
        site = tuple(sites.get(id.split(":")[0], ()))
        if failed.get(site, 0) >= TIRED:
            continue
        client = clients.setdefault(site, http or Http(site, delay=(0.3, 0.8), cap=600))
        d = folder(hunt_dir, id) / tier
        d.mkdir(parents=True, exist_ok=True)
        files, refused = [], 0
        for r in con.execute(f"SELECT idx, url_{tier} AS url FROM images WHERE id=? ORDER BY idx", (id,)).fetchall():
            f = d / f"{r['idx']:02}-{hashlib.sha1(r['url'].encode()).hexdigest()[:8]}.jpg"
            try:
                if not f.exists():
                    if refused == TIRED:
                        continue
                    answer = client.get(r["url"], ok=(200, 403))
                    if answer.status_code == 403:  # mostly an address that has expired
                        refused += 1
                        raise ValueError("HTTP 403, the site refused it")
                    refused = 0
                    im = Image.open(io.BytesIO(answer.content), formats=FORMATS)
                    if im.width * im.height > MAX_PIXELS:
                        raise ValueError(f"photo too big {im.width}×{im.height}")
                    ImageOps.exif_transpose(im).convert("RGB").save(f, quality=95, comment=b"")
                with Image.open(f) as im:
                    con.execute(f"UPDATE images SET {tier}=?, dhash=? WHERE id=? AND idx=?",
                                (f.relative_to(hunt_dir).as_posix(), dhash(im), id, r["idx"]))
                con.commit()  # the next photo may take seconds; do not keep others waiting
                files.append(f)
            except (Blocked, CapReached) as e:
                problems.append(f"photos stopped: {e}")
                failed[site] = TIRED
                break
            except Exception as e:  # decoders raise anything on a corrupt file; the other photos still count
                problems.append(f"{id} photo {r['idx']}: {type(e).__name__} {re.sub(r'[^ ]*://[^ ]*', '…', str(e))[:120]}")
        if failed.get(site, 0) >= TIRED:
            con.commit()
            continue
        failed[site] = failed.get(site, 0) + 1 if refused and not files else 0
        if failed[site] == TIRED:
            problems.append(f"photos stopped: {site[0]} refused {TIRED} ads in a row")
        for old in set(d.iterdir()) - set(files):  # photos the ad no longer has
            old.unlink()
        if files:
            out = d.parent / "sheet.jpg"
            if tier == "thumb":
                sheet(files, out)
            done[id] = out if tier == "thumb" else d
        else:
            unread = con.execute("SELECT 1 FROM listings WHERE id=? AND detail_at IS NULL", (id,)).fetchone()
            problems.append(f"{id}: the ad is not read yet; `deals run <slug> --details` reads the items that passed the filter or lie just past a zone" if unread else f"{id}: no photo")
        con.commit()
    return done, problems


def shared(con):
    """{id: {other id: how many photos they share}} for near-identical photos not known to be one seller's."""
    # compares every pair, fine for hundreds of photos; index by hash prefix if a hunt grows past that
    ads = {}
    for r in con.execute("""SELECT i.id, i.dhash, l.seller_key FROM images i JOIN listings l ON l.id=i.id WHERE i.dhash IS NOT NULL"""):
        ads.setdefault((r["id"], r["seller_key"]), set()).add(r["dhash"])
    ads, out = list(ads.items()), {}
    for n, ((a, seller), xs) in enumerate(ads):
        for (b, other), ys in ads[n + 1:]:
            if seller and seller == other:
                continue
            if many := min(sum(any(near(x, y) for y in vs) for x in us) for us, vs in ((xs, ys), (ys, xs))):
                out.setdefault(a, {})[b] = out.setdefault(b, {})[a] = many
    return out
