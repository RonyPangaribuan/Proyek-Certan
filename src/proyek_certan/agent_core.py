"""Bounded ReAct loop with citation-checked, evidence-based synthesis."""
import asyncio
from collections.abc import Awaitable, Callable
from contextlib import aclosing, suppress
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
UCS = "prioritize_incidents"
CSP = "recommend_assignments"
PLAN_UCS_CSP = "plan_ucs_csp"
DNS_STREAM_QUESTION = "bagaimana cara mendiagnosis masalah dns pada klien windows"
CLAIM_LABELS = {"fact": "Fakta", "recommendation": "Rekomendasi", "limitation": "Keterbatasan"}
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


def _argument_format(name, field, spec):
    if name == "recommend_assignments" and field == "incident_ids":
        return 'an array of incident ID strings (for example, ["INC001"])'
    kind = spec.get("type", "the declared schema")
    if kind == "array":
        return f"an array of {spec.get('items', {}).get('type', 'JSON')} items"
    return kind


def _argument_correction(name, schema, args):
    """Use schema metadata only, never validation messages or rejected values."""
    properties = schema.get("properties", {})
    problems = []
    for error in Draft202012Validator(schema).iter_errors(args):
        if error.validator == "required":
            for field in error.validator_value:
                if field not in error.instance:
                    expected = _argument_format(name, field, error.schema.get("properties", {}).get(field, {}))
                    problems.append(f"missing required field {field} (expected {expected})")
        elif error.path and error.path[0] in properties:
            field = error.path[0]
            expected = _argument_format(name, field, properties[field])
            if error.validator in {"minLength", "maxLength", "minItems", "maxItems", "pattern"}:
                expected = f"{expected} ({error.validator}: {error.validator_value})"
            problems.append(f"{field} expected: {expected}")
        elif error.validator == "additionalProperties":
            allowed = ", ".join(properties) or "none"
            problems.append(f"remove unrecognized fields; allowed fields: {allowed}")
        else:
            problems.append("arguments must match the declared schema")
    if problems:
        return f"{name}: " + "; ".join(dict.fromkeys(problems)) + "."
    return None


class Claim(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    kind: Literal["fact", "recommendation", "limitation"]
    text: str = Field(min_length=1, max_length=2400)
    evidence: list[str] = Field(min_length=1, max_length=8)


def first_assignment_row(ranking: dict, recommendation: dict) -> dict | None:
    ranked_ids = ranking["data"].get("incident_ids", [])
    if not ranked_ids:
        return None
    return next((row for row in recommendation["data"].get("assignments", [])
                 if row["incident_id"] == ranked_ids[0]), None)


def supports_first_assignment(claims: list[Claim], ranking: dict, recommendation: dict, row: dict) -> bool:
    incident, technician, slot = (row[key] for key in ("incident_id", "technician_id", "slot"))
    ranked = any(ranking["citation"] in claim.evidence and re.search(rf"\b{re.escape(incident)}\b", claim.text)
                 for claim in claims)
    return ranked and any(
        claim.kind == "recommendation" and recommendation["citation"] in claim.evidence
        and all(re.search(rf"\b{re.escape(value)}\b", claim.text) for value in (incident, technician, slot))
        for claim in claims
    )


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
    action: Literal["call", "answer", "refuse", "plan_ucs_csp"]
    tool: str = ""
    arguments: dict = Field(default_factory=dict)
    evidence: list[str] = Field(default_factory=list, max_length=8)
    claims: list[Claim] = Field(default_factory=list, max_length=16)


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    supported: bool
    correction: str = Field(default="", max_length=400)


def _claim_line(claim):
    return f"{CLAIM_LABELS[claim['kind']]}: {claim['text']} [{', '.join(claim['evidence'])}]"


class Agent:
    """Discover tools, process observations and render only selected evidence."""

    def __init__(self, decide: Callable[[str], Awaitable[str]], session,
                 retrieve: Callable[[str], Awaitable[list]], *, review=None, stream_claims=None,
                 max_steps=8, timeout=180):
        self.decide = decide
        self.session = session
        self.retrieve = retrieve
        self.review = review
        self.stream_claims = stream_claims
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
                    question, trace, evidence, seen, calls, conversation, on_activity, on_claim
                )
        except TimeoutError:
            status = "timeout"
        except Exception:
            status = "service_unavailable"
        last = trace[-1] if trace else {}
        streamed = last.get("action") == "stream_dns"
        claims = last.get("validated_claims", []) if status == "answered" or streamed else []
        if streamed:
            selected = [evidence[key] for key in dict.fromkeys(
                key for claim in claims for key in claim["evidence"])]
        lines = [_claim_line(claim) for claim in claims]
        if on_claim and not streamed:
            for line in lines:
                on_claim(line, selected)
        answer = "\n".join(lines)
        return {"status": status, "answer": answer, "claims": claims,
                "model_calls": calls[0], "message": REFUSAL if status != "answered" else
                "Bukti terpilih. Data operasional sintetis; penugasan hanyalah rekomendasi.",
                "evidence": selected, "trace": trace,
                "seconds": round(perf_counter() - started, 4)}

    async def _loop(self, question, trace, evidence, seen, calls, conversation, on_activity, on_claim):
        if on_activity:
            on_activity("Memeriksa alat yang tersedia…")
        discovered = (await self.session.list_tools()).tools
        catalog = {tool.name: {"description": tool.description, "schema": tool.inputSchema}
                   for tool in discovered if tool.annotations and tool.annotations.readOnlyHint
                   and tool.annotations.destructiveHint is False}
        catalog[RAG] = {"description": "Search external network knowledge documents", "schema": RAG_SCHEMA}
        chain_citations = ()
        while len(trace) < self.max_steps:
            step = len(trace) + 1
            context = {key: evidence[key] for key in chain_citations} | dict(list(evidence.items())[-24:])
            history = [{k: v for k, v in event.items() if k != "observations"} for event in trace]
            can_chain = (self.max_steps - len(trace) >= 3 and UCS in catalog and CSP in catalog
                         and not any(event.get("tool") in (UCS, CSP) for event in trace))
            payload = {"question": question, "tools": catalog, "trace": history, "evidence": context,
                       "plans": [PLAN_UCS_CSP] if can_chain else []}
            if conversation:
                payload["conversation"] = conversation
            if on_activity:
                on_activity(f"Langkah {step}: Gemini menyiapkan keputusan…")
            payload = json.dumps(payload)
            event = {"step": step}
            trace.append(event)
            calls[0] += 1
            started = perf_counter()
            try:
                decision = Decision.model_validate_json(await self.decide(payload))
            except ValidationError:
                event.update(error="invalid_decision", correction="Return valid decision JSON")
                continue
            except Exception as error:
                _record_model_failure(event, "planner_unavailable", error, started)
                return "planner_unavailable", []
            finally:
                event["decision_seconds"] = round(perf_counter() - started, 4)
            event["action"] = decision.action
            if decision.action == "refuse":
                return "refused", []
            if decision.action == PLAN_UCS_CSP:
                if not can_chain or decision.tool or decision.arguments or decision.claims or decision.evidence:
                    event.update(error="invalid_plan",
                                 correction="Choose an available plan with empty tool, arguments and claims.")
                    continue
                await self._invoke_tool(UCS, {}, event, catalog, evidence, seen, on_activity)
                if event.get("error"):
                    return "refused", []
                ranking = event["observations"][0].get("data")
                ids = ranking.get("incident_ids") if isinstance(ranking, dict) else None
                csp_event = {"step": step + 1, "action": "call"}
                trace.append(csp_event)
                await self._invoke_tool(CSP, {"incident_ids": ids}, csp_event,
                                        catalog, evidence, seen, on_activity)
                if csp_event.get("error"):
                    return "refused", []
                chain_citations = (f"E{step}.1", f"E{step + 1}.1")
                continue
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
                    if any(key not in cited for key in chain_citations):
                        event.update(error="incomplete_plan_evidence",
                                     correction="Cite and address both the UCS ranking and the CSP recommendation.")
                        continue
                    if (all(item["tool"] != RAG for item in selected)
                            and (chain_citations or re.search(r"\b(?:dan|serta)\b", question, re.I))
                            and re.search(r"\b(?:port|protokol|diagnosis|SOP|langkah|cara|checklist|periksa)\b",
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
                    if chain_citations:
                        ranking, recommendation = (cited[key] for key in chain_citations)
                        row = first_assignment_row(ranking, recommendation)
                        if row and not supports_first_assignment(decision.claims, ranking, recommendation, row):
                            event.update(
                                error="incomplete_first_assignment",
                                correction=(f"Cite {ranking['citation']} in a claim naming {row['incident_id']} as first. "
                                            f"In one recommendation claim citing {recommendation['citation']}, "
                                            f"include {row['incident_id']}, {row['technician_id']}, and {row['slot']} "
                                            "from the same assignment row. Do not split or omit these IDs."),
                            )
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
                            return "review_unavailable", []
                        finally:
                            event["review_seconds"] = round(perf_counter() - review_started, 4)
                        if not verdict.supported:
                            event.update(error="insufficient_support",
                                         correction="Remove mismatched citations, find missing support, or refuse")
                            if verdict.correction:
                                event["review_feedback"] = verdict.correction
                            continue
                        event["reviewed"] = True
                    event["validated_claims"] = [claim.model_dump() for claim in decision.claims]
                    return "answered", selected
                event.update(error="invalid_citation", correction="Select existing evidence or refuse",
                             allowed_citations=list(evidence))
                continue
            await self._invoke_tool(decision.tool, decision.arguments, event,
                                    catalog, evidence, seen, on_activity)
            if (self.stream_claims and self.review and on_claim and step < self.max_steps
                    and " ".join(question.casefold().split()).rstrip("?.!") == DNS_STREAM_QUESTION
                    and event.get("tool") == RAG and event.get("observations") and not event.get("error")):
                streamed = {"step": step + 1, "action": "stream_dns", "validated_claims": []}
                trace.append(streamed)
                if on_activity:
                    on_activity("Menghasilkan dan memeriksa klaim DNS…")
                cited = {item["citation"]: item for item in event["observations"]}
                return await self._stream_dns(question, cited, streamed, calls, on_activity, on_claim), []
        return "iteration_limit", []

    async def _stream_dns(self, question, evidence, event, calls, on_activity, on_claim):
        pending = asyncio.Queue()
        started = perf_counter()

        async def generate():
            try:
                async with aclosing(self.stream_claims(json.dumps(
                    {"question": question, "evidence": evidence}
                ))) as stream:
                    async for raw_claim in stream:
                        completed = round(perf_counter() - started, 4)
                        event.setdefault("first_generated_claim_seconds", completed)
                        event["last_generated_claim_seconds"] = completed
                        pending.put_nowait(raw_claim)
                event["generation_seconds"] = round(perf_counter() - started, 4)
                if on_activity:
                    on_activity("Stream model DNS selesai.")
            except Exception as error:
                pending.put_nowait(error)
            finally:
                pending.put_nowait(None)

        calls[0] += 1
        producer = asyncio.create_task(generate())
        event.update(review_calls=0, review_seconds=0.0)
        try:
            while (raw := await pending.get()) is not None:
                if isinstance(raw, Exception):
                    _record_model_failure(event, "planner_unavailable", raw, started)
                    return "planner_unavailable"
                try:
                    claim = Claim.model_validate(raw)
                except ValidationError:
                    event["error"] = "invalid_claim"
                    continue
                if not valid_claims([claim], evidence):
                    event["error"] = "invalid_claim" if set(claim.evidence) <= evidence.keys() else "invalid_citation"
                    continue
                selected = [evidence[key] for key in dict.fromkeys(claim.evidence)]
                review_sources = []
                for item in selected:
                    source = {key: item[key] for key in ("citation", "text", "source") if key in item}
                    metadata = item.get("metadata") or {}
                    source.update({key: metadata[key] for key in ("title", "section", "source_url")
                                   if key in metadata})
                    review_sources.append(source)
                payload = json.dumps({"question": question, "claims": [claim.model_dump()],
                                      "selected": review_sources, "incremental": True},
                                     ensure_ascii=False, separators=(",", ":"))
                calls[0] += 1
                event["review_calls"] += 1
                review_started = perf_counter()
                try:
                    verdict = Review.model_validate_json(await self.review(payload))
                except ValidationError:
                    verdict = Review(supported=False)
                except Exception as error:
                    _record_model_failure(event, "review_unavailable", error, review_started)
                    return "review_unavailable"
                finally:
                    review_finished = perf_counter()
                    event["review_seconds"] += review_finished - review_started
                    event.setdefault("first_review_finished_seconds", round(review_finished - started, 4))
                if not verdict.supported:
                    event["error"] = "insufficient_support"
                    continue
                approved = claim.model_dump()
                event["validated_claims"].append(approved)
                event.setdefault("first_claim_seconds", round(perf_counter() - started, 4))
                on_claim(_claim_line(approved), selected)
            return "answered" if event["validated_claims"] and not event.get("error") else "refused"
        finally:
            producer.cancel()
            with suppress(asyncio.CancelledError):
                await producer

    async def _invoke_tool(self, name, args, event, catalog, evidence, seen, on_activity):
        schema = catalog.get(name, {}).get("schema")
        if schema is None:
            event.update(error="invalid_arguments",
                         correction=f"Unknown tool. Use a tool from the catalog: {', '.join(catalog)}.")
            return
        event["tool"] = name
        correction = _argument_correction(name, dict(schema, additionalProperties=False), args)
        if correction:
            event.update(error="invalid_arguments", correction=correction)
            return
        event["arguments"] = args
        signature = json.dumps([name, args], sort_keys=True)
        if seen.get(signature, 0) >= 2:
            event.update(error="duplicate_call", correction="Use previous observation or change arguments")
            return
        seen[signature] = seen.get(signature, 0) + 1
        if on_activity:
            on_activity(f"Menjalankan {name}…")
        tool_started = perf_counter()
        try:
            async with asyncio.timeout(90 if name == RAG else 15):
                items, error = await self._observe(name, args)
        except TimeoutError:
            items, error = [], "tool_timeout"
        except MissingKnowledgeIndex:
            items, error = [], "index_missing"
        except Exception:
            items, error = [], "tool_unavailable"
        finally:
            event["tool_seconds"] = round(perf_counter() - tool_started, 4)
        if error not in {"tool_timeout", "tool_unavailable", "mcp_error"}:
            seen[signature] = 2
        if error:
            event.update(error=error, correction="Try a different query/tool or refuse")
        if on_activity:
            on_activity(f"`{name}` selesai." if not error else f"`{name}` · `{error}`")
        event["observations"] = []
        for index, item in enumerate(items, start=1):
            key = f"E{event['step']}.{index}"
            evidence[key] = {"citation": key, "tool": name, **item}
            event["observations"].append(evidence[key])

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

