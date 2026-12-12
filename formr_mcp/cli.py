"""Command line: `formr-mcp` serves MCP (what agent configs call); `init` sets up a
study folder; `doctor` checks that everything works."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

SERVER_NAME = "formr"  # distinct from a global "formr-mcp", which would shadow it
REQUIRED_SCOPES = {"run:read", "run:write", "survey:read", "survey:write", "data:read", "session:read", "session:write"}
ENV_TEMPLATE = """# formr server: your institution's formr, https://formr.org, or http://localhost (sandbox)
FORMR_BASE_URL=https://formr.org
# From formr: Account -> API (<server>/admin/account#api). One API client per project;
# revoke it when the project ends. Scopes: run:read run:write survey:read survey:write
# data:read session:read session:write
FORMR_CLIENT_ID=
FORMR_CLIENT_SECRET=
# Optional: AgentMail inbox key, to check in tests that emails arrive
# AGENTMAIL_API_KEY=
"""
GITIGNORE_LINES = [".env", "formr/*/data/"]
SKILL_TARGETS = {"claude": ".claude/skills/formr", "agents": ".agents/skills/formr",
                 "opencode": ".opencode/skills/formr"}


# ── init ──────────────────────────────────────────────────────────────

def skill_source() -> Path:
    """The skill shipped in the package, or skills/formr in a source checkout."""
    here = Path(__file__).resolve().parent
    for candidate in (here / "skill", here.parent / "skills" / "formr"):
        if (candidate / "SKILL.md").exists():
            return candidate
    raise FileNotFoundError("formr skill not found in this installation")


def server_command(dev: str | None) -> dict:
    if dev:
        uv = shutil.which("uv") or "uv"
        return {"command": uv, "args": ["run", "--quiet", "--project", str(Path(dev).resolve()), "formr-mcp"]}
    return {"command": "uvx", "args": ["formr-mcp"]}


def _merge_json(path: Path, key: str, name: str, entry: dict) -> str:
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    existed = name in data.get(key, {})
    data.setdefault(key, {})[name] = entry
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return f"{'updated' if existed else 'added'} server '{name}' in {path.name}"


def init(folder: Path, agent: str = "claude", dev: str | None = None) -> list[str]:
    """Set up `folder` as a formr study project. Never overwrites .env."""
    folder.mkdir(parents=True, exist_ok=True)
    done: list[str] = []
    cmd = server_command(dev)

    if agent == "opencode":
        entry = {"type": "local", "command": [cmd["command"], *cmd["args"]], "enabled": True}
        done.append(_merge_json(folder / "opencode.json", "mcp", SERVER_NAME, entry))
    else:
        done.append(_merge_json(folder / ".mcp.json", "mcpServers", SERVER_NAME, cmd))

    target = folder / SKILL_TARGETS[agent]
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(skill_source(), target)
    done.append(f"installed the formr skill in {target.relative_to(folder)}")

    env = folder / ".env"
    if env.exists():
        done.append(".env exists, left as it is")
    else:
        env.write_text(ENV_TEMPLATE, encoding="utf-8")
        done.append("created .env: fill in FORMR_BASE_URL, FORMR_CLIENT_ID, FORMR_CLIENT_SECRET")

    gi = folder / ".gitignore"
    lines = gi.read_text(encoding="utf-8").splitlines() if gi.exists() else []
    missing = [line for line in GITIGNORE_LINES if line not in lines]
    if missing:
        gi.write_text("\n".join(lines + missing) + "\n", encoding="utf-8")
        done.append(f"added {', '.join(missing)} to .gitignore")
    return done


# ── source ────────────────────────────────────────────────────────────

SOURCES = {
    # repo: (GitHub URL, sparse paths or None for everything)
    "formr": ("https://github.com/rubenarslan/formr.git", None),  # the R package
    "formr.org": ("https://github.com/rubenarslan/formr.org.git",  # the server
                  ["application", "templates", "sql", "documentation"]),
}


def source_cache() -> Path:
    base = os.getenv("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(base) / "formr-mcp" / "src"


def fetch_source(repo: str, ref: str | None = None, update: bool = False) -> Path:
    """Shallow clone of formr's source into a shared cache; returns its path.
    ref: a tag or branch (default: the default branch)."""
    url, sparse = SOURCES[repo]
    dest = source_cache() / f"{repo}@{ref or 'main'}"
    if dest.exists() and update:
        shutil.rmtree(dest)
    if not dest.exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        cmd = ["git", "clone", "--quiet", "--depth", "1"]
        if ref:
            cmd += ["--branch", ref]
        if sparse:
            cmd += ["--filter=blob:none", "--sparse"]
        subprocess.run(cmd + [url, str(dest)], check=True)
        if sparse:
            subprocess.run(["git", "-C", str(dest), "sparse-checkout", "set", *sparse], check=True)
    return dest


def server_version(base_url: str) -> str | None:
    """The server's formr version from GET /api/version (formr >= 1.15 with that endpoint;
    on a dedicated API host the path is /version). None if the server doesn't say."""
    import httpx
    for path in ("api/version", "version"):
        try:
            r = httpx.get(base_url.rstrip("/") + "/" + path, timeout=10)
            if r.status_code == 200 and "version" in r.json():
                return str(r.json()["version"])
        except Exception:
            continue
    return None


def _version_tuple(v: str) -> tuple[int, ...]:
    import re
    return tuple(int(x) for x in re.findall(r"\d+", v)[:3])


def source_version(path: Path) -> str | None:
    f = path / "VERSION"
    return f.read_text().strip().lstrip("v") if f.exists() else None


def source_commit(path: Path) -> str:
    r = subprocess.run(["git", "-C", str(path), "log", "-1", "--format=%h %cs"],
                       capture_output=True, text=True)
    return r.stdout.strip()


# ── doctor ────────────────────────────────────────────────────────────

def _env_values(folder: Path) -> dict[str, str]:
    from dotenv import dotenv_values
    return {k: v or "" for k, v in dotenv_values(folder / ".env").items()} if (folder / ".env").exists() else {}


async def _connect(env: dict[str, str]) -> tuple[bool, str, set[str]]:
    from formr_mcp.client import FormrClient
    client = FormrClient(env["FORMR_BASE_URL"], env["FORMR_CLIENT_ID"], env["FORMR_CLIENT_SECRET"])
    try:
        me = await client.get_user_me()
        scopes = set(me.get("scopes") or [])
        return True, f"connected to {env['FORMR_BASE_URL']} as {me.get('email')}", scopes
    except Exception as e:  # report, don't crash
        return False, f"could not connect to {env['FORMR_BASE_URL']}: {str(e)[:200]}", set()
    finally:
        await client.aclose()


def doctor(folder: Path) -> tuple[bool, list[str]]:
    """Check a study folder. Returns (all required checks passed, report lines)."""
    lines: list[str] = []
    ok = True

    def line(good: bool | None, text: str, fix: str = "") -> None:
        nonlocal ok
        mark = {True: "✓", False: "✗", None: "·"}[good]
        lines.append(f"{mark} {text}" + (f"\n    → {fix}" if fix and good is False else ""))
        if good is False:
            ok = False

    cfg = [p for p in (folder / ".mcp.json", folder / "opencode.json") if p.exists()]
    has_server = any(SERVER_NAME in json.loads(p.read_text()).get(k, {})
                     for p in cfg for k in ("mcpServers", "mcp"))
    line(has_server, "MCP server configured for this folder", "run `formr-mcp init` here")
    has_skill = any((folder / t / "SKILL.md").exists() for t in SKILL_TARGETS.values())
    line(has_skill, "formr skill installed", "run `formr-mcp init` here")

    env = _env_values(folder)
    missing = [k for k in ("FORMR_BASE_URL", "FORMR_CLIENT_ID", "FORMR_CLIENT_SECRET") if not env.get(k)]
    line(not missing, ".env has formr credentials" if not missing else f".env is missing {', '.join(missing)}",
         "create an API client in formr (Account → API) and paste its values into .env yourself")
    if not missing:
        os.environ.pop("FORMR_API_PREFIX", None)  # auto-detect unless .env sets it
        if "FORMR_API_PREFIX" in env:
            os.environ["FORMR_API_PREFIX"] = env["FORMR_API_PREFIX"]
        good, msg, scopes = asyncio.run(_connect(env))
        version = server_version(env["FORMR_BASE_URL"])
        if good:
            msg += f" (formr {version})" if version else " (server doesn't report its formr version)"
        line(good, msg, "check FORMR_BASE_URL and the client ID/secret in .env")
        if good:
            lacking = REQUIRED_SCOPES - scopes
            line(not lacking, "API scopes complete" if not lacking else f"API client lacks {', '.join(sorted(lacking))}",
                 "edit the API client in formr and add these scopes")

    try:
        probe = folder / "formr" / ".write-test"
        probe.parent.mkdir(parents=True, exist_ok=True)
        probe.write_text("x"); probe.unlink()
        line(True, f"study folder writable ({folder / 'formr'})")
    except OSError as e:
        line(False, f"study folder not writable: {e}")

    # optional extras: reported, never required
    rscript = shutil.which("Rscript")
    line(None, f"R {'found: R syntax checks in analyze_run' if rscript else 'not found (optional: enables R syntax checks)'}")
    line(None, "AgentMail key found: scenarios can check that emails arrive" if env.get("AGENTMAIL_API_KEY")
         else "no AgentMail key (optional: lets scenarios check that emails arrive)")
    try:
        import httpx
        r = httpx.get("http://localhost/", timeout=2)
        sandbox = r.status_code < 500 and "formr" in r.text.lower()
    except Exception:
        sandbox = False
    line(None, "local formr sandbox at http://localhost" if sandbox
         else "no local formr sandbox (optional: https://github.com/rubenarslan/formr_dev_docker)")
    cached = sorted(p.name for p in source_cache().glob("*@*")) if source_cache().exists() else []
    line(None, f"formr source cached: {', '.join(cached)} (in {source_cache()})" if cached
         else "no formr source cached (optional: `formr-mcp source formr` / `formr.org` for agents to read)")
    return ok, lines


# ── entry point ───────────────────────────────────────────────────────

def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="formr-mcp", description=__doc__)
    sub = ap.add_subparsers(dest="cmd")
    p_init = sub.add_parser("init", help="set up this folder as a formr study project")
    p_init.add_argument("folder", nargs="?", default=".")
    p_init.add_argument("--agent", choices=sorted(SKILL_TARGETS), default="claude",
                        help="where to install the skill and MCP config (default: claude)")
    p_init.add_argument("--dev", metavar="CHECKOUT", help="use a local formr-mcp checkout instead of PyPI")
    p_doc = sub.add_parser("doctor", help="check that this folder is ready")
    p_doc.add_argument("folder", nargs="?", default=".")
    p_src = sub.add_parser("source", help="download formr's source (R package or server) to a shared cache")
    p_src.add_argument("repo", choices=sorted(SOURCES))
    p_src.add_argument("--ref", help="tag or branch, e.g. the version your server runs (default: main)")
    p_src.add_argument("--update", action="store_true", help="download again")
    sub.add_parser("serve", help="run the MCP server (the default)")
    args = ap.parse_args(argv)

    if args.cmd == "init":
        folder = Path(args.folder).resolve()
        for d in init(folder, agent=args.agent, dev=args.dev):
            print(f"✓ {d}")
        print("\nNext: put your formr API credentials into .env, then run `formr-mcp doctor`.")
        print("Restart your agent (or reload MCP servers) so it picks up the formr server and skill.")
    elif args.cmd == "doctor":
        ok, lines = doctor(Path(args.folder).resolve())
        print("\n".join(lines))
        sys.exit(0 if ok else 1)
    elif args.cmd == "source":
        local = os.getenv("FORMR_SERVER_SOURCE") if args.repo == "formr.org" else None
        path = Path(local).expanduser() if local else fetch_source(args.repo, args.ref, args.update)
        print(f"{path}  ({source_commit(path)}{', from FORMR_SERVER_SOURCE' if local else ''})")
        if args.repo == "formr.org":
            env = _env_values(Path.cwd())
            running = server_version(env["FORMR_BASE_URL"]) if env.get("FORMR_BASE_URL") else None
            have = source_version(path)
            if running and have and _version_tuple(have) < _version_tuple(running):
                print(f"note: this source is formr {have}, your server runs {running}. Newer "
                      f"formr versions may not be public yet; read it as an approximation, or "
                      f"set FORMR_SERVER_SOURCE to a checkout of the version the server runs.")
    else:
        from formr_mcp.server import main as serve
        serve()


if __name__ == "__main__":
    main()
