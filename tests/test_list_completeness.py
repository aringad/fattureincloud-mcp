"""Lists say how many records exist and whether all of them were read."""

import asyncio
import importlib
import json
import sys

import pytest
from unittest.mock import MagicMock, patch

from fattureincloud_python_sdk.exceptions import ApiException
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


def _patch_received(server, side_effect):
    return patch.object(server.received_api, "list_received_documents", side_effect=side_effect)


def test_list_reports_total_returned_complete(server):
    pages = {1: [_received(1)], 2: [_received(2)]}
    with _patch_received(server, lambda *, page, **k: _response(
            ListReceivedDocumentsResponse, pages[page], page, 2, 2)):
        r = _call(server, "list_received_documents", {"year": 2026})
    assert (r["total"], r["returned"], r["complete"]) == (2, 2, True)
    assert "warning" not in r


def test_total_counts_matches_when_filtering(server):
    rows = [_received(1, name="Rossi"), _received(2, name="Bianchi")]
    with _patch_received(server, lambda **k: _response(ListReceivedDocumentsResponse, rows)):
        r = _call(server, "list_received_documents", {"year": 2026, "query": "rossi"})
    assert (r["total"], r["returned"], r["scanned"], r["complete"]) == (1, 1, 2, True)


def test_pages_are_read_in_a_stable_order(server):
    api = MagicMock(return_value=_response(ListReceivedDocumentsResponse, []))
    with patch.object(server.received_api, "list_received_documents", api):
        _call(server, "list_received_documents", {"year": 2026})
    assert api.call_args.kwargs["sort"] == "-date,-id"


def test_failing_page_never_returns_partial_list(server):
    def api(*, page, **kwargs):
        if page == 2:
            raise ApiException(status=500, reason="boom")
        return _response(ListReceivedDocumentsResponse, [_received(1)], page, 3, 3)
    with _patch_received(server, api):
        text = _text(server, "list_received_documents", {"year": 2026})
    assert text.startswith("Errore: Lettura interrotta alla pagina 2 di 3")


def test_duplicates_dropped_and_mismatch_reported(server):
    pages = {1: [_received(1), _received(2)], 2: [_received(2)]}
    with _patch_received(server, lambda *, page, **k: _response(
            ListReceivedDocumentsResponse, pages[page], page, 2, 3)):
        result = _call(server, "list_received_documents", {"year": 2026})
    assert (result["total"], result["returned"], result["complete"]) == (3, 2, False)
    assert "warning" in result
