"""Grade an eval task: run its acceptance scenarios against the agent's uploaded run.

    uv run python evals/grade.py <task> <run-name> --project <project-folder>
"""

from __future__ import annotations

import argparse
import asyncio
import os
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("task")
    ap.add_argument("run")
    ap.add_argument("--project", default=".", help="the agent's project folder (has .env)")
    ap.add_argument("--inbox", default=None,
                    help="AgentMail address for {{inbox}} in scenarios (default: AGENTMAIL_INBOX "
                         "from .env, tagged with the run name: name+<run>@agentmail.to)")
    args = ap.parse_args()

    project = Path(args.project).resolve()
    os.chdir(project)  # the server modules read .env and the workspace from here

    from dotenv import load_dotenv
    load_dotenv(project / ".env", override=True)

    from formr_mcp import utils
    from formr_mcp.client import FormrClient
    from formr_mcp.scenarios import run_scenarios

    utils.WORKSPACE_DIR = Path(os.getenv("FORMR_WORKSPACE_DIR", "formr"))
    src = HERE / "tasks" / args.task / "acceptance"
    dest = utils.run_dir(args.run, create=True) / "scenarios"
    dest.mkdir(exist_ok=True)
    inbox = args.inbox or os.getenv("AGENTMAIL_INBOX", "")
    if inbox and not args.inbox and "+" not in inbox:
        local, _, domain = inbox.partition("@")
        inbox = f"{local}+{args.run}@{domain}"
    for f in sorted(src.glob("*.json")):
        text = f.read_text(encoding="utf-8")
        if "{{inbox}}" in text and not inbox:
            raise SystemExit("This task needs an AgentMail inbox: set AGENTMAIL_INBOX and AGENTMAIL_API_KEY.")
        (dest / f"eval-{f.name}").write_text(text.replace("{{inbox}}", inbox), encoding="utf-8")

    async def go() -> str:
        client = FormrClient(os.environ["FORMR_BASE_URL"], os.environ["FORMR_CLIENT_ID"],
                             os.environ["FORMR_CLIENT_SECRET"])
        try:
            out = []
            for f in sorted(src.glob("*.json")):
                out.append(await run_scenarios(client, args.run, f"eval-{f.stem}"))
            return "\n".join(out)
        finally:
            await client.aclose()

    out = asyncio.run(go())
    print(out)
    if "❌" in out:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
