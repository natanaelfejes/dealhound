"""One run of contestant A or B from compare.md: the same agent, model, effort, tools and time limit; only A gets dealhound.

    python bench/compare.py A piano "a digital piano with 88 weighted keys, up to 250 euros" --program <checkout> --out <folder>

Each run starts in an empty folder with an empty Claude Code configuration, so it needs ANTHROPIC_API_KEY. Its file tools reach only
that folder and, for A, dealhound's guide and its own hunts. There A may change hunt.yaml and nothing else, because dealhound runs the Python
files in its sites folder. These are Claude Code's permission rules, not a sandbox. Everything a run did is kept in run.jsonl.
"""
import argparse, collections, json, os, pathlib, signal, subprocess, sys, time

ASK = ("I want to buy {goods}. I live in Bratislava. Look at used, refurbished and new offers in Slovakia, Czechia and Austria that I can pick up within 100 km "
       "or have delivered. Find the five best offers available right now. For each give the direct link to that very ad or product, the price with its currency, "
       "the place, the condition, and one sentence on why it is worth it. Leave out anything you did not open yourself. If you find fewer than five, say so.")
# coverage.md: the whole market instead of five offers
EVERY = ("List every ad for {goods} that is online right now on {sites}. Where it is does not matter. Give one line per ad: the direct link, the price with its currency. "
         "Leave out other models, accessories, wanted ads and broken items. Say which lists you did not read to the end.")
MODEL, EFFORT, MINUTES, USD = "claude-opus-5-6", "high", 60, 15
BROWSER = {"mcpServers": {"browser": {"command": "npx", "args": ["-y", "@playwright/mcp@0.0.88", "--headless", "--isolated"]}}}
TOOLS = ["WebSearch", "WebFetch", "Edit(./**)", "Agent", "Skill", "ToolSearch", "TaskOutput", "mcp__browser"]


def command(who, goods, program, home, ask=ASK):
    hunts = (home / "deals").as_posix()
    tools = TOOLS + (["Bash(deals:*)", f"Read(/{(program / 'skills').as_posix()}/**)", f"Read(/{hunts}/**)", f"Edit(/{hunts}/*/hunt.yaml)"] if who == "A" else [])
    return ["claude", "-p", ask.format(goods=goods), "--model", MODEL, "--effort", EFFORT, "--output-format", "stream-json", "--verbose",
            "--setting-sources", "project", "--strict-mcp-config", "--mcp-config", json.dumps(BROWSER), "--permission-mode", "dontAsk",
            "--max-budget-usd", str(USD), "--disallowedTools", "mcp__browser__browser_run_code_unsafe",
            "--allowedTools", ",".join(tools)] + (["--plugin-dir", str(program)] if who == "A" else [])


def read(log):
    """The events of a run; one that was stopped may end in the middle of a line."""
    lines = [line for line in log.splitlines() if line.startswith("{")]
    try:
        return [json.loads(line) for line in lines]
    except json.JSONDecodeError:
        return [json.loads(line) for line in lines[:-1]]


def summary(events):
    """Tokens of the whole run, sub-agents included, as Claude Code itself reports them."""
    end = next((e for e in reversed(events) if e.get("type") == "result"), {})
    used = collections.Counter()
    for m in end.get("modelUsage", {}).values():
        used.update({k: m.get(k, 0) for k in ("inputTokens", "outputTokens", "cacheReadInputTokens", "cacheCreationInputTokens")})
    calls = collections.Counter(b["name"] for e in events if e.get("type") == "assistant" for b in e["message"]["content"] if b["type"] == "tool_use")
    return {"finished": end.get("subtype") == "success" and not end.get("is_error"), "tokens": dict(used), "models": sorted(end.get("modelUsage", {})),
            "usd_at_list_price": end.get("total_cost_usd"), "turns": end.get("num_turns"), "tools": dict(calls),
            "refused_tools": len(end.get("permission_denials", [])), "answer": end.get("result")}


def environment(who, program, home):
    keep = ("PATH", "HOME", "USER", "LANG", "TMPDIR", "SHELL", "ANTHROPIC_API_KEY")
    env = {k: os.environ[k] for k in keep if k in os.environ} | {"CLAUDE_CONFIG_DIR": str(home / "config"), "DEALS_HOME": str(home / "deals")}
    if who == "A":
        env["PATH"] = f"{program / '.venv/bin'}:{env['PATH']}"
    return env


def clean(out):
    """Claude Code reads CLAUDE.md of every folder above the one it starts in."""
    if found := [str(f) for d in (out, *out.parents) for f in (d / "CLAUDE.md", d / "AGENTS.md") if f.exists()]:
        sys.exit(f"--out lies under {found[0]}, which the contestants would read; choose another folder")


def run(who, name, goods, program, out, ask=ASK):
    home = out / f"{name}-{who}-{time.strftime('%m%d-%H%M%S')}"
    (home / "work").mkdir(parents=True)
    env = environment(who, program, home)
    began, late = time.time(), False
    with open(home / "run.jsonl", "w", encoding="utf8") as log, open(home / "errors.txt", "w", encoding="utf8") as bad:
        p = subprocess.Popen(command(who, goods, program, home, ask), cwd=home / "work", env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=bad, start_new_session=True)
        try:
            p.wait(MINUTES * 60)
        except subprocess.TimeoutExpired:
            late = True
        finally:  # its browser and any hunt still running end with it
            try:
                os.killpg(p.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            p.wait()
    events = read((home / "run.jsonl").read_text(encoding="utf8"))
    r = {"contestant": who, "request": name, "goods": goods, "began": time.strftime("%F %T", time.localtime(began)), "minutes": round((time.time() - began) / 60, 1),
         "out_of_time": late, "effort": EFFORT} | summary(events)
    (home / "result.json").write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf8")
    return home, r


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("who", choices=["A", "B"])
    ap.add_argument("name")
    ap.add_argument("goods")
    ap.add_argument("--program", type=pathlib.Path, required=True)
    ap.add_argument("--out", type=pathlib.Path, required=True)
    ap.add_argument("--sites", help="ask for every ad on these sites (coverage.md) instead of the five best offers")
    a = ap.parse_args()
    clean(a.out.resolve())
    home, r = run(a.who, a.name, a.goods, a.program.resolve(), a.out.resolve(), EVERY.replace("{sites}", a.sites) if a.sites else ASK)
    print(home, json.dumps({k: v for k, v in r.items() if k != "answer"}, ensure_ascii=False), sep="\n")
    sys.exit(not r["finished"])
