"""A slow shop must not hold back the ad texts: the agent waits for them, or opens the pages itself."""
import json
import threading
from argparse import Namespace

from dealhound import cli, db
from dealhound.providers.base import Listing
from test_deals import RATES, Fake


class Shop(Fake):
    name, conditions, local, prices = "alza_sk", ("new",), False, False

    def __init__(self, read):
        super().__init__({})
        self.read, self.in_time = read, None

    def search(self, q, hunt, lo, hi, page, zone=None):
        self.in_time = self.read.wait(5)
        return [Listing("alza_sk", "s1", "https://www.alza.sk/s1", "iPhone 16 Pro", price=600, currency="EUR", condition="new", channel="shop", market="sk")]


class Market(Fake):
    def __init__(self, ads, read):
        super().__init__(ads)
        self.read = read

    def detail(self, stub):
        self.read.set()
        return super().detail(stub)


def test_texts_are_read_while_a_shop_is_still_searching(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("DEALS_HOME", str(tmp_path))
    (tmp_path / "h").mkdir()
    (tmp_path / "h" / "hunt.yaml").write_text(json.dumps({"queries": ["q"], "markets": ["sk"], "budget_eur": {"min": 400, "max": 750}}), encoding="utf8")
    read = threading.Event()
    shop, market = Shop(read), Market({"1": ("iPhone 16 Pro 256GB", 700, "EUR")}, read)
    cli.cmd_run(Namespace(slug="h"), {"alza_sk": shop, "bazos_sk": market}, RATES)
    assert shop.in_time, "the ad texts waited for the shop"
    con = db.connect(tmp_path / "h" / "hunt.sqlite")
    assert {r[0] for r in con.execute("SELECT id FROM listings")} == {"alza_sk:s1", "bazos_sk:1"}  # the late shop is saved as well
    assert "`deals read h`" in capsys.readouterr().out  # whoever waits for the run learns that reading can start
