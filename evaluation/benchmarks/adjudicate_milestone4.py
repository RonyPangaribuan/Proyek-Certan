"""Score independent, source-by-source reviews without treating regex hits as truth."""

import argparse
import hashlib
import json
from pathlib import Path


def ratio(passed: int, total: int) -> dict:
    return {"passed": passed, "total": total, "rate": passed / total if total else None}


def adjudicate(run: dict, review: dict) -> dict:
    """Accumulate explicit reviews; incomplete reviews can never become passes."""
    rows = run["cases"]
    entries = review["cases"]
    expected = {row["case"]["id"] for row in rows if row["result"]["status"] == "answered"}
    if set(entries) - expected:
        raise ValueError("Reviews must refer to answered cases in this trace")

    grounded = correct = complete = supported = claims = precise = citations = 0
    outcomes = {}
    for row in rows:
        case_id = row["case"]["id"]
        result = row["result"]
        if case_id not in entries:
            outcomes[case_id] = "unreviewed" if case_id in expected else result["status"]
            continue
        entry = entries[case_id]
        judgments = entry["claims"]
        actual_claims = result["claims"]
        observed = {item["citation"]: item for event in result["trace"]
                    for item in event.get("observations", [])}
        selected = {item["citation"]: item for item in result["evidence"]}
        if not actual_claims or len(judgments) != len(actual_claims) or not entry["note"].strip():
            raise ValueError(f"{case_id}: review every claim and document the rationale")
        if type(entry["complete"]) is not bool or type(entry["correct"]) is not bool:
            raise ValueError(f"{case_id}: completeness and correctness require booleans")
        for claim, judgment in zip(actual_claims, judgments, strict=True):
            if (type(judgment["supported"]) is not bool
                    or set(judgment["citations"]) != set(claim["evidence"])
                    or any(type(value) is not bool for value in judgment["citations"].values())
                    or not judgment["note"].strip()
                    or judgment["supported"] and not any(judgment["citations"].values())):
                raise ValueError(f"{case_id}: require a verdict for every cited source and claim")
            supported += judgment["supported"]
            claims += 1
            precise += sum(judgment["citations"].values())
            citations += len(judgment["citations"])
        passed = (not row["case"].get("refuse") and entry["correct"] and entry["complete"]
                  and all(key in selected and selected[key] == observed.get(key)
                          for claim in actual_claims for key in claim["evidence"])
                  and all(judgment["supported"] for judgment in judgments))
        grounded += passed
        correct += entry["correct"]
        complete += entry["complete"]
        outcomes[case_id] = "pass" if passed else "fail"

    reviewed = len(entries)
    positives = sum(not row["case"].get("refuse") for row in rows)
    unresolved = len(expected - set(entries))
    return {
        "review_coverage": ratio(reviewed, len(expected)),
        "claim_groundedness": ratio(supported, claims),
        "citation_precision": ratio(precise, citations),
        "answer_correctness_reviewed": ratio(correct, reviewed),
        "answer_completeness_reviewed": ratio(complete, reviewed),
        "grounded_answer_accuracy_end_to_end": ratio(grounded, positives) if not unresolved else None,
        "outcomes": outcomes,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    parser.add_argument("review", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    trace = args.trace.read_bytes()
    review = json.loads(args.review.read_text(encoding="utf-8-sig"))
    digest = hashlib.sha256(trace).hexdigest()
    if review["trace_sha256"] != digest:
        parser.error("Review refers to a different trace")
    metrics = adjudicate(json.loads(trace), review)
    with args.output.open("x", encoding="utf-8", newline="\n") as output:
        json.dump({"trace_sha256": digest, "metrics": metrics}, output, ensure_ascii=False, indent=2)
        output.write("\n")


if __name__ == "__main__":
    main()
