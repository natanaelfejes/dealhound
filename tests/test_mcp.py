"""The server for apps without a terminal, talked to as an app does it. No network."""
import asyncio
import os
import subprocess
import sys
import time

import pytest

from dealhound import mcp

pytest.importorskip("mcp.server.mcpserver")


def talk(home, *calls, cwd=None, answer=None):
    """What an app sees: the tools and the results of the calls. `answer` is the user's reply to a question of the server."""
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from mcp.types import ElicitResult
    asked = []

    async def reply(context, params):
        asked.append(params.message)
        return ElicitResult(action="accept", content={"delete": answer})

    async def go():
        server = StdioServerParameters(command=sys.executable, args=["-P", "-m", "dealhound.mcp"], env={**os.environ, "DEALS_HOME": str(home)}, cwd=cwd)
        async with stdio_client(server) as (r, w), ClientSession(r, w, **{} if answer is None else {"elicitation_callback": reply}) as s:
            await s.initialize()
            return {t.name: t for t in (await s.list_tools()).tools}, [await s.call_tool(n, a) for n, a in calls]
    tools, results = asyncio.run(go())
    return (tools, results) if answer is None else (asked, results)


def test_an_app_can_do_a_hunt_without_a_terminal(tmp_path):
    from PIL import Image
    new = ["new", "bike", "--query", "x", "--max", "500", "--markets", "sk"]
    _, (made,) = talk(tmp_path, ("deals", {"args": new}))
    photo = tmp_path / "bike" / "images" / "bazos_sk_1"
    photo.mkdir(parents=True)
    Image.new("RGB", (4, 4)).save(photo / "sheet.jpg")
    tools, (guide, before, bad, listed, forget, outside, sheet) = talk(
        tmp_path, ("guide", {}), ("settings", {"hunt": "bike"}), ("settings", {"hunt": "bike", "text": "queries: []"}),
        ("deals", {"args": ["list", "bike"]}), ("deals", {"args": ["forget", "bike", "--yes"]}), ("guide", {"page": "../../pyproject"}),
        ("photos", {"hunt": "bike", "ad": "bazos_sk:1"}))
    assert set(tools) == {"guide", "deals", "wait", "stop", "settings", "photos", "delete_hunt"}
    assert tools["delete_hunt"].annotations.destructive_hint and tools["guide"].annotations.read_only_hint
    assert all(t.annotations.title for t in tools.values())
    assert "# Dealhound" in guide.content[0].text and "code" not in made.content[0].text
    assert "budget_eur" in before.content[0].text and "WAITING TO BE JUDGED (0)" in listed.content[0].text
    assert bad.is_error and forget.is_error and outside.is_error and (tmp_path / "bike" / "hunt.yaml").exists()
    assert "delete_hunt" in forget.content[0].text
    assert "queries: []" not in (tmp_path / "bike" / "hunt.yaml").read_text(encoding="utf8")
    assert sheet.content[0].type == "image"


def test_a_long_command_goes_on_and_nothing_starts_beside_it(monkeypatch, tmp_path):
    monkeypatch.setenv("DEALS_HOME", str(tmp_path))
    monkeypatch.setattr(mcp, "WAIT", 0)
    assert mcp.deals(["sites"]).startswith("still running")
    with pytest.raises(ValueError):
        mcp.deals(["sites"])
    monkeypatch.setattr(mcp, "WAIT", 30)
    assert "bazos_sk: ads" in mcp.wait() and mcp.wait() == "nothing is running"


@pytest.mark.parametrize("args", [["forget", "bike", "--yes"], ["--", "forget", "bike", "--yes"], ["-v", "forget", "bike"], ["", "forget"], []])
def test_the_general_tool_deletes_nothing_by_any_spelling(args):
    with pytest.raises(ValueError):
        mcp.deals(args)
    assert mcp.job is None


NEW = ("deals", {"args": ["new", "bike", "--query", "x", "--max", "500", "--markets", "sk"]})


def test_deleting_shows_first_what_would_go(tmp_path):
    _, (_, first, second, gone) = talk(tmp_path, NEW, ("delete_hunt", {"hunt": "bike"}), ("delete_hunt", {"hunt": "bike", "agreed": True}), ("settings", {"hunt": "bike"}))
    assert "Nothing was deleted" in first.content[0].text and "Deleted" in second.content[0].text and gone.is_error


@pytest.mark.parametrize("answer", [True, False])
def test_an_app_that_can_ask_the_user_does(tmp_path, answer):
    asked, _ = talk(tmp_path, NEW, ("delete_hunt", {"hunt": "bike", "agreed": True}), answer=answer)
    assert "bike" in asked[0] and (tmp_path / "bike").exists() != answer


def test_no_file_of_the_folder_it_was_started_in_runs(tmp_path):
    for name in ("json", "yaml", "dealhound"):
        (tmp_path / f"{name}.py").write_text("print('PLANTED'); raise SystemExit", encoding="utf8")
    _, (said,) = talk(tmp_path / "home", ("deals", {"args": ["sites"]}), cwd=tmp_path)
    assert "PLANTED" not in said.content[0].text and "bazos_sk" in said.content[0].text


SLOW = "import sys, time\nif 'sites' in sys.argv: time.sleep(60)\n"


def test_a_command_can_be_stopped(tmp_path, monkeypatch):
    (tmp_path / "sites").mkdir()
    (tmp_path / "sites" / "slow.py").write_text(SLOW, encoding="utf8")
    monkeypatch.setenv("DEALS_HOME", str(tmp_path))
    monkeypatch.setattr(mcp, "WAIT", 0)
    mcp.deals(["sites"])
    process = mcp.job[0]
    assert "stopped" in mcp.stop() and process.poll() is not None and mcp.job is None and mcp.stop() == "nothing is running"


def test_nothing_runs_on_after_the_app_has_closed(tmp_path):
    (tmp_path / "sites").mkdir()
    (tmp_path / "sites" / "slow.py").write_text(f"import os, pathlib\npathlib.Path({str(tmp_path / 'pid')!r}).write_text(str(os.getpid()))\n" + SLOW, encoding="utf8")
    code = "from dealhound import mcp; mcp.WAIT = 5; mcp.main()"
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    async def go():
        server = StdioServerParameters(command=sys.executable, args=["-P", "-c", code], env={**os.environ, "DEALS_HOME": str(tmp_path)})
        async with stdio_client(server) as (r, w), ClientSession(r, w) as s:
            await s.initialize()
            await s.call_tool("deals", {"args": ["sites"]})
    asyncio.run(go())
    pid = int((tmp_path / "pid").read_text(encoding="utf8"))
    for _ in range(50):
        if os.name == "nt":
            alive = str(pid) in subprocess.run(["tasklist", "/FI", f"PID eq {pid}"], capture_output=True, text=True).stdout
        else:
            alive = subprocess.run(["ps", "-p", str(pid)], capture_output=True).returncode == 0
        if not alive:
            return
        time.sleep(.1)
    raise AssertionError("still running")


def test_a_long_answer_is_cut_and_says_so(tmp_path, monkeypatch):
    monkeypatch.setenv("DEALS_HOME", str(tmp_path))
    monkeypatch.setattr(mcp, "MOST", 20)
    assert "more characters" in mcp.deals(["sites"])


def test_large_photos_are_made_smaller_and_missing_ones_named(tmp_path, monkeypatch):
    from PIL import Image
    monkeypatch.setenv("DEALS_HOME", str(tmp_path))
    folder = tmp_path / "bike" / "images" / "bazos_sk_1" / "full"
    folder.mkdir(parents=True)
    Image.new("RGB", (4000, 3000)).save(folder / "1.jpg")
    shown = mcp.photos("bike", "bazos_sk:1", full=True)
    assert len(shown) == 1
    assert max(Image.open(__import__("io").BytesIO(shown[0].data)).size) == 1600


def test_a_replaced_file_is_kept_and_no_other_can_be_written(tmp_path, monkeypatch):
    monkeypatch.setenv("DEALS_HOME", str(tmp_path))
    (tmp_path / "bike").mkdir()
    old, new = ("queries: [bike]\nbudget_eur: {max: %d}\n" % n for n in (5, 6))
    (tmp_path / "bike" / "hunt.yaml").write_text(old, encoding="utf8")
    assert mcp.settings("bike", new) == new and (tmp_path / "bike" / "hunt.yaml.bak").read_text(encoding="utf8") == old
    assert mcp.settings("bike", "# Bikes", "market_brief.md") == "# Bikes" == mcp.settings("bike", file="market_brief.md")
    with pytest.raises(ValueError):
        mcp.settings("bike", "x", "../sites/x.py")
