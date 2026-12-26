"""Sbazar.cz: public JSON, no seller ratings, photos on numbered servers. No network."""
import json

import httpx
import pytest

from dealhound import http
from dealhound.hunt import MARKETS
from dealhound.providers import REGISTRY
from dealhound.providers.sbazar import Sbazar
from test_deals import FIX, served


def provider():
    return served(Sbazar, search="sbazar_search.json", **{"items/": "sbazar_detail.json"})


def answering(data, seen=None):
    def answer(req):
        if seen is not None:
            seen.append(req.url)
        return httpx.Response(200, json=data)
    p = Sbazar()
    p.http = http.Http(p.hosts, delay=(0, 0), transport=httpx.MockTransport(answer))
    return p


def test_search_reads_price_place_and_the_total():
    page = provider().search("pračka", {}, 3000, 6000, 0)
    first, agreed, reserved, _ = page
    assert (page.total, first.id, first.price, first.currency, first.market) == (761, "sbazar:101", 4500, "CZK", "cz")
    assert first.location == "Praha, Hostivař" and first.url == "https://www.sbazar.cz/inzerat/101-pracka-testovaci"
    assert agreed.price is None and reserved.state == "reserved"       # "by agreement" is an unknown price, not zero


def test_search_asks_for_the_price_band_and_page():
    seen = []
    answering({"pagination": {"total": 0}, "results": []}, seen).search("pračka", {}, 3000, 6000.4, 2)
    q = dict(seen[0].params)
    assert (q["phrase"], q["price_from"], q["price_to"], q["offset"], q["limit"]) == ("pračka", "3000", "6000", "200", "100")


def test_detail_has_text_and_photos_but_not_the_seller_name():
    p = provider()
    d = p.detail(p.search("x", {}, 0, 1, 0)[0])
    assert d.description == "Prodám funkční pračku.\nOsobní odběr." and d.state == "active" and d.location == "102 00 Praha, Hostivař"
    assert len(d.images) == 2 and d.images[0]["full"].startswith("https://d46-a.sdn.cz/") and "?fl=" in d.images[0]["thumb"]
    assert d.seller_key == "sbazar:901" and d.seller == {"since": "2023-08-01"} and "Jan" not in repr(d)


@pytest.mark.parametrize("change", [{"status": "deactivated"}, {"deactivation_reason": "sold"}])
def test_an_inactive_ad_is_gone_although_the_answer_is_200(change):
    data = json.loads((FIX / "sbazar_detail.json").read_text(encoding="utf8"))
    data["result"] |= change
    p = answering(data)
    with pytest.raises(http.Gone):
        p.detail(p.parse_url("https://www.sbazar.cz/inzerat/101-pracka"))


def test_a_changed_site_is_a_block_and_not_an_empty_result():
    with pytest.raises(http.Blocked):
        answering({"status_code": 200}).search("x", {}, 0, 1, 0)


def test_other_ads_of_the_seller():
    seen = []
    p = answering(json.loads((FIX / "sbazar_search.json").read_text(encoding="utf8")), seen)
    stub = p.parse_url("https://www.sbazar.cz/inzerat/101-x")
    stub.seller_key = "sbazar:901"
    page, _ = p.by_seller(stub)
    assert len(page) == 4 and dict(seen[0].params)["user_id"] == "901"
    stub.seller_key = "sbazar:abc"
    with pytest.raises(ValueError):
        p.by_seller(stub)


def test_links():
    p = Sbazar()
    assert p.parse_url("https://www.sbazar.cz/inzerat/123456789-iphone-17").ad_id == "123456789"
    assert p.parse_url("https://sbazar.cz/inzerat/123456789").currency == "CZK"
    assert not p.parse_url("https://sbazar.cz.evil.com/inzerat/1-x") and not p.parse_url("https://www.sbazar.cz/rozbalena-nabidka/x-1")


def test_it_is_read_on_every_czech_hunt():
    assert "sbazar" in MARKETS["cz"] and REGISTRY["sbazar"]().market == "cz"


def test_photo_servers_differ_only_by_number():
    asked = []
    h = http.Http(Sbazar.image_hosts, delay=(0, 0), transport=httpx.MockTransport(lambda r: asked.append(r.url.host) or httpx.Response(200)))
    h.get("https://d46-a.sdn.cz/x"), h.get("https://d790-a.sdn.cz/x")
    for bad in ("evil.sdn.cz", "d46-a.sdn.cz.evil.com", "d-a.sdn.cz", "d#-a.sdn.cz"):
        with pytest.raises((ValueError, httpx.InvalidURL)):
            h.get(f"https://{bad}/x")
    assert asked == ["d46-a.sdn.cz", "d790-a.sdn.cz"]
