"""Small things the report and the messages got wrong."""
import pytest

from dealhound import cli, db, http, report
from test_deals import world  # noqa: F401


def flag(con, id, text):
    db.update(con, id, flags=f'["{text}"]')
    con.commit()


def test_the_report_marks_an_ad_the_program_could_not_check(world, capsys):  # noqa: F811
    p, run, con, d = world
    run()
    c = con()
    flag(c, "bazos_sk:1", "not checked, read it: the pattern took too long")
    pending = report.build(c, cli.load("h"))["pending"]
    row = next(i["row"] for i in pending if i["row"]["id"] == "bazos_sk:1")
    assert "not checked, read it" in report.doubt(row)


def test_an_unchecked_ad_does_not_move_the_market_price(world):  # noqa: F811
    p, run, con, d = world
    p.ads = {str(n): ("iPhone 16 Pro 256GB", price, "EUR") for n, price in enumerate((500, 510, 600, 690, 700, 710, 720), 1)}
    run()
    c = con()
    assert report.build(c, cli.load("h"))["market"] == 690
    for n in ("1", "2"):
        flag(c, f"bazos_sk:{n}", "not checked, read it: the pattern took too long")
    assert report.build(c, cli.load("h"))["market"] == 700


def test_a_limit_of_one_is_one_request():
    log = http.Log("shop", {"DEALS_PER_HOUR": 1})
    log.add()
    with pytest.raises(http.CapReached, match="limit of 1 request an hour"):
        log.check()
