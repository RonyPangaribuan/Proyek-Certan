"""Bounded evidence-selection loop. Model output never becomes factual prose."""
import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import asdict
import json
from time import perf_counter

from jsonschema import Draft202012Validator
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from typing import Literal

REFUSAL = "Tidak dapat menjawab dengan bukti yang tersedia."
RAG = "search_knowledge"
RAG_SCHEMA = {
    "type": "object", "required": ["query"], "additionalProperties": False,
    "properties": {"query": {"type": "string", "minLength": 1, "maxLength": 1000}},
}


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    action: Literal["call", "answer", "refuse"]
    tool: str = ""
    arguments: dict = Field(default_factory=dict)
    evidence: list[str] = Field(default_factory=list, max_length=8)


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    supported: bool


class Agent:
    """Discover tools, process observations and render only selected evidence."""

    def __init__(self, decide: Callable[[str], Awaitable[str]], session,
                 retrieve: Callable[[str], Awaitable[list]], *, review=None, max_steps=8, timeout=120):
        self.decide = decide
        self.session = session
        self.retrieve = retrieve
        self.review = review
        self.max_steps = max_steps
        self.timeout = timeout

    async def run(self, question: str) -> dict:
        trace, evidence, seen = [], {}, set()
        started = perf_counter()
        status = "iteration_limit"
        selected = []
        try:
            async with asyncio.timeout(self.timeout):
                status, selected = await self._loop(question, trace, evidence, seen)
        except TimeoutError:
            status = "timeout"
        except Exception:
            status = "service_unavailable"
        return {"status": status, "message": REFUSAL if status != "answered" else
                "Bukti terpilih. Data operasional sintetis; penugasan hanyalah rekomendasi.",
                "evidence": selected, "trace": trace,
                "seconds": round(perf_counter() - started, 4)}

    async def _loop(self, question, trace, evidence, seen):
        discovered = (await self.session.list_tools()).tools
        catalog = {tool.name: {"description": tool.description, "schema": tool.inputSchema}
                   for tool in discovered if tool.annotations and tool.annotations.readOnlyHint
                   and tool.annotations.destructiveHint is False}
        catalog[RAG] = {"description": "Search external network knowledge documents", "schema": RAG_SCHEMA}
        for step in range(1, self.max_steps + 1):
            payload = {"question": question, "tools": catalog, "trace": trace, "evidence": evidence}
            try:
                decision = Decision.model_validate_json(await self.decide(json.dumps(payload)))
            except ValidationError:
                trace.append({"step": step, "error": "invalid_decision", "correction": "Return valid decision JSON"})
                continue
            except Exception as error:
                trace.append({"step": step, "error": "planner_unavailable",
                              "http_status": getattr(error, "code", None)})
                return "planner_unavailable", []
            event = {"step": step, "action": decision.action}
            trace.append(event)
            if decision.action == "refuse":
                return "refused", []
            if decision.action == "answer":
                event["citations"] = decision.evidence
                if decision.evidence and all(key in evidence for key in decision.evidence):
                    selected = [evidence[key] for key in dict.fromkeys(decision.evidence)]
                    if self.review is not None:
                        payload = json.dumps({"question": question, "selected": selected})
                        try:
                            supported = Review.model_validate_json(await self.review(payload)).supported
                        except ValidationError:
                            supported = False
                        except Exception:
                            event["error"] = "review_unavailable"
                            return "planner_unavailable", []
                        if not supported:
                            event.update(error="insufficient_support",
                                         correction="Find directly relevant evidence or refuse")
                            continue
                    return "answered", selected
                event.update(error="invalid_citation", correction="Select existing evidence or refuse",
                             allowed_citations=list(evidence))
                continue
            name, args = decision.tool, decision.arguments
            event.update(tool=name, arguments=args)
            schema = catalog.get(name, {}).get("schema")
            if schema is None or not Draft202012Validator(dict(schema, additionalProperties=False)).is_valid(args):
                event.update(error="invalid_arguments", correction="Use discovered tool and its schema")
                continue
            signature = json.dumps([name, args], sort_keys=True)
            if signature in seen:
                event.update(error="duplicate_call", correction="Use previous observation or change arguments")
                continue
            seen.add(signature)
            try:
                async with asyncio.timeout(40 if name == RAG else 15):
                    items, error = await self._observe(name, args)
            except TimeoutError:
                items, error = [], "tool_timeout"
            except Exception:
                items, error = [], "tool_unavailable"
            if error:
                event.update(error=error, correction="Try a different query/tool or refuse")
            event["observations"] = []
            for index, item in enumerate(items, start=1):
                key = f"E{step}.{index}"
                evidence[key] = {"citation": key, "tool": name, **item}
                event["observations"].append(evidence[key])
        return "iteration_limit", []

    async def _observe(self, name, args):
        if name == RAG:
            candidates = await self.retrieve(args["query"])
            return [asdict(item) for item in candidates], None if candidates else "no_candidates"
        response = await self.session.call_tool(name, args)
        data = response.structuredContent
        if response.isError or not isinstance(data, dict):
            return [], "mcp_error"
        if data.get("ok") is not True:
            return [], data.get("error") or "operation_failed"
        return [data], None

