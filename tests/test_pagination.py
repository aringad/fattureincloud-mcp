"""Pagination tests: list tools must read every page, not just the first
100 records. `last_page` is always a real int here, because a bare
MagicMock would be coerced to 1 and hide pagination bugs.
"""

import asyncio
import importlib
import json
import sys
from types import SimpleNamespace

import pytest
from unittest.mock import MagicMock, patch


@pytest.fixture
def server(tmp_path, monkeypatch):
    monkeypatch.setenv("FIC_CACHE_DIR", str(tmp_path))
    monkeypatch.setenv("FIC_ACCESS_TOKEN", "test_token")
    monkeypatch.setenv("FIC_COMPANY_ID", "100")
    monkeypatch.setenv("FIC_SENDER_EMAIL", "test@example.invalid")
    for mod in ("server", "cache"):
        sys.modules.pop(mod, None)
    return importlib.import_module("server")


def _paged(pages):
    """Fake SDK list endpoint serving `pages` (lists of dicts, or None)."""
    def call(*, page=1, **kwargs):
        rows = pages[page - 1]
        data = None if rows is None else [
            SimpleNamespace(to_dict=lambda r=r: r) for r in rows
        ]
        return SimpleNamespace(data=data, last_page=len(pages))
    return MagicMock(side_effect=call)


def _call(server, name, args):
    return json.loads(asyncio.run(server.call_tool(name, args))[0].text)


def test_list_all_reads_every_page_and_forwards_kwargs(server):
    api = _paged([[{"id": 1}], None, [{"id": 3}]])

    result = server._list_all(api, company_id=100, q="x")

    assert [d.to_dict()["id"] for d in result.data] == [1, 3]
    assert [c.kwargs for c in api.call_args_list] == [
        {"per_page": 100, "page": p, "company_id": 100, "q": "x"} for p in (1, 2, 3)
    ]


def test_list_clients_finds_client_beyond_first_page(server):
    api = _paged([
        [{"id": i, "name": f"Client {i}"} for i in range(100)],
        [{"id": 100, "name": "Zeta"}],
    ])
    with patch.object(server.clients_api, "list_clients", api):
        assert len(_call(server, "list_clients", {})) == 101
        assert [c["id"] for c in _call(server, "list_clients", {"query": "zeta"})] == [100]


@pytest.mark.parametrize("tool,api_name,method", [
    ("list_invoices", "issued_api", "list_issued_documents"),
    ("list_received_documents", "received_api", "list_received_documents"),
])
def test_document_lists_read_every_page(server, tool, api_name, method):
    api = _paged([[{"id": 1}], [{"id": 2}]])
    with patch.object(getattr(server, api_name), method, api):
        assert [d["id"] for d in _call(server, tool, {"year": 2026})] == [1, 2]


def test_get_situation_totals_include_every_page(server):
    def doc(amount):
        return {"payments_list": [{"amount": amount, "status": "paid"}]}
    invoices = _paged([[doc(100)], [doc(50)]])
    credit_notes = _paged([[doc(10)], [doc(5)]])

    def issued(*, type, **kwargs):
        return (invoices if type == "invoice" else credit_notes)(**kwargs)

    expenses = _paged([[{"amount_gross": 20}], [{"amount_gross": 30}]])
    no_documents = _paged([[]])

    def received(*, type, **kwargs):
        return (expenses if type == "expense" else no_documents)(**kwargs)

    with patch.object(server.issued_api, "list_issued_documents", side_effect=issued), \
         patch.object(server.received_api, "list_received_documents", side_effect=received):
        result = _call(server, "get_situation", {"year": 2026})

    assert result["fatturato_lordo"] == 150
    assert result["note_credito"] == 15
    assert result["costi_totali"] == 50


def test_check_numeration_spans_pages_without_refetching(server):
    api = _paged([[{"number": 1}, {"number": 2}], [{"number": 4}]])
    with patch.object(server.issued_api, "list_issued_documents", api):
        result = _call(server, "check_numeration", {"year": 2026})

    assert result["total_invoices"] == 3
    assert [g["missing"] for g in result["gaps"]] == [[3]]
    assert api.call_count == 2


@pytest.mark.parametrize("tool,api_name,method", [
    ("list_invoices", "issued_api", "list_issued_documents"),
    ("list_received_documents", "received_api", "list_received_documents"),
])
@pytest.mark.parametrize("year,last_day", [(2026, 28), (2028, 29)])
def test_february_upper_bound(server, tool, api_name, method, year, last_day):
    api = _paged([[]])
    with patch.object(getattr(server, api_name), method, api):
        _call(server, tool, {"year": year, "month": 2})
    assert api.call_args.kwargs["q"].endswith(f"date <= '{year}-02-{last_day}'")
