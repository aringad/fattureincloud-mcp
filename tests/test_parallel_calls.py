"""Tool calls must not block the event loop."""

import asyncio
import importlib
import sys
import threading

import pytest
from unittest.mock import patch


@pytest.fixture
def server(tmp_path, monkeypatch):
    monkeypatch.setenv("FIC_CACHE_DIR", str(tmp_path))
    monkeypatch.setenv("FIC_ACCESS_TOKEN", "test_token")
    monkeypatch.setenv("FIC_COMPANY_ID", "100")
    for mod in ("server", "cache"):
        sys.modules.pop(mod, None)
    return importlib.import_module("server")


@pytest.mark.parametrize("tool,side_by_side", [("list_clients", True), ("send_to_sdi", False)])
def test_reads_run_in_parallel_and_writes_one_at_a_time(server, tool, side_by_side):
    running, peak, lock = 0, 0, threading.Lock()

    def slow(name, arguments):
        nonlocal running, peak
        with lock:
            running += 1
            peak = max(peak, running)
        threading.Event().wait(0.1)
        with lock:
            running -= 1
        return []

    async def three():
        await asyncio.gather(*(server.call_tool(tool, {}) for _ in range(3)))
    with patch.object(server, "_run_tool", slow):
        asyncio.run(three())
    assert peak == (3 if side_by_side else 1)
