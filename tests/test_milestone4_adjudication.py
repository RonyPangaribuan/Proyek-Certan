"""Semantic adjudication is independent of regex matches and source IDs."""

from pathlib import Path
import runpy


adjudicate = runpy.run_path(str(Path(__file__).resolve().parents[1]
                               / "evaluation/benchmarks/adjudicate_milestone4.py"))["adjudicate"]


def test_alternate_source_can_pass_but_unsupported_extra_claim_fails():
    citation = {"citation": "E1.1", "chunk_id": "DOC03-0013", "text": "DHCP Client service"}
    run = {"cases": [{"case": {"id": "dhcp", "document": "DOC04"},
                     "grounded": False,
                     "result": {"status": "answered", "evidence": [citation],
                                "trace": [{"observations": [citation]}],
                                "claims": [{"text": "DHCP Client", "evidence": ["E1.1"]}]}}]}
    verdict = {"supported": True, "citations": {"E1.1": True}, "note": "Names the service"}
    review = {"cases": {"dhcp": {"complete": True, "correct": True,
                                 "claims": [verdict], "note": "Alternative source supports the answer"}}}
    assert adjudicate(run, review)["grounded_answer_accuracy_end_to_end"]["passed"] == 1

    run["cases"][0]["result"]["claims"].append({"text": "Disable DNS permanently", "evidence": ["E1.1"]})
    review["cases"]["dhcp"]["claims"].append(
        {"supported": False, "citations": {"E1.1": False}, "note": "Unsupported extra advice"})
    assert adjudicate(run, review)["grounded_answer_accuracy_end_to_end"]["passed"] == 0
    assert adjudicate(run, {"cases": {}})["grounded_answer_accuracy_end_to_end"] is None
