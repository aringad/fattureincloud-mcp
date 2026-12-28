"""get_situation includes self-invoices (foreign suppliers) once."""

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


def test_situation_counts_self_invoices_without_vat(server):
    r = _situation(server, expense=[_received(1)],
                   self_invoice=[_received(2, "M-1", 200, 244, "Foreign Ltd", "self_invoice")])
    assert (r["costi_totali"], r["costi_imponibile"], r["margine_lordo"]) == (322, 300, -300)
    assert (r["autofatture_estere"]["conteggiate"], r["autofatture_estere"]["imponibile"]) == (1, 200)
    assert "self_invoice" in r["nota"]


@pytest.mark.parametrize("expense,counted", [
    (_received(1, "X", 20, 20, "foreign ltd", date="2026-12-10"), 0),   # close date
    (_received(1, "C-9", 20, 20, "Foreign Ltd", date="2026-03-01"), 0),  # same number
    (_received(1, "X", 20, 20, "Foreign Ltd", date="2026-06-01"), 1),    # another month
    (_received(1, "X", 21, 21, "Foreign Ltd", date="2026-12-23"), 1),    # other amount
    (_received(1, "X", 20, 20, "Other Ltd", date="2026-12-23"), 1),    # other supplier
])
def test_self_invoice_already_registered_is_not_counted_twice(server, expense, counted):
    r = _situation(server, expense=[expense],
                   self_invoice=[_received(2, "C-9", 20, 24.4, "Foreign Ltd", "self_invoice")])
    assert r["autofatture_estere"]["conteggiate"] == counted
    assert len(r["autofatture_estere"]["escluse_perche_gia_tra_le_spese"]) == 1 - counted


def test_one_expense_covers_only_one_self_invoice(server):
    r = _situation(server, expense=[_received(1, "X", 20, 20, "Foreign Ltd")],
                   self_invoice=[_received(i, f"C-{i}", 20, 24.4, "Foreign Ltd", "self_invoice") for i in (2, 3)])
    assert (r["autofatture_estere"]["conteggiate"], r["costi_imponibile"]) == (1, 40)
