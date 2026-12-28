"""Retries on rate limiting and gateway errors."""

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
    module = importlib.import_module("server")
    monkeypatch.setattr(module.time, "sleep", MagicMock())
    return module


def _text(server, name, args):
    return asyncio.run(server.call_tool(name, args))[0].text


def _patch_http(server, answers):
    """Fake the transport under the retry logic: answers are (status, headers)."""
    ok = json.dumps({"current_page": 1, "last_page": 1, "total": 0, "data": []}).encode()
    responses = [MagicMock(status=status, reason="", headers=headers, data=ok,
                           **{"read.return_value": ok, "getheaders.return_value": headers,
                              "getheader.return_value": "application/json"})
                 for status, headers in answers]
    for resp in responses:
        resp.response = resp
    return patch.object(server.api_client.rest_client, "request", side_effect=responses)


def _read(server):
    return _text(server, "list_received_documents", {"year": 2026})


def test_reads_retry_on_rate_limit_and_gateway_errors(server):
    with _patch_http(server, [(429, {"Retry-After": "7"}), (502, {}), (504, {}), (200, {})]) as http:
        assert json.loads(_read(server)) == []
    assert http.call_count == 4
    assert [c.args[0] for c in server.time.sleep.call_args_list] == [7, 2, 4]


def test_persistent_gateway_error_is_reported(server):
    with _patch_http(server, [(503, {})] * 4) as http:
        assert _read(server).startswith("Errore")
    assert http.call_count == 4


def test_gives_up_when_wait_is_too_long(server):
    with _patch_http(server, [(429, {"Retry-After": "3000"})]):
        assert _read(server).startswith("Errore")
    server.time.sleep.assert_not_called()


def test_writes_are_not_repeated_on_gateway_errors(server):
    with _patch_http(server, [(502, {})]) as http:
        text = _text(server, "create_received_document", {"supplier_name": "X", "amount_net": 1})
    assert text.startswith("Errore")
    assert http.call_count == 1
