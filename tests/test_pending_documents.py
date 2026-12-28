"""list_pending_received_documents, through the real SDK request code."""

import asyncio
import importlib
import json
import sys

import pytest
from unittest.mock import MagicMock, patch


@pytest.fixture
def server(tmp_path, monkeypatch):
    monkeypatch.setenv("FIC_CACHE_DIR", str(tmp_path))
    monkeypatch.setenv("FIC_ACCESS_TOKEN", "test_token")
    monkeypatch.setenv("FIC_COMPANY_ID", "100")
    for mod in ("server", "cache"):
        sys.modules.pop(mod, None)
    return importlib.import_module("server")


def _text(server, name, args):
    return asyncio.run(server.call_tool(name, args))[0].text


def _call(server, name, args):
    return json.loads(_text(server, name, args))


COUNTERS = {"agyo": 3, "mail": 0, "browser": 0}


def _raw(payload, status=200, headers=None):
    return MagicMock(status=status, reason="", headers=headers or {}, data=json.dumps(payload).encode())


def _patch_http(server, answer):
    return patch.object(server.api_client, "call_api",
                        side_effect=lambda method, url, *a, **k: MagicMock(response=answer(url)))


def _pending(id):
    return {"id": id, "type": "agyo", "document_type": "expense", "supplier_name": "Acme",
            "date": "2026-12-24 13:13:25", "emssion_date": "2026-12-23",
            "amount_net": 100, "amount_gross": 122}


@pytest.mark.parametrize("args,expected", [({}, 3), ({"type": "agyo"}, 3), ({"type": "mail"}, 0)])
def test_reads_every_page_and_counts_per_channel(server, args, expected):
    """Dates carry a time, and `total` is the same on every channel."""
    def answer(url):
        if "type=agyo" not in url:
            return _raw({"last_page": 1, "total": 3, "counters": COUNTERS, "data": []})
        rows = [_pending(3)] if "page=2" in url else [_pending(1), _pending(2)]
        return _raw({"last_page": 2, "total": 3, "counters": COUNTERS, "data": rows})
    with _patch_http(server, answer):
        r = _call(server, "list_pending_received_documents", args)
    assert (r["total"], r["returned"], r["complete"]) == (expected, expected, True)
    if expected:
        assert (r["documents"][0]["date"], r["documents"][0]["total"]) == ("2026-12-24", 122)


def test_missing_documents_are_reported(server):
    with _patch_http(server, lambda url: _raw({"last_page": 1, "total": 2, "data": [{"id": 1}]})):
        r = _call(server, "list_pending_received_documents", {"type": "mail"})
    assert (r["total"], r["returned"], r["complete"]) == (2, 1, False)


def test_http_error_is_not_an_empty_list(server):
    with _patch_http(server, lambda url: _raw({"error": {}}, status=401)):
        assert _text(server, "list_pending_received_documents", {}).startswith("Errore")
