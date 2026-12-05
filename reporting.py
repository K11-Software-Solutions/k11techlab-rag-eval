"""Write JSON evidence and a metadata-only GitHub Actions scorecard."""

import argparse
import copy
import json
from pathlib import Path


def emit_report(report, *, file=None, include_text=False):
    clean = copy.deepcopy(report)
    if not include_text:
        for case in clean.get("cases", []):
            for key in ("completion_reason", "reason", "abstention_message"):
                case.pop(key, None)
            for unit in case.get("units", []):
                unit.pop("text", None)
                unit.pop("reason", None)
    rendered = json.dumps(clean, indent=2) + "\n"
    if file is not None:
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(rendered, encoding="utf-8", newline="\n")
    print(rendered, end="")


def format_value(value):
    if type(value) is float:
        return f"{value:.1%}"
    return str(value) if type(value) is int else "n/a"


def scorecard(report):
    if report is None:
        return "## K11 RAG Eval\n\n**Execution error:** no report file was produced.\n"
    metrics = report["metrics"]
    verdict = "ERROR" if "error_type" in report else "PASS" if metrics["passed"] else "REJECT"
    modes = {"replay_baseline": "Offline replay", "replay_regressed": "Offline regression control",
             "live_rag": "Live RAG evaluation", "live_judge_calibration": "Live judge calibration"}
    lines = ["## K11 RAG Eval", "", f"**{verdict}** | {modes.get(report['mode'], 'Unknown mode')}", "",
             "| Metric | Result |", "| --- | ---: |"]
    for key, label in (("case_count", "Cases"), ("cases_passed", "Passed cases"),
                       ("retrieval_recall_at_3", "Retrieval recall@3"), ("faithfulness", "Faithfulness"),
                       ("hallucination_flag_rate", "Flagged claim rate"), ("task_completion", "Task completion"),
                       ("count", "Calibration cases"), ("agreement", "Judge agreement"), ("false_support", "False support")):
        if key in metrics:
            lines.append(f"| {label} | {format_value(metrics[key])} |")
    scope = report.get("manifest", {}).get("scope")
    if scope == "single_case_smoke":
        lines.extend(("", "One smoke case only; this is not a suite-level result."))
    if verdict == "ERROR":
        lines.extend(("", "See the evaluation step for setup, input, or provider errors."))
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--summary-file", type=Path, required=True)
    args = parser.parse_args()
    report = json.loads(args.report.read_text(encoding="utf-8")) if args.report.is_file() else None
    with args.summary_file.open("a", encoding="utf-8", newline="\n") as out:
        out.write(scorecard(report))


if __name__ == "__main__":
    main()
