"""Entry point for `uv run server.py`; the server lives in formr_mcp/server.py."""

from formr_mcp.server import *  # noqa: F401,F403
from formr_mcp.server import main

if __name__ == "__main__":
    main()
