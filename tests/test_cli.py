"""formr-mcp init / doctor."""

import json

from formr_mcp import cli


def test_init_sets_up_folder(tmp_path):
    done = cli.init(tmp_path)
    cfg = json.loads((tmp_path / ".mcp.json").read_text())
    assert cfg["mcpServers"]["formr"] == {"command": "uvx", "args": ["formr-mcp"]}
    assert (tmp_path / ".claude/skills/formr/SKILL.md").exists()
    assert (tmp_path / ".claude/skills/formr/references/patterns").is_dir()
    assert "FORMR_CLIENT_SECRET=" in (tmp_path / ".env").read_text()
    gi = (tmp_path / ".gitignore").read_text().splitlines()
    assert ".env" in gi and "formr/*/data/" in gi
    assert any("created .env" in d for d in done)


def test_init_keeps_env_and_other_servers(tmp_path):
    (tmp_path / ".env").write_text("FORMR_BASE_URL=https://mine\n")
    (tmp_path / ".mcp.json").write_text(json.dumps({"mcpServers": {"other": {"command": "x"}}}))
    (tmp_path / ".gitignore").write_text(".env\n")
    cli.init(tmp_path)
    cli.init(tmp_path)  # idempotent
    assert (tmp_path / ".env").read_text() == "FORMR_BASE_URL=https://mine\n"
    servers = json.loads((tmp_path / ".mcp.json").read_text())["mcpServers"]
    assert set(servers) == {"other", "formr"}
    assert (tmp_path / ".gitignore").read_text().splitlines().count(".env") == 1


def test_init_opencode_and_dev(tmp_path):
    cli.init(tmp_path, agent="opencode", dev=str(tmp_path))
    entry = json.loads((tmp_path / "opencode.json").read_text())["mcp"]["formr"]
    assert entry["type"] == "local" and "--project" in entry["command"]
    assert (tmp_path / ".opencode/skills/formr/SKILL.md").exists()


def test_doctor_reports_missing_setup(tmp_path):
    ok, lines = cli.doctor(tmp_path)
    text = "\n".join(lines)
    assert not ok
    assert "✗ MCP server configured" in text and "formr-mcp init" in text
    assert ".env is missing FORMR_BASE_URL" in text


def test_doctor_after_init_only_needs_credentials(tmp_path):
    cli.init(tmp_path)
    ok, lines = cli.doctor(tmp_path)
    failed = [l for l in lines if l.startswith("✗")]
    assert not ok and len(failed) == 1 and ".env is missing" in failed[0]


def test_source_uses_cache_dir_and_reuses_clone(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    calls = []
    monkeypatch.setattr(cli.subprocess, "run", lambda cmd, **kw: calls.append(cmd))
    path = cli.fetch_source("formr.org", ref="v1.1.1")
    assert path == tmp_path / "formr-mcp" / "src" / "formr.org@v1.1.1"
    clone = calls[0]
    assert clone[:2] == ["git", "clone"] and "--branch" in clone and "--sparse" in clone
    assert calls[1][-4:] == ["application", "templates", "sql", "documentation"]
    path.mkdir(parents=True)
    calls.clear()
    cli.fetch_source("formr.org", ref="v1.1.1")
    assert calls == []  # cached: no network


def test_version_compare():
    assert cli._version_tuple("1.1.1") < cli._version_tuple("v1.15.0")
