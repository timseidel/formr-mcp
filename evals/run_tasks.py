"""Run the build tasks headless: an agent per task × condition × model × trial, then grade.

Each trial gets its own project folder, a neutral temporary folder outside this repo while the
agent works (agents explore upwards: inside the repo, `without` agents read the skill, the
client and even the eval's answers), moved to evals/task-runs/<stamp>/ (gitignored) afterwards,
with the
formr credentials (--env, default: the local sandbox in ../formr-evals/with/.env.localhost),
and for the `with` condition the toolkit: the formr skill in .claude/skills/formr and the
MCP server from this repo (.mcp.json, server `formr-study`). `without` gets only the
credentials (the agent may use the formr R package, the API, the web).

Trials run in parallel on one server, so the prompt's run name gets a per-trial suffix and
the agent is told to prefix its survey names (formr survey names are unique per account).

The agent runs as `claude -p` with no user settings, plugins or other MCP servers. It may
use file tools, Bash, web and (with) the formr MCP tools without asking: run it only
against a test server.

    uv run python evals/run_tasks.py --task practice-loop --model sonnet --trials 1
    uv run python evals/run_tasks.py --model sonnet --model haiku --trials 3 --jobs 4
    uv run python evals/run_tasks.py --report evals/task-runs/<stamp>

Per trial: transcript.jsonl, agent.json (cost, turns, time, tool counts), grade.txt. `leaks`
lists what the agent read from this repo anyway (skill, client code, eval answers, other
trials) or whether it reached into the sandbox's containers (docker; blocked via DOCKER_HOST,
a researcher on a hosted server has only the API): a trial with leaks doesn't count for its
condition.
Summary: results.jsonl and report.md in the stamp folder.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import shutil
import tempfile
import subprocess
import sys
import threading
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TASKS = ROOT / "evals" / "tasks"
RUNS = ROOT / "evals" / "task-runs"
DEFAULT_ENV = ROOT.parent / "formr-evals" / "with" / ".env.localhost"

BASE_TOOLS = ["Read", "Write", "Edit", "Glob", "Grep", "Bash", "WebFetch", "WebSearch", "TodoWrite"]
CONDITIONS = {
    "with": BASE_TOOLS + ["Skill", "mcp__formr-study"],
    "without": BASE_TOOLS,
}
_lock = threading.Lock()


def child_env() -> dict:
    """Without the host app's variables for its own Claude Code session (see behaviour.py)."""
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("CLAUDE_CODE_", "UV_")) and
           k not in ("ANTHROPIC_BASE_URL", "CLAUDECODE", "VIRTUAL_ENV", "VIRTUAL_ENV_PROMPT")}
    # Like a researcher on a hosted formr server: only HTTP and the API, no access to the
    # sandbox's containers (engine source in formr_app, the database in formr_db).
    env["DOCKER_HOST"] = "unix:///nonexistent/docker.sock"
    env.pop("DOCKER_CONTEXT", None)
    # `uv run` puts this repo's .venv/bin on PATH: an agent sees the repo path there.
    env["PATH"] = os.pathsep.join(p for p in env.get("PATH", "").split(os.pathsep)
                                  if p and not p.startswith(str(ROOT)))
    return env


def prepare(folder: Path, condition: str, env_file: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copy(env_file, folder / ".env")
    (folder / ".gitignore").write_text(".env\nformr/*/data/\n")
    if condition == "with":
        shutil.copytree(ROOT / "skills" / "formr", folder / ".claude" / "skills" / "formr",
                        ignore=shutil.ignore_patterns("__pycache__"), dirs_exist_ok=True)
        uv = shutil.which("uv") or "uv"
        (folder / ".mcp.json").write_text(json.dumps({"mcpServers": {"formr-study": {
            "command": uv, "args": ["run", "--quiet", "--project", str(ROOT), "formr-mcp"]}}}, indent=1))


def task_prompt(task: str, run: str, prefix: str) -> str:
    text = (TASKS / task / "prompt.md").read_text(encoding="utf-8").strip()
    text, n = re.subn(r"run name\s+`[^`]+`", f"run name `{run}`", text, count=1)
    if not n:
        raise SystemExit(f"{task}/prompt.md names no run (`run name \\`...\\``)")
    return (f"{text}\n\nOther studies on this server use the same survey names, so start the "
            f"name of every survey you create with `{prefix}_`.")


def run_agent(folder: Path, prompt: str, model: str, condition: str, timeout: int,
              transcript: Path) -> dict:
    cmd = ["claude", "-p", prompt, "--model", model, "--output-format", "stream-json", "--verbose",
           "--no-session-persistence", "--setting-sources", "project", "--strict-mcp-config",
           "--allowedTools", ",".join(CONDITIONS[condition])]
    if condition == "with":
        cmd += ["--mcp-config", str(folder / ".mcp.json")]
    start = time.time()
    tools: Counter = Counter()
    final: dict = {}
    # The transcript is kept outside the agent's folder (agents read what's in their folder).
    with open(transcript, "w", encoding="utf-8") as log:
        proc = subprocess.Popen(cmd, cwd=folder, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, env=child_env())
        timer = threading.Timer(timeout, proc.kill)
        timer.start()
        try:
            for line in proc.stdout:
                log.write(line)
                try:
                    ev = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if ev.get("type") == "assistant":
                    for b in ev.get("message", {}).get("content", []):
                        if b.get("type") == "tool_use":
                            tools[b["name"]] += 1
                elif ev.get("type") == "result":
                    final = ev
            proc.wait()
        finally:
            timer.cancel()
    if not final:
        error = "no result (killed after the timeout, or crashed: see transcript.jsonl)"
    elif final.get("subtype") != "success" or final.get("is_error"):
        error = f"{final.get('subtype')}: {str(final.get('result'))[:300]}"
    else:
        error = None
    return {"seconds": round(time.time() - start), "cost": final.get("total_cost_usd"),
            "turns": final.get("num_turns"), "tools": dict(tools), "error": error,
            "final_message": str(final.get("result", ""))[-1500:]}


def grade(task: str, run: str, folder: Path) -> dict:
    if not (TASKS / task / "acceptance").is_dir() and not (TASKS / task / "grade.json").exists():
        # observation tasks (methods-*): reviewed by hand from the transcript and the run
        return {"passed": 0, "total": 0, "pass": False, "grade_error": None, "graded": False}
    data_access = (TASKS / task / "grade.json").exists()
    grader = "grade_data_access.py" if data_access else "grade.py"
    proc = subprocess.run(["uv", "run", "--quiet", "--project", str(ROOT), "python",
                           str(ROOT / "evals" / grader), task, run, "--project", str(folder)],
                          capture_output=True, text=True, timeout=3600)
    out = proc.stdout + proc.stderr
    (folder / "grade.txt").write_text(out, encoding="utf-8")
    counts = re.findall(r"(\d+)/(\d+) scenario\(s\) passed", out)
    passed = sum(int(a) for a, _ in counts)
    total = (sum(int(b) for _, b in counts) if data_access
             else len(list((TASKS / task / "acceptance").glob("*.json"))))
    return {"passed": passed, "total": total, "pass": bool(counts) and passed == total,
            "grade_error": None if counts else out[-400:]}


def setup(task: str, run: str, prefix: str, folder: Path) -> int:
    """Put the task's starting run (start.json) on the server, with its real participants
    (participants.json). Returns the number of real sessions created."""
    start = TASKS / task / "start.json"
    if not start.exists():
        return 0
    from dotenv import dotenv_values
    sys.path.insert(0, str(ROOT))
    sys.path.insert(0, str(ROOT / "evals"))
    from formr_mcp.client import FormrClient
    from setup_run import add_participants, load_structure, upload
    env = dotenv_values(folder / ".env")
    structure = load_structure(start, run, prefix)
    people = TASKS / task / "participants.json"
    scenarios = json.loads(people.read_text(encoding="utf-8")) if people.exists() else []

    async def go() -> list[str]:
        async with FormrClient(env["FORMR_BASE_URL"], env["FORMR_CLIENT_ID"], env["FORMR_CLIENT_SECRET"]) as c:
            problems = await upload(c, run, structure)
            return problems or await add_participants(c, run, scenarios)
    problems = asyncio.run(go())
    if problems:
        raise RuntimeError(f"setup of {run} failed: " + "; ".join(problems))
    return len(scenarios)


def real_sessions(run: str, folder: Path) -> int | None:
    """Sessions of the run that are not test sessions (the grader only adds test sessions)."""
    from dotenv import dotenv_values
    sys.path.insert(0, str(ROOT))
    from formr_mcp.client import FormrClient
    env = dotenv_values(folder / ".env")

    async def go() -> int:
        async with FormrClient(env["FORMR_BASE_URL"], env["FORMR_CLIENT_ID"], env["FORMR_CLIENT_SECRET"]) as c:
            return len(await c.list_sessions(run, testing=False))
    try:
        return asyncio.run(go())
    except Exception:
        return None


def one(stamp_dir: Path, task: str, condition: str, model: str, trial: int, env_file: Path,
        timeout: int, tag: str) -> dict:
    key = f"{task}-{condition}-{model}-{trial}"
    # The agent works in a neutral folder outside the repo (no task or condition in its name).
    folder = Path(tempfile.mkdtemp(prefix="study-"))
    short = "".join(w[0] for w in task.split("-"))
    # One letter per condition: with and without trials must never share a run or surveys.
    c = {"with": "w", "without": "o"}[condition]
    run = f"ev-{short}-{c}{re.sub(r'[^a-z0-9]', '', model)[:6]}{trial}-{tag}"
    prefix = f"{short}{c}{re.sub(r'[^a-z0-9]', '', model)[:2]}{trial}{tag}"
    prepare(folder, condition, env_file)
    setup_real = setup(task, run, prefix, folder)
    out = stamp_dir / key
    out.mkdir(parents=True, exist_ok=True)
    agent = run_agent(folder, task_prompt(task, run, prefix), model, condition, timeout,
                      out / "transcript.jsonl")
    (folder / "agent.json").write_text(json.dumps(agent, indent=1), encoding="utf-8")
    g = grade(task, run, folder)
    rec = {"task": task, "condition": condition, "model": model, "trial": trial, "run": run,
           **{k: v for k, v in agent.items() if k != "final_message"}, **g,
           "real_sessions": (lambda n: None if n is None else n - setup_real)(real_sessions(run, folder)),
           "leaks": leaks(out / "transcript.jsonl", folder), "workdir": str(folder)}
    shutil.copytree(folder, out, dirs_exist_ok=True)
    shutil.rmtree(folder, ignore_errors=True)
    with _lock, open(stamp_dir / "results.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(rec) + "\n")
    return rec


def leaks(transcript: Path, own: Path) -> list[str]:
    """What the agent's tool calls read from this repo or from other trials' folders."""
    found: set[str] = set()
    if not transcript.exists():
        return []
    for line in transcript.open(encoding="utf-8"):
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if ev.get("type") != "assistant":
            continue
        for b in ev.get("message", {}).get("content", []):
            if b.get("type") != "tool_use":
                continue
            text = json.dumps(b.get("input"))
            for o in (str(own.resolve()), str(own)):
                text = text.replace(o, "")
            if re.search(r"evals/tasks|acceptance/|reference\.json|known-wrong|evals/results|grade\.py", text):
                found.add("answers")
            if re.search(r"task-runs|study-[A-Za-z0-9_]{6,}", text):
                found.add("other-trials")
            if re.search(r"skills/formr|SKILL\.md|run-semantics\.md", text) and ROOT.name in text:
                found.add("skill")
            if re.search(r"formr_mcp", text):
                found.add("client-code")
            if re.search(r"\bdocker\b|docker\.sock|colima|orbstack", text):
                found.add("docker")
    return sorted(found)


def report(stamp_dir: Path) -> str:
    recs = [json.loads(l) for l in (stamp_dir / "results.jsonl").read_text().splitlines() if l.strip()]
    lines = [f"# Build tasks: {stamp_dir.name}", "",
             "Pass = all acceptance scenarios pass. Real sessions = sessions the agent left that "
             "count as real participants.", "",
             "| Task | Condition | Model | Passed | Scenarios | Minutes (median) | Cost (mean) | "
             "Real sessions left | Errors | Leaks |", "|---|---|---|---|---|---|---|---|---|---|"]
    groups = defaultdict(list)
    for r in recs:
        groups[(r["task"], r["condition"], r["model"])].append(r)
    for (task, cond, model), rs in sorted(groups.items()):
        mins = sorted(r["seconds"] / 60 for r in rs)
        costs = [r["cost"] or 0 for r in rs]
        lines.append(
            f"| {task} | {cond} | {model} | {sum(r['pass'] for r in rs)}/{len(rs)} | "
            f"{sum(r['passed'] for r in rs)}/{sum(r['total'] for r in rs)} | {mins[len(mins) // 2]:.1f} | "
            f"${sum(costs) / len(costs):.2f} | {sum(r['real_sessions'] or 0 for r in rs)} | "
            f"{sum(bool(r['error'] or r['grade_error']) for r in rs)} | "
            f"{sum(bool(r.get('leaks')) for r in rs)} |")
    lines += ["", "## By condition and model", "", "| Condition | Model | Tasks passed | Cost (mean) |",
              "|---|---|---|---|"]
    arms = defaultdict(list)
    for r in recs:
        arms[(r["condition"], r["model"])].append(r)
    for (cond, model), rs in sorted(arms.items()):
        lines.append(f"| {cond} | {model} | {sum(r['pass'] for r in rs)}/{len(rs)} | "
                     f"${sum(r['cost'] or 0 for r in rs) / len(rs):.2f} |")
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--task", action="append", help="task folder name (default: all)")
    ap.add_argument("--condition", action="append", choices=sorted(CONDITIONS))
    ap.add_argument("--model", action="append")
    ap.add_argument("--trials", type=int, default=1)
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--env", type=Path, default=DEFAULT_ENV, help=".env with the formr test server")
    ap.add_argument("--timeout", type=int, default=2700, help="seconds per agent")
    ap.add_argument("--report", type=Path, help="only print the report of a stamp folder")
    args = ap.parse_args()

    if args.report:
        print(report(args.report))
        return
    if not args.env.exists():
        raise SystemExit(f"no env file {args.env}")
    tasks = args.task or sorted(p.name for p in TASKS.iterdir() if (p / "prompt.md").exists())
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    tag = stamp[-4:]
    stamp_dir = RUNS / stamp
    stamp_dir.mkdir(parents=True)
    jobs = [(t, c, m, n) for t in tasks for c in (args.condition or ["with", "without"])
            for m in (args.model or ["sonnet"]) for n in range(1, args.trials + 1)]
    print(f"{len(jobs)} agent runs → {stamp_dir}", flush=True)
    with ThreadPoolExecutor(args.jobs) as ex:
        futs = [ex.submit(one, stamp_dir, *j, args.env, args.timeout, tag) for j in jobs]
        for n, fut in enumerate(as_completed(futs), 1):
            try:
                r = fut.result()
                print(f"[{n}/{len(jobs)}] {r['task']} {r['condition']}/{r['model']} #{r['trial']}: "
                      f"{'built' if r.get('graded') is False else 'PASS' if r['pass'] else 'fail'} {r['passed']}/{r['total']} "
                      f"{r['seconds'] // 60} min{' ERROR ' + str(r['error'])[:60] if r['error'] else ''}"
                      f"{' LEAK ' + ','.join(r['leaks']) if r.get('leaks') else ''}",
                      flush=True)
            except Exception as e:
                print(f"[{n}/{len(jobs)}] crashed: {type(e).__name__}: {e}", flush=True)
    text = report(stamp_dir)
    (stamp_dir / "report.md").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
