"""The comparison's runner: both sides get the same but dealhound, and every token counts. Starts no agent."""
import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("compare", Path(__file__).parents[1] / "bench/compare.py")
compare = importlib.util.module_from_spec(spec)
spec.loader.exec_module(compare)


def test_only_dealhound_differs_between_the_two_sides():
    a, b = (compare.command(who, "a lamp", Path("/program"), Path("/run")) for who in "AB")
    assert a[-2:] == ["--plugin-dir", str(Path("/program"))]
    allowed = b.index("--allowedTools") + 1
    assert a[allowed] == b[allowed] + f",Bash(deals:*),Read(/{Path('/program/skills').as_posix()}/**),Read(/{Path('/run/deals').as_posix()}/**),Edit(/{Path('/run/deals').as_posix()}/*/hunt.yaml)"
    assert a[:allowed] == b[:allowed]
    assert len(b) == allowed + 1 and "lamp" in b[2]


def test_the_coverage_request_is_the_one_published_in_its_rules():
    rules = (Path(__file__).parents[1] / "bench/coverage.md").read_text(encoding="utf8")
    assert "> " + compare.EVERY in rules
    asked = compare.command("B", "a lamp", Path("/program"), Path("/run"), compare.EVERY.replace("{sites}", "Bazoš.sk"))[2]
    assert "every ad for a lamp" in asked and "on Bazoš.sk." in asked


def test_tokens_of_every_model_and_refused_tools_are_counted():
    use = {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "WebSearch"}, {"type": "text", "text": "x"}]}}
    end = {"type": "result", "subtype": "success", "is_error": False, "total_cost_usd": 1.5, "num_turns": 3, "result": "five offers", "permission_denials": [{}],
           "modelUsage": {"opus": {"inputTokens": 10, "outputTokens": 5}, "haiku": {"inputTokens": 1, "cacheReadInputTokens": 7}}}
    r = compare.summary([use, use, end])
    assert r["finished"] and r["answer"] == "five offers" and r["refused_tools"] == 1 and r["tools"] == {"WebSearch": 2}
    assert r["tokens"] == {"inputTokens": 11, "outputTokens": 5, "cacheReadInputTokens": 7, "cacheCreationInputTokens": 0}


def test_a_log_cut_in_the_middle_of_a_line_is_still_read():
    assert compare.read('{"a": 1}\n{"b": {"c": 1}') == [{"a": 1}]


def test_a_run_cut_short_is_not_a_finished_one():
    assert compare.summary([])["finished"] is False
    assert compare.summary([{"type": "result", "subtype": "error_max_turns", "is_error": True}])["finished"] is False
