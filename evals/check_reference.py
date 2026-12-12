"""Upload a task's reference solution to a test server and run its acceptance scenarios.

    uv run python evals/check_reference.py <task> [--env ../formr-evals/with/.env.localhost]

Creates (or replaces the structure of) run `ref-<task>` from tasks/<task>/reference.json,
in a project folder under evals/task-runs/refs/<task>/ (gitignored), then grades it like an
agent's run. A task is ready when its reference passes every acceptance scenario and its known-wrong
variant (--wrong) fails at least one; for a repair task, its start.json (--start, the run the
agent gets) must fail too.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "evals"))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("task")
    ap.add_argument("--env", type=Path, default=ROOT.parent / "formr-evals" / "with" / ".env.localhost")
    ap.add_argument("--run", help="run name (default ref-<task>, wrong-<task> with --wrong)")
    variant = ap.add_mutually_exclusive_group()
    variant.add_argument("--wrong", action="store_true",
                         help="check known-wrong.json instead: it must FAIL at least one scenario")
    variant.add_argument("--start", action="store_true",
                         help="check start.json instead (repair tasks): it must FAIL at least one scenario")
    args = ap.parse_args()
    kind = "wrong" if args.wrong else "start" if args.start else "ref"

    from dotenv import dotenv_values
    from formr_mcp.client import FormrClient
    from setup_run import load_structure, upload

    run = args.run or f"{kind}-{args.task}"
    task = ROOT / "evals" / "tasks" / args.task
    folder = ROOT / "evals" / "task-runs" / "refs" / (args.task + ("" if kind == "ref" else f"-{kind}"))
    (folder / "formr" / run).mkdir(parents=True, exist_ok=True)
    shutil.copy(args.env, folder / ".env")
    source = task / {"wrong": "known-wrong.json", "start": "start.json", "ref": "reference.json"}[kind]
    # {{prefix}} (tasks with a start.json): survey names of their own per task and variant
    prefix = {"wrong": "w", "start": "s", "ref": "r"}[kind] + "".join(w[0] for w in args.task.split("-"))
    structure = load_structure(source, run, prefix=prefix)
    (folder / "formr" / run / "run.json").write_text(json.dumps(structure, indent=2, ensure_ascii=False))
    env = dotenv_values(folder / ".env")

    async def go() -> list[str]:
        async with FormrClient(env["FORMR_BASE_URL"], env["FORMR_CLIENT_ID"], env["FORMR_CLIENT_SECRET"]) as c:
            return await upload(c, run, structure)

    problems = asyncio.run(go())
    if problems:
        raise SystemExit("formr did not create everything:\n" + "\n".join(problems))
    print(f"uploaded {run} to {env['FORMR_BASE_URL']}")
    proc = subprocess.run([sys.executable, str(ROOT / "evals" / "grade.py"), args.task, run,
                           "--project", str(folder)], text=True)
    if kind != "ref":
        label = "known-wrong" if kind == "wrong" else "start"
        print(label + (" is caught" if proc.returncode else " PASSES every scenario: the task can't tell it apart"))
        sys.exit(0 if proc.returncode else 1)
    sys.exit(proc.returncode)


if __name__ == "__main__":
    main()
