from __future__ import annotations

import asyncio
from typing import Any
from urllib.parse import urljoin, quote

import httpx

from formr_mcp.utils import validate_run_name
from .auth import OAuthToken, api_path, get_token


class FormrClientError(Exception):
    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


class FormrClient:
    def __init__(
        self,
        base_url: str,
        client_id: str,
        client_secret: str,
        http_client: httpx.AsyncClient | None = None,
        api_prefix: str | None = None,
        agentmail_key: str | None = None,
    ):
        self.base_url = base_url.rstrip("/") + "/"
        self.client_id = client_id
        self.client_secret = client_secret
        # Per client, not per process: None = FORMR_API_PREFIX if set, else detected with
        # the first token (auth.get_token) and kept here.
        self.api_prefix = api_prefix
        # AgentMail inbox key for scenarios' expect_email; None = AGENTMAIL_API_KEY.
        self.agentmail_key = agentmail_key
        self._http = http_client or httpx.AsyncClient(timeout=httpx.Timeout(120.0, connect=15.0))
        self._token: OAuthToken | None = None
        self._owns_http = http_client is None

    async def aclose(self) -> None:
        if self._owns_http:
            await self._http.aclose()

    async def __aenter__(self) -> FormrClient:
        return self

    async def __aexit__(self, *args) -> None:
        await self.aclose()

    async def _ensure_token(self) -> str:
        if self._token is None or self._token.is_expired:
            self._token = await get_token(
                self.base_url,
                self.client_id,
                self.client_secret,
                self._http,
                api_prefix=self.api_prefix,
            )
            self.api_prefix = self._token.api_prefix
        return self._token.access_token

    async def request(
        self,
        method: str,
        path: str,
        *,
        retried: bool = False,
        **kwargs: Any,
    ) -> Any:
        token = await self._ensure_token()  # first: it may detect the API prefix
        url = urljoin(self.base_url, api_path(path, self.api_prefix))
        headers = kwargs.pop("headers", {})
        headers["Authorization"] = f"Bearer {token}"

        resp = await self._http.request(method, url, headers=headers, **kwargs)

        if resp.status_code == 401 and not retried:
            self._token = None
            return await self.request(method, path, retried=True, **kwargs)

        if resp.status_code == 204:
            return None
        if not resp.is_success:
            body = resp.text[:500]
            raise FormrClientError(f"{method} {path} -> {resp.status_code}: {body}", resp.status_code)

        ct = resp.headers.get("content-type", "")
        if "json" in ct:
            return resp.json()
        return resp.text

    async def get_surveys(self, name: str | None = None) -> list[dict]:
        params = {"name": name} if name else {}
        return await self.request("GET", "api/v1/surveys", params=params)

    async def get_survey(self, name: str, format: str = "json") -> Any:
        validate_run_name(name)
        return await self.request(
            "GET", f"api/v1/surveys/{quote(name, safe='')}", params={"format": format}
        )

    async def get_runs(self, name: str | None = None) -> list[dict]:
        params = {"name": name} if name else {}
        return await self.request("GET", "api/v1/runs", params=params)

    async def get_run(self, name: str) -> dict:
        validate_run_name(name)
        return await self.request("GET", f"api/v1/runs/{quote(name, safe='')}")

    async def get_run_structure(self, name: str) -> dict:
        validate_run_name(name)
        return await self.request("GET", f"api/v1/runs/{quote(name, safe='')}/structure")

    async def put_run_structure(self, name: str, structure: dict, attempts: int = 3) -> dict:
        """Replace the run's units. formr answers a database deadlock during the import
        (SQLSTATE 40001, e.g. two uploads at once) with a bare "Import incomplete: run has 0
        units", so that answer is retried a few times; the import replaces all units, so a
        retry is safe."""
        validate_run_name(name)
        for attempt in range(attempts):
            try:
                return await self.request(
                    "PUT", f"api/v1/runs/{quote(name, safe='')}/structure", json=structure
                )
            except FormrClientError as e:
                if e.status != 500 or "Import incomplete" not in str(e) or attempt == attempts - 1:
                    raise
                await asyncio.sleep(1.5 * (attempt + 1))
        raise AssertionError("unreachable")

    async def create_run(self, name: str) -> dict:
        validate_run_name(name)
        return await self.request("POST", f"api/v1/runs/{quote(name, safe='')}")

    async def patch_run(self, name: str, settings: dict) -> dict:
        validate_run_name(name)
        return await self.request("PATCH", f"api/v1/runs/{quote(name, safe='')}", json=settings)

    async def patch_survey(self, name: str, settings: dict) -> dict:
        """Change a survey's settings (expiry, paging, ...); needs the survey:write scope."""
        return await self.request("PATCH", f"api/v1/surveys/{quote(name, safe='')}", json=settings)

    async def delete_run(self, name: str) -> None:
        validate_run_name(name)
        return await self.request("DELETE", f"api/v1/runs/{quote(name, safe='')}")

    async def get_user_me(self) -> dict:
        return await self.request("GET", "api/v1/user/me")

    # --- participant data and sessions (scopes data:read, session:read/write) ---

    def _run_path(self, name: str, *rest: str) -> str:
        validate_run_name(name)
        return "/".join(["api/v1/runs", quote(name, safe=""), *rest])

    async def get_results(self, name: str, surveys: list[str] | None = None,
                          items: list[str] | None = None) -> dict:
        """{survey_name: [row, ...], 'shuffles': [...]}; rows carry 'session'."""
        params = {}
        if surveys:
            params["surveys"] = ",".join(surveys)
        if items:
            params["items"] = ",".join(items)
        try:
            return await self.request("GET", self._run_path(name, "results"), params=params)
        except FormrClientError as e:
            if "-> 404" in str(e) and "No sessions" in str(e):
                return {}
            raise

    async def list_sessions(self, name: str, testing: bool | None = None,
                            limit: int = 10000) -> list[dict]:
        params: dict[str, Any] = {"limit": limit}
        if testing is not None:
            params["testing"] = "1" if testing else "0"
        return await self.request("GET", self._run_path(name, "sessions"), params=params)

    async def get_session(self, name: str, code: str) -> dict:
        return await self.request("GET", self._run_path(name, "sessions", quote(code, safe="")))

    async def create_test_session(self, name: str) -> str:
        r = await self.request("POST", self._run_path(name, "sessions"), json={"testing": 1})
        return r["sessions"][0]

    async def session_action(self, name: str, code: str, action: str, **body: Any) -> Any:
        return await self.request(
            "POST", self._run_path(name, "sessions", quote(code, safe=""), "actions"),
            json={"action": action, **body},
        )

    async def get_unit_sessions(self, name: str, code: str) -> list[dict]:
        return await self.request("GET", self._run_path(name, "unit_sessions"),
                                  params={"session": code})
