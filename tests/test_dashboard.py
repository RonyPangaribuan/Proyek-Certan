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
        assert [frame[0][-1]["content"] for frame in streamed] == [answer]
        assert "https://example.com/dns" in streamed[0][3]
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
            assert "Panggilan model (planner + reviewer): **3**" in final[4]
            assert "| Planner | Alat | Reviewer |" in final[4]
            search, answer = result["trace"]
            assert f"| {search['decision_seconds']:.2f} dtk | {search['tool_seconds']:.2f} dtk | — |" in final[4]
            assert f"| {answer['decision_seconds']:.2f} dtk | — | {answer['review_seconds']:.2f} dtk |" in final[4]
            return

        assert attempts == [503, 503]
        assert result["status"] == "review_unavailable"
        assert result["trace"][-1]["http_status"] == 503
        assert not result["answer"] and not result["claims"] and not result["evidence"]
        assert "validated_claims" not in result["trace"][-1]
        assert "`review_unavailable`" in final[4]
        assert "Panggilan model (planner + reviewer): **3**" in final[4]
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


@pytest.mark.parametrize("omit_incident", [False, True], ids=["complete", "retry-incomplete"])
def test_historical_first_assignment_uses_reviewed_session_evidence(dashboard, monkeypatch, tmp_path,
                                                                  omit_incident):
    import json

    from proyek_certan import agent_cli
    from proyek_certan.mcp_server import seed

    db = tmp_path / "operations.sqlite3"
    seed(db)
    monkeypatch.setenv("CERTAN_OPERATIONS_DB", str(db))
    calls = []
    tool_calls = []
    reviews = []

    call_tool = agent_cli.ClientSession.call_tool

    async def record_tool(session, name, arguments):
        tool_calls.append((name, arguments))
        return await call_tool(session, name, arguments)

    monkeypatch.setattr(agent_cli.ClientSession, "call_tool", record_tool)

    class Planner:
        requires_claims = True

        def __init__(self, **kwargs):
            pass

        async def __call__(self, payload):
            turn = json.loads(payload)
            calls.append(turn)
            evidence = turn["evidence"]
            refresh = turn["question"].startswith("Hitung ulang")
            if not evidence:
                if refresh:
                    reference = turn["conversation"][-1]
                    assert "assignment_context" not in reference
                    assert reference["previous_first_incident_id"] == "INC011"
                    return json.dumps({"action": "call", "tool": "recommend_assignments",
                                       "arguments": {"incident_ids": ["INC011"]}})
                return '{"action":"plan_ucs_csp"}'

            source = next(item for item in evidence.values() if item["tool"] == "recommend_assignments")
            row = next(row for row in source["data"]["assignments"] if row["incident_id"] == "INC011")
            claims = [{"kind": "recommendation", "evidence": [source["citation"]],
                       "text": f"Rekomendasi INC011 adalah {row['technician_id']} pada {row['slot']}."}]
            if not refresh:
                if omit_incident and len(turn["trace"]) == 2:
                    claims[0]["text"] = (f"Rekomendasi penugasan untuk insiden peringkat pertama "
                                         f"adalah teknisi {row['technician_id']} pada {row['slot']}.")
                elif omit_incident:
                    failure = turn["trace"][-1]
                    assert failure["error"] == "incomplete_first_assignment"
                    assert all(value in failure["correction"] for value in ("INC011", "TECH004", "SLOT_3", "E2.1"))
                claims.insert(0, {"kind": "fact", "text": "INC011 menjadi prioritas pertama.",
                                  "evidence": ["E1.1"]})
            return json.dumps({"action": "answer", "claims": claims})

        async def review(self, payload):
            reviews.append(json.loads(payload)["claims"])
            return '{"supported":true}'

        async def close(self):
            pass

    monkeypatch.setattr(agent_cli, "GeminiPlanner", Planner)
    reply = dashboard["reply"]
    followup = "Siapa teknisi yang direkomendasikan untuk insiden pertama yang tadi diprioritaskan?"

    async def submit(question, state):
        return [frame async for frame in reply(question, state)][-1]

    async def exercise():
        initial = await submit("Prioritaskan dengan UCS lalu rekomendasikan dengan CSP.", ([], []))
        context = initial[1][1][-1]["assignment_context"]
        assert (context["incident_id"], context["technician_id"], context["slot"]) == (
            "INC011", "TECH004", "SLOT_3")
        assert f"**{4 if omit_incident else 3}**" in initial[4]
        assert len(reviews) == 1 and "INC011" in reviews[0][1]["text"]
        assert [name for name, _ in tool_calls] == ["prioritize_incidents", "recommend_assignments"]

        history = await submit(followup, initial[1])
        assert len(calls) == 2 + omit_incident
        assert len(reviews) == 1 and len(tool_calls) == 2
        assert "INC011) adalah TECH004 pada SLOT_3. [G1-E1.1, G1-E2.1]" in history[0][-1]["content"]
        assert "`rujukan sesi`" in history[4] and "**0**" in history[4]
        assert "[G1-E2.1] recommend_assignments" in history[5]

        refreshed = await submit("Hitung ulang rekomendasi terbaru untuk insiden pertama tadi.", history[1])
        assert len(calls) == 4 + omit_incident
        assert tool_calls[-1] == ("recommend_assignments", {"incident_ids": ["INC011"]})
        assert len(tool_calls) == 3 and len(reviews) == 2
        assert "`recommend_assignments` | `selesai` | E1.1" in refreshed[4]
        assert "INC011 adalah TECH001 pada SLOT_1. [E1.1]" in refreshed[0][-1]["content"]
        assert "[G1-" not in refreshed[0][-1]["content"]
        assert calls[-1]["evidence"]["E1.1"]["data"]["assignments"]

        for empty in (dashboard["clear"]()[1], ([], [])):
            reset = await submit(followup, empty)
            assert reset[1][1] == []
            assert "Belum ada rekomendasi" in reset[0][-1]["content"]
            assert "G1-E2.1" not in reset[5]
        assert len(calls) == 4 + omit_incident
        assert len(tool_calls) == 3 and len(reviews) == 2

    asyncio.run(exercise())


@pytest.mark.parametrize("outcome", ["answered", "invalid_citation", "review_unavailable", "cancelled"])
def test_dns_stream_releases_a_cited_claim_while_model_is_still_running(dashboard, monkeypatch, outcome):
    import json
    from types import SimpleNamespace

    import httpx
    from proyek_certan.agent_core import Agent
    from proyek_certan.gemini import GeminiPlanner

    reply = dashboard["reply"]
    question = "Bagaimana cara mendiagnosis masalah DNS pada klien Windows?"

    async def exercise():
        release_second, stream_closed = asyncio.Event(), asyncio.Event()
        first_review_started, second_prefix_read = asyncio.Event(), asyncio.Event()
        reviewed, results = [], []

        async def stream(**request):
            async def chunks():
                first = json.dumps({"kind": "fact", "text": "Periksa konfigurasi IP.", "evidence": ["E1.1"]})
                second = json.dumps({"kind": "recommendation", "text": "Uji konektivitas.",
                                     "evidence": ["E9.1" if outcome == "invalid_citation" and not results else "E1.2"]})
                try:
                    yield SimpleNamespace(text="[" + first[:-2])
                    yield SimpleNamespace(text=first[-2:] + ",")
                    await first_review_started.wait()
                    yield SimpleNamespace(text=second[:-2])
                    second_prefix_read.set()
                    await release_second.wait()
                    yield SimpleNamespace(text=second[-2:] + "]")
                finally:
                    stream_closed.set()
            return chunks()

        async def decide(payload):
            return '{"action":"call","tool":"search_knowledge","arguments":{"query":"Windows DNS"}}'

        async def retrieve(query):
            return [{"chunk_id": "DOC02-0001", "text": "Periksa konfigurasi IP.",
                     "source": "DNS guide", "similarity": 0.95,
                     "metadata": {"title": "DNS troubleshooting", "section": "Client-side issues",
                                  "source_url": "https://example.test/dns", "chunk_index": 1}},
                    {"chunk_id": "DOC02-0002", "text": "Uji konektivitas."}]

        async def list_tools():
            return SimpleNamespace(tools=[])

        async def review(payload):
            request = json.loads(payload)
            citations = request["claims"][0]["evidence"]
            reviewed.append(citations)
            if citations == ["E1.1"]:
                assert request["selected"] == [{
                    "citation": "E1.1", "text": "Periksa konfigurasi IP.", "source": "DNS guide",
                    "title": "DNS troubleshooting", "section": "Client-side issues",
                    "source_url": "https://example.test/dns",
                }]
                first_review_started.set()
                await second_prefix_read.wait()
            if outcome == "review_unavailable" and len(reviewed) == 2:
                response = httpx.Response(503)
                raise httpx.HTTPStatusError("provider unavailable", request=httpx.Request("POST", "https://example.test"),
                                            response=response)
            return '{"supported":true}'

        planner = GeminiPlanner.__new__(GeminiPlanner)
        planner.client = SimpleNamespace(models=SimpleNamespace(generate_content_stream=stream))

        async def run(question, **kwargs):
            result = await Agent(decide, SimpleNamespace(list_tools=list_tools), retrieve, review=review,
                                 stream_claims=planner.stream_dns).run(question, **kwargs)
            results.append(result)
            return result

        monkeypatch.setitem(reply.__globals__, "run", run)
        async with asyncio.timeout(5):
            frames = reply(question, ([], []))
            async for first_frame in frames:
                if isinstance(first_frame[0], list) and first_frame[0][-1]["role"] == "assistant":
                    break
            assert reviewed == [["E1.1"]]
            assert not stream_closed.is_set()
            assert first_frame[0][-1]["content"] == "Fakta: Periksa konfigurasi IP. [E1.1]"
            assert "DOC02-0001" in first_frame[3] and "DOC02-0002" not in first_frame[3]
            assert "https://example.test/dns" in first_frame[3]
            assert first_frame[1] == gr.skip()
            if outcome == "cancelled":
                await frames.aclose()
                assert stream_closed.is_set() and not results
                return

            release_second.set()
            remaining = [frame async for frame in frames]
            final = remaining[-1]
            stage = results[0]["trace"][-1]
            assert (stage["first_generated_claim_seconds"] <= stage["first_review_finished_seconds"]
                    <= stage["first_claim_seconds"] <= stage["last_generated_claim_seconds"]
                    <= stage["generation_seconds"])
            assert "Klaim pertama lengkap:" in final[4] and "Review pertama selesai:" in final[4]
            if outcome == "answered":
                assert results[0]["status"] == "answered" and results[0]["model_calls"] == 4
                second_frame = next(frame for frame in remaining[:-1] if isinstance(frame[0], list))
                assert "Uji konektivitas. [E1.2]" in second_frame[0][-1]["content"]
                assert "DOC02-0001" in second_frame[3] and "DOC02-0002" in second_frame[3]
                assert final[1][1][0]["question"] == question
                return

            assert all("Uji konektivitas." not in frame[0][-1]["content"]
                       for frame in remaining if isinstance(frame[0], list))
            assert final[1][1] == []
            assert "DOC02-0002" not in final[3]
            assert final[0][-1]["content"].startswith(first_frame[0][-1]["content"])
            assert "Bagian berikutnya tidak ditampilkan." in final[0][-1]["content"]
            if outcome == "invalid_citation":
                assert stage["error"] == "invalid_citation"
                assert reviewed == [["E1.1"]]
            else:
                assert results[0]["status"] == outcome and stage["http_status"] == 503
                assert "Layanan pemeriksaan sitasi sedang tidak tersedia" in final[0][-1]["content"]

            continued = [frame async for frame in reply(question, final[1])][-1]
            assert results[-1]["status"] == "answered"
            assert "Uji konektivitas. [E1.2]" in continued[0][-1]["content"]

    asyncio.run(exercise())
