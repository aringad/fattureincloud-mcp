"""get_situation payments, with real SDK models: the SDK returns enum members."""

import asyncio
import importlib
import json
import sys

import pytest
from unittest.mock import MagicMock, patch

from fattureincloud_python_sdk.models.list_issued_documents_response import ListIssuedDocumentsResponse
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


def _issued(id, type="invoice", gross=122, status="paid"):
    return {"id": id, "type": type, "number": id, "date": "2026-12-01", "entity": {"name": "Cliente"},
            "payments_list": [{"amount": gross, "status": status, "due_date": "2026-12-31"}]}


def _situation(server, invoices, credit_notes):
    rows = {"invoice": invoices, "credit_note": credit_notes}
    with patch.object(server.issued_api, "list_issued_documents",
                      side_effect=lambda *, type, **k: _response(ListIssuedDocumentsResponse, rows[type])), \
         patch.object(server.received_api, "list_received_documents",
                      side_effect=lambda **k: _response(ListReceivedDocumentsResponse, [])):
        return _call(server, "get_situation", {"year": 2026})


def test_collected_outstanding_and_deadlines(server):
    r = _situation(server, [_issued(1), _issued(2, gross=244, status="not_paid")], [])
    assert (r["incassato"], r["da_incassare"]) == (122, 244)
    assert [p["number"] for p in r["prossime_scadenze"]] == [2]


@pytest.mark.parametrize("invoice,note,expected", [
    ("not_paid", "not_paid", 61), ("paid", "paid", 0), ("reversed", "reversed", 0),
])
def test_outstanding_accounts_for_credit_note_status(server, invoice, note, expected):
    r = _situation(server, [_issued(1, status=invoice)], [_issued(2, "credit_note", 61, note)])
    assert r["da_incassare"] == expected
