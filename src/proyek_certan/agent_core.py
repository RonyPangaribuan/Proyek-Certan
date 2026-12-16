"""Bounded ReAct loop with citation-checked, evidence-based synthesis."""
import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import asdict
import json
import logging
import re
from time import perf_counter

from jsonschema import Draft202012Validator
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from typing import Literal

REFUSAL = "Tidak dapat menjawab dengan bukti yang tersedia."
RAG = "search_knowledge"
logger = logging.getLogger(__name__)


def _record_model_failure(event: dict, failure: str, error: Exception, started: float) -> None:
    status = getattr(error, "code", None)
    if not isinstance(status, int) or not 100 <= status <= 599:
        status = getattr(getattr(error, "response", None), "status_code", None)
    if not isinstance(status, int) or not 100 <= status <= 599:
        status = None
    duration = round(perf_counter() - started, 4)
    event.update(error=failure, exception_type=type(error).__name__,
                 http_status=status, failure_seconds=duration)
    logger.warning("%s step=%d exception_type=%s http_status=%s duration_seconds=%.4f",
                   failure, event["step"], event["exception_type"], status, duration)


class MissingKnowledgeIndex(ValueError):
    """The persisted document index has not been prepared."""


RAG_SCHEMA = {
    "type": "object", "required": ["query"], "additionalProperties": False,
    "properties": {"query": {"type": "string", "minLength": 1, "maxLength": 1000}},
}


class Claim(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    kind: Literal["fact", "recommendation", "limitation"]
    text: str = Field(min_length=1, max_length=2400)
    evidence: list[str] = Field(min_length=1, max_length=8)


def valid_claims(claims: list[Claim], evidence: dict) -> bool:
    """Require real citations and literal support for IDs and numerical values."""
    for claim in claims:
        if any(key not in evidence for key in claim.evidence):
            return False
        if client_server_mismatch(claim, evidence):
            return False
        if (any(evidence[key].get("tool") == "recommend_assignments"
                for key in claim.evidence)
                and re.search(r"\b(?:ditugaskan|menugaskan|ditetapkan|dialokasikan|"
                              r"dijadwalkan|penanggung jawab)\b",
                              claim.text, re.I)):
            # CSP proposes a schedule; it never commits an assignment.
            return False
        source = json.dumps([
            evidence[key].get("data", evidence[key].get("text", ""))
            for key in claim.evidence
        ], ensure_ascii=False)
        literals = r"\b(?:INC[0-9]+|TECH[0-9]+|SLOT_[0-9]+|[0-9]+(?:[.,][0-9]+)?)\b"
        allowed = {value.replace(",", ".") for value in re.findall(literals, source, re.I)}
        if any(value.replace(",", ".") not in allowed
               for value in re.findall(literals, claim.text, re.I)):
            return False
    return True


def client_server_mismatch(claim: Claim, evidence: dict) -> bool:
    if not re.search(r"\b(?:klien|client)\b", claim.text, re.I):
        return False
    for key in claim.evidence:
        item = evidence.get(key, {})
        source_text = item.get("text", "")
        if (item.get("tool") == RAG and
                re.search(r"\b(?:DHCP server|server DHCP)\b", source_text, re.I) and
                not re.search(r"\b(?:klien|client)\b", source_text, re.I)):
            return True
    return False


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    action: Literal["call", "answer", "refuse"]
    tool: str = ""
    arguments: dict = Field(default_factory=dict)
    evidence: list[str] = Field(default_factory=list, max_length=8)
    claims: list[Claim] = Field(default_factory=list, max_length=16)


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    supported: bool
    correction: str = Field(default="", max_length=400)


class Agent:
    """Discover tools, process observations and render only selected evidence."""

    def __init__(self, decide: Callable[[str], Awaitable[str]], session,
                 retrieve: Callable[[str], Awaitable[list]], *, review=None, max_steps=8, timeout=180):
        self.decide = decide
        self.session = session
        self.retrieve = retrieve
        self.review = review
        self.max_steps = max_steps
        self.timeout = timeout

    async def run(self, question: str, *, conversation=(), on_activity=None, on_claim=None) -> dict:
        trace, evidence, seen = [], {}, {}
        calls = [0]
        started = perf_counter()
        status = "iteration_limit"
        selected = []
        try:
            async with asyncio.timeout(self.timeout):
                status, selected = await self._loop(
                    question, trace, evidence, seen, calls, conversation, on_activity
                )
        except TimeoutError:
            status = "timeout"
        except Exception:
            status = "service_unavailable"
        claims = trace[-1].get("validated_claims", []) if status == "answered" else []
        labels = {"fact": "Fakta", "recommendation": "Rekomendasi", "limitation": "Keterbatasan"}
        lines = []
        for claim in claims:
            line = f"{labels[claim['kind']]}: {claim['text']} [{', '.join(claim['evidence'])}]"
            lines.append(line)
            if on_claim:
                on_claim(line, selected)
        answer = "\n".join(lines)
        return {"status": status, "answer": answer, "claims": claims,
                "model_calls": calls[0], "message": REFUSAL if status != "answered" else
                "Bukti terpilih. Data operasional sintetis; penugasan hanyalah rekomendasi.",
                "evidence": selected, "trace": trace,
                "seconds": round(perf_counter() - started, 4)}

    async def _loop(self, question, trace, evidence, seen, calls, conversation, on_activity):
        if on_activity:
            on_activity("Memeriksa alat yang tersedia…")
        discovered = (await self.session.list_tools()).tools
        catalog = {tool.name: {"description": tool.description, "schema": tool.inputSchema}
                   for tool in discovered if tool.annotations and tool.annotations.readOnlyHint
                   and tool.annotations.destructiveHint is False}
        catalog[RAG] = {"description": "Search external network knowledge documents", "schema": RAG_SCHEMA}
        for step in range(1, self.max_steps + 1):
            started = perf_counter()
            context = dict(list(evidence.items())[-24:])
            history = [{k: v for k, v in event.items() if k != "observations"} for event in trace]
            payload = {"question": question, "tools": catalog, "trace": history, "evidence": context}
            if conversation:
                payload["conversation"] = conversation
            calls[0] += 1
            if on_activity:
                on_activity(f"Langkah {step}: Gemini menyiapkan keputusan…")
            try:
                decision = Decision.model_validate_json(await self.decide(json.dumps(payload)))
            except ValidationError:
                trace.append({"step": step, "error": "invalid_decision", "correction": "Return valid decision JSON"})
                continue
            except Exception as error:
                failure = {"step": step}
                _record_model_failure(failure, "planner_unavailable", error, started)
                trace.append(failure)
                return "planner_unavailable", []
            event = {"step": step, "action": decision.action,
                     "decision_seconds": round(perf_counter() - started, 4)}
            trace.append(event)
            if decision.action == "refuse":
                return "refused", []
            if decision.action == "answer":
                citations = decision.evidence
                if "evidence" not in decision.model_fields_set:
                    citations = list(dict.fromkeys(
                        key for claim in decision.claims for key in claim.evidence
                    ))
                event["citations"] = citations
                if 1 <= len(citations) <= 8 and all(key in evidence for key in citations):
                    selected = [evidence[key] for key in dict.fromkeys(citations)]
                    cited = {item["citation"]: item for item in selected}
                    if (all(item["tool"] != RAG for item in selected)
                            and re.search(r"\b(?:dan|serta)\b", question, re.I)
                            and re.search(r"\b(?:port|protokol|diagnosis|langkah|cara|checklist|periksa)\b",
                                          question, re.I)):
                        event.update(error="missing_knowledge_evidence",
                                     correction="The question also asks for procedural knowledge; search_knowledge before answering")
                        continue
                    used_citations = {key for claim in decision.claims for key in claim.evidence}
                    if (decision.claims and (used_citations != set(cited)
                                            or not valid_claims(decision.claims, cited))
                            or getattr(self.decide, "requires_claims", False) and not decision.claims):
                        correction = "Every selected citation must support a claim; cite the exact observation for every ID and value"
                        if any(client_server_mismatch(claim, cited) for claim in decision.claims):
                            correction = "A client-side DHCP claim cites a server-only observation. Remove that citation and use client-side evidence."
                        elif used_citations != set(cited):
                            correction = "Remove selected citations not used by any claim, or cite them only where they directly support the claim."
                        event.update(error="invalid_claim", correction=correction)
                        continue
                    if self.review is not None:
                        if on_activity:
                            on_activity(f"Langkah {step}: memeriksa dukungan bukti dan sitasi…")
                        review_payload = {"question": question, "selected": selected,
                                          "claims": [claim.model_dump() for claim in decision.claims]}
                        if conversation:
                            review_payload["conversation"] = conversation
                        payload = json.dumps(review_payload)
                        calls[0] += 1
                        review_started = perf_counter()
                        try:
                            verdict = Review.model_validate_json(await self.review(payload))
                        except ValidationError:
                            verdict = Review(supported=False)
                        except Exception as error:
                            _record_model_failure(event, "review_unavailable", error, review_started)
                            return "planner_unavailable", []
                        if not verdict.supported:
                            event.update(error="insufficient_support",
                                         correction="Remove mismatched citations, find missing support, or refuse")
                            if verdict.correction:
                                event["review_feedback"] = verdict.correction
                            continue
                    event["validated_claims"] = [claim.model_dump() for claim in decision.claims]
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
            if seen.get(signature, 0) >= 2:
                event.update(error="duplicate_call", correction="Use previous observation or change arguments")
                continue
            seen[signature] = seen.get(signature, 0) + 1
            tool_started = perf_counter()
            if on_activity:
                on_activity(f"Menjalankan {name}…")
            try:
                async with asyncio.timeout(90 if name == RAG else 15):
                    items, error = await self._observe(name, args)
            except TimeoutError:
                items, error = [], "tool_timeout"
            except MissingKnowledgeIndex:
                items, error = [], "index_missing"
            except Exception:
                items, error = [], "tool_unavailable"
            event["tool_seconds"] = round(perf_counter() - tool_started, 4)
            if error not in {"tool_timeout", "tool_unavailable", "mcp_error"}:
                seen[signature] = 2
            if error:
                event.update(error=error, correction="Try a different query/tool or refuse")
            if on_activity:
                on_activity(f"`{name}` selesai." if not error else f"`{name}` · `{error}`")
            event["observations"] = []
            for index, item in enumerate(items, start=1):
                key = f"E{step}.{index}"
                evidence[key] = {"citation": key, "tool": name, **item}
                event["observations"].append(evidence[key])
        return "iteration_limit", []

    async def _observe(self, name, args):
        if name == RAG:
            candidates = await self.retrieve(args["query"])
            return [item if isinstance(item, dict) else asdict(item) for item in candidates], None if candidates else "no_candidates"
        response = await self.session.call_tool(name, args)
        data = response.structuredContent
        if response.isError or not isinstance(data, dict):
            return [], "mcp_error"
        if data.get("ok") is not True:
            error = data.get("error") or "operation_failed"
            if error == "not_found" and name in {"get_incident", "get_technician"}:
                # A successful lookup with no record supports only a scoped
                # negative claim, not the existence of an incident or technician.
                return [{**data, "data": {"requested": args, "status": "not_found"}}], error
            return [], error
        return [data], None

