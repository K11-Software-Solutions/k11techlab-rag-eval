"""Run the synthetic RAG suite in replay mode or make budgeted live model calls."""

import argparse
import hashlib
import json
import os
from pathlib import Path

from contracts import VERDICTS, validate_answer, validate_judgment
from evaluation import calibration_summary, case_result, replay_judgment, summarize
from live_models import ChatClient, LiveModels, ProviderError
from rag_index import RagIndex
from reporting import emit_report

DATA = Path(__file__).resolve().parent / "data"


def read_json(path):
    raw = path.read_bytes()
    return json.loads(raw), hashlib.sha256(raw).hexdigest()


def load_data(name, directory=DATA):
    return read_json(directory / name)


def golden_rows(cases, index):
    seen = set()
    for row in cases:
        case_id = row["id"]
        if not isinstance(case_id, str) or not case_id.strip() or case_id in seen:
            raise ValueError("golden cases require unique nonempty IDs")
        seen.add(case_id)
        refs, points = row["required_chunks"], row["required_points"]
        if (not isinstance(refs, list) or len(refs) != len(set(refs)) or not set(refs) <= index.chunks.keys()
                or not isinstance(points, list) or not all(isinstance(p, str) and p for p in points)):
            raise ValueError(f"{case_id}: invalid reference points or chunks")
        if row["outcome"] not in ("answer", "abstain") or bool(refs) != bool(points) or bool(refs) != (row["outcome"] == "answer"):
            raise ValueError(f"{case_id}: outcome does not match evidence expectations")
    if not seen:
        raise ValueError("golden suite is empty")
    return cases


def select_cases(cases, case_id=None):
    if case_id is None:
        return cases
    matches = [row for row in cases if row["id"] == case_id]
    if not matches:
        raise ValueError(f"unknown case ID: {case_id}")
    return matches


def call_budget(count, maximum):
    if count < 1:
        raise ValueError("an empty live run is not valid evidence")
    if maximum < 1 or count > maximum:
        raise ValueError(f"needs {count} live requests; --max-calls is {maximum}")


def live_models(*, calibration=False):
    generator = os.environ.get("RAG_GENERATOR_MODEL", "").strip()
    judge = os.environ.get("RAG_JUDGE_MODEL", "").strip()
    if not judge or (not calibration and not generator):
        raise ValueError("set RAG_JUDGE_MODEL and, for a chatbot run, RAG_GENERATOR_MODEL")
    if not calibration and generator == judge:
        raise ValueError("choose different generator and judge model IDs for this lab")
    return LiveModels(ChatClient(os.environ.get("OPENAI_API_KEY")), generator, judge)


def run_suite(index, cases, *, models=None, replay=None):
    if (models is None) == (replay is None):
        raise ValueError("provide exactly one generator/judge source")
    results = []
    for case in cases:
        chunks = index.retrieve(case["question"])
        evidence = [chunk.as_evidence() for chunk in chunks]
        trace = {}
        if models is None:
            fixture = replay[case["id"]]
            answer = fixture["answer"]
            judgment = replay_judgment(fixture["judge"])
        else:
            answer, trace["generator"] = models.generate(case["question"], evidence)
            judgment, trace["judge"] = models.judge(case["question"], evidence, answer, case["required_points"])
        results.append(case_result(case, chunks, answer, judgment) | {"trace": trace})
    return {"metrics": summarize(results), "cases": results}


def calibrate_judge(index, calibration, models):
    rows = []
    seen = set()
    for sample in calibration:
        if sample["id"] in seen or sample["expected_verdict"] not in VERDICTS:
            raise ValueError("invalid calibration ID or reference verdict")
        seen.add(sample["id"])
        chunks = [index.chunks[key].as_evidence() for key in sample["chunk_ids"]]
        answer = validate_answer({"outcome": "answer", "units": [{"text": sample["text"], "citation": sample["citation"]}]})
        judgment, trace = models.judge(sample["question"], chunks, answer, [])
        assessment = validate_judgment(judgment, 1)["assessments"][0]
        rows.append({"id": sample["id"], "expected": sample["expected_verdict"], "observed": assessment["verdict"],
                     "reason": assessment["reason"], "trace": trace})
    return {"metrics": calibration_summary(rows), "cases": rows}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=DATA, help="documents, golden cases, and replay or calibration JSON")
    parser.add_argument("--replay-file", type=Path, help="offline case-keyed replay capture in place of data-dir/replays.json")
    parser.add_argument("--report", type=Path, help="also write the JSON report to this file")
    parser.add_argument("--include-text", action="store_true", help="include answer units and judge reasons; use only with approved data")
    parser.add_argument("--live", action="store_true", help="make paid OpenAI requests using the synthetic fixture data")
    parser.add_argument("--case", help="run one case as a smoke check, not the full suite")
    parser.add_argument("--regressed", action="store_true", help="replay known bad results offline")
    parser.add_argument("--calibrate", action="store_true", help="judge-only live check on six separately labeled examples")
    parser.add_argument("--max-calls", type=int, default=12, help="live request budget; checked before requests are made")
    args = parser.parse_args(argv)
    if args.live and args.regressed:
        parser.error("--regressed is an offline replay only")
    if args.calibrate and (not args.live or args.case):
        parser.error("--calibrate requires --live and cannot use --case")
    if args.replay_file and (args.live or args.regressed):
        parser.error("--replay-file is for offline replay without --regressed")

    mode = "live_judge_calibration" if args.calibrate else "live_rag" if args.live else "replay_regressed" if args.regressed else "replay_baseline"
    planned = 0
    manifest = {}
    try:
        documents, document_hash = load_data("documents.json", args.data_dir)
        index = RagIndex(documents)
        manifest = {"corpus_sha256": document_hash, "retriever": "local-bm25-top3-v1"}
        if args.calibrate:
            calibration, data_hash = load_data("judge_calibration.json", args.data_dir)
            planned = len(calibration)
            call_budget(planned, args.max_calls)
            models = live_models(calibration=True)
            report = calibrate_judge(index, calibration, models)
        else:
            all_cases, data_hash = load_data("golden.json", args.data_dir)
            cases = select_cases(golden_rows(all_cases, index), args.case)
            manifest["scope"] = "single_case_smoke" if args.case else "golden_suite"
            if args.live:
                planned = 2 * len(cases)
                call_budget(planned, args.max_calls)
                report = run_suite(index, cases, models=live_models())
            else:
                if args.replay_file:
                    replay, replay_hash = read_json(args.replay_file)
                else:
                    fixtures, replay_hash = load_data("replays.json", args.data_dir)
                    replay = fixtures["baseline"]
                    if args.regressed:
                        replay = replay | fixtures["regressed_overrides"]
                if not isinstance(replay, dict) or set(replay) != {case["id"] for case in all_cases}:
                    raise ValueError("replay capture must match the full golden case ID set")
                manifest["replay_sha256"] = replay_hash
                report = run_suite(index, cases, replay=replay)
        manifest["case_data_sha256"] = data_hash
        emit_report({"schema_version": 1, "mode": mode, "live_requests_planned": planned, "manifest": manifest, **report},
                    file=args.report, include_text=args.include_text)
        return 0 if report["metrics"]["passed"] else 1
    except (OSError, KeyError, TypeError, ValueError, ProviderError) as error:
        # Do not serialize arbitrary error messages or provider bodies into CI artifacts.
        try:
            emit_report({"schema_version": 1, "mode": mode, "live_requests_planned": planned,
                         "manifest": manifest, "metrics": {"passed": False}, "cases": [],
                         "error_type": type(error).__name__}, file=args.report)
        except OSError:
            parser.exit(2, "No passing evaluation: report could not be written.\n")
        if isinstance(error, ProviderError):
            parser.exit(2, f"No passing evaluation: {error}\n")
        detail = str(error) if isinstance(error, ValueError) else type(error).__name__
        parser.exit(2, f"No passing evaluation: {detail}\n")


if __name__ == "__main__":
    raise SystemExit(main())
