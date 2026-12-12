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
