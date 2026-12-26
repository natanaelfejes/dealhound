import os
import tempfile

import pytest

os.environ["DEALS_HOME"] = tempfile.gettempdir() + "/no-deals-here"  # before the import: it loads the user's own sites
for k in [k for k in os.environ if k.startswith("DEALS_PROXY")]:
    del os.environ[k]

from dealhound import http, report


@pytest.fixture(autouse=True)
def one_site_a_market(request, monkeypatch):
    """Most tests run one site and expect a complete report; test_guarded.py looks at the ones that came later."""
    if request.module.__name__ != "test_guarded":
        every = report.sites_of
        monkeypatch.setattr(report, "sites_of", lambda hunt, markets: [n for n in every(hunt, markets) if not n.startswith("facebook")])


@pytest.fixture(autouse=True)
def no_pause_left_over(monkeypatch):
    monkeypatch.setattr(http, "PACE", {})


@pytest.fixture(autouse=True)
def own_folder(monkeypatch, tmp_path_factory):
    """No test may read or write the user's own hunts, or see limits set by the user or by the test before it."""
    for k in [k for k in os.environ if k.startswith(("DEALS_PER_", "DEALS_PAUSE", "DEALS_REST"))]:
        monkeypatch.delenv(k)
    monkeypatch.setenv("DEALS_HOME", str(tmp_path_factory.mktemp("home")))
