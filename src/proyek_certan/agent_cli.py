"""Run the agent with the persisted M3 index and a separate MCP process."""
import argparse
import asyncio
import json
import os
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from proyek_certan.agent_core import Agent, REFUSAL
from proyek_certan.gemini import GeminiPlanner


async def run(question: str, *, planner=None) -> dict:
    owned = planner is None
    planner = GeminiPlanner() if owned else planner

    def retrieve(query):
        from proyek_certan.knowledge.embeddings import EmbeddingModel
        from proyek_certan.knowledge.final_corpus import load_final_corpus, verify_index
        from proyek_certan.knowledge.retrieval import KnowledgeRetriever
        from proyek_certan.knowledge.vector_store import VectorStore

        corpus = load_final_corpus()
        if not (corpus.database_path / "chroma.sqlite3").is_file():
            raise ValueError("M3 index missing")
        with VectorStore(corpus.database_path, model_name=corpus.manifest["embedding"]["model_name"]) as store:
            verify_index(store, corpus)
            retriever = KnowledgeRetriever(store, EmbeddingModel(cache_folder=corpus.model_cache))
            return retriever.search(query, top_k=5)

    async def search(query):
        return await asyncio.to_thread(retrieve, query)

    child_env = {key: os.environ[key] for key in ("CERTAN_OPERATIONS_DB",) if key in os.environ}
    server = StdioServerParameters(
        command=sys.executable, args=["-m", "proyek_certan.mcp_server"], env=child_env,
    )
    try:
        async with stdio_client(server) as (reader, writer), ClientSession(reader, writer) as session:
            async with asyncio.timeout(10):
                await session.initialize()
            return await Agent(planner, session, search, review=planner.review if owned else None).run(question)
    except Exception:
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

