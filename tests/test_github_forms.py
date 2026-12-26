"""GitHub drops an issue form with an unknown key without telling anybody."""
import pathlib

import pytest
import yaml

FORMS = [f for f in sorted((pathlib.Path(__file__).parent.parent / ".github/ISSUE_TEMPLATE").glob("*.yml")) if f.name != "config.yml"]
KEYS = {"label", "description", "placeholder", "value", "render", "options", "multiple", "default"}


@pytest.mark.parametrize("form", FORMS, ids=lambda f: f.name)
def test_a_form_has_only_keys_github_knows(form):
    data = yaml.safe_load(form.read_text(encoding="utf8"))
    assert {"name", "description", "body"} <= set(data)
    for part in data["body"]:
        assert set(part) <= {"type", "id", "attributes", "validations"} and set(part["attributes"]) <= KEYS
        assert part["type"] == "markdown" or part["attributes"]["label"]


def test_the_forms_are_there():
    assert len(FORMS) == 3
