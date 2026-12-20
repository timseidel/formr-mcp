"""formr MCP server: a small set of actions. Knowledge lives in the formr skill."""

from __future__ import annotations

import asyncio
import functools
import json
import os
import webbrowser
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, AsyncIterator, Literal

import httpx
from dotenv import dotenv_values, load_dotenv
from pydantic import Field

# .env in the project folder wins; the repo's own .env is the fallback for `uv run server.py`.
load_dotenv(Path.cwd() / ".env")
load_dotenv(Path(__file__).resolve().parent.parent / ".env")

from mcp.server.fastmcp import FastMCP  # noqa: E402
from mcp.server.fastmcp.exceptions import ToolError  # noqa: E402
from mcp.server.fastmcp.server import Context  # noqa: E402
from mcp.types import ClientCapabilities, RootsCapability, ToolAnnotations  # noqa: E402

from formr_mcp import data as data_mod  # noqa: E402
from formr_mcp import utils  # noqa: E402
from formr_mcp import scenarios as scen  # noqa: E402
from formr_mcp.analysis import analyze_run as run_analysis  # noqa: E402
from formr_mcp.auth import AuthError, check_credentials  # noqa: E402
from formr_mcp.client import FormrClient, FormrClientError  # noqa: E402
from formr_mcp.editing import renormalize_positions as editing_renormalize  # noqa: E402
from formr_mcp.summarize import summarize_run_structure  # noqa: E402
from formr_mcp.utils import run_filepath, validate_run_name  # noqa: E402
from formr_mcp.validation import apply_survey_settings, missing_after_upload, validate_structure  # noqa: E402

RunName = Annotated[str, Field(pattern=r"^[a-z][a-z0-9-]{2,254}$", min_length=3, max_length=255)]

BASE_URL = os.getenv("FORMR_BASE_URL", "")
CLIENT_ID = os.getenv("FORMR_CLIENT_ID", "")
CLIENT_SECRET = os.getenv("FORMR_CLIENT_SECRET", "")
FLOWCHART_URL = os.getenv("FLOWCHART_URL", "https://formr-flowchart-test.tim-seidel.workers.dev")

# Run settings holding text or code that an upload must not blank by accident.
_TEXT_SETTINGS = ("custom_r", "custom_js", "custom_css", "description", "footer_text",
                  "public_blurb", "privacy", "tos")

VALID_SETTINGS = {
    "title", "description", "footer_text", "public_blurb",
    "privacy", "tos", "header_image_path", "custom_css", "custom_js",
    "custom_r", "cron_active", "expiresOn",
    "expire_cookie_value", "expire_cookie_unit", "public", "locked",
}

INSTRUCTIONS = """Actions for building, testing and running formr studies (formr = survey
framework for psychology research). How to design runs, write formr R, use patterns and
test is in the `formr` skill — load it before building or changing a run. If the skill is
not installed, tell the user: setup instructions are in the formr-mcp README.

STUDY FOLDER: each run lives in formr/<run>/ in the current project: run.json (structure),
scenarios/*.json (tests), data/ (pulled results, gitignored). Commit the rest.

WORKFLOW: get_run_structure_to_file → edit formr/<run>/run.json directly → analyze_run →
update_run_structure_from_file → run_scenarios. Insert units at in-between positions
(e.g. 25), then renormalize_positions keeps all if_true / Wait references intact.

DATA POLICY: participant data may be pulled for development and pretests.
  - pull_results pulls TEST sessions only unless include_real=True.
  - Before include_real=True (or any R/API call that reads real participants' data), ask
    the user unless they already said so for this run in this conversation.
  - Data goes to files. Read only the columns you need; never paste raw participant data
    into chat. Every pull is logged in formr/access.log.
  - Credentials sit in .env: the user should use one API client per project and revoke it
    when the project ends.

SETUP: .env with FORMR_BASE_URL, FORMR_CLIENT_ID, FORMR_CLIENT_SECRET (scopes: run:read
run:write survey:read survey:write data:read session:read session:write). Auth errors mean .env is
missing or wrong."""


@asynccontextmanager
async def lifespan(server: FastMCP) -> AsyncIterator[FormrClient]:
    err = check_credentials(BASE_URL, CLIENT_ID, CLIENT_SECRET)
    if err:
        import sys
        print(f"formr-mcp: authentication not configured.\n{err}", file=sys.stderr)
    client = FormrClient(BASE_URL, CLIENT_ID, CLIENT_SECRET)
    try:
        yield client
    finally:
        await client.aclose()


mcp = FastMCP("formr-mcp", lifespan=lifespan, instructions=INSTRUCTIONS)

# readOnlyHint lets a client skip its approval prompt: only for tools that change nothing,
# neither on the server nor in the study folder.
READ = ToolAnnotations(readOnlyHint=True)
WRITE = ToolAnnotations(destructiveHint=False, idempotentHint=False, openWorldHint=False)

# Failures an agent can act on (bad input, a missing file, formr's answer, no connection).
_EXPECTED = (ValueError, OSError, FormrClientError, AuthError, httpx.HTTPError)


def _message(e: Exception) -> str:
    if isinstance(e, httpx.TimeoutException):  # its own text is empty
        return (f"The server did not answer in time ({type(e).__name__}). The request may "
                "still have gone through: check before repeating a change.")
    return str(e) or type(e).__name__


def tool(**kwargs):
    """Register a tool (like mcp.tool) whose expected failures are raised as ToolError.
    A ToolError's message is what the agent reads; newer MCP SDKs replace the message of
    any other exception with a generic one. The module keeps the plain function."""
    def register(fn):
        @functools.wraps(fn)
        async def run(*args, **kw):
            try:
                return await fn(*args, **kw)
            except _EXPECTED as e:
                raise ToolError(_message(e)) from e
        mcp.tool(**kwargs)(run)
        return fn
    return register


def _client(ctx: Context) -> FormrClient:
    return ctx.request_context.lifespan_context


# project folder → (its .env as last read, the client for it)
_project_clients: dict[Path, tuple[tuple[int, int] | None, FormrClient]] = {}


def _root_path(uri: str) -> Path | None:
    from urllib.parse import unquote, urlparse
    u = urlparse(uri)
    return Path(unquote(u.path)) if u.scheme == "file" else None


async def _project_folder(ctx: Context) -> Path:
    """The user's project folder: the client's first file root (MCP roots), else the
    working directory. A server started by an app (e.g. Claude Desktop) runs in `/`, so
    the working directory alone is not enough."""
    try:
        check = getattr(ctx.session, "check_client_capability", None)
        if check is not None and not check(ClientCapabilities(roots=RootsCapability())):
            raise LookupError("client has no roots")  # asking would never be answered
        roots = (await asyncio.wait_for(ctx.session.list_roots(), timeout=5)).roots
        for r in roots:
            path = _root_path(str(r.uri))
            if path and path.is_dir():
                return path
    except Exception:  # client without roots support
        pass
    cwd = Path.cwd()
    if cwd == Path("/") or not os.access(cwd, os.W_OK):
        raise ToolError(
            "formr-mcp doesn't know your project folder: the client sent no roots and the "
            f"server runs in {cwd}. Start the server in the project folder, or set "
            "FORMR_WORKSPACE_DIR to <project>/formr in its environment.")
    return cwd


async def _ready(ctx: Context) -> FormrClient:
    """Per tool call: use the calling session's project folder for formr/ and, if that
    folder has a .env with formr credentials, a client for that project. One server
    process (e.g. Claude Desktop's) can then serve several projects at once."""
    client = _client(ctx)
    if os.getenv("FORMR_WORKSPACE_DIR") or utils.WORKSPACE_DIR != Path("formr"):
        return client  # explicitly configured
    project = await _project_folder(ctx)
    utils.use_workspace(project / "formr")
    env_file = project / ".env"
    try:
        st = env_file.stat()
        seen = (st.st_mtime_ns, st.st_size)
    except OSError:
        seen = None
    cached = _project_clients.get(project)
    if cached and cached[0] == seen:
        return cached[1]
    # First call for this project, or its .env changed (credentials filled in or replaced):
    # read it again. A replaced client is left open for calls still using it.
    env = dotenv_values(env_file) if seen else {}
    if env.get("FORMR_BASE_URL") and env.get("FORMR_CLIENT_ID") and env.get("FORMR_CLIENT_SECRET"):
        # The API prefix and the AgentMail key stay with this project's client.
        client = FormrClient(
            env["FORMR_BASE_URL"], env["FORMR_CLIENT_ID"], env["FORMR_CLIENT_SECRET"],
            api_prefix=(env["FORMR_API_PREFIX"] or "") if "FORMR_API_PREFIX" in env else None,
            agentmail_key=env.get("AGENTMAIL_API_KEY") or None)
    _project_clients[project] = (seen, client)
    return client


# ── account and runs ──────────────────────────────────────────────────

@tool(annotations=READ)
async def whoami(ctx: Context = None) -> dict:
    """Check the connection: the authenticated user, the server, and the token's scopes."""
    me = await (await _ready(ctx)).get_user_me()
    keep = ("email", "first_name", "last_name", "admin", "scopes", "allowed_runs")
    return {"server": (await _ready(ctx)).base_url.rstrip("/"),
            "study_folder": str(utils.workspace_dir().resolve()),
            **{k: me.get(k) for k in keep if k in me}}


@tool(annotations=READ)
async def list_runs(name: RunName | None = None, ctx: Context = None) -> list[dict]:
    """List your runs, or get one run (with its settings) by exact name: [] if there is none."""
    if name is not None:
        validate_run_name(name)
        try:
            return [await (await _ready(ctx)).get_run(name)]
        except FormrClientError as e:
            if e.status == 404:
                return []
            raise
    return await (await _ready(ctx)).get_runs()


@tool(annotations=ToolAnnotations(destructiveHint=False, idempotentHint=True, openWorldHint=False))
async def create_run(name: RunName, ctx: Context = None) -> dict:
    """Create an empty run (name: a-z, 0-9, hyphens, 3-255 chars, starts with a letter)."""
    validate_run_name(name)
    return await (await _ready(ctx)).create_run(name)


@tool(annotations=ToolAnnotations(destructiveHint=True, idempotentHint=False, openWorldHint=False))
async def delete_run(name: RunName, ctx: Context = None) -> str:
    """Permanently delete a run and ALL its data. Confirm with the user first."""
    validate_run_name(name)
    await (await _ready(ctx)).delete_run(name)
    return f"Run '{name}' has been deleted."


@tool(annotations=ToolAnnotations(destructiveHint=False, idempotentHint=True, openWorldHint=False))
async def update_run_settings(name: RunName, settings: dict, ctx: Context = None) -> dict:
    """Change run settings; pass only what changes. Keys: title, description, public
    (0 = test only, 2 = anyone with the link), locked, custom_css, custom_js, custom_r
    (R functions available in every R evaluation), cron_active, expiresOn, footer_text,
    public_blurb, privacy, tos, header_image_path, expire_cookie_value, expire_cookie_unit.
    Secret values are set in the formr admin UI, not here."""
    validate_run_name(name)
    val = settings.get("use_material_design")
    if val is not None and val != 0:
        raise ValueError(
            "'use_material_design' must be 0 or omitted. "
            "Material Design is a legacy theme that is not supported. "
            "Use custom_css to style the survey instead."
        )
    settings.pop("use_material_design", None)
    unknown = set(settings) - VALID_SETTINGS
    if unknown:
        raise ValueError(
            f"Unknown settings: {', '.join(sorted(unknown))}. "
            f"Valid settings: {', '.join(sorted(VALID_SETTINGS))}"
        )
    client = (await _ready(ctx))
    await client.patch_run(name, settings)
    # Keep formr/<name>/run.json in step: a later upload of the file sends its settings, and
    # an empty custom_r there would undo this change.
    filepath = run_filepath(name)
    if filepath.exists():
        with open(filepath, encoding="utf-8") as f:
            local = json.load(f)
        local.setdefault("settings", {}).update(settings)
        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(local, f, indent=2, ensure_ascii=False)
    return await client.get_run(name)


# ── structure: fetch, check, upload ───────────────────────────────────

@tool(annotations=WRITE)
async def get_run_structure_to_file(name: RunName, ctx: Context = None) -> str:
    """Download the run structure to formr/<name>/run.json, replacing the local file (if it
    differs from the server's, it is kept as run.json.bak). Returns a one-line summary;
    read or edit the file itself."""
    validate_run_name(name)
    client = await _ready(ctx)
    filepath = run_filepath(name)
    bak = filepath.with_suffix(".json.bak")
    structure = await client.get_run_structure(name)
    kept = False
    if filepath.exists():
        try:
            same = json.loads(filepath.read_text(encoding="utf-8")) == structure
        except ValueError:
            same = False
        # Only a local file that differs becomes the backup: fetching twice must not
        # replace a backup of local edits with a copy of the server's structure.
        if not same:
            os.replace(filepath, bak)
            kept = True
    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(structure, f, indent=2, ensure_ascii=False)
    note = f" (the local file differed: it is kept as {bak.name})" if kept else ""
    return f"Run '{name}': wrote {len(structure.get('units', []))} units to {filepath}{note}"


def _normalize_survey_choices(structure: dict) -> None:
    """Inline survey items with 'choices' also need 'choice_list' (set to the item's
    name); formr's importer silently drops their choices otherwise."""
    for unit in structure.get("units", []):
        if unit.get("type") == "Survey" and isinstance(unit.get("survey_data"), dict):
            items = unit["survey_data"].get("items", [])
            if isinstance(items, list):
                for item in items:
                    if isinstance(item, dict) and item.get("choices") and not item.get("choice_list"):
                        if item.get("name"):
                            item["choice_list"] = item["name"]


@tool(annotations=ToolAnnotations(destructiveHint=True, idempotentHint=False, openWorldHint=False))
async def update_run_structure_from_file(name: RunName, ctx: Context = None) -> str:
    """Validate formr/<name>/run.json and upload it, replacing the run's structure.
    Returns validation errors to fix, or a summary on success."""
    validate_run_name(name)
    await _ready(ctx)
    filepath = run_filepath(name)
    if not filepath.exists():
        raise FileNotFoundError(
            f"No local file for run '{name}' at {filepath}. "
            f"Call get_run_structure_to_file(\"{name}\") first."
        )
    with open(filepath, encoding="utf-8") as f:
        structure = json.load(f)
    _normalize_survey_choices(structure)
    errors = validate_structure(structure)
    if errors:
        raise ValueError("Structure validation failed:\n" + "\n".join(f"  - {e}" for e in errors))
    client = (await _ready(ctx))
    # An empty text setting in run.json (custom_r: "" from an export taken before custom_r
    # was set) would blank the server's value: formr applies what is sent, keeps what isn't.
    kept = []
    local_settings = structure.get("settings") or {}
    empty = [k for k in _TEXT_SETTINGS if k in local_settings and not str(local_settings[k] or "").strip()]
    if empty:
        server_settings = (await client.get_run_structure(name)).get("settings") or {}
        for k in empty:
            if str(server_settings.get(k) or "").strip():
                local_settings.pop(k)
                kept.append(k)
    await client.put_run_structure(name, structure)
    result = await client.get_run_structure(name)
    problems = missing_after_upload(structure, result)
    if problems:
        raise ValueError(
            f"Run '{name}': formr accepted the upload but did not create everything:\n"
            + "\n".join(f"  - {p}" for p in problems)
            + "\nformr shows its reason on the survey's page in the formr admin (and in its "
              "error log). Fix run.json and upload again.")
    # formr keeps an existing survey's settings on import: set the changed ones directly.
    left = await apply_survey_settings(client, structure, result)
    done = f"Run '{name}': uploaded ({len(result.get('units', []))} units)."
    if kept:
        done += (f"\nKept the server's {', '.join(kept)}: run.json has it empty. Copy the current "
                 f"value into run.json (get_run_structure_to_file), or clear it with update_run_settings.")
    if left:
        return (done + "\nWARNING: formr keeps an existing survey's settings when a structure is "
                "uploaded, and these could not be set:\n" + "\n".join(f"  - {x}" for x in left)
                + "\nThe surveys run with their OLD settings. Add the survey:write scope to the API "
                  "client (formr: Account -> API), or set them on the survey's page in the formr admin.")
    return done


@tool(annotations=READ)
async def summarize_run(name: RunName, detail: Literal["units", "items"] = "items", ctx: Context = None) -> str:
    """Readable overview of formr/<name>/run.json: units, conditions and (detail='items')
    survey items, HTML stripped. Cheaper than reading a large run.json."""
    validate_run_name(name)
    await _ready(ctx)
    return summarize_run_structure(name, detail=detail)


@tool(annotations=READ)
async def analyze_run(name: RunName, ctx: Context = None) -> str:
    """Fast static checks of formr/<name>/run.json: R syntax (if R is installed), references
    to unknown surveys/items, branch targets, unreachable units, common mistakes. Reports
    only problems. Static checks cannot tell how formr behaves; run_scenarios can."""
    validate_run_name(name)
    await _ready(ctx)
    # R can take up to a minute: in a thread (which sees this call's study folder), so the
    # server keeps answering other requests.
    return await asyncio.to_thread(run_analysis, name)


@tool(annotations=WRITE)
async def renormalize_positions(name: RunName, spacing: Annotated[int, Field(ge=1)] = 10, ctx: Context = None) -> str:
    """Renumber units in formr/<name>/run.json to spacing, 2*spacing, … in their current
    order, updating every if_true and Wait body reference. Use after inserting units at
    in-between positions or deleting units."""
    validate_run_name(name)
    await _ready(ctx)
    return editing_renormalize(name, spacing=spacing)


# ── testing on the real engine ────────────────────────────────────────

@tool(annotations=WRITE)
async def run_scenarios(name: RunName, scenario: str | None = None, ctx: Context = None) -> str:
    """Run scenario tests from formr/<name>/scenarios/*.json (or just `scenario`) against the
    server: each one walks a NEW test session through the real engine (answers survey pages,
    checks position / unit / page text). Upload the structure first. Format: formr skill,
    references/testing.md."""
    validate_run_name(name)
    return await scen.run_scenarios((await _ready(ctx)), name, scenario)


@tool(annotations=WRITE)
async def test_session(
    name: RunName,
    action: Literal["create", "status", "move_to", "execute", "advance", "history"],
    code: str | None = None,
    position: int | None = None,
    ctx: Context = None,
) -> str:
    """Drive one test session by hand, for debugging. create → new test session (returns
    code and participant link); status → position and current unit; move_to (position) →
    force to a position; execute → run the engine; advance → end the current unit and move
    on; history → units this session went through. Only works on testing sessions."""
    validate_run_name(name)
    client = (await _ready(ctx))
    if action == "create":
        code = await client.create_test_session(name)
        url = await scen.participant_url(client, name)
        return f"Test session: {code}\nParticipant link: {url}?code={code}"
    if not code:
        raise ValueError("code is required for this action")
    s = await client.get_session(name, code)
    if not s.get("testing"):
        raise ValueError("Refusing: this is not a test session.")
    if action == "move_to":
        if position is None:
            raise ValueError("position is required for move_to")
        await client.session_action(name, code, "move_to_position", position=position)
    elif action in ("execute", "advance"):
        await client.session_action(name, code, action)
    elif action == "history":
        rows = await client.get_unit_sessions(name, code)
        return "\n".join(
            f"pos {r.get('position')} {r.get('unit_type')} it={r.get('iteration')} "
            f"created={r.get('created')} ended={r.get('ended')} expired={r.get('expired')} "
            f"result={r.get('result')}" for r in rows) or "No unit sessions."
    s = await client.get_session(name, code)
    unit = s.get("current_unit") or {}
    return (f"Session at position {s.get('position')} ({unit.get('type')}"
            f"{' – ' + unit['description'] if unit.get('description') else ''}), "
            f"ended={s.get('ended')}")


# ── data ──────────────────────────────────────────────────────────────

@tool(annotations=READ)
async def run_sessions(name: RunName, ctx: Context = None) -> str:
    """Where participants are: session counts per position, split test/real and
    active/ended. Good for monitoring a live run and finding drop-off points."""
    validate_run_name(name)
    return await data_mod.session_overview((await _ready(ctx)), name)


@tool(annotations=WRITE)  # writes participant data to files: never without the client's prompt
async def pull_results(
    name: RunName,
    include_real: bool = False,
    surveys: list[str] | None = None,
    items: list[str] | None = None,
    ctx: Context = None,
) -> str:
    """Download survey results to formr/<name>/data/<survey>.csv and return a summary
    (row counts, columns; no values). TEST sessions only unless include_real=True: ask the
    user before pulling real participants' data. Optionally limit to surveys / items.
    Removes an earlier pull's CSV that holds only real sessions' rows."""
    validate_run_name(name)
    return await data_mod.pull_results((await _ready(ctx)), name, include_real, surveys, items)


# ── visual ────────────────────────────────────────────────────────────

@tool(annotations=ToolAnnotations(destructiveHint=False, idempotentHint=False, openWorldHint=True))
async def open_flowchart(name: RunName, ctx: Context = None) -> str:
    """Open an interactive flowchart of formr/<name>/run.json in the browser. Uploads the
    structure (no participant data) to the formr Flowchart Generator; link expires in 24h."""
    validate_run_name(name)
    await _ready(ctx)
    filepath = run_filepath(name)
    if not filepath.exists():
        raise FileNotFoundError(f"No local file for run '{name}'. Call get_run_structure_to_file(\"{name}\") first.")
    structure = json.loads(filepath.read_text(encoding="utf-8"))
    if not isinstance(structure, dict) or "units" not in structure:
        raise ValueError(f"Invalid run structure in {filepath}: missing 'units' key")
    payload = json.dumps(structure, separators=(",", ":"))
    if len(payload) > 1024 * 1024:
        raise ValueError(f"Run structure is too large ({len(payload) / 1024:.0f} KB). Maximum size is 1 MB.")
    import httpx
    async with httpx.AsyncClient() as client:
        resp = await client.post(f"{FLOWCHART_URL}/api/share", content=payload,
                                 headers={"Content-Type": "application/json"}, timeout=30)
        resp.raise_for_status()
        result = resp.json()
    webbrowser.open(result["url"])
    return f"Flowchart link for run '{name}' (expires in 24h):\n\n  {result['url']}"


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
