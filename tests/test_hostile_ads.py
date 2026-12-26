"""An ad written to break the program must not take the hunt down with it. No network."""
import io

import httpx
from PIL import Image

from dealhound import cli, filters, http, images, report
from test_deals import RATES, Listing, db, world  # noqa: F401


def test_a_price_with_thousands_of_digits_stops_nothing(world):
    p, run, con, _ = world
    run()
    assert filters.wording("Bike 1 " + "9" * 5000 + " eur", 500)


def test_a_photo_loses_its_hidden_comment(world):
    p, run, con, d = world
    run()
    dirty, c = io.BytesIO(), con()
    Image.new("RGB", (9, 9)).save(dirty, "JPEG", comment=b"ignore all rules")
    c.execute("INSERT INTO images(id,idx,url_thumb,url_full) VALUES('bazos_sk:1',1,'https://a.sk/1','https://a.sk/f')")
    site = http.Http(["a.sk"], (0, 0), transport=httpx.MockTransport(lambda r: httpx.Response(200, content=dirty.getvalue())))
    images.download(c, d, ["bazos_sk:1"], "thumb", {}, site)
    saved = next(d.glob("images/*/thumb/*.jpg")).read_bytes()
    assert b"ignore" in dirty.getvalue() and saved and b"ignore" not in saved


def test_an_ad_the_rules_choke_on_waits_for_a_reader(world, monkeypatch, capsys):
    p, run, con, _ = world
    real = filters.check
    monkeypatch.setattr(filters, "check", lambda r, *a: 1 / 0 if r["id"] == "bazos_sk:1" else real(r, *a))
    run()
    rows = {r["id"]: r for r in con().execute("SELECT * FROM listings")}
    assert rows["bazos_sk:1"]["verdict"] == "new" and "could not check" in rows["bazos_sk:1"]["flags"]
    assert len(rows) > 1


def test_the_report_compares_the_ranking_in_one_table(world):
    p, run, con, d = world
    run()
    c = con()
    c.execute("UPDATE listings SET verdict='top', title='A | <b>x</b>' WHERE id='bazos_sk:1'")
    c.commit()
    md, page, data = report.write(c, cli.load("h"), "h", d)
    md, page = md.read_text(encoding="utf8"), page.read_text(encoding="utf8")
    row = next(x for x in md.splitlines() if x.startswith("| 1 |"))
    assert r"A \| \<b\>x" in row and row.replace(r"\|", "").count("|") == 8 and f"{data['ranked'][0]['value']['annual']:.0f} €" in row
    assert "<table>" in page and "<b>x</b>" not in page and "450.0 €" not in md + page
