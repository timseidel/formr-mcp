"""Tests for editing.py — renormalize_positions."""

import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from formr_mcp.editing import renormalize_positions
from formr_mcp.utils import load_structure


@pytest.fixture
def run_file(tmp_path, monkeypatch):
    """Point the workspace at a temp dir."""
    workspace = tmp_path / "formr"
    workspace.mkdir()
    monkeypatch.setattr("formr_mcp.utils.WORKSPACE_DIR", workspace)
    return workspace


def _write_run(workspace, units, name="test-run"):
    structure = {"name": name, "units": units, "settings": {}, "files": []}
    path = workspace / name / "run.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(structure, indent=2))
    return path


def _read_run(workspace, name="test-run"):
    return json.loads((workspace / name / "run.json").read_text())


class TestRenormalizePositions:
    def test_basic_renumbering(self, run_file):
        _write_run(run_file, [
            {"type": "Survey", "position": 10, "description": "first"},
            {"type": "Endpage", "position": 20, "body": "end"},
        ])
        result = renormalize_positions("test-run")
        assert "2 unit(s)" in result
        structure = _read_run(run_file)
        positions = sorted(u["position"] for u in structure["units"])
        assert positions == [10, 20]

    def test_messy_positions_cleaned_up(self, run_file):
        _write_run(run_file, [
            {"type": "Survey", "position": 10, "description": "first"},
            {"type": "Survey", "position": 19, "description": "second"},
            {"type": "Survey", "position": 29, "description": "third"},
            {"type": "Endpage", "position": 39, "body": "end"},
        ])
        renormalize_positions("test-run")
        structure = _read_run(run_file)
        positions = sorted(u["position"] for u in structure["units"])
        assert positions == [10, 20, 30, 40]

    def test_remap_if_true_references(self, run_file):
        _write_run(run_file, [
            {"type": "Survey", "position": 10, "description": "screening"},
            {"type": "SkipForward", "position": 19, "condition": "x==1", "if_true": 39,
             "automatically_jump": 1, "automatically_go_on": 1},
            {"type": "Endpage", "position": 29, "body": "not eligible"},
            {"type": "Survey", "position": 39, "description": "consent"},
        ])
        renormalize_positions("test-run")
        structure = _read_run(run_file)
        positions = sorted(u["position"] for u in structure["units"])
        assert positions == [10, 20, 30, 40]
        skip = next(u for u in structure["units"] if u["type"] == "SkipForward")
        assert skip["position"] == 20
        assert skip["if_true"] == 40

    def test_remap_wait_body(self, run_file):
        _write_run(run_file, [
            {"type": "Survey", "position": 10, "description": "s1"},
            {"type": "Wait", "position": 19, "body": 29},
            {"type": "Survey", "position": 29, "description": "s2"},
        ])
        renormalize_positions("test-run")
        structure = _read_run(run_file)
        wait = next(u for u in structure["units"] if u["type"] == "Wait")
        assert wait["position"] == 20
        assert wait["body"] == 30

    def test_remap_skip_backward(self, run_file):
        _write_run(run_file, [
            {"type": "Survey", "position": 10, "description": "loop body"},
            {"type": "SkipBackward", "position": 29, "condition": "x<5", "if_true": 10},
        ])
        renormalize_positions("test-run")
        structure = _read_run(run_file)
        skip = next(u for u in structure["units"] if u["type"] == "SkipBackward")
        assert skip["position"] == 20
        assert skip["if_true"] == 10

    def test_already_clean_positions(self, run_file):
        _write_run(run_file, [
            {"type": "Survey", "position": 10, "description": "first"},
            {"type": "Endpage", "position": 20, "body": "end"},
        ])
        result = renormalize_positions("test-run")
        assert "No position changes needed" in result

    def test_custom_spacing(self, run_file):
        _write_run(run_file, [
            {"type": "Survey", "position": 5, "description": "first"},
            {"type": "Endpage", "position": 8, "body": "end"},
        ])
        renormalize_positions("test-run", spacing=5)
        structure = _read_run(run_file)
        positions = sorted(u["position"] for u in structure["units"])
        assert positions == [5, 10]

    def test_empty_run(self, run_file):
        _write_run(run_file, [])
        result = renormalize_positions("test-run")
        assert "No units" in result

    def test_invalid_spacing_raises(self, run_file):
        _write_run(run_file, [
            {"type": "Survey", "position": 10, "description": "first"},
        ])
        with pytest.raises(ValueError, match="spacing must be >= 1"):
            renormalize_positions("test-run", spacing=0)

    def test_inserted_unit_keeps_references(self, run_file):
        _write_run(run_file, [
            {"type": "Survey", "position": 10},
            {"type": "SkipForward", "position": 20, "condition": "x==1", "if_true": 30},
            {"type": "Page", "position": 25, "body": "inserted"},
            {"type": "Endpage", "position": 30, "body": "end"},
        ])
        renormalize_positions("test-run")
        units = _read_run(run_file)["units"]
        assert [u["position"] for u in units] == [10, 20, 30, 40]
        assert units[1]["if_true"] == 40


class TestWorkspaceDir:
    def test_error_message_includes_absolute_path(self, run_file):
        with pytest.raises(FileNotFoundError, match=r"/.+\.json"):
            load_structure("does-not-exist")

    def test_workspace_dir_env_override(self, tmp_path, monkeypatch):
        alt = tmp_path / "alt-workspace"
        alt.mkdir()
        monkeypatch.setenv("FORMR_WORKSPACE_DIR", str(alt))
        monkeypatch.setattr("formr_mcp.utils.WORKSPACE_DIR", alt)
        (alt / "test-run").mkdir()
        (alt / "test-run" / "run.json").write_text(
            '{"name":"test-run","units":[],"settings":{}}', encoding="utf-8"
        )
        result = load_structure("test-run")
        assert result["name"] == "test-run"