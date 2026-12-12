<p align="center">
  <img src="https://raw.githubusercontent.com/timseidel/formr-mcp/main/assets/logo/logo-256.png" width="128" alt="formr-mcp logo">
</p>

# formr-mcp

An agent toolkit for [formr](https://formr.org) studies: a small
[MCP](https://modelcontextprotocol.io) server plus the **formr skill**. With it, an agent
(Claude Code, opencode, Codex, Cursor, …) can design a run with a researcher, build it,
test it on the real formr engine, and pull pretest data.

formr-mcp is an independent project by Tim Seidel. It works with formr through formr's
public API and is not an official formr or Rform product.

## Install: one line

Paste this into your agent, in the folder where your study should live:

> Set up formr for me: follow https://github.com/timseidel/formr-mcp/blob/main/SETUP.md

Or do it yourself in that folder:

```bash
uvx formr-mcp init
```

```bash
uvx formr-mcp doctor
```

`init` adds the MCP server to the folder's `.mcp.json`, installs the skill in
`.claude/skills/formr/` (`--agent opencode` or `--agent agents` for other agents), and
creates a `.env` template. You paste your formr API credentials into `.env` yourself;
`doctor` then checks the connection, scopes and optional extras, and says how to fix
anything that's missing. Restart your agent afterwards so it loads the server and skill.

In Claude Code, the plugin installs the same server and skill in one step
(`/plugin install formr --marketplace timseidel/formr-mcp`); run `formr-mcp doctor` in
the study folder afterwards.

Configure formr-mcp per project like this, not in a global MCP config: a global server
(e.g. Claude Desktop's) is shared by all sessions and can't tell projects apart.

## What you get

**The skill** (`skills/formr/`): how formr runs work, how to write formr R, inline
survey JSON, ten patterns from real complex runs (balanced assignment, waiting rooms,
adaptive loops, …), how to test, and how to find out how formr behaves when the docs
don't say.

**The tools:**

| Tool | Does |
|---|---|
| `whoami` | Check the connection, server and scopes |
| `list_runs`, `create_run`, `delete_run`, `update_run_settings` | Manage runs |
| `get_run_structure_to_file` | Download a run to `formr/<run>/run.json` |
| `update_run_structure_from_file` | Validate and upload it |
| `summarize_run` | Readable overview of a large run |
| `analyze_run` | Static checks: R syntax, unknown items, branch targets, unreachable units |
| `renormalize_positions` | Renumber positions and keep every branch/Wait reference intact |
| `run_scenarios` | Scenario tests: walk new test sessions through the real engine |
| `test_session` | Drive one test session by hand |
| `run_sessions` | Where participants are (counts per position, test/real) |
| `pull_results` | Results to CSV files (test sessions only unless you allow real data) |
| `open_flowchart` | Interactive flowchart of the run in the browser |

## formr's source for agents

```bash
uvx formr-mcp source formr       # R package
uvx formr-mcp source formr.org   # server: application/, templates/, sql/, documentation/
```

Shallow copies in a shared cache (`~/.cache/formr-mcp/src/`), fetched only when asked, for
agents to grep when a question about formr's behaviour isn't answered by the skill. The
public server repository can be behind the version servers run; `doctor` shows the
server's version (formr with `GET /api/version`), `source formr.org` warns about a gap,
and `FORMR_SERVER_SOURCE=<checkout>` uses a local copy of the right version instead.

## The study folder

```
formr/
  .gitignore              written automatically (data/, backups, access.log)
  access.log              one line per data pull
  <run>/
    run.json              the run structure; agents edit it directly
    scenarios/*.json      scenario tests
    data/                 pulled results, never committed
```

Commit `formr/`: the study is code, and `git diff` of `run.json` is a good review tool.

## Scenario tests

```json
{
  "description": "under-18s are screened out",
  "steps": [
    {"answer": {"age": 16, "consent": 1}},
    {"expect": {"position": 50, "text": "Not eligible"}}
  ]
}
```

`run_scenarios` creates a fresh **test** session per scenario, submits the survey pages
like a participant, and checks where the session ends up. Format and limits:
`skills/formr/references/testing.md`.

## Participant data

Agents may pull data during development and pretests:

- `pull_results` pulls **test sessions** by default; real participants' data needs
  `include_real=True`, and the agent is told to ask you first.
- Data goes to files; the tool result has counts and column names only. Every pull is
  logged in `formr/access.log`.
- Credentials sit in `.env`. Use one API client per project and revoke it when the
  project ends.

## Configuration

`.env` in the project folder (see `.env.example`):

| Variable | |
|---|---|
| `FORMR_BASE_URL` | Your formr server, e.g. `https://formr.org` or `http://localhost` |
| `FORMR_CLIENT_ID`, `FORMR_CLIENT_SECRET` | From formr → Account → API. Scopes: `run:read run:write survey:read survey:write data:read session:read session:write` |
| `FORMR_API_PREFIX` | Optional; detected automatically (`/api` or, on a dedicated API host such as `https://formr-api.uni-muenster.de`, the root) |
| `FORMR_RUN_URL` | Optional fallback participant URL template; normally the run's own link is used |
| `FORMR_WORKSPACE_DIR` | Optional; default `formr` |
| `FLOWCHART_URL` | Optional; flowchart service for `open_flowchart` |

Requirements: [uv](https://docs.astral.sh/uv/). R is optional (R syntax checks).

## Development

```bash
uv run server.py
```

```bash
uv run --with pytest pytest tests/
```

To try local changes in an agent, set up a study folder with
`uv run --project /path/to/formr-mcp formr-mcp init --dev /path/to/formr-mcp`; its server then runs
`uv run --project /path/to/formr-mcp formr-mcp`: it runs the current code and keeps the
agent's project folder as the working directory. (`uvx --from /path/to/formr-mcp` caches
the first build and keeps running it after you change the code.)

For end-to-end checks, run formr locally with
[formr_dev_docker](https://github.com/rubenarslan/formr_dev_docker) and point `.env` at
`http://localhost`. Design principles and data-protection guarantees for contributors are
in `AGENTS.md`; study-building evals are in `evals/`.

### Upgrading from 0.1

Run files moved from `.formr/<run>.json` to `formr/<run>/run.json`, and the
documentation/pattern tools became the formr skill. Move your files or fetch the runs again
with `get_run_structure_to_file`.

## License

MIT
