"""Dashboard Gradio untuk pendukung keputusan insiden jaringan kampus."""

import asyncio
from contextlib import suppress
from html import escape
import json
from urllib.parse import urlsplit

import gradio as gr

from proyek_certan.agent_cli import run
from proyek_certan.agent_core import RAG, REFUSAL
from proyek_certan.followup import previous_assignment


EMPTY_SOURCES = "<p>Rujukan akan muncul setelah agen menyelesaikan giliran.</p>"
EMPTY_TRACE = "Aktivitas agen akan muncul di sini."
INITIAL_STATUS = "Siap menerima pertanyaan."
EXAMPLES = [
    "Prioritaskan insiden dengan UCS, lalu rekomendasikan teknisi dan slot dengan CSP.",
    "Bagaimana cara mendiagnosis masalah DNS pada klien Windows?",
]
MAX_QUESTION_LENGTH = 2000
CONTEXT_TURNS = 4
DASHBOARD_CSS = """
body { --certan-heading: #222642; --certan-muted: #697087; --certan-shell: #faf9ff;
       --certan-surface: #fff; --certan-answer: #f2efff; --certan-border: #e5e2f1;
       --certan-status: #f1efff; --certan-accent: #6559d9; --certan-dots: #e8e4f8; }
body.dark { --certan-heading: #f0efff; --certan-muted: #b8b6d0;
            --certan-shell: #171828; --certan-surface: #22243a;
            --certan-answer: #302d50; --certan-border: #41415f;
            --certan-status: #302d50; --certan-accent: #aca2ff;
            --certan-dots: #292b42; }
#dashboard-shell { max-width: 1500px; margin: auto; padding: 10px; }
#app-frame { border: 1px solid var(--certan-border); border-radius: 18px;
             background: var(--certan-surface); overflow: hidden; gap: 0; }
#sidebar { background: var(--certan-surface); border-right: 1px solid var(--certan-border);
           padding: 18px 14px; min-width: 0; gap: 16px; }
#sidebar-brand h2 { margin: 0; font-size: 1.2rem; color: var(--certan-heading); }
#sidebar-brand h2::before { content: '✦'; color: var(--certan-accent); margin-right: 8px; }
#sidebar-label { color: var(--certan-muted); font-size: .82rem; }
#sidebar-note { color: var(--certan-muted); font-size: .86rem; line-height: 1.5; }
#workspace { min-width: 0; gap: 0; }
#workspace-header { padding: 18px 24px 8px; border-bottom: 1px solid var(--certan-border);
                    background: var(--certan-surface); align-items: center; }
#dashboard-heading { margin-bottom: 0; }
#dashboard-heading h1 { color: var(--certan-heading); margin-bottom: 4px; }
#dashboard-heading p { color: var(--certan-muted); }
#operator-layout { background-color: var(--certan-shell);
                   background-image: radial-gradient(var(--certan-dots) 1px, transparent 1px);
                   background-size: 20px 20px; padding: 24px; gap: 22px; align-items: stretch; }
#conversation, #references { min-width: 0; }
#conversation { border: 1px solid var(--certan-border); border-radius: 14px;
                background: var(--certan-surface); box-shadow: 0 12px 32px #30266510; }
#conversation .message.bot { background: var(--certan-answer); }
#question-box { background: var(--certan-surface); border: 1px solid var(--certan-border);
                border-radius: 14px; box-shadow: 0 12px 32px #30266510; }
#agent-status { border-left: 3px solid var(--certan-accent); background: var(--certan-status);
                border-radius: 8px; padding: 10px 14px; margin: 2px 0; }
#actions { align-items: center; justify-content: flex-end; }
#actions button.primary, #new-chat { background: var(--certan-accent); border-color: var(--certan-accent); }
#references { gap: 12px; }
#references .panel { background: var(--certan-surface); border: 1px solid var(--certan-border);
                      border-radius: 14px; padding: 10px 14px; box-shadow: 0 12px 32px #30266510; }
#references .panel h3 { margin: 0 0 8px; color: var(--certan-heading); }
#references pre { white-space: pre-wrap; overflow-wrap: anywhere; }
#references section { padding: 8px 0; border-bottom: 1px solid var(--border-color-primary); }
#references details { overflow-wrap: anywhere; }
@media (max-width: 980px) {
    #app-frame { flex-direction: column; }
    #sidebar { border-right: 0; border-bottom: 1px solid var(--certan-border); }
    #sidebar, #workspace { width: 100% !important; max-width: none !important; }
    #sidebar-note { display: none; }
}
@media (max-width: 700px) {
    #dashboard-shell { padding: 0; }
    #workspace-header { padding: 14px; }
    #operator-layout { flex-direction: column; padding: 12px; }
    #operator-layout > div { min-width: 0 !important; width: 100%; }
    #conversation { max-height: 40dvh; }
    #actions button { min-width: 0 !important; }
}
"""
STATUS_MESSAGES = {
    "refused": REFUSAL,
    "timeout": "Agen melewati batas waktu. Coba lagi dengan pertanyaan yang lebih spesifik.",
    "mcp_connection_failed": "MCP tidak dapat terhubung. Periksa konfigurasi dan jalankan kembali aplikasi.",
    "planner_unavailable": "Gemini tidak dapat diakses. Periksa koneksi, kuota, dan konfigurasi API.",
    "review_unavailable": "Layanan pemeriksaan sitasi sedang tidak tersedia. Coba lagi sebentar.",
    "iteration_limit": "Agen mencapai batas langkah sebelum menemukan bukti yang cukup.",
    "service_unavailable": "Layanan agen mengalami gangguan. Coba lagi.",
    "missing_key": "Atur GEMINI_API_KEY sebelum menjalankan aplikasi.",
}


def source_panel(items):
    cards = []
    for item in items:
        if item.get("tool") != RAG:
            continue

        metadata = item.get("metadata") or {}
        title = metadata.get("title") or item.get("source") or "Dokumen"
        url = metadata.get("source_url") or ""
        try:
            usable_url = urlsplit(url)
        except ValueError:
            usable_url = None
        link = ""
        if usable_url and usable_url.scheme in {"http", "https"} and usable_url.hostname:
            link = (
                f'<p><a href="{escape(url, quote=True)}" target="_blank" '
                'rel="noopener noreferrer">Buka dokumen sumber</a></p>'
            )
        citation = escape(item["citation"])
        excerpt = escape(item.get("text") or "")
        chunk = escape(item.get("chunk_id") or "")
        cards.append(
            f"<details><summary>[{citation}] {escape(title)}</summary>"
            f"<p><code>{chunk}</code></p><blockquote>{excerpt}</blockquote>{link}</details>"
        )
    return "".join(cards) or "<p>Tidak ada kutipan dokumen pada giliran ini.</p>"


def operation_panel(items):
    cards = []
    for item in items:
        if item.get("tool") == RAG:
            continue
        citation = escape(item["citation"])
        tool = escape(item["tool"])
        data = escape(json.dumps(item.get("data"), indent=2, ensure_ascii=False))
        payload = item.get("data")
        summary = ""
        if item["tool"] == "prioritize_incidents" and isinstance(payload, dict):
            order = " → ".join(map(str, payload.get("incident_ids", [])))
            summary = f"<p>Urutan UCS: {escape(order)}</p>"
        if item["tool"] == "recommend_assignments" and isinstance(payload, dict):
            rows = "".join(
                "<tr>" + "".join(f"<td>{escape(str(row.get(key, '—')))}</td>"
                                  for key in ("incident_id", "technician_id", "slot")) + "</tr>"
                for row in payload.get("assignments", [])
            )
            summary = (f"<p>Status CSP: {escape(str(payload.get('status', '—')))}</p>"
                       "<table><thead><tr><th>Insiden</th><th>Teknisi</th><th>Slot</th></tr></thead>"
                       f"<tbody>{rows}</tbody></table>")
        cards.append(f"<section><strong>[{citation}] {tool}</strong>{summary}"
                     f"<details><summary>Lihat data FastMCP</summary><pre>{data}</pre></details></section>")
    return "".join(cards) or "<p>Tidak ada bukti operasional yang dirujuk.</p>"


def activity_summary(events, evidence, *, model_calls=None):
    cited = {item["citation"] for item in evidence}
    summary = [f"Panggilan model (planner + reviewer): **{model_calls}**", ""] if model_calls is not None else []
    rows = []
    for event in events:
        step = event["step"]
        target = event.get("tool") or event.get("action") or "validasi"
        result = event.get("error") or "selesai"
        observations = event.get("observations", [])
        citations = ", ".join(
            item["citation"] for item in observations if item["citation"] in cited
        )
        durations = [event.get(key) for key in ("decision_seconds", "tool_seconds", "review_seconds")]
        elapsed = " | ".join(f"{duration:.2f} dtk" if duration is not None else "—" for duration in durations)
        rows.append(f"| {step} | `{target}` | `{result}` | {citations or '—'} | {elapsed} |")
    if not rows:
        return "\n".join([*summary, "Tidak ada aktivitas agen yang tercatat."])
    for event in events:
        if event.get("action") == "stream_dns":
            metrics = []
            for key, label in (("first_claim_seconds", "Klaim pertama disetujui"),
                               ("last_generated_claim_seconds", "Klaim terakhir diterima"),
                               ("generation_seconds", "Stream model selesai")):
                if key in event:
                    metrics.append(f"{label}: {event[key]:.3f} dtk")
            metrics.append(f"Panggilan reviewer DNS: {event.get('review_calls', 0)}")
            summary.extend([" · ".join(metrics), ""])
    return "\n".join([
        *summary,
        "| Langkah | Aksi | Status | Bukti dirujuk | Planner | Alat | Reviewer |",
        "| --- | --- | --- | --- | --- | --- | --- |",
        *rows,
    ])


async def reply(question, session):
    messages, conversation = session
    question = question.strip()
    if not question or len(question) > MAX_QUESTION_LENGTH:
        yield (
            gr.skip(), gr.skip(), gr.skip(), gr.skip(), gr.skip(), gr.skip(),
            "Masukkan pertanyaan sepanjang 1–2000 karakter.",
        )
        return

    turn = [*messages, {"role": "user", "content": question}]
    status = "Menyiapkan giliran…"
    yield turn, gr.skip(), "", EMPTY_SOURCES, EMPTY_TRACE, "", status

    updates = asyncio.Queue()
    streamed_claims = []
    streamed_evidence = {}

    def publish_activity(message):
        updates.put_nowait(("activity", message))

    def publish_claim(line, evidence):
        updates.put_nowait(("claim", (line, evidence)))

    task = asyncio.create_task(
        run(question, conversation=conversation, on_activity=publish_activity,
            on_claim=publish_claim)
    )
    task.add_done_callback(lambda _: updates.put_nowait(("done", None)))
    try:
        while True:
            kind, update = await updates.get()
            if kind == "done":
                break
            if kind == "claim":
                line, evidence = update
                streamed_claims.append(line)
                streamed_evidence.update((item["citation"], item) for item in evidence)
                cited = list(streamed_evidence.values())
                yield ([*turn, {"role": "assistant", "content": "\n".join(streamed_claims)}],
                       gr.skip(), gr.skip(), source_panel(cited), gr.skip(),
                       operation_panel(cited), "Menampilkan klaim tervalidasi…")
            else:
                status = update
                yield gr.skip(), gr.skip(), gr.skip(), gr.skip(), gr.skip(), gr.skip(), status
        try:
            response = await task
        except ValueError:
            response = {"status": "missing_key"}
        except Exception:
            response = {"status": "service_unavailable"}
    finally:
        if not task.done():
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

    outcome = response["status"]
    evidence = response.get("evidence", [])
    sources = source_panel(evidence)
    events = response.get("trace", [])
    trace = activity_summary(events, evidence, model_calls=response.get("model_calls"))
    operations = operation_panel(evidence)
    if outcome == "mcp_connection_failed":
        status = "MCP gagal terhubung."
    elif outcome == "missing_key":
        status = "Konfigurasi Gemini belum tersedia."
    elif outcome == "review_unavailable":
        status = "Pemeriksaan sitasi gagal."
    elif outcome == "answered":
        origin = "Rujukan sesi" if response.get("historical") else "MCP terhubung"
        status = f"{origin} · selesai dalam {response['seconds']:.1f} dtk."
    else:
        status = "Tidak ada bukti yang cukup." if outcome == "refused" else "Permintaan gagal."

    answer = response.get("answer", "")
    failure = STATUS_MESSAGES.get(outcome, REFUSAL)
    if (outcome == "review_unavailable" and events and events[-1].get("http_status") == 503
            and any(event.get("tool") == RAG and event.get("observations")
                    for event in events)):
        failure = f"Dokumen ditemukan. {failure}"
    if outcome != "answered":
        if answer and events and events[-1].get("action") == "stream_dns":
            answer = f"{answer}\n\nBagian berikutnya tidak ditampilkan. {failure}"
        else:
            answer = answer or failure
    if outcome in {"refused", "iteration_limit"}:
        errors = {event.get("error") for event in events}
        hints = {
            "index_missing": "Indeks ChromaDB belum tersedia. Jalankan penyiapan indeks di README.",
            "database_unavailable": "Data operasional tidak tersedia. Siapkan ulang data sintetis.",
            "tool_timeout": "Alat tidak merespons tepat waktu. Coba lagi.",
            "tool_unavailable": "Alat pencarian tidak tersedia. Periksa indeks dan konfigurasi.",
            "mcp_error": "Alat FastMCP gagal. Periksa layanan dan coba lagi.",
        }
        details = [hint for code, hint in hints.items() if code in errors]
        answer = "\n".join([answer, *details])
        if details:
            status = "Pengambilan bukti terganggu."
    if outcome == "answered" and response.get("answer"):
        record = {"question": question, "answer": answer[:3000]}
        assignment = response.get("assignment_context")
        if assignment:
            number = sum(message["role"] == "user" for message in turn)
            record["assignment_context"] = {**assignment, "turn": number}
        elif previous := previous_assignment(conversation):
            record["assignment_context"] = previous
        conversation = [*conversation, record][-CONTEXT_TURNS:]

    updated = [*turn, {"role": "assistant", "content": answer}]
    yield updated, (updated, conversation), gr.skip(), sources, trace, operations, status


def clear():
    return [], ([], []), "", EMPTY_SOURCES, EMPTY_TRACE, "", INITIAL_STATUS


def cancelled(session):
    messages, _ = session
    return messages, gr.skip(), gr.skip(), EMPTY_SOURCES, EMPTY_TRACE, "", "Permintaan dibatalkan."


def evidence_visibility(selection):
    return gr.update(visible=selection != "FastMCP"), gr.update(visible=selection != "Dokumen")


def build_app():
    with gr.Blocks(title="CERTAN · Insiden jaringan kampus") as app:
        with gr.Column(elem_id="dashboard-shell"):
            session = gr.State(([], []))
            with gr.Row(elem_id="app-frame"):
                with gr.Column(scale=1, min_width=205, elem_id="sidebar"):
                    gr.Markdown("## CERTAN", elem_id="sidebar-brand")
                    reset = gr.Button("＋ Percakapan baru", elem_id="new-chat")
                    gr.Markdown("**PANDUAN CEPAT**", elem_id="sidebar-label")
                    gr.Markdown("Prioritaskan insiden dengan UCS, periksa rekomendasi CSP, "
                                "atau telusuri SOP jaringan. Semua data operasional adalah sintetis.",
                                elem_id="sidebar-note")
                with gr.Column(scale=5, min_width=0, elem_id="workspace"):
                    with gr.Row(elem_id="workspace-header"):
                        gr.Markdown(
                            "# Copilot Insiden Jaringan\n"
                            "Pendukung keputusan jaringan kampus · keputusan akhir tetap di tangan operator.",
                            elem_id="dashboard-heading",
                        )
                        theme_mode = gr.Radio(["Sistem", "Terang", "Gelap"], value="Sistem",
                                              label="Tema", interactive=True, min_width=190)
                    with gr.Row(elem_id="operator-layout"):
                        with gr.Column(scale=3, min_width=300):
                            chat = gr.Chatbot(label="Percakapan", height=430, render_markdown=False,
                                              buttons=["copy", "copy_all"],
                                              elem_id="conversation")
                            question = gr.Textbox(
                                label="Pertanyaan operator",
                                placeholder="Tanyakan SOP, prioritaskan insiden, atau periksa rekomendasi penugasan…",
                                lines=2, max_lines=4, elem_id="question-box",
                            )
                            status = gr.Markdown(INITIAL_STATUS, label="Status", elem_id="agent-status")
                            with gr.Row(elem_id="actions"):
                                send = gr.Button("Kirim", variant="primary")
                                stop = gr.Button("Batalkan")
                            gr.Examples(EXAMPLES, inputs=question, label="Contoh pertanyaan")
                        with gr.Column(scale=2, min_width=280, elem_id="references"):
                            evidence_filter = gr.Dropdown(
                                ["Semua", "Dokumen", "FastMCP"], value="Semua",
                                label="Filter jenis bukti", interactive=True,
                            )
                            with gr.Group(elem_classes="panel"):
                                with gr.Accordion("Jejak aktivitas agen", open=True):
                                    trace = gr.Markdown(EMPTY_TRACE)
                            with gr.Group(elem_classes="panel"):
                                with gr.Accordion("Sumber rujukan", open=True):
                                    with gr.Group() as document_group:
                                        gr.Markdown("### Dokumen")
                                        sources = gr.HTML(EMPTY_SOURCES)
                                    with gr.Group() as operation_group:
                                        gr.Markdown("### Bukti operasional FastMCP")
                                        operations = gr.HTML()

            evidence_filter.change(evidence_visibility, inputs=evidence_filter,
                                   outputs=[document_group, operation_group], queue=False)
            theme_mode.change(
                fn=None, inputs=theme_mode, outputs=None, queue=False,
                js="(mode) => { document.body.classList.toggle('dark', mode === 'Gelap' || "
                   "(mode === 'Sistem' && matchMedia('(prefers-color-scheme: dark)').matches)); }",
            )

        outputs = [chat, session, question, sources, trace, operations, status]
        request = gr.on(
            triggers=[question.submit, send.click], fn=reply, inputs=[question, session],
            outputs=outputs, trigger_mode="once", concurrency_limit=1, stream_every=0,
        )
        stop.click(cancelled, inputs=session, outputs=outputs, cancels=[request], queue=False)
        reset.click(clear, outputs=outputs, cancels=[request], queue=False)
        chat.clear(clear, outputs=outputs, cancels=[request], queue=False)
    return app


def prepare_search():
    """Warm the cached embedding model before accepting dashboard requests."""
    from proyek_certan.knowledge.embeddings import EmbeddingModel
    from proyek_certan.knowledge.final_corpus import load_final_corpus

    try:
        corpus = load_final_corpus()
        if not (corpus.database_path / "chroma.sqlite3").is_file():
            print("Indeks ChromaDB belum tersedia; pencarian dokumen belum siap.")
            return
        EmbeddingModel(
            model_name=corpus.manifest["embedding"]["model_name"],
            cache_folder=corpus.model_cache,
        ).dimension
    except (OSError, RuntimeError, ValueError) as error:
        print(f"Model embedding belum siap: {type(error).__name__}")
    else:
        print("Model embedding siap untuk pencarian dokumen.")


if __name__ == "__main__":
    prepare_search()
    build_app().queue().launch(server_name="127.0.0.1", share=False, css=DASHBOARD_CSS)
