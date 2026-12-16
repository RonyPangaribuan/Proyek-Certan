"""Collect live traces and regex diagnostics; use adjudication for semantic scores."""
import argparse
import asyncio
from datetime import datetime, timezone
from importlib.metadata import version
import json
import math
import os
from pathlib import Path
import re
import subprocess
from time import perf_counter

from proyek_certan.agent_cli import run
from proyek_certan.mcp_server import DEFAULT_DB, seed


def ratio(values):
    values = list(values)
    return {"passed": sum(values), "total": len(values),
            "rate": sum(values) / len(values) if values else None}


def score(case, result):
    calls = [event for event in result["trace"] if event.get("action") == "call"]
    observations = {obs["citation"]: obs for event in calls for obs in event.get("observations", [])}
    claims = result.get("claims", [])
    selected = {item["citation"]: item for item in result["evidence"]}
    validity = [selected.get(key) == observations.get(key) and key in selected
                for claim in claims for key in claim["evidence"]]
    covered = [any(re.search(fact["answer"], claim["text"], re.I)
                   for claim in claims) for fact in case["facts"]]

    def matches(claim, item, fact):
        data = item.get("data")
        identifier = fact.get("operational_id")
        return (re.search(fact["answer"], claim["text"], re.I)
                and (not identifier or isinstance(data, dict) and identifier in
                     (data.get("incident_id"), data.get("technician_id")))
                and item.get("tool") == fact["tool"]
                and (not fact.get("document")
                     or item.get("metadata", {}).get("document_id") == fact["document"]))

    supported = [any(matches(claim, observations.get(key, {}), fact)
                     for claim in claims for key in claim["evidence"])
                 for fact in case["facts"]]
    precision = [any(matches(claim, observations.get(key, {}), fact) for fact in case["facts"])
                 for claim in claims for key in claim["evidence"]]
    claim_checks = [any(matches(claim, observations.get(key, {}), fact)
                        for key in claim["evidence"] for fact in case["facts"]) for claim in claims]
    statuses = []
    for event in calls:
        if not event.get("error"):
            statuses.append("success")
        elif (case.get("missing") and event["error"] == "not_found"
              and event.get("arguments", {}).get("incident_id") == case["missing"]):
            statuses.append("expected_business_error")
        else:
            statuses.append("unexpected_failure")
    actual = [event["tool"] for event in calls]
    if not case.get("correction"):
        actual = list(dict.fromkeys(actual))
    expected = case["tools"]
    selection = sorted(actual) == sorted(expected) if case.get("unordered") else actual == expected
    rank_ok = True
    if case.get("multi"):
        ranking = next((o["data"]["incident_ids"] for o in observations.values()
                        if o["tool"] == "prioritize_incidents"), [])
        call = next((e for e in calls if e["tool"] == "recommend_assignments" and not e.get("error")), {})
        rank_ok = bool(ranking) and call.get("arguments", {}).get("incident_ids") == ranking[:case["rank_prefix"]]
    grounded = (result["status"] == "answered" and bool(claims) and bool(supported)
                and all(supported) and all(validity) and rank_ok)
    return dict(case=case, result=result, execution=statuses, selection=selection, grounded=grounded,
                complete=bool(covered) and all(covered), citation_validity=validity,
                citation_precision_proxy=precision, citation_coverage=supported,
                claim_groundedness_proxy=claim_checks,
                corrected=grounded and "expected_business_error" in statuses)


def summarize(rows):
    positive = [r for r in rows if not r["case"].get("refuse")]
    negative = [r for r in rows if r["case"].get("refuse")]
    times = sorted(r["wall_seconds"] for r in rows)
    return {
        "tool_selection_accuracy": ratio(r["selection"] for r in rows),
        "tool_execution_success_rate": ratio(s == "success" for r in rows for s in r["execution"]),
        "valid_execution_rate": ratio(s != "unexpected_failure" for r in rows for s in r["execution"]),
        "multi_step_task_success_rate": ratio(r["grounded"] for r in rows if r["case"].get("multi")),
        "self_correction_success_rate": ratio(r["corrected"] for r in rows if r["case"].get("correction")),
        **{key: ratio(flag for r in rows for flag in r[key]) for key in
           ("citation_validity", "citation_precision_proxy", "citation_coverage", "claim_groundedness_proxy")},
        "grounded_answer_accuracy": ratio(r["grounded"] for r in positive),
        "answer_completeness": ratio(r["complete"] for r in positive),
        "out_of_domain_refusal_accuracy": ratio(r["result"]["status"] == "refused"
                                                for r in negative if r["case"]["group"] == "ood"),
        "false_acceptance_rate": ratio(r["result"]["status"] == "answered" for r in negative),
        "false_rejection_rate": ratio(r["result"]["status"] == "refused" for r in positive),
        "completion_rate": ratio(r["result"]["status"] in {"answered", "refused"} for r in rows),
        "execution_seconds": {"sum": sum(times), "total": len(times), "average": sum(times) / len(times),
                              "p95": times[math.ceil(len(times) * .95) - 1]},
        "average_tool_calls": {"calls": sum(len(r["execution"]) for r in rows), "cases": len(rows),
                               "average": sum(len(r["execution"]) for r in rows) / len(rows)},
        "gemini_logical_calls": sum(r["result"].get("model_calls", 0) for r in rows),
    }


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--dataset", type=Path, default=Path("evaluation/milestone-4/ground_truth_v2.json"))
    parser.add_argument("--delay", type=float, default=3)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose a new output path")
    dataset = json.loads(args.dataset.read_text(encoding="utf-8-sig"))
    seed(Path(os.environ.get("CERTAN_OPERATIONS_DB", DEFAULT_DB)))
    rows = []
    meta = {
        "mode": "live_gemini_chroma_mcp", "started_utc": datetime.now(timezone.utc).isoformat(),
        "automatic_scores": "regex_proxy_only; use source adjudication for semantic scores",
        "commit": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "working_tree": subprocess.check_output(["git", "status", "--porcelain"], text=True).splitlines(),
        "dataset_version": dataset["version"], "model_requested": "gemini-2.5-flash",
        "embedding": "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
        "retrieval": {"dense_depth": 8, "direct": 5, "neighbor_seeds": 3, "radius": 1},
        "agent": {"max_steps": 8, "session_timeout_seconds": 180,
                  "rag_tool_timeout_seconds": 90},
        "dependencies": {name: version(name) for name in
                         ("google-genai", "mcp", "chromadb", "sentence-transformers", "pydantic")},
    }
    with args.output.open("x", encoding="utf-8", newline="\n") as output:
        key = os.environ.get("GEMINI_API_KEY")
        for case in dataset["cases"]:
            start = perf_counter()
            row = score(case, await run(case["question"]))
            row["wall_seconds"] = round(perf_counter() - start, 4)
            rows.append(row)
            report = json.dumps({**meta, "metrics": summarize(rows), "cases": rows},
                                ensure_ascii=False, indent=2)
            if key and key in report:
                raise RuntimeError("Refusing to write a trace containing credential material")
            output.seek(0)
            output.write(report + "\n")
            output.truncate()
            output.flush()
            print(f"{len(rows)}/{len(dataset['cases'])} {case['id']}: {row['result']['status']}", flush=True)
            if len(rows) < len(dataset["cases"]):
                await asyncio.sleep(args.delay)
    print(json.dumps(summarize(rows), indent=2))


if __name__ == "__main__":
    asyncio.run(main())
