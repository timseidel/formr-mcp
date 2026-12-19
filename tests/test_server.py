import sys
import os
import json
import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, patch, MagicMock

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import formr_mcp.server as server_mod
from formr_mcp.server import VALID_SETTINGS, _normalize_survey_choices
from formr_mcp.utils import run_filepath


class TestValidSettings:
    def test_known_settings_complete(self):
        expected = {
            "title", "description", "footer_text", "public_blurb",
            "privacy", "tos", "header_image_path", "custom_css", "custom_js",
            "custom_r", "cron_active", "expiresOn",
            "expire_cookie_value", "expire_cookie_unit", "public", "locked",
        }
        assert VALID_SETTINGS == expected


class TestSettingsValidation:
    def test_rejects_unknown_settings(self):
        unknown = {"foo"} - VALID_SETTINGS
        assert unknown == {"foo"}

    def test_rejects_mix_of_known_and_unknown(self):
        settings = {"title": "Hello", "invalid_key": 1}
        unknown = set(settings) - VALID_SETTINGS
        assert unknown == {"invalid_key"}

    def test_all_known_settings_pass(self):
        settings = {"title": "Test", "locked": 0}
        unknown = set(settings) - VALID_SETTINGS
        assert unknown == set()

    def test_use_material_design_one_rejected(self):
        with pytest.raises(ValueError, match="must be 0 or omitted"):
            asyncio.run(
                server_mod.update_run_settings("demo", {"use_material_design": 1}, ctx=MagicMock())
            )

    def test_use_material_design_zero_accepted(self, tmp_path, monkeypatch):
        monkeypatch.setattr("formr_mcp.utils.WORKSPACE_DIR", tmp_path / "ws")
        mock_client = AsyncMock()
        mock_client.get_run.return_value = {"name": "demo", "settings": {}}
        mock_client.patch_run.return_value = None
        monkeypatch.setattr(server_mod, "_client", lambda ctx: mock_client)
        result = asyncio.run(
            server_mod.update_run_settings("demo", {"use_material_design": 0}, ctx=MagicMock())
        )
        assert result["name"] == "demo"

    def test_use_material_design_is_not_a_known_setting(self):
        assert "use_material_design" not in VALID_SETTINGS


class TestRunFilepath:
    def test_derives_path_from_name(self, tmp_path, monkeypatch):
        monkeypatch.setattr("formr_mcp.utils.WORKSPACE_DIR", tmp_path / "ws")
        path = run_filepath("my-run")
        assert path.name == "run.json"
        assert path.parent.name == "my-run"

    def test_creates_workspace_dir(self, tmp_path, monkeypatch):
        monkeypatch.setattr("formr_mcp.utils.WORKSPACE_DIR", tmp_path / "ws")
        path = server_mod.run_filepath("test-run")
        assert (tmp_path / "ws" / "test-run").is_dir()
        assert (tmp_path / "ws" / ".gitignore").exists()
        assert path.name == "run.json"

    def test_bak_path(self, tmp_path, monkeypatch):
        monkeypatch.setattr("formr_mcp.utils.WORKSPACE_DIR", tmp_path / "ws")
        bak = run_filepath("my-run").with_suffix(".json.bak")
        assert bak.name == "run.json.bak"

    def test_rejects_path_traversal(self):
        with pytest.raises(ValueError, match="Invalid run name"):
            run_filepath("../../etc/passwd")

    def test_rejects_short_name(self):
        with pytest.raises(ValueError, match="Invalid run name"):
            run_filepath("ab")

    def test_rejects_uppercase(self):
        with pytest.raises(ValueError, match="Invalid run name"):
            run_filepath("My-Run")


class TestGetRunStructureToFile:
    def test_creates_file_and_writes_structure(self, tmp_path, monkeypatch):
        monkeypatch.setattr("formr_mcp.utils.WORKSPACE_DIR", tmp_path / "ws")

        mock_client = AsyncMock()
        mock_client.get_run_structure.return_value = {
            "units": [{"type": "Survey", "position": 10}]
        }
        monkeypatch.setattr(server_mod, "_client", lambda ctx: mock_client)

        result = asyncio.run(
            server_mod.get_run_structure_to_file("demo", ctx=MagicMock())
        )
        assert "wrote" in result
        filepath = tmp_path / "ws" / "demo" / "run.json"
        assert filepath.exists()
        data = json.loads(filepath.read_text())
        assert len(data["units"]) == 1

    def test_backs_up_existing_file(self, tmp_path, monkeypatch):
        monkeypatch.setattr("formr_mcp.utils.WORKSPACE_DIR", tmp_path / "ws")

        filepath = server_mod.run_filepath("demo")
        filepath.parent.mkdir(parents=True, exist_ok=True)
        filepath.write_text('{"old": true}')

        mock_client = AsyncMock()
        mock_client.get_run_structure.return_value = {"units": []}
        monkeypatch.setattr(server_mod, "_client", lambda ctx: mock_client)

        asyncio.run(
            server_mod.get_run_structure_to_file("demo", ctx=MagicMock())
        )

        bak = filepath.with_suffix(".json.bak")
        assert bak.exists()
        assert json.loads(bak.read_text()) == {"old": True}

    def test_no_backup_when_no_existing_file(self, tmp_path, monkeypatch):
        monkeypatch.setattr("formr_mcp.utils.WORKSPACE_DIR", tmp_path / "ws")

        mock_client = AsyncMock()
        mock_client.get_run_structure.return_value = {"units": []}
        monkeypatch.setattr(server_mod, "_client", lambda ctx: mock_client)

        asyncio.run(
            server_mod.get_run_structure_to_file("new-run", ctx=MagicMock())
        )

        bak = server_mod.run_filepath("new-run").with_suffix(".json.bak")
        assert not bak.exists()


class TestUpdateRunStructureFromFile:
    def test_raises_when_file_missing(self, tmp_path, monkeypatch):
        monkeypatch.setattr("formr_mcp.utils.WORKSPACE_DIR", tmp_path / "ws")

        with pytest.raises(FileNotFoundError, match="No local file"):
            asyncio.run(
                server_mod.update_run_structure_from_file("nonexistent", ctx=MagicMock())
            )

    def test_uploads_valid_structure(self, tmp_path, monkeypatch):
        monkeypatch.setattr("formr_mcp.utils.WORKSPACE_DIR", tmp_path / "ws")

        filepath = server_mod.run_filepath("demo")
        filepath.parent.mkdir(parents=True, exist_ok=True)

        structure = {
            "units": [{"type": "Survey", "position": 10, "survey_data": {"name": "s", "items": [
                {"type": "note", "name": "n1", "label": "Welcome", "optional": 1}
            ]}}]
        }
        filepath.write_text(json.dumps(structure))

        bak = filepath.with_suffix(".json.bak")
        bak.write_text('{"old": true}')

        mock_client = AsyncMock()
        mock_client.put_run_structure.return_value = None
        mock_client.get_run_structure.return_value = structure
        monkeypatch.setattr(server_mod, "_client", lambda ctx: mock_client)

        result = asyncio.run(
            server_mod.update_run_structure_from_file("demo", ctx=MagicMock())
        )
        assert "uploaded (1 units)" in result
        mock_client.put_run_structure.assert_awaited_once()

    def test_empty_custom_r_in_file_does_not_blank_the_server(self, tmp_path, monkeypatch):
        # get_run_structure_to_file wrote custom_r "" before update_run_settings set it
        monkeypatch.setattr("formr_mcp.utils.WORKSPACE_DIR", tmp_path / "ws")
        filepath = server_mod.run_filepath("demo")
        filepath.parent.mkdir(parents=True, exist_ok=True)
        units = [{"type": "Survey", "position": 10, "survey_data": {"name": "s", "items": [
            {"type": "note", "name": "n1", "label": "Welcome", "optional": 1}]}}]
        filepath.write_text(json.dumps({"units": units, "settings": {"custom_r": "", "cron_active": 1}}))
        mock_client = AsyncMock()
        mock_client.get_run_structure.return_value = {"units": units, "settings": {"custom_r": "f <- function() 1"}}
        monkeypatch.setattr(server_mod, "_client", lambda ctx: mock_client)
        result = asyncio.run(server_mod.update_run_structure_from_file("demo", ctx=MagicMock()))
        sent = mock_client.put_run_structure.await_args.args[1]
        assert "custom_r" not in sent["settings"] and sent["settings"]["cron_active"] == 1
        assert "Kept the server's custom_r" in result

    def test_update_run_settings_writes_run_json(self, tmp_path, monkeypatch):
        monkeypatch.setattr("formr_mcp.utils.WORKSPACE_DIR", tmp_path / "ws")
        filepath = server_mod.run_filepath("demo")
        filepath.parent.mkdir(parents=True, exist_ok=True)
        filepath.write_text(json.dumps({"units": [], "settings": {"custom_r": ""}}))
        mock_client = AsyncMock()
        monkeypatch.setattr(server_mod, "_client", lambda ctx: mock_client)
        asyncio.run(server_mod.update_run_settings("demo", {"custom_r": "g <- 2"}, ctx=MagicMock()))
        assert json.loads(filepath.read_text())["settings"]["custom_r"] == "g <- 2"

    def test_upload_reports_survey_formr_left_empty(self, tmp_path, monkeypatch):
        monkeypatch.setattr("formr_mcp.utils.WORKSPACE_DIR", tmp_path / "ws")
        filepath = server_mod.run_filepath("demo")
        filepath.parent.mkdir(parents=True, exist_ok=True)
        structure = {
            "name": "demo",
            "units": [{"type": "Survey", "position": 10, "survey_data": {"name": "s", "items": [
                {"type": "note", "name": "n1", "label": "Welcome", "optional": 1}
            ]}}]
        }
        filepath.write_text(json.dumps(structure))

        mock_client = AsyncMock()
        mock_client.put_run_structure.return_value = {"units_imported": 1}
        mock_client.get_run_structure.return_value = {
            "units": [{"type": "Survey", "position": 10, "survey_data": {"name": "s", "items": []}}]
        }
        monkeypatch.setattr(server_mod, "_client", lambda ctx: mock_client)

        with pytest.raises(ValueError, match="survey 's' has no items"):
            asyncio.run(server_mod.update_run_structure_from_file("demo", ctx=MagicMock()))

    def test_validation_error_preserves_file(self, tmp_path, monkeypatch):
        monkeypatch.setattr("formr_mcp.utils.WORKSPACE_DIR", tmp_path / "ws")

        filepath = server_mod.run_filepath("bad-run")
        filepath.parent.mkdir(parents=True, exist_ok=True)

        bad_structure = {"units": [{"type": "Survey", "position": 10, "survey_data": {"name": "s", "items": []}, "condition": "x", "if_true": "not_int"}]}
        filepath.write_text(json.dumps(bad_structure))

        bak = filepath.with_suffix(".json.bak")
        bak.write_text('{"old": true}')

        with pytest.raises(ValueError, match="Structure validation failed"):
            asyncio.run(
                server_mod.update_run_structure_from_file("bad-run", ctx=MagicMock())
            )

        assert filepath.exists()
        assert bak.exists()

class TestListRuns:
    def test_missing_run_is_empty_list(self, tmp_path, monkeypatch):
        monkeypatch.setattr("formr_mcp.utils.WORKSPACE_DIR", tmp_path / "ws")
        mock_client = AsyncMock()
        mock_client.get_run.side_effect = server_mod.FormrClientError(
            'GET api/v1/runs/nope -> 404: {"message":"Run not found"}', 404)
        monkeypatch.setattr(server_mod, "_client", lambda ctx: mock_client)
        assert asyncio.run(server_mod.list_runs("nope", ctx=MagicMock())) == []

    def test_other_errors_still_raise(self, tmp_path, monkeypatch):
        monkeypatch.setattr("formr_mcp.utils.WORKSPACE_DIR", tmp_path / "ws")
        mock_client = AsyncMock()
        mock_client.get_run.side_effect = server_mod.FormrClientError("GET … -> 500: boom", 500)
        monkeypatch.setattr(server_mod, "_client", lambda ctx: mock_client)
        with pytest.raises(server_mod.FormrClientError):
            asyncio.run(server_mod.list_runs("x-run", ctx=MagicMock()))


class TestBackupOfLocalEdits:
    def test_second_fetch_keeps_the_backup_of_local_edits(self, tmp_path, monkeypatch):
        monkeypatch.setattr("formr_mcp.utils.WORKSPACE_DIR", tmp_path / "ws")
        filepath = server_mod.run_filepath("demo")
        filepath.write_text('{"units": [], "edited": true}')  # not uploaded yet
        mock_client = AsyncMock()
        mock_client.get_run_structure.return_value = {"units": []}
        monkeypatch.setattr(server_mod, "_client", lambda ctx: mock_client)

        first = asyncio.run(server_mod.get_run_structure_to_file("demo", ctx=MagicMock()))
        second = asyncio.run(server_mod.get_run_structure_to_file("demo", ctx=MagicMock()))

        bak = filepath.with_suffix(".json.bak")
        assert json.loads(bak.read_text()) == {"units": [], "edited": True}
        assert "run.json.bak" in first and "run.json.bak" not in second


class TestToolRegistration:
    def _tools(self):
        return {t.name: t for t in asyncio.run(server_mod.mcp.list_tools())}

    def test_tools_that_write_are_not_marked_read_only(self):
        tools = self._tools()
        read_only = {n for n, t in tools.items() if t.annotations and t.annotations.readOnlyHint}
        assert read_only == {"whoami", "list_runs", "summarize_run", "analyze_run", "run_sessions"}
        assert tools["update_run_structure_from_file"].annotations.destructiveHint is True
        assert tools["delete_run"].annotations.destructiveHint is True

    def test_registered_tools_keep_their_schema(self):
        tool = self._tools()["test_session"]
        assert set(tool.inputSchema["properties"]) == {"name", "action", "code", "position"}  # no ctx
        assert tool.description.startswith("Drive one test session")

    def _call(self, name, args):
        with pytest.raises(Exception) as err:
            asyncio.run(server_mod.mcp.call_tool(name, args))
        return err.value

    def test_expected_failure_is_a_tool_error_with_its_message(self, tmp_path, monkeypatch):
        from mcp.server.fastmcp.exceptions import ToolError
        monkeypatch.setattr("formr_mcp.utils.WORKSPACE_DIR", tmp_path / "ws")
        monkeypatch.setattr(server_mod, "_client", lambda ctx: AsyncMock())
        err = self._call("update_run_structure_from_file", {"name": "nonexistent"})
        raised = err.__cause__  # what the tool itself raised, before the SDK wrapped it
        assert isinstance(raised, ToolError) and "No local file" in str(raised)
        assert isinstance(raised.__cause__, FileNotFoundError)

    def test_timeout_gets_a_message(self, tmp_path, monkeypatch):
        import httpx
        monkeypatch.setattr("formr_mcp.utils.WORKSPACE_DIR", tmp_path / "ws")
        client = AsyncMock()
        client.get_runs.side_effect = httpx.ReadTimeout("")
        monkeypatch.setattr(server_mod, "_client", lambda ctx: client)
        err = self._call("list_runs", {})
        assert "did not answer in time (ReadTimeout)" in str(err.__cause__)

    def test_unexpected_failure_is_not_presented_as_a_tool_error(self, tmp_path, monkeypatch):
        monkeypatch.setattr("formr_mcp.utils.WORKSPACE_DIR", tmp_path / "ws")
        client = AsyncMock()
        client.get_runs.side_effect = KeyError("bug")
        monkeypatch.setattr(server_mod, "_client", lambda ctx: client)
        assert isinstance(self._call("list_runs", {}).__cause__, KeyError)
