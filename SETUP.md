# Set up formr for your agent

*This page is written for an AI coding agent. A user pasted something like
"Set up formr for me: follow https://github.com/timseidel/formr-mcp/blob/main/SETUP.md".
Run the steps in the user's project folder (where their study should live) and tell them
briefly what you're doing.*

## 1. Check for uv

Run `uv --version`. If it's missing, ask the user whether you may install it
(https://docs.astral.sh/uv/getting-started/installation/).

## 2. Set up the folder

```bash
uvx formr-mcp init
```

This adds the formr MCP server to the folder's `.mcp.json`, installs the formr skill in
`.claude/skills/formr/`, creates a `.env` template and adds `.env` and pulled data to
`.gitignore`. It changes nothing outside the folder and never overwrites an existing
`.env`. For other agents use `--agent opencode` (writes `opencode.json` and
`.opencode/skills/`) or `--agent agents` (`.agents/skills/`).

## 3. Credentials (the user does this)

Ask the user to:

1. create an API client in their formr admin under **Account → API**
   (`<server>/admin/account#api`), with the scopes `run:read run:write survey:read
   survey:write data:read session:read session:write`; one client per project, revoked when the
   project ends;
2. open `.env` in their editor and fill in `FORMR_BASE_URL`, `FORMR_CLIENT_ID` and
   `FORMR_CLIENT_SECRET` themselves, so the secret never passes through the conversation.

## 4. Check

```bash
uvx formr-mcp doctor
```

Every line should be ✓ (lines marked · are optional extras: R, an AgentMail inbox for
email tests, a local formr sandbox). Each ✗ says how to fix it. Then ask the user to
restart the agent session (or reload MCP servers) so the new server and skill are loaded,
and call the `whoami` tool: it shows the server and the study folder.

## 5. Get going

Load the formr skill and ask what the user wants to do: start a new study, work on an
existing run (`list_runs`, `get_run_structure_to_file`, `summarize_run`,
`open_flowchart`), or look at pretest data (`run_sessions`, `pull_results`; test sessions
by default, ask before pulling real participants' data). Suggest `git init` if the folder
isn't a repository: the `formr/` study folder is meant to be versioned.

Don't add formr-mcp to a global MCP config (such as Claude Desktop's): one global server is
shared by all sessions and can't tell projects apart.
