"""The server finds the user's project folder (MCP roots) and uses its .env."""

import asyncio
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from mcp.server.fastmcp.exceptions import ToolError

import formr_mcp.server as srv
from formr_mcp import utils
from formr_mcp.client import FormrClient


def _ctx(roots, client):
    async def list_roots():
        if roots is None:
            raise RuntimeError("no roots support")
        return SimpleNamespace(roots=[SimpleNamespace(uri=r) for r in roots])
    return SimpleNamespace(session=SimpleNamespace(list_roots=list_roots),
                           request_context=SimpleNamespace(lifespan_context=client))


def _resolve(ctx):
    """Run _ready and read the study folder inside the same context, like a tool call."""
    async def go():
        client = await srv._ready(ctx)
        return client, utils.workspace_dir()
    return asyncio.run(go())


@pytest.fixture
def fresh(monkeypatch):
    monkeypatch.setattr(srv, "_project_clients", {})
    utils._current_workspace.set(None)
    monkeypatch.setattr(utils, "WORKSPACE_DIR", Path("formr"))
    monkeypatch.delenv("FORMR_WORKSPACE_DIR", raising=False)
    saved = {k: v for k, v in os.environ.items() if k.startswith(("FORMR_", "AGENTMAIL_"))}
    yield monkeypatch
    for k in [k for k in os.environ if k.startswith(("FORMR_", "AGENTMAIL_"))]:
        del os.environ[k]
    os.environ.update(saved)


def test_root_sets_study_folder_and_credentials(tmp_path, fresh):
    (tmp_path / ".env").write_text("FORMR_BASE_URL=https://api.example.org\n"
                                   "FORMR_CLIENT_ID=cid\nFORMR_CLIENT_SECRET=sec\n")
    client = FormrClient("http://localhost", "old", "old")
    got, ws = _resolve(_ctx([tmp_path.as_uri()], client))
    assert ws == tmp_path / "formr"
    assert got.base_url == "https://api.example.org/"
    assert (got.client_id, got.client_secret) == ("cid", "sec")


def test_root_without_env_keeps_credentials(tmp_path, fresh):
    client = FormrClient("http://localhost", "old", "old")
    got, ws = _resolve(_ctx([tmp_path.as_uri()], client))
    assert ws == tmp_path / "formr"
    assert got is client and client.base_url == "http://localhost/"


def test_no_roots_and_root_cwd_is_a_clear_error(fresh):
    fresh.chdir("/")
    with pytest.raises(ToolError, match="project folder"):
        asyncio.run(srv._ready(_ctx(None, FormrClient("http://h", "a", "b"))))


def test_explicit_workspace_wins(tmp_path, fresh):
    fresh.setattr(utils, "WORKSPACE_DIR", tmp_path / "ws")
    asyncio.run(srv._ready(_ctx([Path("/").as_uri()], FormrClient("http://h", "a", "b"))))
    assert utils.workspace_dir() == tmp_path / "ws"


def test_two_projects_get_their_own_folder_and_client(tmp_path, fresh):
    a, b = tmp_path / "a", tmp_path / "b"
    for d, host in ((a, "https://one.example"), (b, "https://two.example")):
        d.mkdir()
        (d / ".env").write_text(f"FORMR_BASE_URL={host}\nFORMR_CLIENT_ID=i\nFORMR_CLIENT_SECRET=s\n")
    shared = FormrClient("http://localhost", "x", "y")
    ca, wa = _resolve(_ctx([a.as_uri()], shared))
    cb, wb = _resolve(_ctx([b.as_uri()], shared))
    assert (wa, wb) == (a / "formr", b / "formr")
    assert ca.base_url == "https://one.example/" and cb.base_url == "https://two.example/"
    assert _resolve(_ctx([a.as_uri()], shared))[0] is ca  # cached per project


def test_client_without_roots_capability_uses_cwd(tmp_path, fresh):
    fresh.chdir(tmp_path)
    ctx = _ctx([Path("/elsewhere").as_uri()], FormrClient("http://h", "a", "b"))
    ctx.session.check_client_capability = lambda caps: False  # never asks for roots
    _, ws = _resolve(ctx)
    assert ws == tmp_path / "formr"


def test_env_filled_in_later_is_picked_up(tmp_path, fresh):
    """init writes an empty .env; the user fills it in while the server runs."""
    env = tmp_path / ".env"
    env.write_text("FORMR_BASE_URL=https://formr.org\nFORMR_CLIENT_ID=\nFORMR_CLIENT_SECRET=\n")
    shared = FormrClient("http://localhost", "", "")
    ctx = _ctx([tmp_path.as_uri()], shared)
    assert _resolve(ctx)[0] is shared
    env.write_text("FORMR_BASE_URL=https://formr.org\nFORMR_CLIENT_ID=cid\nFORMR_CLIENT_SECRET=sec\n")
    got = _resolve(ctx)[0]
    assert (got.client_id, got.client_secret) == ("cid", "sec")
    assert _resolve(ctx)[0] is got  # unchanged .env: same client


def test_project_settings_stay_with_its_client(tmp_path, fresh):
    """A project's API prefix and AgentMail key must not reach another project."""
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir(), b.mkdir()
    creds = "FORMR_CLIENT_ID=i\nFORMR_CLIENT_SECRET=s\n"
    (a / ".env").write_text("FORMR_BASE_URL=https://one.example\n" + creds
                            + "FORMR_API_PREFIX=\nAGENTMAIL_API_KEY=key-a\n")
    (b / ".env").write_text("FORMR_BASE_URL=https://two.example\n" + creds)
    shared = FormrClient("http://localhost", "x", "y")
    before = {k: os.environ.get(k) for k in ("FORMR_API_PREFIX", "AGENTMAIL_API_KEY")}
    ca = _resolve(_ctx([a.as_uri()], shared))[0]
    cb = _resolve(_ctx([b.as_uri()], shared))[0]
    assert (ca.api_prefix, ca.agentmail_key) == ("", "key-a")
    assert (cb.api_prefix, cb.agentmail_key) == (None, None)  # detects its own
    assert {k: os.environ.get(k) for k in before} == before  # the process is left alone


def test_analysis_thread_sees_the_calls_study_folder(tmp_path, fresh):
    run = tmp_path / "formr" / "demo"
    run.mkdir(parents=True)
    (run / "run.json").write_text('{"units": []}')
    ctx = _ctx([tmp_path.as_uri()], FormrClient("http://h", "a", "b"))
    assert isinstance(asyncio.run(srv.analyze_run("demo", ctx=ctx)), str)  # not: no local file
