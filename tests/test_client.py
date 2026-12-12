import asyncio
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from formr_mcp import client as client_mod
from formr_mcp.client import FormrClient, FormrClientError


def _client(monkeypatch, outcomes):
    c = FormrClient("http://localhost", "id", "secret")
    calls = []

    async def request(method, path, **kw):
        calls.append(path)
        out = outcomes[len(calls) - 1]
        if isinstance(out, Exception):
            raise out
        return out

    async def no_sleep(_):
        return None

    monkeypatch.setattr(c, "request", request)
    monkeypatch.setattr(client_mod.asyncio, "sleep", no_sleep)
    return c, calls


INCOMPLETE = FormrClientError('PUT … -> 500: {"message":"Import incomplete: run has 0 units, expected 2."}', 500)


def test_incomplete_import_is_retried(monkeypatch):
    c, calls = _client(monkeypatch, [INCOMPLETE, {"units_imported": 2}])
    assert asyncio.run(c.put_run_structure("my-run", {"units": []})) == {"units_imported": 2}
    assert len(calls) == 2


def test_gives_up_after_three(monkeypatch):
    c, calls = _client(monkeypatch, [INCOMPLETE] * 3)
    with pytest.raises(FormrClientError):
        asyncio.run(c.put_run_structure("my-run", {"units": []}))
    assert len(calls) == 3


def test_other_errors_not_retried(monkeypatch):
    c, calls = _client(monkeypatch, [FormrClientError("PUT … -> 400: bad", 400)])
    with pytest.raises(FormrClientError):
        asyncio.run(c.put_run_structure("my-run", {"units": []}))
    assert len(calls) == 1


def test_settings_not_applied_and_patched():
    """formr keeps an existing survey's settings on import; the upload sets them directly."""
    import asyncio
    from unittest.mock import AsyncMock
    from formr_mcp.client import FormrClientError
    from formr_mcp.validation import apply_survey_settings, settings_not_applied

    def run(x, items=None):
        return {"units": [{"type": "Survey", "position": 10, "survey_data": {
            "name": "diary", "settings": x, "items": items or []}}]}

    sent = run({"expire_invitation_after": 10, "expire_after": 0, "unknown_key": 5})
    stored = run({"expire_invitation_after": 600, "expire_after": "0"})
    assert settings_not_applied(sent, stored) == {"diary": {"expire_invitation_after": 10}}
    assert settings_not_applied(sent, run({"expire_invitation_after": "10"})) == {}

    client = AsyncMock()
    assert asyncio.run(apply_survey_settings(client, sent, stored)) == []
    client.patch_survey.assert_awaited_once_with("diary", {"expire_invitation_after": 10})

    client.patch_survey.side_effect = FormrClientError("forbidden", 403)
    left = asyncio.run(apply_survey_settings(client, sent, stored))
    assert len(left) == 1 and "survey:write" in left[0] and "expire_invitation_after=10" in left[0]


def test_array_choices_are_refused():
    from formr_mcp.validation import validate_structure
    errs = validate_structure({"units": [{"type": "Survey", "position": 10, "survey_data": {
        "name": "s1", "items": [{"type": "range", "name": "vas", "label": "VAS", "type_options": "0,100,1",
                                 "choices": ["Very badly", "Very well"]}]}}]})
    assert any("write 'choices' as an object" in e for e in errs)
