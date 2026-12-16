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

    async def run(question, *, conversation, on_activity, on_claim):
        requests.append((question, conversation))
        on_activity("MCP terhubung.")
        on_claim(answer, [item])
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
        streamed = [frame for frame in frames[:-1]
                    if isinstance(frame[0], list) and frame[0][-1]["role"] == "assistant"]
        assert len(streamed) > 1
        assert streamed[0][0][-1]["content"] != answer
        assert streamed[-1][0][-1]["content"] == answer
        assert "[E1.1]" not in streamed[0][0][-1]["content"]
        assert "[E1.1]" in streamed[-1][0][-1]["content"]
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


def test_validated_token_stream_preserves_exact_text(dashboard):
    line = "Fakta: Periksa DNS klien. [E1.1]"
    tokens = dashboard["validated_text_tokens"](line)
    assert len(tokens) > 1
    assert "".join(tokens) == line


def test_interrupted_model_stream_restarts_without_partial_json():
    from types import SimpleNamespace

    from httpx import ReadError
    from proyek_certan.gemini import GeminiPlanner

    async def stream(**request):
        async def chunks():
            yield SimpleNamespace(text='{"action":')
            raise ReadError("stream interrupted")
        return chunks()

    async def complete(**request):
        return SimpleNamespace(text='{"action":"refuse"}')

    planner = GeminiPlanner.__new__(GeminiPlanner)
    planner.client = SimpleNamespace(models=SimpleNamespace(
        generate_content_stream=stream, generate_content=complete,
    ))
    result = asyncio.run(planner._generate("request", "instruction", {}, stream=True))
    assert result == '{"action":"refuse"}'


def test_prepare_search_does_not_block_dashboard_without_index(dashboard, monkeypatch, tmp_path, capsys):
    from types import SimpleNamespace
    from proyek_certan.knowledge import final_corpus

    prepare = dashboard["prepare_search"]
    monkeypatch.setattr(final_corpus, "load_final_corpus",
                        lambda: SimpleNamespace(database_path=tmp_path))
    prepare()
    assert "Indeks ChromaDB belum tersedia" in capsys.readouterr().out


def test_closing_reply_cancels_agent_work(dashboard, monkeypatch):
    reply = dashboard["reply"]

    async def exercise():
        stopped = asyncio.Event()

        async def run(question, *, conversation, on_activity, on_claim):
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

    async def run(question, *, conversation, on_activity, on_claim):
        if status == "missing_key":
            raise ValueError("configuration missing")
        return {"status": status, "trace": [{"step": 1, "error": error}]}

    async def exercise():
        frames = [frame async for frame in reply("Periksa DNS", ([], []))]
        assert message in frames[-1][0][-1]["content"]
        assert frames[-1][1][1] == []

    monkeypatch.setitem(reply.__globals__, "run", run)
    asyncio.run(exercise())


def test_recover_after_missing_index_in_same_session(dashboard, monkeypatch):
    reply = dashboard["reply"]
    calls = []
    evidence = {"citation": "E1.1", "tool": "search_knowledge",
                "text": "Periksa konfigurasi IP klien.", "chunk_id": "DOC02-0001"}

    async def run(question, *, conversation, on_activity, on_claim):
        calls.append((question, conversation))
        if len(calls) == 1:
            return {"status": "refused", "trace": [{"step": 1, "error": "index_missing"}]}
        on_claim("Rekomendasi: Periksa konfigurasi IP klien. [E1.1]", [evidence])
        return {"status": "answered", "answer": "Rekomendasi: Periksa konfigurasi IP klien. [E1.1]",
                "seconds": 0.1, "evidence": [evidence], "trace": []}

    async def exercise():
        first = [frame async for frame in reply("Diagnosis DNS", ([], []))][-1]
        assert "Indeks ChromaDB belum tersedia" in first[0][-1]["content"]
        assert first[1][1] == []
        second = [frame async for frame in reply("Periksa IP klien", first[1])][-1]
        assert second[1][1][0]["question"] == "Periksa IP klien"
        assert "[E1.1]" in second[0][-1]["content"]
        assert calls[1][1] == []

    monkeypatch.setitem(reply.__globals__, "run", run)
    asyncio.run(exercise())


@pytest.mark.parametrize("recovers", [True, False], ids=["retry-succeeds", "retry-exhausted"])
def test_reviewer_503_sdk_retry_in_dashboard(dashboard, monkeypatch, recovers):
    import json
    from types import SimpleNamespace

    import httpx
    from google import genai
    from proyek_certan.agent_core import Agent
    from proyek_certan.gemini import GeminiPlanner

    statuses = iter([503, 200 if recovers else 503, 200])
    attempts, results, contexts = [], [], []
    claim = "Periksa konfigurasi resolver DNS klien."
    evidence = {"chunk_id": "DOC02-0001", "text": claim}
    prior = {"question": "Pertanyaan awal", "answer": "Jawaban sebelumnya"}
    history = [{"role": "user", "content": prior["question"]},
               {"role": "assistant", "content": prior["answer"]}]

    def review_response(request):
        assert request.url.path.endswith(":generateContent")
        status = next(statuses)
        attempts.append(status)
        if status == 503:
            return httpx.Response(503, json={"error": {
                "code": 503, "status": "UNAVAILABLE", "message": "Temporary outage",
            }})
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [
            {"text": '{"supported":true,"correction":""}'},
        ]}}]})

    create_client = genai.Client

    def client(*, api_key, http_options):
        # Replace only the HTTP transport: keep the production SDK retry policy.
        http_options.async_client_args = {"transport": httpx.MockTransport(review_response)}
        return create_client(api_key=api_key, http_options=http_options)

    async def decide(payload):
        if not json.loads(payload)["evidence"]:
            return '{"action":"call","tool":"search_knowledge","arguments":{"query":"DNS"}}'
        return json.dumps({"action": "answer", "claims": [
            {"kind": "recommendation", "text": claim, "evidence": ["E1.1"]},
        ]})

    async def retrieve(query):
        return [evidence]

    async def list_tools():
        return SimpleNamespace(tools=[])

    async def run(question, **kwargs):
        contexts.append(kwargs["conversation"])
        planner = GeminiPlanner()
        try:
            agent = Agent(decide, SimpleNamespace(list_tools=list_tools), retrieve,
                          review=planner.review)
            result = await agent.run(question, **kwargs)
            results.append(result)
            return result
        finally:
            await planner.close()

    reply = dashboard["reply"]
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(genai, "Client", client)
    monkeypatch.setitem(reply.__globals__, "run", run)

    async def exercise():
        async for final in reply("Diagnosis DNS", (history, [prior])):
            chat, _, _, sources, _, _, _ = final
            publishes_answer = (isinstance(chat, list) and len(chat) == 4
                                and chat[-1]["content"].startswith("Rekomendasi:"))
            publishes_source = isinstance(sources, str) and "DOC02-0001" in sources
            if publishes_answer or publishes_source:
                assert recovers and attempts == [503, 200]

        result = results[0]
        assert final[0][:2] == history
        assert result["trace"][0]["observations"][0]["chunk_id"] == "DOC02-0001"
        assert "`search_knowledge` | `selesai`" in final[4]
        if recovers:
            assert attempts == [503, 200]
            assert result["status"] == "answered"
            assert final[0][-1]["content"] == f"Rekomendasi: {claim} [E1.1]"
            assert "DOC02-0001" in final[3]
            return

        assert attempts == [503, 503]
        assert result["status"] == "review_unavailable"
        assert result["trace"][-1]["http_status"] == 503
        assert not result["answer"] and not result["claims"] and not result["evidence"]
        assert "validated_claims" not in result["trace"][-1]
        assert "`review_unavailable`" in final[4]
        assert final[0][-1]["content"] == (
            "Dokumen ditemukan. Layanan pemeriksaan sitasi sedang tidak tersedia. Coba lagi sebentar."
        )
        assert final[-1] == "Pemeriksaan sitasi gagal."
        assert final[3] == dashboard["source_panel"]([])
        assert final[1][1] == [prior]

        continued = [frame async for frame in reply("Periksa resolver", final[1])][-1]
        assert attempts == [503, 503, 200]
        assert results[-1]["status"] == "answered"
        assert continued[0][:4] == final[0]
        assert continued[1][1][-1]["question"] == "Periksa resolver"
        assert contexts == [[prior], [prior]]

    asyncio.run(exercise())


def test_multi_claims_stream_only_after_validation(dashboard, monkeypatch):
    reply = dashboard["reply"]
    item = {"citation": "E1.1", "tool": "search_knowledge", "text": "DNS resolver", "chunk_id": "dns"}

    async def run(question, *, conversation, on_activity, on_claim):
        on_activity("MCP terhubung.")
        on_claim("Fakta: Periksa resolver. [E1.1]", [item])
        on_claim("Rekomendasi: Uji konektivitas. [E1.1]", [item])
        return {"status": "answered", "answer": "Fakta: Periksa resolver. [E1.1]\nRekomendasi: Uji konektivitas. [E1.1]",
                "seconds": 0.1, "evidence": [item],
                "trace": [{"step": 1, "observations": [item]}]}

    monkeypatch.setitem(reply.__globals__, "run", run)

    async def exercise():
        frames = [frame async for frame in reply("Diagnosis DNS", ([], []))]
        streamed = [frame[0][-1]["content"] for frame in frames[:-1]
                    if isinstance(frame[0], list) and frame[0][-1]["role"] == "assistant"]
        assert len(streamed) > 2
        panel_updates = [frame[3] for frame in frames[:-1]
                         if isinstance(frame[3], str) and "[E1.1]" in frame[3]]
        assert len(panel_updates) == 1
        cancelled = reply("Diagnosis DNS", ([], []))
        async for frame in cancelled:
            if isinstance(frame[0], list) and frame[0][-1]["role"] == "assistant":
                break
        await cancelled.aclose()
        with pytest.raises(StopAsyncIteration):
            await anext(cancelled)
        assert streamed[0].count("[E1.1]") == 0
        assert streamed[-1].count("[E1.1]") == 2
        assert frames[-1][0][-1]["content"].count("[E1.1]") == 2

    asyncio.run(exercise())
