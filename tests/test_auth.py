"""API prefix detection in auth.get_token: the answer stays with the caller."""

import asyncio
import os

import httpx

from formr_mcp import auth
from formr_mcp.client import FormrClient

TOKEN = {"access_token": "t", "token_type": "Bearer", "scope": "", "expires_in": 3600}


def _client(api_host: bool, seen: list | None = None):
    def handler(request: httpx.Request):
        if seen is not None:
            seen.append(request.url.path)
        at_root = request.url.path == "/oauth/access_token"
        under_api = request.url.path == "/api/oauth/access_token"
        if (api_host and at_root) or (not api_host and under_api):
            return httpx.Response(200, json=TOKEN)
        if request.url.path == ("/v1/user/me" if api_host else "/api/v1/user/me"):
            return httpx.Response(200, json={"email": "x"})
        return httpx.Response(403)
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_default_prefix_kept(monkeypatch):
    monkeypatch.delenv("FORMR_API_PREFIX", raising=False)
    tok = asyncio.run(auth.get_token("http://h", "id", "secret", _client(api_host=False)))
    assert tok.api_prefix == "api/"
    assert auth.api_path("api/v1/runs", tok.api_prefix) == "api/v1/runs"


def test_dedicated_api_host_detected(monkeypatch):
    monkeypatch.delenv("FORMR_API_PREFIX", raising=False)
    tok = asyncio.run(auth.get_token("http://h", "id", "secret", _client(api_host=True)))
    assert tok.access_token == "t"
    assert tok.api_prefix == ""
    assert auth.api_path("api/v1/runs", tok.api_prefix) == "v1/runs"
    assert "FORMR_API_PREFIX" not in os.environ  # not remembered for the whole process


def test_explicit_prefix_not_overridden(monkeypatch):
    monkeypatch.setenv("FORMR_API_PREFIX", "api/")
    try:
        asyncio.run(auth.get_token("http://h", "id", "secret", _client(api_host=True)))
    except httpx.HTTPStatusError:
        pass
    assert auth.api_path("api/v1/runs") == "api/v1/runs"


def test_prefix_argument_wins_over_environment(monkeypatch):
    monkeypatch.setenv("FORMR_API_PREFIX", "api/")
    tok = asyncio.run(auth.get_token("http://h", "id", "secret", _client(api_host=True), api_prefix=""))
    assert tok.api_prefix == ""


def test_two_clients_in_one_process_keep_their_own_prefix(monkeypatch):
    """One server process serves a dedicated API host and a standard install."""
    monkeypatch.delenv("FORMR_API_PREFIX", raising=False)
    seen_a, seen_b = [], []
    a = FormrClient("http://a", "id", "secret", _client(api_host=True, seen=seen_a))
    b = FormrClient("http://b", "id", "secret", _client(api_host=False, seen=seen_b))

    async def go():
        await a.get_user_me()   # detects the API at the root
        await b.get_user_me()   # must still find it under /api
        await a.get_user_me()

    asyncio.run(go())
    assert (a.api_prefix, b.api_prefix) == ("", "api/")
    assert seen_a[-1] == "/v1/user/me" and seen_b[-1] == "/api/v1/user/me"


def test_scope_lists_agree():
    """Every place that tells the user which scopes to give the API client."""
    from formr_mcp import cli, server
    from pathlib import Path
    assert set(auth.SCOPES.split()) == cli.REQUIRED_SCOPES
    texts = {"server INSTRUCTIONS": server.INSTRUCTIONS, "cli ENV_TEMPLATE": cli.ENV_TEMPLATE,
             "check_credentials": auth.check_credentials("", "", "")}
    example = Path(__file__).resolve().parent.parent / ".env.example"
    if example.exists():  # not part of the sdist
        texts[".env.example"] = example.read_text()
    for where, text in texts.items():
        missing = [s for s in cli.REQUIRED_SCOPES if s not in text]
        assert not missing, f"{where} lacks {missing}"
