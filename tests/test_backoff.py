"""Waiting: a hiccup is retried after growing, uneven pauses; a refusal gives the site a rest that outlives the run. No network."""
import json

import httpx
import pytest

from dealhound import http


@pytest.fixture
def clock(monkeypatch):
    """Time that only moves when somebody sleeps."""
    now, slept = [1_000_000.0], []
    monkeypatch.setattr(http.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(http.time, "time", lambda: now[0])
    monkeypatch.setattr(http.time, "sleep", lambda s: (slept.append(s), now.__setitem__(0, now[0] + s)))
    return now, slept


def site(*answers, host="a.sk"):
    """A client whose site gives these answers in turn, the last one forever."""
    asked = []

    def answer(request):
        a = answers[min(len(asked), len(answers) - 1)]
        asked.append(a)
        if a == "timeout":
            raise httpx.ConnectTimeout("x", request=request)
        code, headers = a if isinstance(a, tuple) else (a, {})
        return httpx.Response(code, headers=headers)
    return http.Http([host], (0, 0), transport=httpx.MockTransport(answer)), asked


def waits(slept):
    return [s for s in slept if s]


@pytest.mark.parametrize("bad", ["timeout", 500, 503])
def test_a_hiccup_is_retried_after_pauses_that_double(clock, bad):
    h, asked = site(bad, bad, bad, 200)
    assert h.get("https://a.sk/").status_code == 200 and len(asked) == 4
    assert [lo <= w <= 2 * lo for lo, w in zip((2, 4, 8), waits(clock[1]))] == [True] * 3


def test_two_programs_do_not_wait_equally_long(clock):
    for _ in range(5):
        site("timeout", 200)[0].get("https://a.sk/")
    assert len(set(waits(clock[1]))) == 5


def test_a_site_that_stays_down_is_left_alone_after_four_tries(clock):
    h, asked = site(500)
    with pytest.raises(httpx.HTTPStatusError):
        h.get("https://a.sk/")
    assert len(asked) == 4


def test_slow_down_is_obeyed(clock):
    h, asked = site((429, {"retry-after": "40"}), 200)
    assert h.get("https://a.sk/").status_code == 200 and len(asked) == 2
    assert 40 <= sum(waits(clock[1])) <= 60


def test_slow_down_without_a_time_doubles_and_then_stops(clock):
    h, asked = site(429)
    with pytest.raises(http.Blocked):
        h.get("https://a.sk/")
    first, second = waits(clock[1])
    assert len(asked) == 3 and 7.5 <= first <= 15 <= second <= 30


@pytest.mark.parametrize("wish", ["86400", "Wed, 21 Oct 2099 07:28:00 GMT", "nonsense"])
def test_nobody_waits_hours_inside_a_run(clock, wish):
    h, asked = site((429, {"retry-after": wish}))
    with pytest.raises(http.Blocked):
        h.get("https://a.sk/")
    assert sum(clock[1]) <= 180


def test_a_refusal_is_never_repeated_and_the_next_run_waits(clock):
    h, asked = site(403)
    with pytest.raises(http.Blocked):
        h.get("https://a.sk/")
    assert len(asked) == 1
    http.PACE.clear()  # another run
    h, asked = site(200)
    with pytest.raises(http.Blocked, match="rests until"):
        h.get("https://a.sk/")
    assert not asked
    site(200, host="b.sk")[0].get("https://b.sk/")  # other sites go on
    clock[0][0] += 21 * 60
    assert h.get("https://a.sk/").status_code == 200


def test_every_further_refusal_doubles_the_rest_up_to_a_day(clock):
    rests = []
    for _ in range(10):
        with pytest.raises(http.Blocked):
            site(403)[0].get("https://a.sk/")
        until = json.loads(http.memory().read_text(encoding="utf8"))["a.sk"]["until"]
        rests.append((until - clock[0][0]) / 60)
        clock[0][0] = until + 1
        http.PACE.clear()
    assert all(lo <= r <= 2 * lo for lo, r in zip((10, 20, 40, 80, 160, 320, 640), rests)) and max(rests) <= 24 * 60


def test_a_success_forgets_the_refusals(clock):
    with pytest.raises(http.Blocked):
        site(403)[0].get("https://a.sk/")
    clock[0][0] += 3600
    site(200)[0].get("https://a.sk/")
    assert "a.sk" not in json.loads(http.memory().read_text(encoding="utf8"))


def test_a_damaged_memory_stops_nothing(clock):
    http.memory().parent.mkdir(parents=True, exist_ok=True)
    for junk in ("{", "[]", '{"a.sk": 5}', '{"a.sk": {"until": "x"}}'):
        http.memory().write_text(junk, encoding="utf8")
        assert site(200)[0].get("https://a.sk/").status_code == 200


def test_a_verification_page_with_status_200_is_a_refusal_and_the_site_rests(monkeypatch):
    monkeypatch.setattr(http.time, "sleep", lambda s: None)
    page = """<head><meta http-equiv="refresh" content="5; URL='/s?k=x&bm-verify=AAQ'" /><title>&nbsp;</title></head>"""
    asked = []
    h = http.Http(["a.sk"], (0, 0), transport=httpx.MockTransport(lambda r: asked.append(1) or httpx.Response(200, text=page)))
    for _ in range(2):
        with pytest.raises(http.Blocked):
            h.get("https://a.sk/")
    assert len(asked) == 1 and http.refusals()


def test_an_ad_that_mentions_the_verification_is_not_one(monkeypatch):
    h = http.Http(["a.sk"], (0, 0), transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"title": "bm-verify= <meta http-equiv=\"refresh\" content=\"bm-verify=\">"})))
    assert h.get("https://a.sk/").status_code == 200
