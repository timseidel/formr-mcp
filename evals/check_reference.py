"""Upload a task's reference solution to a test server and run its acceptance scenarios.

    uv run python evals/check_reference.py <task> [--env ../formr-evals/with/.env.localhost]

Creates (or replaces the structure of) run `ref-<task>` from tasks/<task>/reference.json,
in a project folder under evals/task-runs/refs/<task>/ (gitignored), then grades it like an
agent's run. A task is ready when its reference passes every acceptance scenario.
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


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("task")
    ap.add_argument("--env", type=Path, default=ROOT.parent / "formr-evals" / "with" / ".env.localhost")
    ap.add_argument("--run", help="run name (default ref-<task>)")
    args = ap.parse_args()

    from dotenv import dotenv_values
    from formr_mcp.client import FormrClient
    from formr_mcp.server import _normalize_survey_choices
    from formr_mcp.validation import missing_after_upload, validate_structure

    run = args.run or f"ref-{args.task}"
    task = ROOT / "evals" / "tasks" / args.task
    folder = ROOT / "evals" / "task-runs" / "refs" / args.task
    (folder / "formr" / run).mkdir(parents=True, exist_ok=True)
    shutil.copy(args.env, folder / ".env")
    structure = json.loads((task / "reference.json").read_text(encoding="utf-8"))
    structure["name"] = run
    _normalize_survey_choices(structure)
    errors = validate_structure(structure)
    if errors:
        raise SystemExit("reference.json does not validate:\n" + "\n".join(errors))
    (folder / "formr" / run / "run.json").write_text(json.dumps(structure, indent=2, ensure_ascii=False))
    env = dotenv_values(folder / ".env")

    async def upload() -> list[str]:
        async with FormrClient(env["FORMR_BASE_URL"], env["FORMR_CLIENT_ID"], env["FORMR_CLIENT_SECRET"]) as c:
            if not await c.get_runs(run):
                await c.create_run(run)
            await c.put_run_structure(run, structure)
            if structure.get("settings"):
                allowed = {k: v for k, v in structure["settings"].items() if k in ("cron_active", "custom_r", "expire_cookie")}
                if allowed:
                    await c.patch_run(run, allowed)
            return missing_after_upload(structure, await c.get_run_structure(run))

    problems = asyncio.run(upload())
    if problems:
        raise SystemExit("formr did not create everything:\n" + "\n".join(problems))
    print(f"uploaded {run} to {env['FORMR_BASE_URL']}")
    proc = subprocess.run([sys.executable, str(ROOT / "evals" / "grade.py"), args.task, run,
                           "--project", str(folder)], text=True)
    sys.exit(proc.returncode)


if __name__ == "__main__":
    main()
