"""Run the agent with the persisted M3 index and a separate MCP process."""
import argparse
import asyncio
import json
import os
import sys
from functools import lru_cache

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from proyek_certan.agent_core import Agent, MissingKnowledgeIndex, REFUSAL
from proyek_certan.followup import historical_assignment, previous_assignment, reviewed_first_assignment
from proyek_certan.gemini import GeminiPlanner


async def run(question: str, *, planner=None, conversation=(), on_activity=None, on_claim=None) -> dict:
    previous = previous_assignment(conversation)
    historical = historical_assignment(question, previous, on_claim)
    if historical is not None:
        return historical
    # Historical observations are not evidence for a fresh recommendation.
    context = [{key: value for key, value in turn.items() if key != "assignment_context"}
               for turn in conversation]
    if previous:
        context[-1]["previous_first_incident_id"] = previous["incident_id"]
    owned = planner is None
    planner = GeminiPlanner(stream_decisions=on_claim is not None) if owned else planner

    @lru_cache(maxsize=1)
    def verified_corpus():
        from proyek_certan.knowledge.final_corpus import load_final_corpus, verify_index
        from proyek_certan.knowledge.vector_store import VectorStore

        corpus = load_final_corpus()
        if not (corpus.database_path / "chroma.sqlite3").is_file():
            raise MissingKnowledgeIndex("M3 index missing")
        with VectorStore(corpus.database_path, model_name=corpus.manifest["embedding"]["model_name"]) as store:
            verify_index(store, corpus)
        return corpus

    def retrieve(query):
        from proyek_certan.knowledge.embeddings import EmbeddingModel
        from dataclasses import asdict
        from proyek_certan.knowledge.retrieval import KnowledgeRetriever
        from proyek_certan.knowledge.vector_store import VectorStore

        corpus = verified_corpus()
        by_position = {(chunk.metadata["document_id"], chunk.metadata["chunk_index"]): chunk
                       for chunk in corpus.chunks}
        with VectorStore(corpus.database_path, model_name=corpus.manifest["embedding"]["model_name"]) as store:
            retriever = KnowledgeRetriever(store, EmbeddingModel(cache_folder=corpus.model_cache))
            ranked = retriever.search(query, top_k=8)

        # Keep actual evidence IDs separate; adjacency is not a cosine match.
        candidates = {item.chunk_id: asdict(item) for item in ranked[:5]}
        scores = {item.chunk_id: item.similarity for item in ranked}
        for hit in ranked[:3]:
            for offset in (-1, 1):
                index = hit.metadata["chunk_index"] + offset
                chunk = by_position.get((hit.metadata["document_id"], index))
                if chunk and chunk.chunk_id not in candidates:
                    candidates[chunk.chunk_id] = {
                        "chunk_id": chunk.chunk_id,
                        "text": chunk.text,
                        "source": chunk.metadata["source"],
                        "metadata": {**chunk.metadata, "context_neighbor_of": hit.chunk_id},
                        "similarity": scores.get(chunk.chunk_id),
                    }
        return list(candidates.values())
    async def search(query):
        return await asyncio.to_thread(retrieve, query)

    child_env = {key: os.environ[key] for key in ("CERTAN_OPERATIONS_DB",) if key in os.environ}
    server = StdioServerParameters(
        command=sys.executable, args=["-m", "proyek_certan.mcp_server"], env=child_env,
    )
    try:
        for attempt in range(2):
            initialized = False
            try:
                async with stdio_client(server) as (reader, writer), ClientSession(reader, writer) as session:
                    async with asyncio.timeout(10):
                        await session.initialize()
                    initialized = True
                    if on_activity:
                        on_activity("MCP terhubung. Agen sedang memproses permintaan.")
                    agent = Agent(planner, session, search, review=planner.review if owned else None,
                                  stream_claims=getattr(planner, "stream_dns", None) if owned else None)
                    result = await agent.run(question, conversation=context,
                                             on_activity=on_activity, on_claim=on_claim)
                    assignment = reviewed_first_assignment(result)
                    if assignment:
                        result["assignment_context"] = assignment
                    return result
            except Exception:
                # Retry only startup. Never replay a turn that may have emitted claims.
                if initialized or attempt == 1:
                    break
                if on_activity:
                    on_activity("MCP belum terhubung. Mencoba sekali lagi…")
                await asyncio.sleep(0.5)
        return {"status": "mcp_connection_failed", "message": REFUSAL, "evidence": [], "trace": []}
    finally:
        if owned:
            await planner.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("question")
    args = parser.parse_args()
    if not args.question.strip() or len(args.question) > 2000:
        parser.error("Question must be 1–2000 characters")
    try:
        response = asyncio.run(run(args.question))
    except ValueError:
        parser.exit(2, "GEMINI_API_KEY is not configured.\n")
    print(json.dumps(response, ensure_ascii=True, indent=2))
    return 0 if response["status"] in {"answered", "refused"} else 2


if __name__ == "__main__":
    raise SystemExit(main())

