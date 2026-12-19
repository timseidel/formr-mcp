import os
import time
from dataclasses import dataclass, field
from urllib.parse import urljoin

import httpx


class AuthError(Exception):
    pass


SCOPES = "run:read run:write survey:read survey:write data:read session:read session:write"


@dataclass
class OAuthToken:
    access_token: str
    token_type: str
    scope: str
    expires_in: int
    api_prefix: str = "api/"  # the prefix the token endpoint answered under
    expires_at: float = field(init=False)

    def __post_init__(self):
        self.expires_at = time.time() + self.expires_in

    @property
    def is_expired(self) -> bool:
        return time.time() >= self.expires_at - 60


def check_credentials(base_url: str, client_id: str, client_secret: str) -> str | None:
    """Return a user-facing error message if credentials are clearly misconfigured, or None."""
    if not base_url or not base_url.strip():
        return (
            "FORMR_BASE_URL is not set. "
            "Create a .env file with:\n"
            "  FORMR_BASE_URL=http://localhost\n"
            "  FORMR_CLIENT_ID=your_32_hex_client_id\n"
            "  FORMR_CLIENT_SECRET=your_64_hex_client_secret\n"
            "\n"
            "Get API credentials at <base_url>/admin/account#api"
            f" (requires admin >= 2, scopes: {SCOPES})"
        )
    if not client_id or not client_id.strip():
        return (
            "FORMR_CLIENT_ID is not set. "
            "Add it to .env — generate one at your formr instance's /admin/account#api"
        )
    if not client_secret or not client_secret.strip():
        return (
            "FORMR_CLIENT_SECRET is not set. "
            "Add it to .env — generate one at your formr instance's /admin/account#api"
        )
    return None


# Path prefix of the API on the server. Most installs serve it under /api
# (http://host/api/v1/...); a dedicated API host such as
# https://formr-api.uni-muenster.de serves it at the root (/v1/..., /oauth/...).
# A client's api_prefix (from its project's .env) or FORMR_API_PREFIX in the environment
# sets it explicitly; when neither is set, get_token tries /api first and falls back to
# the root. The answer is returned with the token and kept by the client that asked: one
# server process can serve projects on differently laid out servers.
def api_path(path: str, prefix: str | None = None) -> str:
    """Map a canonical 'api/...' path onto `prefix` (default: FORMR_API_PREFIX, else api/)."""
    if prefix is None:
        prefix = os.getenv("FORMR_API_PREFIX", "api/")
    if prefix and not prefix.endswith("/"):
        prefix += "/"
    path = path.lstrip("/")
    if path.startswith("api/"):
        path = path[len("api/"):]
    return prefix.lstrip("/") + path


async def get_token(
    base_url: str,
    client_id: str,
    client_secret: str,
    http_client: httpx.AsyncClient | None = None,
    api_prefix: str | None = None,
) -> OAuthToken:
    """Get a token. api_prefix None: FORMR_API_PREFIX if set, else detect (see api_path)."""
    err = check_credentials(base_url, client_id, client_secret)
    if err:
        raise AuthError(err)

    explicit = api_prefix if api_prefix is not None else os.environ.get("FORMR_API_PREFIX")
    prefix = "api/" if explicit is None else explicit
    url = urljoin(base_url.rstrip("/") + "/", api_path("api/oauth/access_token", prefix))
    data = {
        "grant_type": "client_credentials",
        "client_id": client_id,
        "client_secret": client_secret,
    }

    client = http_client or httpx.AsyncClient()
    try:
        resp = await client.post(url, data=data)
        if resp.status_code in (403, 404) and explicit is None:
            root = urljoin(base_url.rstrip("/") + "/", "oauth/access_token")
            alt = await client.post(root, data=data)
            if alt.status_code not in (403, 404):
                prefix = ""  # dedicated API host: API at the root
                resp = alt
        if resp.status_code == 400:
            raise AuthError(
                "Authentication failed (400 Bad Request). "
                "The formr server rejected the credentials. "
                "Check that your FORMR_CLIENT_ID and FORMR_CLIENT_SECRET are correct "
                "and were generated at <base_url>/admin/account#api."
            )
        if resp.status_code == 401:
            raise AuthError(
                "Authentication failed (401 Unauthorized). "
                "Your FORMR_CLIENT_ID and FORMR_CLIENT_SECRET were rejected. "
                "Verify they are correct and have the required scopes "
                f"({SCOPES})."
            )
        resp.raise_for_status()
        body = resp.json()
        return OAuthToken(
            access_token=body["access_token"],
            token_type=body["token_type"],
            scope=body.get("scope", ""),
            expires_in=body["expires_in"],
            api_prefix=prefix,
        )
    except httpx.ConnectError:
        raise AuthError(
            f"Cannot connect to formr server at {base_url}.\n"
            "Make sure the server is running and reachable.\n"
            "If running locally, start it with your dev server.\n"
            "Check FORMR_BASE_URL in .env (default: http://localhost)."
        )
    finally:
        if http_client is None:
            await client.aclose()
