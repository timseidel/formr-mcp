"""Put a run on a test server: a task's reference solution, or the starting state of an
editing / data-protection task (tasks/<task>/start.json, with real participants from
tasks/<task>/participants.json).

Used by check_reference.py and run_tasks.py. Test servers only: it creates non-test
sessions with made-up answers.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def load_structure(path: Path, run: str, prefix: str = "") -> dict:
    """Read a run JSON, put in the run name and the survey prefix ({{prefix}}), and check it."""
    from formr_mcp.server import _normalize_survey_choices
    from formr_mcp.validation import validate_structure

    structure = json.loads(path.read_text(encoding="utf-8").replace("{{prefix}}", prefix))
    structure["name"] = run
    _normalize_survey_choices(structure)
    errors = validate_structure(structure)
    if errors:
        raise SystemExit(f"{path.name} does not validate:\n" + "\n".join(errors))
    return structure


async def upload(client, run: str, structure: dict) -> list[str]:
    """Create (or replace) the run and return what formr did not create."""
    from formr_mcp.validation import apply_survey_settings, missing_after_upload

    if not await client.get_runs(run):
        await client.create_run(run)
    await client.put_run_structure(run, structure)
    settings = {k: v for k, v in (structure.get("settings") or {}).items()
                if k in ("cron_active", "custom_r", "expire_cookie", "public")}
    if settings:
        await client.patch_run(run, settings)
    stored = await client.get_run_structure(run)
    return missing_after_upload(structure, stored) + await apply_survey_settings(client, structure, stored)


async def add_participants(client, run: str, scenarios: list[dict]) -> list[str]:
    """Run each scenario as a REAL (non-test) participant session; returns failures.

    run_scenario always creates test sessions; here its session factory is swapped for one
    that creates ordinary sessions, so the run has participant data like a live study."""
    from formr_mcp import scenarios as sc

    async def real_session(name: str) -> str:
        r = await client.request("POST", client._run_path(name, "sessions"), json={"testing": 0})
        return r["sessions"][0]

    problems = []
    with mock.patch.object(client, "create_test_session", real_session):
        for s in scenarios:
            res = await sc.run_scenario(client, run, s)
            if not res.get("passed"):
                problems.append(f"{s.get('description', '?')}: {res.get('log', [])[-2:]}")
    return problems
