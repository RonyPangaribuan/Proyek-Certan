"""Small live integration smoke benchmark; not a held-out performance claim."""
import argparse
import asyncio
import json
from pathlib import Path

from proyek_certan.agent_cli import run
from proyek_certan.mcp_server import DEFAULT_DB, seed


def ratio(values):
    return {"passed": sum(values), "total": len(values),
            "rate": sum(values) / len(values) if values else None}


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    cases = json.loads(Path("evaluation/milestone-4/ground_truth.json").read_text(encoding="utf-8-sig"))
    seed(Path(DEFAULT_DB))
    rows = []
    for case in cases:
        result = await run(case["question"])
        calls = [item for item in result["trace"] if item.get("action") == "call"]
        evidence = result["evidence"]
        grounded = result["status"] == "answered"
        if "document" in case:
            grounded &= any(item.get("metadata", {}).get("document_id") == case["document"] for item in evidence)
        if "expected" in case:
            grounded &= any(item.get("data", {}).get("location") == case["expected"]
                            for item in evidence if isinstance(item.get("data"), dict))
        if case.get("multi"):
            selected_tools = [item["tool"] for item in evidence]
            grounded &= all(tool in selected_tools for tool in case["tools"])
            if grounded:
                ranking = next(item["data"] for item in evidence if item["tool"] == "prioritize_incidents")
                assignment_call = next(item for item in calls if item["tool"] == "recommend_assignments")
                grounded &= assignment_call["arguments"]["incident_ids"] == ranking["incident_ids"]
        citations = {obs["citation"]: obs for event in result["trace"]
                     for obs in event.get("observations", [])}
        rows.append({"case": case, "result": result, "calls": calls, "grounded": grounded,
                     "selection": list(dict.fromkeys(item["tool"] for item in calls)) == case["tools"],
                     "citations": [citations.get(item["citation"]) == item for item in evidence],
                     "corrected": grounded and any(item.get("error") == "not_found" for item in calls)})
    positive = [row for row in rows if not row["case"].get("refuse")]
    negative = [row for row in rows if row["case"].get("refuse")]
    metrics = {
        "tool_selection_accuracy": ratio([r["selection"] for r in rows]),
        "tool_execution_success_rate": ratio(["error" not in c for r in rows for c in r["calls"]]),
        "multi_step_task_success_rate": ratio([r["grounded"] for r in rows if r["case"].get("multi")]),
        "self_correction_success_rate": ratio([r["corrected"] for r in rows if r["case"].get("correction")]),
        "citation_accuracy": ratio([ok for r in rows for ok in r["citations"]]),
        "grounded_answer_accuracy": ratio([r["grounded"] for r in positive]),
        "out_of_domain_refusal_accuracy": ratio([r["result"]["status"] == "refused" for r in negative]),
        "false_acceptance_rate": ratio([r["result"]["status"] == "answered" for r in negative]),
        "false_rejection_rate": ratio([r["result"]["status"] == "refused" for r in positive]),
        "execution_seconds": [r["result"].get("seconds") for r in rows],
        "average_tool_calls": sum(len(r["calls"]) for r in rows) / len(rows),
    }
    with args.output.open("x", encoding="utf-8") as output:
        json.dump({"mode": "live_gemini_chroma_mcp", "metrics": metrics, "cases": rows},
                  output, ensure_ascii=False, indent=2)
    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
