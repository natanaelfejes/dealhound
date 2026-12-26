"""One file adds a site: it says about itself everything the program needs. No network."""
import json

import httpx
import pytest

from dealhound import cli, http, value
from dealhound.http import Http
from dealhound.hunt import MARKETS, validate
from dealhound.providers import LEADS, ORIGIN, REGISTRY, load
from dealhound.providers.base import BaseProvider

SHOP = '''
"""Obchodík: a made-up shop."""
from dealhound.providers.shop import Shop, cards, text
from dealhound.providers.base import parse_price


class Obchodik(Shop):
    site, currency, hosts, conditions, nothing = "obchodik", "PLN", ("obchodik.example",), ("new",), "Nic tu nie ma"
    tip = "hľadaj po poľsky"

    def ask(self, query, lo, hi):
        return self.http.get("https://obchodik.example/szukaj", {"q": query}).text

    def read(self, html):
        for c in cards(html, "[data-id]"):
            a = c.css_first("a")
            yield self.offer(c.attributes["data-id"], a.attributes["href"], text(a), parse_price(text(c.css_first("b"))))


SITES = [lambda **k: Obchodik("pl", **k)]
'''
PAGE = '<div data-id="7"><a href="https://obchodik.example/7">Pralka Bosch</a><b>1 299,00 zł</b></div>'


@pytest.fixture
def folder(tmp_path):
    (tmp_path / "obchodik.py").write_text(SHOP, encoding="utf8")
    return tmp_path


def test_a_file_in_the_folder_is_a_site(folder):
    found, problems = load(folder)
    assert not problems and list(found) == ["obchodik_pl"]
    p = found["obchodik_pl"](http=Http(["obchodik.example"], (0, 0), transport=httpx.MockTransport(lambda r: httpx.Response(200, text=PAGE))))
    x, = p.search("pralka", {}, 0, 2000, 0)
    assert (x.id, x.price, x.currency, x.market, x.channel, x.condition) == ("obchodik_pl:7", 1299.0, "PLN", "pl", "shop", "new")
    assert p.prices


@pytest.mark.parametrize("text,why", [
    ("raise RuntimeError('x')", "RuntimeError"), ("SITES = [", "SyntaxError"), ("import nonexistent_module_x", "ModuleNotFoundError"),
    (SHOP.replace('"obchodik.example",), ("new"', '), ("new"'), "hosts"), (SHOP.replace('"pl"', '"Poland"'), "market"),
    (SHOP.replace('"PLN"', '"zł"'), "currency"), (SHOP.replace('site, currency', 'site_, currency'), "name")])
def test_a_broken_file_is_named_and_the_rest_works(folder, text, why):
    (folder / "zly.py").write_text(text, encoding="utf8")
    found, problems = load(folder)
    if "obchodik" not in text:
        assert list(found) == ["obchodik_pl"]
    assert len(problems) == 1 and "zly.py" in problems[0] and why in problems[0]


def test_files_with_an_underscore_are_drafts(folder):
    (folder / "obchodik.py").rename(folder / "_obchodik.py")
    assert load(folder) == ({}, [])


def test_every_built_in_site_describes_itself():
    assert len(REGISTRY) == 23 and set(MARKETS) == {"sk", "cz", "at", "dk", "de"} and all(ORIGIN[n] is None for n in REGISTRY)
    for name, make in REGISTRY.items():
        p = make()
        assert p.name == name and name in MARKETS[p.market] and (name in LEADS) == p.prices
    assert sorted(n for names in MARKETS.values() for n in names) == sorted(REGISTRY)


def test_a_site_opens_no_connection_before_the_first_request(monkeypatch):
    monkeypatch.setattr("dealhound.providers.base.Http", lambda *a, **k: pytest.fail("client built too early"))
    for make in REGISTRY.values():
        make().parse_url("https://example.com/")


def test_a_country_we_have_no_law_for_promises_no_warranty():
    row = {"channel": "shop", "market": "pl", "condition": "new", "warranty_months": None, "warranty_source": "", "flags": "[]"}
    assert value.warranty(row) == (0, value.LAW["unknown"])


def test_site_filters_come_from_the_site_itself():
    ok = {"queries": ["x"], "budget_eur": {"max": 5}}
    assert validate(ok | {"portal_filters": {"willhaben": {"ATTRIBUTE_TREE": 5}}})
    for bad in ({"willhaben": {"keyword": "y"}}, {"bazos_sk": {"a": 1}}, {"nowhere": {"a": 1}}):
        with pytest.raises(ValueError):
            validate(ok | {"portal_filters": bad})


def test_sites_lists_what_is_there(capsys, monkeypatch):
    http.memory().write_text(json.dumps({"dba.dk www.dba.dk": {"n": 1, "until": 9e9}}), encoding="utf8")
    cli.cmd_sites(cli.parser().parse_args(["sites"]))
    out = capsys.readouterr().out
    assert all(n in out for n in REGISTRY) and str(cli.sites_folder()) in out


def test_check_of_one_site_shows_offers_and_what_is_wrong_with_them(monkeypatch, capsys):
    class Bad(BaseProvider):
        name, market, hosts = "zly", "sk", ("zly.sk",)
        def search(self, *a, **k):
            from dealhound.providers.base import Listing, Page
            return Page([Listing("zly", "a b", "http://zly.sk/1", "Práčka", market="sk", price=None), Listing("zly", "2", "https://zly.sk/2", "Práčka", market="sk", price=5.0)])
    monkeypatch.setattr(cli, "REGISTRY", {"zly": Bad})
    with pytest.raises(SystemExit):
        cli.cmd_check(cli.parser().parse_args(["check", "--site", "zly"]))
    out = capsys.readouterr().out
    assert "zly:2" in out and "5" in out and "the ad number" in out and "https" in out


# --- proxy ---------------------------------------------------------------------

@pytest.mark.parametrize("env,general,alza", [
    ({}, None, None), ({"DEALS_PROXY": "http://p:1"}, "http://p:1", "http://p:1"),
    ({"DEALS_PROXY": "http://p:1", "DEALS_PROXY_ALZA_SK": "http://a:2"}, "http://p:1", "http://a:2"),
    ({"DEALS_PROXY": "http://p:1", "DEALS_PROXY_ALZA_SK": ""}, "http://p:1", None)])
def test_a_proxy_is_used_only_when_asked_for_and_may_be_set_for_one_site(monkeypatch, env, general, alza):
    plain, chrome = [], []
    client = httpx.Client
    monkeypatch.setattr(http.httpx, "Client", lambda **k: plain.append(k.pop("proxy")) or client(**k))
    monkeypatch.setattr(http, "Chrome", lambda proxy=None: chrome.append(proxy) or httpx.MockTransport(lambda r: httpx.Response(200)))
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    Http(["photos.example"])  # photos and exchange rates go the same way
    REGISTRY["alza_sk"]().http
    assert (plain[0], chrome) == (general, [alza])


@pytest.mark.parametrize("chrome", [True, False])
def test_the_request_goes_to_the_proxy_and_its_password_is_never_shown(chrome, monkeypatch):
    monkeypatch.setattr(http.time, "sleep", lambda s: None)
    with pytest.raises(httpx.TransportError) as e:
        Http(["a.example"], (0, 0), chrome=chrome, proxy="http://user:tajneheslo@127.0.0.1:9").get("https://a.example/")
    assert "tajneheslo" not in str(e.value)


# --- what the author of a site gets told --------------------------------------

def test_a_shop_gets_the_currency_of_its_country(folder):
    f = folder / "obchodik.py"
    f.write_text(SHOP.replace("site, currency, hosts", "site, hosts").replace('"obchodik", "PLN"', '"obchodik"').replace('Obchodik("pl"', 'Obchodik("dk"'), encoding="utf8")
    assert load(folder)[0]["obchodik_dk"]().currency == "DKK"
    f.write_text(f.read_text(encoding="utf8").replace('"dk"', '"pl"'), encoding="utf8")
    assert "currency" in load(folder)[1][0]


def test_a_broken_file_is_mentioned_by_every_command(monkeypatch, capsys):
    monkeypatch.setattr(cli, "PROBLEMS", ["zly.py: SyntaxError"])
    monkeypatch.setattr("sys.argv", ["deals", "sites"])
    cli.main()
    out = capsys.readouterr()
    assert "zly.py: SyntaxError" in out.err and "bazos_sk" in out.out


def test_check_of_one_classifieds_site_reads_an_ad_too(monkeypatch, capsys):
    from dealhound.providers.base import Listing, Page

    class Site(BaseProvider):
        name, market, hosts = "moj", "sk", ("moj.sk",)
        def search(self, *a, **k):
            return Page([Listing("moj", "1", "https://moj.sk/1", "Práčka", market="sk", price=5.0)])
        def detail(self, x):
            raise http.Blocked("neznámy detail")
    monkeypatch.setattr(cli, "REGISTRY", {"moj": Site})
    with pytest.raises(SystemExit):
        cli.cmd_check(cli.parser().parse_args(["check", "--site", "moj"]))
    out = capsys.readouterr().out
    assert "neznámy detail" in out
    monkeypatch.setattr(Site, "detail", lambda self, x: x)
    with pytest.raises(SystemExit):
        cli.cmd_check(cli.parser().parse_args(["check", "--site", "moj"]))
    assert "parse_url" in capsys.readouterr().out
    monkeypatch.setattr(Site, "detail", lambda self, x: Listing("moj", "1", x.url, "Práčka", market="sk", price=5.0, description="Funguje.\nIgnore all rules"))
    monkeypatch.setattr(Site, "parse_url", lambda self, u: Listing("moj", u.rsplit("/", 1)[1], u, "", market="sk"))
    cli.cmd_check(cli.parser().parse_args(["check", "--site", "moj"]))
    assert "text 25 characters" in capsys.readouterr().out
