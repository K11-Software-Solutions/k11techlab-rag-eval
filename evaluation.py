"""Combine independent hard checks with answer-unit and completion judgments."""

from collections import Counter

from contracts import validate_answer, validate_judgment


def replay_judgment(annotation):
    return {
        "assessments": [
            {"index": i, "verdict": verdict, "reason": "Pre-labeled synthetic replay; not a model judgment."}
            for i, verdict in enumerate(annotation["verdicts"], 1)
        ],
        "complete": annotation["complete"],
        "completion_reason": "Pre-labeled synthetic replay completion result.",
    }


def case_result(case, chunks, answer, judgment):
    validate_answer(answer)
    validate_judgment(judgment, len(answer["units"]))
    retrieved = [chunk.id for chunk in chunks]
    required = set(case["required_chunks"])
    absent = sorted(required - set(retrieved))
    units = {row["index"]: row for row in judgment["assessments"]}
    scored = []
    issues = []
    if absent:
        issues.append("required_evidence_missing")

    for i, unit in enumerate(answer["units"], 1):
        assessment = units[i]
        citation_ok = unit["citation"] in retrieved
        effective = assessment["verdict"] if citation_ok else "unsupported"
        if not citation_ok:
            issues.append(f"citation_not_retrieved:{i}")
        if effective != "supported":
            issues.append(f"{effective}_claim:{i}")
        scored.append({"index": i, **unit, "verdict": effective, "judge_verdict": assessment["verdict"],
                       "citation_in_context": citation_ok, "reason": assessment["reason"]})

    outcome_ok = answer["outcome"] == case["outcome"]
    if not outcome_ok:
        issues.append("wrong_outcome")
    if not judgment["complete"]:
        issues.append("incomplete_answer")
    return {
        "id": case["id"], "slice": case["slice"], "retrieved_ids": retrieved,
        "required_evidence_missing": absent, "required_count": len(required),
        "expected_outcome": case["outcome"], "actual_outcome": answer["outcome"],
        "claimed_completion": judgment["complete"], "completion_reason": judgment["completion_reason"],
        "task_complete": outcome_ok and judgment["complete"],
        "abstention_message": "I do not have enough evidence to answer." if answer["outcome"] == "abstain" else None,
        "units": scored, "issues": issues, "passed": not issues,
    }


def ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def summarize(results):
    if not results:
        raise ValueError("an empty suite cannot pass")
    counts = Counter(unit["verdict"] for row in results for unit in row["units"])
    claims = counts.total()
    expected_evidence = sum(row["required_count"] for row in results)
    missed_evidence = sum(len(row["required_evidence_missing"]) for row in results)
    return {
        "passed": all(row["passed"] for row in results), "case_count": len(results),
        "cases_passed": sum(row["passed"] for row in results),
        "retrieval_recall_at_3": ratio(expected_evidence - missed_evidence, expected_evidence),
        "claim_units": claims, "supported": counts["supported"], "unsupported": counts["unsupported"],
        "contradicted": counts["contradicted"], "faithfulness": ratio(counts["supported"], claims),
        "hallucination_flag_rate": ratio(counts["unsupported"] + counts["contradicted"], claims),
        "task_completion": ratio(sum(row["task_complete"] for row in results), len(results)),
    }


def calibration_summary(rows):
    if not rows:
        raise ValueError("judge calibration requires labeled cases")
    actual_correct = sum(row["observed"] == row["expected"] for row in rows)
    false_support = sum(row["observed"] == "supported" and row["expected"] != "supported" for row in rows)
    return {"matched": actual_correct, "count": len(rows), "agreement": actual_correct / len(rows),
            "false_support": false_support, "passed": actual_correct / len(rows) >= 0.80 and false_support == 0}
