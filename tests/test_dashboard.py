"""Regression tests for the dashboard session and evidence presentation."""

import asyncio
import runpy
from pathlib import Path

import gradio as gr
import pytest


@pytest.fixture
def dashboard():
    return runpy.run_path(str(Path(__file__).resolve().parents[1] / "app.py"))


def test_stream_and_follow_up_use_session_context(dashboard, monkeypatch):
    requests = []
    answer = "Fakta: Periksa konfigurasi resolver pada klien terlebih dahulu berdasarkan dokumen berikut. [E1.1]"
    item = {
        "citation": "E1.1", "tool": "search_knowledge", "source": "DNS",
        "chunk_id": "dns", "text": "<script>alert(1)</script>",
        "metadata": {"source_url": "https://example.com/dns"},
    }

    async def run(question, *, conversation, on_activity):
        requests.append((question, conversation))
        on_activity("MCP terhubung.")
        return {
            "status": "answered", "answer": answer, "seconds": 0.25,
            "evidence": [item],
            "trace": [{"step": 1, "tool": "search_knowledge", "observations": [item]}],
        }

    reply = dashboard["reply"]
    monkeypatch.setitem(reply.__globals__, "run", run)

    async def exercise():
        frames = [frame async for frame in reply("Bagaimana diagnosis DNS?", ([], []))]
        assert all(len(frame) == 7 for frame in frames)
        assert any(frame[-1] == "MCP terhubung." for frame in frames[:-1])
        assert not any(isinstance(frame[0], list) and frame[0][-1]["role"] == "assistant"
                       for frame in frames[:-1])
        final = frames[-1]
        assert final[0][-1]["content"] == answer
        assert "https://example.com/dns" in final[3]
        assert "<script>" not in final[3]
        assert "E1.1" in final[4]

        continued = [frame async for frame in reply("Pemeriksaan mana yang paling awal?", final[1])]
        assert len(continued[-1][0]) == 4
        assert requests[1][1] == [{"question": "Bagaimana diagnosis DNS?", "answer": answer}]
        assert dashboard["clear"]()[1] == ([], [])
        assert dashboard["cancelled"](final[1])[0] == final[0]
        isolated = [frame async for frame in reply("Sesi lain", ([], []))]
        assert len(isolated[-1][0]) == 2
        assert requests[-1][1] == []

    asyncio.run(exercise())


def test_dashboard_launch_configuration_and_empty_input(dashboard):
    app = dashboard["build_app"]()
    assert isinstance(app, gr.Blocks)

    async def exercise():
        for question in (" ", "x" * 2001):
            frames = [frame async for frame in dashboard["reply"](question, ([], []))]
            assert frames[-1][-1] == "Masukkan pertanyaan sepanjang 1–2000 karakter."

    asyncio.run(exercise())


def test_closing_reply_cancels_agent_work(dashboard, monkeypatch):
    reply = dashboard["reply"]

    async def exercise():
        stopped = asyncio.Event()

        async def run(question, *, conversation, on_activity):
            try:
                on_activity("Menjalankan alat")
                await asyncio.Future()
            finally:
                stopped.set()

        monkeypatch.setitem(reply.__globals__, "run", run)
        frames = reply("Periksa DNS", ([], []))
        await anext(frames)
        assert (await anext(frames))[-1] == "Menjalankan alat"
        await frames.aclose()
        assert stopped.is_set()

    asyncio.run(exercise())


@pytest.mark.parametrize(("status", "error", "message"), [
    ("refused", "index_missing", "Indeks ChromaDB belum tersedia"),
    ("refused", "database_unavailable", "Data operasional tidak tersedia"),
    ("refused", "tool_timeout", "Alat tidak merespons tepat waktu"),
    ("timeout", None, "Agen melewati batas waktu"),
    ("planner_unavailable", None, "Gemini tidak dapat diakses"),
    ("mcp_connection_failed", None, "MCP tidak dapat terhubung"),
    ("missing_key", None, "Atur GEMINI_API_KEY"),
])
def test_failure_does_not_enter_agent_context(dashboard, monkeypatch, status, error, message):
    reply = dashboard["reply"]

    async def run(question, *, conversation, on_activity):
        if status == "missing_key":
            raise ValueError("configuration missing")
        return {"status": status, "trace": [{"step": 1, "error": error}]}

    async def exercise():
        frames = [frame async for frame in reply("Periksa DNS", ([], []))]
        assert message in frames[-1][0][-1]["content"]
        assert frames[-1][1][1] == []

    monkeypatch.setitem(reply.__globals__, "run", run)
    asyncio.run(exercise())
