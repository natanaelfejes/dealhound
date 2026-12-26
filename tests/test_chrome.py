"""The client that speaks like Chrome keeps every guard of the plain one. Talks only to a server on this machine."""
import gzip
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest

from dealhound import http


@pytest.fixture
def site():
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append((self.path, {k.lower(): v for k, v in self.headers.items()}))
            body = gzip.compress("ponuky žlté".encode())
            self.send_response(302 if self.path == "/presun" else 200)
            if self.path == "/presun":
                self.send_header("Location", "https://inam.sk/")
            self.send_header("Set-Cookie", "relacia=1; Path=/")
            self.send_header("Content-Encoding", "gzip")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", seen
    server.shutdown()
    server.server_close()


def ask(url, transport=None, **headers):
    with httpx.Client(transport=transport or http.Chrome()) as c:
        return c.get(url, headers=headers)


def test_it_introduces_itself_as_chrome_and_unpacks_the_page(site):
    url, seen = site
    r = ask(url + "/hladaj", cookie="a=b")
    sent = seen[0][1]
    assert r.status_code == 200 and r.text == "ponuky žlté"
    assert "Chrome/" in sent["user-agent"] and "httpx" not in str(sent) and "sec-ch-ua" in sent
    assert sent["cookie"] == "a=b" and "text/html" in sent["accept"]


def test_a_redirect_is_handed_back_so_the_address_can_be_checked(site):
    url, seen = site
    r = ask(url + "/presun")
    assert r.status_code == 302 and r.headers["location"] == "https://inam.sk/" and len(seen) == 1


def test_cookies_stay_with_one_owner(site):
    """The client keeps them; the transport must not remember them behind its back."""
    url, seen = site
    t = http.Chrome()
    t.handle_request(httpx.Request("GET", url)).read()
    t.handle_request(httpx.Request("GET", url)).read()
    assert "cookie" not in seen[1][1]


def test_a_dead_address_is_a_transport_error():
    with pytest.raises(httpx.TransportError):
        ask("http://127.0.0.1:9/")


def test_the_guards_hold_for_it_too():
    c = http.Http(["a.sk"], (0, 0), chrome=True)
    assert isinstance(c.client._transport, http.Chrome)
    for url in ("https://b.sk/", "http://a.sk/", "https://a.sk:8443/"):
        with pytest.raises(ValueError):
            c.get(url)
    assert c.count == 0


def reply(status=200, **kw):
    return httpx.MockTransport(lambda r: httpx.Response(status, **kw))


def test_503_is_a_refusal_from_a_guarded_shop_and_a_hiccup_elsewhere(monkeypatch):
    calls = []
    t = httpx.MockTransport(lambda r: calls.append(1) or httpx.Response(503))
    monkeypatch.setattr(http.time, "sleep", lambda s: None)
    with pytest.raises(http.Blocked):
        http.Http(["a.sk"], (0, 0), transport=t, chrome=True).get("https://a.sk/")
    assert len(calls) == 1
    with pytest.raises(httpx.HTTPStatusError):
        http.Http(["b.sk"], (0, 0), transport=t).get("https://b.sk/")
    assert len(calls) == 5


def test_a_fresh_client_forgets_the_last_visit():
    got = []
    t = httpx.MockTransport(lambda r: got.append(r.headers.get("cookie")) or httpx.Response(200, headers={"set-cookie": "x=1"}))
    for fresh in (False, True):
        c = http.Http(["a.sk"], (0, 0), transport=t, fresh=fresh)
        c.get("https://a.sk/"), c.get("https://a.sk/")
    assert got == [None, "x=1", None, None]


@pytest.mark.parametrize("host,ok", [("telefony.heureka.sk", True), ("heureka.sk", False), ("a.b.heureka.sk", False),
                                     ("evilheureka.sk", False), ("telefony.heureka.sk.evil.com", False)])
def test_a_star_stands_for_one_name(host, ok):
    c = http.Http(["*.heureka.sk"], (0, 0), transport=reply())
    if ok:
        assert c.get(f"https://{host}/").status_code == 200
    else:
        with pytest.raises(ValueError):
            c.get(f"https://{host}/")
