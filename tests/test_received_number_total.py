"""Received documents, with real SDK models: to_dict() drops readOnly amounts."""

import asyncio
import importlib
import json
import sys

import pytest
from unittest.mock import MagicMock, patch

from fattureincloud_python_sdk.models.get_received_document_response import GetReceivedDocumentResponse
from fattureincloud_python_sdk.models.list_received_documents_response import ListReceivedDocumentsResponse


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


def _response(model, rows, page=1, last_page=1, total=None):
    return model.from_dict({
        "current_page": page, "last_page": last_page,
        "total": len(rows) if total is None else total, "data": rows,
    })


def _received(id, number="1", net=100, gross=122, name="Fornitore", type="expense", date="2026-12-23"):
    return {"id": id, "type": type, "date": date, "invoice_number": number,
            "entity": {"name": name}, "amount_net": net, "amount_vat": gross - net,
            "amount_gross": gross}


def _list(server, rows, **args):
    with patch.object(server.received_api, "list_received_documents",
                      side_effect=lambda **k: _response(ListReceivedDocumentsResponse, rows)):
        return _call(server, "list_received_documents", {"year": 2026, **args})


def test_list_exposes_number_and_gross_total(server):
    doc = _list(server, [_received(1, "FT-42")])[0]
    assert (doc["number"], doc["total"]) == ("FT-42", 122)


def test_query_matches_invoice_number(server):
    rows = [_received(1, "FT-42"), _received(2, "FT-77"), _received(3, None)]
    assert [d["id"] for d in _list(server, rows, query="ft-77")] == [2]


def test_detail_exposes_gross_amount(server):
    response = GetReceivedDocumentResponse.from_dict({"data": _received(1)})
    with patch.object(server.received_api, "get_received_document", return_value=response):
        assert _call(server, "get_received_document", {"document_id": 1})["amount_gross"] == 122
