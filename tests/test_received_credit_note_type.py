"""Received credit notes: the FIC API only accepts passive_credit_note."""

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


@pytest.mark.parametrize("given", ["credit_note", "passive_credit_note"])
def test_list_sends_the_type_the_api_accepts(server, given):
    api = MagicMock()
    api.return_value.data = []
    with patch.object(server.received_api, "list_received_documents", api):
        _call(server, "list_received_documents", {"year": 2026, "type": given})
    assert api.call_args.kwargs["type"] == "passive_credit_note"


def test_create_sends_the_type_the_api_accepts(server):
    api = MagicMock()
    api.return_value.data.to_dict.return_value = {"id": 1, "amount_gross": 1}
    with patch.object(server.received_api, "create_received_document", api):
        _call(server, "create_received_document", {"supplier_name": "X", "amount_net": 1, "type": "credit_note"})
    assert api.call_args.kwargs["create_received_document_request"]["data"]["type"] == "passive_credit_note"
