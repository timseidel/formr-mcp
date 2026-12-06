"""API prefix detection in auth.get_token."""

import asyncio

import httpx

from formr_mcp import auth

TOKEN = {"access_token": "t", "token_type": "Bearer", "scope": "", "expires_in": 3600}


def _client(api_host: bool):
    def handler(request: httpx.Request):
        at_root = request.url.path == "/oauth/access_token"
        under_api = request.url.path == "/api/oauth/access_token"
        if (api_host and at_root) or (not api_host and under_api):
            return httpx.Response(200, json=TOKEN)
        return httpx.Response(403)
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_default_prefix_kept(monkeypatch):
    monkeypatch.delenv("FORMR_API_PREFIX", raising=False)
    asyncio.run(auth.get_token("http://h", "id", "secret", _client(api_host=False)))
    assert auth.api_path("api/v1/runs") == "api/v1/runs"


def test_dedicated_api_host_detected(monkeypatch):
    monkeypatch.delenv("FORMR_API_PREFIX", raising=False)
    tok = asyncio.run(auth.get_token("http://h", "id", "secret", _client(api_host=True)))
    assert tok.access_token == "t"
    assert auth.api_path("api/v1/runs") == "v1/runs"


def test_explicit_prefix_not_overridden(monkeypatch):
    monkeypatch.setenv("FORMR_API_PREFIX", "api/")
    try:
        asyncio.run(auth.get_token("http://h", "id", "secret", _client(api_host=True)))
    except httpx.HTTPStatusError:
        pass
    assert auth.api_path("api/v1/runs") == "api/v1/runs"
