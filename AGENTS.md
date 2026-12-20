# formr-mcp — Agent Instructions

This repo is the formr agent toolkit: a small MCP server (actions) plus the `formr`
skill (knowledge). Users install both with one line, see `SETUP.md`.

## Layout

```
formr_mcp/server.py      MCP tools (the only place tools are defined)
formr_mcp/cli.py         `formr-mcp` (serve), `formr-mcp init`, `formr-mcp doctor`
formr_mcp/client.py      formr V1 API client
formr_mcp/data.py        pull_results / run_sessions (participant data → files)
formr_mcp/scenarios.py   scenario tests on the real engine (test sessions)
formr_mcp/analysis.py    static checks; validation.py: upload validator; editing.py: renumbering
skills/formr/            the skill: SKILL.md + references/ + references/patterns/
scripts/sync_patterns.py copies references/patterns/ from the website repo (their source)
SETUP.md                 the page the one-line install points to (written for agents)
.claude-plugin/, .mcp.json   Claude Code plugin packaging (server from PyPI: `uvx formr-mcp`)
evals/                   study-building tasks to measure the toolkit
```

## Running and testing

The skill ships inside the wheel (`skills/formr` → `formr_mcp/skill`, see pyproject), so
`formr-mcp init` can install it from any installation. Release: sync the patterns from the
website repo (`python scripts/sync_patterns.py`, see below), bump the version in
`pyproject.toml`, `uv build`, check the sdist has no local files, `uv publish`.

```bash
uv run server.py
```

```bash
uv run --with pytest pytest tests/
```

The tests are offline (temp workspace via monkeypatched `formr_mcp.utils.WORKSPACE_DIR`,
mocked client). For end-to-end checks use the local formr sandbox
(`formr_dev_docker`, `FORMR_BASE_URL=http://localhost`): upload a throwaway run and call
`run_scenarios` / `pull_results` against it.

## Principles

- **Keep the MCP small.** A tool exists only if an agent can't do the job with its own
  file tools or by reading the skill: talking to the server, renumbering positions with
  reference remapping, testing on the real engine. Knowledge goes into the skill, not
  into tool docstrings or Python strings.
- **Don't re-implement formr.** Behaviour questions are answered by the real engine
  (scenarios, test sessions, the local sandbox) and by formr's source
  (https://github.com/rubenarslan/formr.org, https://github.com/rubenarslan/formr) at the
  deployed version. An offline simulator was tried and removed: it produced false
  positives faster than it could be calibrated. Keep static checks to things that are
  certainly wrong.
  The run-semantics checks in `analysis.py` (`_check_run_semantics`) follow this: each
  warning states behaviour that was tested on the engine and cites its rule in
  `skills/formr/references/run-semantics.md`. That file is copied from the website repo
  (`formr/spec/`), where `scripts/probe_run_semantics.sh` runs its conformance cases against
  the local sandbox. Add a check only for a rule tagged `[T:…]`, and re-run the cases
  there after a formr upgrade.
- **Files, not payloads.** Structures and data go to `formr/<run>/…`; tools return short
  summaries.
- **Study folder.** `formr/<run>/run.json`, `scenarios/`, `data/` (gitignored, the
  workspace writes its own `.gitignore`), `formr/access.log`.
  The project folder comes from the client's MCP roots (an app-launched server runs in
  `/`), else the working directory; a `.env` there switches the server to that
  project's credentials (`_ready` in `server.py`).

## Data protection

Participant data **may** be accessed (development and pretests need it; agents can pull
everything through the formr R package anyway, so a ban in the MCP would only push them to
a less careful path). The MCP makes the careful path the default:

- `pull_results` pulls **test sessions only** unless `include_real=True`; the server
  instructions and the skill tell agents to ask the user before pulling real participants'
  data, or whenever they can't tell whether data is real.
- Data is written to files, the tool result has counts and column names only, and every
  pull is logged in `formr/access.log`.
- `data/` holds what the last pull said: a test-only pull removes an earlier pull's CSV that
  has only real sessions' rows (the server still has them). A CSV the server has no rows
  for is never deleted, only reported: it may be the only copy.
- `test_session` refuses to act on non-test sessions; scenarios always create new test
  sessions.
- Credentials live in the user's `.env`; the user is responsible for one API client per
  project and for rotating/revoking it.

Keep these guarantees when changing data tools, and keep `SKILL.md`, the server
`INSTRUCTIONS` and this section in sync.

## Adding a tool

1. Define it in `formr_mcp/server.py` with `@tool(annotations=…)` (short docstring: what it
   does and when). `readOnlyHint` only if it changes nothing, on the server or in the study
   folder: clients skip their approval prompt for it.
2. Implement it in a `formr_mcp/` module that works on files in the study folder.
3. Test it in `tests/` (temp workspace, mocked client).
4. Mention it where the skill's workflow needs it (`skills/formr/SKILL.md`), and in the
   README tool table.

## Implementation notes

- `tool` in `server.py` registers the function and raises its expected failures
  (`_EXPECTED`: bad input, missing file, formr's answer, no connection) as `ToolError`: that
  message is what the agent reads, and MCP SDK 2 hides the message of any other exception.
  Modules raise plain `ValueError`/`FileNotFoundError`; the module-level tool functions stay
  plain too (tests call them directly).
- Per-project settings (API prefix, AgentMail key) live on that project's `FormrClient`, never
  in `os.environ`: one server process serves several projects. `_ready` re-reads a project's
  `.env` when the file changes.
- `renormalize_positions` renumbers in current order and remaps every `if_true` and Wait
  `body` (`POSITION_REF_FIELDS` in `editing.py`). Wait `body` is a position; Pause/Page/
  Endpage/Email `body` is display content.
- `analyze_run`: Page/Endpage have no sequential successor, so units after them are
  reported unreachable unless a branch jumps there. The reference checker whitelists
  formr system columns (`created`, `modified`, `ended`, `expired`) and `custom_r` names.
- `update_run_structure_from_file` adds `choice_list` to inline items with `choices`;
  formr drops the choices otherwise.
- formr answers a deadlock during a structure import (SQLSTATE 40001, e.g. two uploads at
  once) with a bare 500 "Import incomplete: run has 0 units"; `put_run_structure` retries
  that answer (the import replaces all units). Under load the engine can also skip a unit
  after such a deadlock: re-run a failing scenario before trusting the failure.
- The results endpoint does not say which rows are test sessions; `data.py` gets the test
  session codes from `/sessions?testing=1` and filters.
- Scenario `answer` steps post the participant form (`form.main_formr_survey`) with its
  hidden fields, and send empty values for unanswered text fields except inside a
  `data-showif` block (a browser disables hidden items; formr re-checks showif on the
  server). formr reports an Endpage as unit type `Page`; once it has ended the session the
  API reports no current unit, and `expect` takes the type of the unit at the session's
  position.
