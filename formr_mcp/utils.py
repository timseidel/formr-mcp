"""Run names and the study folder layout.

Each run gets a folder inside the workspace (default ``./formr``, override with
FORMR_WORKSPACE_DIR)::

    formr/
      .gitignore            # written automatically: data/, *.bak, access.log
      access.log            # one line per participant-data pull
      <run-name>/
        run.json            # the run structure (edit this)
        run.json.bak        # previous version: what a fetch replaced (if it differed) or a save
        scenarios/*.json    # scenario tests (see scenarios.py)
        data/               # pulled results (gitignored)

Everything except data/ and backups is meant to be committed: the study is code.
"""

from __future__ import annotations

import json
import os
import re
import shutil
from contextvars import ContextVar
from pathlib import Path

_env_workspace = os.environ.get("FORMR_WORKSPACE_DIR")
WORKSPACE_DIR = Path(_env_workspace) if _env_workspace else Path("formr")

VALID_NAME = re.compile(r"^[a-z][a-z0-9-]{2,254}$")

# Set per tool call by the server (the calling session's project folder); falls back to
# WORKSPACE_DIR. A context variable, because one server process can serve several sessions.
_current_workspace: ContextVar[Path | None] = ContextVar("formr_workspace", default=None)


def use_workspace(path: Path) -> None:
    _current_workspace.set(path)


def workspace_dir() -> Path:
    return _current_workspace.get() or WORKSPACE_DIR


_GITIGNORE = "# written by formr-mcp\n*/data/\n*.bak\naccess.log\n"


def validate_run_name(name: str) -> None:
    """Raise ValueError unless name is a valid formr run name."""
    if not VALID_NAME.match(name):
        raise ValueError(
            f"Invalid run name '{name}'. "
            f"Name must start with a letter, contain only a-z, 0-9, hyphens, "
            f"and be 3-255 characters long."
        )


def workspace() -> Path:
    """Create the workspace (with its .gitignore) if needed and return it."""
    ws = workspace_dir()
    ws.mkdir(parents=True, exist_ok=True)
    gi = ws / ".gitignore"
    if not gi.exists():
        gi.write_text(_GITIGNORE, encoding="utf-8")
    return ws


def run_dir(name: str, create: bool = False) -> Path:
    """The run's folder inside the workspace; refuses paths that escape it."""
    validate_run_name(name)
    root = workspace() if create else workspace_dir()
    path = (root / name).resolve()
    if path.parent != root.resolve():
        raise ValueError("Path traversal detected: file path escapes workspace directory")
    if create:
        path.mkdir(parents=True, exist_ok=True)
    return path


def run_filepath(name: str) -> Path:
    """Path of the run's run.json, creating its folder."""
    return run_dir(name, create=True) / "run.json"


def load_structure(name: str) -> dict:
    """Load run.json; FileNotFoundError with a hint if it was never fetched."""
    filepath = run_dir(name) / "run.json"
    if not filepath.exists():
        raise FileNotFoundError(
            f"No local file for run '{name}' at {filepath}. "
            f"Call get_run_structure_to_file(\"{name}\") first."
        )
    with open(filepath, encoding="utf-8") as f:
        return json.load(f)


def save_structure(name: str, structure: dict) -> str:
    """Write run.json, keeping the previous version as run.json.bak."""
    path = run_filepath(name)
    if path.exists():
        shutil.copy2(str(path), str(path.with_suffix(".json.bak")))
    with open(path, "w", encoding="utf-8") as f:
        json.dump(structure, f, indent=2, ensure_ascii=False)
    return f"Saved {len(structure.get('units', []))} units to {path}"
