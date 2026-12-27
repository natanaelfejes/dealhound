"""How often one site may be asked, across runs and hunts, and how the user changes it."""
import time

import httpx
import pytest

from dealhound import cli, http, hunt
from dealhound.providers import REGISTRY


def client(name="shop", delay=(0, 0), hosts=("a.sk",)):
    return http.Http(hosts, delay, cap=10_000, transport=httpx.MockTransport(lambda r: httpx.Response(200)), name=name)


def ask(n=1, **kw):
    c = client(**kw)
    for _ in range(n):
        c.get("https://a.sk/")
    return c


def test_the_hourly_limit_counts_every_run(monkeypatch):
    monkeypatch.setenv("DEALS_PER_HOUR", "3")
    ask(2)
    c = ask(1)
    with pytest.raises(http.CapReached) as e:
        c.get("https://a.sk/")
    told = str(e.value)
    assert "3 requests an hour" in told and "DEALS_PER_HOUR" in told
    # The message rounds up to the minute, which in the last minute of an hour is the next hour.
    assert any(time.strftime("%H:", time.localtime(time.time() + s)) in told for s in (3600, 3660))


def test_the_limit_ends_when_the_hour_does(monkeypatch):
    monkeypatch.setenv("DEALS_PER_HOUR", "2")
    ask(2)
    real = time.time
    monkeypatch.setattr(time, "time", lambda: real() + 3601)
    ask(1)


def test_the_daily_limit_holds_after_the_hour(monkeypatch):
    monkeypatch.setenv("DEALS_PER_DAY", "2")
    ask(2)
    real = time.time
    monkeypatch.setattr(time, "time", lambda: real() + 3601)
    with pytest.raises(http.CapReached, match="2 requests a day.*DEALS_PER_DAY"):
        ask(1)


def test_the_recommended_limits_need_no_setting():
    assert http.limits("shop") == {"DEALS_PER_HOUR": 150, "DEALS_PER_DAY": 300}
    ask(150)
    with pytest.raises(http.CapReached, match="150 requests an hour"):
        ask(1)


def test_zero_switches_a_limit_off_and_one_site_can_differ(monkeypatch):
    monkeypatch.setenv("DEALS_PER_HOUR", "1")
    monkeypatch.setenv("DEALS_PER_HOUR_SHOP", "0")
    ask(3)
    ask(1, name="other", hosts=("a.sk", "b.sk"))
    with pytest.raises(http.CapReached):
        ask(1, name="other", hosts=("a.sk", "b.sk"))


@pytest.mark.parametrize("key, value", [("DEALS_PER_HOUR", "many"), ("DEALS_PER_DAY", "-1"), ("DEALS_PAUSE", "x"), ("DEALS_PAUSE", "-1"), ("DEALS_PAUSE", "nan"), ("DEALS_REST", "maybe")])
def test_a_wrong_setting_is_told(monkeypatch, key, value):
    monkeypatch.setenv(key, value)
    with pytest.raises(ValueError, match=key):
        client()


def test_the_pause_holds_between_runs_too(monkeypatch):
    slept = []
    ask(1, delay=(5, 5))
    http.PACE.clear()  # a new program
    monkeypatch.setattr(time, "sleep", slept.append)
    ask(1, delay=(5, 5))
    assert 4 < sum(slept) <= 5


def test_the_pause_can_be_longer_or_none(monkeypatch):
    monkeypatch.setenv("DEALS_PAUSE", "2")
    assert client(delay=(2, 4)).delay == (4, 8)
    monkeypatch.setenv("DEALS_PAUSE_SHOP", "0")
    assert client(delay=(2, 4)).delay == (0, 0)


def test_the_rest_after_a_refusal_can_be_switched_off(monkeypatch):
    def refusing():
        return http.Http(["a.sk"], (0, 0), transport=httpx.MockTransport(lambda r: httpx.Response(403)), name="shop")
    with pytest.raises(http.Blocked):
        refusing().get("https://a.sk/")
    with pytest.raises(http.Resting, match="recently.*DEALS_REST"):
        ask(1)
    monkeypatch.setenv("DEALS_REST", "off")
    ask(1)


def test_photos_and_exchange_rates_are_not_counted(monkeypatch):
    monkeypatch.setenv("DEALS_PER_HOUR", "1")
    ask(3, name="")


def test_every_site_has_the_limits():
    for n, make in REGISTRY.items():
        assert not make().hosts or make().http.log.limits == http.limits(n)


def test_facebook_in_five_countries_is_one_site(monkeypatch):
    monkeypatch.setenv("DEALS_PER_HOUR", "2")
    ask(1, name="facebook_sk")
    ask(1, name="facebook_cz")
    with pytest.raises(http.CapReached):
        ask(1, name="facebook_at")


def test_a_hunt_may_ask_for_more_than_300_requests():
    h = {"queries": ["lamp"], "budget_eur": {"max": 10}, "max_requests": 900}
    assert hunt.validate(h)["max_requests"] == 900


def test_a_higher_limit_brings_one_warning(monkeypatch):
    assert not cli.above_recommended(["shop", "other"])
    monkeypatch.setenv("DEALS_PER_HOUR_SHOP", "500")
    monkeypatch.setenv("DEALS_PER_DAY", "0")
    told = cli.above_recommended(["shop", "other"])
    assert "DEALS_PER_HOUR_SHOP=500" in told and "DEALS_PER_DAY=0" in told and "block" in told
    assert told.count("DEALS_PER_DAY") == 1


def test_a_damaged_log_is_told_and_not_ignored(tmp_path, monkeypatch):
    monkeypatch.setenv("DEALS_HOME", str(tmp_path))
    (tmp_path / ".requests.sqlite").write_bytes(b"not a database, long enough to be read as one" * 9)
    with pytest.raises(http.CapReached, match="requests.sqlite"):
        ask(1)
