"""get_situation costs and margin, with real SDK models."""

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


def _received(id, number="1", net=100, gross=122, name="Fornitore", type="expense", date="2026-12-23"):
    return {"id": id, "type": type, "date": date, "invoice_number": number,
            "entity": {"name": name}, "amount_net": net, "amount_vat": gross - net,
            "amount_gross": gross}


def _issued(id, type="invoice", net=100, gross=122):
    return {"id": id, "type": type, "number": id, "date": "2026-12-01", "entity": {"name": "Cliente"},
            "amount_net": net, "amount_gross": gross,
            "payments_list": [{"amount": gross, "status": "paid", "due_date": "2026-12-31"}]}


def _situation(server, invoice=(), credit_note=(), **received):
    issued = {"invoice": list(invoice), "credit_note": list(credit_note)}
    with patch.object(server.issued_api, "list_issued_documents",
                      side_effect=lambda *, type, **k: _response(ListIssuedDocumentsResponse, issued[type])), \
         patch.object(server.received_api, "list_received_documents",
                      side_effect=lambda *, type, **k: _response(
                          ListReceivedDocumentsResponse, received.get(type, []))):
        return _call(server, "get_situation", {"year": 2026})


def test_margin_compares_taxable_amounts(server):
    r = _situation(server, invoice=[_issued(1), _issued(2, net=200, gross=244)],
                   credit_note=[_issued(3, "credit_note", 50, 61)],
                   expense=[_received(1), _received(2)],
                   passive_credit_note=[_received(3, net=10, gross=12.2, type="passive_credit_note")])
    assert (r["costi_totali"], r["note_credito_passive"]) == (231.8, 12.2)
    assert (r["ricavi_imponibile"], r["costi_imponibile"], r["margine_lordo"]) == (250, 190, 60)
