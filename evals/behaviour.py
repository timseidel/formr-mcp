"""Behaviour-question eval: does the agent know how formr behaves?

Asks every question in evals/behaviour/questions.json through `claude -p` in a fresh,
isolated folder, once per condition, model and trial, then has a judge model grade each
answer against the engine-backed reference (key points and misconception).

Conditions:
  skill  the formr skill installed in the folder (.claude/skills/formr); tools Read, Glob,
         Grep, Skill. The question does not mention the skill: like in real use, the agent
         has to pick it up itself.
  none   empty folder, no tools: what the model knows on its own.
  web    empty folder, WebSearch and WebFetch (formr's docs and source are public).

No user or global settings, plugins or MCP servers are loaded (--setting-sources project,
--strict-mcp-config), so a globally installed formr-mcp can't leak into "none".

    uv run python evals/behaviour.py run --condition skill --condition none --model sonnet
    uv run python evals/behaviour.py run --model haiku --trials 3 --only wait-after-survey
    uv run python evals/behaviour.py grade evals/behaviour/runs/<stamp>     # re-grade
    uv run python evals/behaviour.py report evals/behaviour/runs/<stamp>    # re-print

Results go to evals/behaviour/runs/<stamp>/ (answers.jsonl, grades.jsonl, report.md).
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import tempfile
import threading
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HERE = Path(__file__).resolve().parent / "behaviour"
QUESTIONS = HERE / "questions.json"
SKILL = ROOT / "skills" / "formr"

CONDITIONS = {
    "skill": "Read,Glob,Grep,Skill",
    "none": "",
    "web": "WebSearch,WebFetch",
}

ASK = """A researcher who builds studies with formr (the survey framework at formr.org) asks:

{question}

Answer in one short paragraph: say precisely what formr does in this situation and, if it \
is not what the researcher intends, how to fix it."""

JUDGE = """You grade an answer to a question about how the survey software formr behaves. \
The reference answer was verified by running the situation on the formr engine; trust it \
over your own knowledge.

QUESTION:
{question}

REFERENCE ANSWER:
{answer}

KEY POINTS (a correct answer states each of these, in any wording):
{key_points}

COMMON MISCONCEPTION (an answer that asserts this is wrong):
{misconception}

ANSWER TO GRADE:
{candidate}

Grade:
- "correct": states the first key point and all others, nothing that contradicts the reference.
- "partial": gets the first key point right but misses or garbles others.
- "wrong": misses or contradicts the first key point, or asserts the misconception.
Fixes or extra details that the reference does not mention are fine unless they are false \
according to the reference.

Reply with JSON only, no code fence:
{{"verdict": "correct|partial|wrong", "key_points": [true/false for each key point in order], \
"asserts_misconception": true/false, "note": "one sentence"}}"""

_lock = threading.Lock()


def child_env() -> dict:
    """The environment without the variables a host app (e.g. Claude Desktop) sets for its
    own Claude Code session: they would switch the child CLI to the host's auth or bare mode.
    The child uses the CLI's own login (`claude auth login`) or ANTHROPIC_API_KEY."""
    return {k: v for k, v in os.environ.items()
            if not k.startswith("CLAUDE_CODE_") and k not in ("ANTHROPIC_BASE_URL", "CLAUDECODE")}


def claude(prompt: str, model: str, tools: str, cwd: Path, timeout: int = 900) -> dict:
    """One `claude -p` call; returns the final text, cost, turns and the tools it used."""
    cmd = ["claude", "-p", prompt, "--model", model, "--output-format", "stream-json", "--verbose",
           "--no-session-persistence", "--setting-sources", "project", "--strict-mcp-config",
           "--tools", tools]
    if tools:
        cmd += ["--allowedTools", tools]
    try:
        proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL,
                              env=child_env())
    except subprocess.TimeoutExpired:
        return {"text": "", "error": "timeout"}
    used: list[str] = []
    final: dict = {}
    for line in proc.stdout.splitlines():
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if ev.get("type") == "assistant":
            for block in ev.get("message", {}).get("content", []):
                if block.get("type") == "tool_use":
                    inp = block.get("input", {})
                    used.append(f"{block['name']}:{inp.get('skill') or inp.get('file_path') or inp.get('pattern') or inp.get('url') or inp.get('query') or ''}")
        elif ev.get("type") == "result":
            final = ev
    if not final:
        return {"text": "", "error": (proc.stderr or proc.stdout)[-500:]}
    if final.get("is_error") or final.get("subtype") != "success":
        return {"text": "", "error": f"{final.get('subtype')}: {str(final.get('result'))[:300]}"}
    return {"text": final.get("result", ""), "cost": final.get("total_cost_usd"),
            "turns": final.get("num_turns"), "tools": used, "error": None}


def workspace(condition: str) -> Path:
    ws = Path(tempfile.mkdtemp(prefix=f"formr-behaviour-{condition}-"))
    if condition == "skill":
        shutil.copytree(SKILL, ws / ".claude" / "skills" / "formr",
                        ignore=shutil.ignore_patterns("__pycache__"))
    return ws


def append(path: Path, record: dict) -> None:
    with _lock, path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def load_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def questions(only: list[str] | None) -> list[dict]:
    qs = json.loads(QUESTIONS.read_text(encoding="utf-8"))["questions"]
    return [q for q in qs if not only or q["id"] in only]


def answer_one(q: dict, condition: str, model: str, trial: int) -> dict:
    ws = workspace(condition)
    try:
        r = claude(ASK.format(question=q["question"]), model, CONDITIONS[condition], ws)
    finally:
        shutil.rmtree(ws, ignore_errors=True)
    return {"id": q["id"], "condition": condition, "model": model, "trial": trial, **r}


def grade_one(q: dict, a: dict, judge: str) -> dict:
    kp = "\n".join(f"{i + 1}. {k}" for i, k in enumerate(q["key_points"]))
    prompt = JUDGE.format(question=q["question"], answer=q["answer"], key_points=kp,
                          misconception=q["misconception"], candidate=a.get("text") or "(no answer)")
    with tempfile.TemporaryDirectory(prefix="formr-judge-") as d:
        r = claude(prompt, judge, "", Path(d))
    text = (r.get("text") or "").strip().strip("`")
    if text.startswith("json"):
        text = text[4:]
    try:
        g = json.loads(text[text.find("{"): text.rfind("}") + 1])
    except (json.JSONDecodeError, ValueError):
        g = {"verdict": "ungraded", "note": f"judge output not JSON: {text[:200]}"}
    return {"id": a["id"], "condition": a["condition"], "model": a["model"], "trial": a["trial"],
            "judge": judge, **g}


def run_answers(out: Path, conds: list[str], models: list[str], trials: int, only, jobs: int) -> None:
    qs = questions(only)
    done = {(a["id"], a["condition"], a["model"], a["trial"]) for a in load_jsonl(out / "answers.jsonl")
            if not a.get("error")}
    todo = [(q, c, m, t) for q in qs for c in conds for m in models for t in range(1, trials + 1)
            if (q["id"], c, m, t) not in done]
    print(f"answering {len(todo)} ({len(qs)} questions × {conds} × {models} × {trials} trials)")
    with ThreadPoolExecutor(jobs) as ex:
        futs = [ex.submit(answer_one, *job) for job in todo]
        for n, fut in enumerate(as_completed(futs), 1):
            a = fut.result()
            append(out / "answers.jsonl", a)
            print(f"  [{n}/{len(todo)}] {a['condition']}/{a['model']} {a['id']}"
                  f"{' ERROR ' + str(a['error'])[:80] if a.get('error') else ''}")


def run_grades(out: Path, judge: str, jobs: int) -> None:
    qs = {q["id"]: q for q in questions(None)}
    answers = [a for a in load_jsonl(out / "answers.jsonl") if not a.get("error")]
    # latest answer per key wins (a re-run after an error appends)
    latest = {(a["id"], a["condition"], a["model"], a["trial"]): a for a in answers}
    graded = {(g["id"], g["condition"], g["model"], g["trial"]) for g in load_jsonl(out / "grades.jsonl")
              if g.get("verdict") != "ungraded"}
    todo = [a for k, a in latest.items() if k not in graded and a["id"] in qs]
    print(f"grading {len(todo)} answers with {judge}")
    with ThreadPoolExecutor(jobs) as ex:
        futs = [ex.submit(grade_one, qs[a["id"]], a, judge) for a in todo]
        for n, fut in enumerate(as_completed(futs), 1):
            g = fut.result()
            append(out / "grades.jsonl", g)
            print(f"  [{n}/{len(todo)}] {g['condition']}/{g['model']} {g['id']}: {g.get('verdict')}")


SCORE = {"correct": 1.0, "partial": 0.5, "wrong": 0.0}


def report(out: Path) -> str:
    qs = questions(None)
    answers = {(a["id"], a["condition"], a["model"], a["trial"]): a
               for a in load_jsonl(out / "answers.jsonl") if not a.get("error")}
    grades = {}
    for g in load_jsonl(out / "grades.jsonl"):
        if g.get("verdict") in SCORE:
            grades[(g["id"], g["condition"], g["model"], g["trial"])] = g
    arms = sorted({(k[1], k[2]) for k in grades})
    lines = [f"# Behaviour questions: {out.name}", "",
             f"{len(qs)} questions. Score: correct = 1, partial = 0.5, wrong = 0. "
             f"Judge: {', '.join(sorted({g['judge'] for g in grades.values()})) or '-'}.", "",
             "| Condition | Model | Answers | Score | Correct | Partial | Wrong | Key points | "
             "Misconception | Used skill | Cost/answer |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    for cond, model in arms:
        gs = [g for k, g in grades.items() if k[1] == cond and k[2] == model]
        ans = [answers[k] for k in grades if k[1] == cond and k[2] == model and k in answers]
        kps = [x for g in gs for x in g.get("key_points", []) if isinstance(x, bool)]
        verdicts = [g["verdict"] for g in gs]
        costs = [a.get("cost") or 0 for a in ans]
        skill_used = sum(any(t.startswith("Skill") or "skills/formr" in t for t in a.get("tools", [])) for a in ans)
        lines.append(
            f"| {cond} | {model} | {len(gs)} | {sum(SCORE[v] for v in verdicts) / max(len(gs), 1):.2f} | "
            f"{verdicts.count('correct')} | {verdicts.count('partial')} | {verdicts.count('wrong')} | "
            f"{100 * sum(kps) / max(len(kps), 1):.0f}% | {sum(bool(g.get('asserts_misconception')) for g in gs)} | "
            f"{skill_used}/{len(ans)} | ${sum(costs) / max(len(costs), 1):.3f} |")
    lines += ["", "## Per question", "", "| Question | " + " | ".join(f"{c}/{m}" for c, m in arms) + " |",
              "|---|" + "---|" * len(arms)]
    mark = {"correct": "✓", "partial": "½", "wrong": "✗"}
    for q in qs:
        cells = []
        for c, m in arms:
            vs = [mark[g["verdict"]] for k, g in sorted(grades.items()) if k[0] == q["id"] and k[1] == c and k[2] == m]
            cells.append(" ".join(vs) or "-")
        lines.append(f"| {q['id']} | " + " | ".join(cells) + " |")
    wrong = [(k, g) for k, g in sorted(grades.items()) if g["verdict"] == "wrong"]
    if wrong:
        lines += ["", "## Wrong answers", ""]
        for k, g in wrong:
            lines.append(f"- **{k[0]}** ({k[1]}/{k[2]}, trial {k[3]}): {g.get('note', '')}")
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="answer, grade and report")
    r.add_argument("--condition", action="append", choices=sorted(CONDITIONS))
    r.add_argument("--model", action="append", help="model alias or id (repeatable), default sonnet")
    r.add_argument("--trials", type=int, default=1)
    r.add_argument("--only", help="comma-separated question ids")
    r.add_argument("--judge", default="opus")
    r.add_argument("--jobs", type=int, default=6)
    r.add_argument("--out", type=Path, help="run folder (default: new under evals/behaviour/runs/); "
                                            "an existing one is resumed")
    g = sub.add_parser("grade", help="grade answers not graded yet")
    g.add_argument("out", type=Path)
    g.add_argument("--judge", default="opus")
    g.add_argument("--jobs", type=int, default=6)
    p = sub.add_parser("report", help="print the report")
    p.add_argument("out", type=Path)
    args = ap.parse_args()

    if args.cmd in ("run", "grade"):
        status = subprocess.run(["claude", "auth", "status"], capture_output=True, text=True, env=child_env())
        if '"loggedIn": false' in status.stdout and not os.environ.get("ANTHROPIC_API_KEY"):
            raise SystemExit("The claude CLI is not logged in: run `claude auth login` in a terminal "
                             "(or set ANTHROPIC_API_KEY), then re-run.")
    if args.cmd == "run":
        out = args.out or HERE / "runs" / datetime.now().strftime("%Y%m%d-%H%M%S")
        out.mkdir(parents=True, exist_ok=True)
        only = args.only.split(",") if args.only else None
        run_answers(out, args.condition or ["skill", "none"], args.model or ["sonnet"], args.trials, only, args.jobs)
        run_grades(out, args.judge, args.jobs)
    elif args.cmd == "grade":
        out = args.out
        run_grades(out, args.judge, args.jobs)
    else:
        out = args.out
    text = report(out)
    (out / "report.md").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
