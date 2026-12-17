"""Resolve lookups of the first incident's previously reviewed recommendation."""
import re
from time import perf_counter

from proyek_certan.agent_core import CSP, UCS, Claim, valid_claims


# Match a standalone historical lookup, not a request to recalculate, compare,
# or answer an additional question. Those stay on the live evidence path.
HISTORICAL_FIRST = re.compile(
    r"(?:siapa teknisi(?:nya| yang direkomendasikan)?|apa rekomendasi teknisi(?: dan slot)?)"
    r" (?:untuk|bagi) insiden pertama (?:yang )?(?:tadi|sebelumnya)(?: diprioritaskan)?[?.!]*",
    re.I,
)


def reviewed_first_assignment(result):
    if result["status"] != "answered" or not result["trace"][-1].get("reviewed"):
        return None
    claims = result["claims"]
    ranking = next((item for item in result["evidence"] if item["tool"] == UCS), None)
    if not ranking or not ranking["data"].get("incident_ids"):
        return None
    first = ranking["data"]["incident_ids"][0]
    if not any(ranking["citation"] in claim["evidence"] and
               re.search(rf"\b{re.escape(first)}\b", claim["text"]) for claim in claims):
        return None
    for source in result["evidence"]:
        if source["tool"] != CSP:
            continue
        for row in source["data"].get("assignments", []):
            if row["incident_id"] != first:
                continue
            identifiers = (first, row["technician_id"], row["slot"])
            if any(source["citation"] in claim["evidence"] and all(
                re.search(rf"\b{re.escape(value)}\b", claim["text"]) for value in identifiers
            ) for claim in claims):
                return {**row, "evidence": [ranking, source]}
    return None


def previous_assignment(conversation):
    return next((turn["assignment_context"] for turn in reversed(conversation)
                 if turn.get("assignment_context")), None)


def historical_assignment(question, previous, on_claim):
    if not HISTORICAL_FIRST.fullmatch(" ".join(question.split())):
        return None
    started = perf_counter()
    result = {
        "status": "refused", "answer": "Belum ada rekomendasi UCS–CSP tervalidasi dalam sesi ini.",
        "claims": [], "evidence": [], "trace": [], "model_calls": 0, "historical": True,
    }
    if previous:
        turn = previous["turn"]
        evidence = [{**item, "citation": f"G{turn}-{item['citation']}"} for item in previous["evidence"]]
        claim = Claim(kind="recommendation",
                      text=(f"Pada hasil sebelumnya, rekomendasi CSP untuk insiden pertama "
                            f"({previous['incident_id']}) adalah {previous['technician_id']} "
                            f"pada {previous['slot']}."),
                      evidence=[item["citation"] for item in evidence])
        if valid_claims([claim], {item["citation"]: item for item in evidence}):
            answer = f"Rekomendasi: {claim.text} [{', '.join(claim.evidence)}]"
            result.update(status="answered", answer=answer, claims=[claim.model_dump()],
                          evidence=evidence, trace=[{"step": 1, "action": "rujukan sesi",
                                                     "observations": evidence}])
            if on_claim:
                on_claim(answer, evidence)
    return {**result, "seconds": round(perf_counter() - started, 4)}
