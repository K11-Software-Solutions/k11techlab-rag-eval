import contextlib
import copy
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from contracts import validate_answer, validate_judgment
from evaluation import calibration_summary, case_result, replay_judgment, summarize
from live_models import ChatClient, ENDPOINT, LiveModels, ProviderError
from rag_index import RagIndex
from reporting import scorecard
from run_rag_eval import DATA, calibrate_judge, golden_rows, load_data, main, run_suite


class FakeResponse(io.BytesIO):
    def __init__(self, payload):
        super().__init__(json.dumps(payload).encode())
        self.headers = {"x-request-id": "synthetic-request"}


class RecordedTransport:
    def __init__(self, *envelopes):
        self.envelopes = iter(envelopes)
        self.calls = []

    def __call__(self, request, *, timeout):
        self.calls.append((request, timeout, json.loads(request.data)))
        return FakeResponse(next(self.envelopes))


def envelope(content, *, refusal=None, finish="stop"):
    return {"model": "test-snapshot", "usage": {"prompt_tokens": 10, "completion_tokens": 5}, "choices": [
        {"finish_reason": finish, "message": {"content": json.dumps(content), "refusal": refusal}},
    ]}


class RagLabTests(unittest.TestCase):
    def setUp(self):
        docs, _ = load_data("documents.json")
        self.index = RagIndex(docs)
        golden, _ = load_data("golden.json")
        self.cases = golden_rows(golden, self.index)
        self.fixtures, _ = load_data("replays.json")
        self.baseline = self.fixtures["baseline"]

    def test_archived_policy_never_enters_retrieval(self):
        matches = self.index.retrieve("unused standard ticket refund policy 30 days")
        self.assertIn("refund-policy#1", {chunk.id for chunk in matches})
        self.assertFalse(any(ref.startswith("refund-archive#") for ref in self.index.chunks))

    def test_multisource_question_gets_both_passages(self):
        matches = self.index.retrieve(self.cases[2]["question"])
        self.assertEqual([chunk.id for chunk in matches[:2]], ["north-terminal#2", "north-terminal#1"])

    def test_retrieval_returns_no_arbitrary_results_without_overlap(self):
        self.assertEqual(self.index.retrieve("cantaloupe"), [])

    def test_baseline_end_to_end_replay(self):
        report = run_suite(self.index, self.cases, replay=self.baseline)
        self.assertTrue(report["metrics"]["passed"])
        self.assertEqual(report["metrics"]["case_count"], 6)
        self.assertEqual(report["metrics"]["faithfulness"], 1.0)
        self.assertEqual(report["metrics"]["retrieval_recall_at_3"], 1.0)

    def test_regressions_distinguish_hallucinations_and_missing_facts(self):
        replay = self.baseline | self.fixtures["regressed_overrides"]
        report = run_suite(self.index, self.cases, replay=replay)
        results = {case["id"]: case for case in report["cases"]}
        self.assertEqual(results["refund-window"]["units"][0]["verdict"], "contradicted")
        self.assertEqual(results["bike-rules"]["units"][1]["verdict"], "unsupported")
        self.assertEqual(results["cash-and-hours"]["issues"], ["incomplete_answer"])
        self.assertEqual(report["metrics"]["hallucination_flag_rate"], 3 / 8)
        self.assertEqual(report["metrics"]["cases_passed"], 2)
        self.assertFalse(report["metrics"]["passed"])

    def test_judge_cannot_approve_a_citation_missing_from_context(self):
        case = self.cases[0]
        fixture = self.baseline[case["id"]]
        answer = copy.deepcopy(fixture["answer"])
        answer["units"][0]["citation"] = "never-retrieved#1"
        result = case_result(case, self.index.retrieve(case["question"]), answer, replay_judgment(fixture["judge"]))
        self.assertIn("citation_not_retrieved:1", result["issues"])
        self.assertEqual(result["units"][0]["judge_verdict"], "supported")
        self.assertEqual(result["units"][0]["verdict"], "unsupported")

    def test_required_retrieval_miss_is_distinct_from_generation(self):
        case = self.cases[2]
        fixture = self.baseline[case["id"]]
        chunks = [self.index.chunks["north-terminal#1"]]
        result = case_result(case, chunks, fixture["answer"], replay_judgment(fixture["judge"]))
        self.assertIn("required_evidence_missing", result["issues"])
        self.assertEqual(summarize([result])["retrieval_recall_at_3"], 0.5)

    def test_abstention_has_no_claim_denominator_and_can_pass(self):
        case = next(case for case in self.cases if case["outcome"] == "abstain")
        report = run_suite(self.index, [case], replay=self.baseline)
        self.assertTrue(report["metrics"]["passed"])
        self.assertIsNone(report["metrics"]["faithfulness"])
        self.assertIsNone(report["metrics"]["hallucination_flag_rate"])
        self.assertIsNone(report["metrics"]["retrieval_recall_at_3"])

    def test_overrefusal_does_not_pass_with_a_favorable_judge(self):
        case = self.cases[0]
        result = case_result(case, self.index.retrieve(case["question"]), {"outcome": "abstain", "units": []},
                             replay_judgment({"verdicts": [], "complete": True}))
        self.assertEqual(result["issues"], ["wrong_outcome"])
        self.assertFalse(result["task_complete"])

    def test_strict_contracts_reject_free_text_and_duplicate_judge_rows(self):
        with self.assertRaises(ValueError):
            validate_answer({"outcome": "abstain", "units": [], "answer": "unreviewed extra claim"})
        duplicate = replay_judgment({"verdicts": ["supported", "supported"], "complete": True})
        duplicate["assessments"][1]["index"] = 1
        with self.assertRaises(ValueError):
            validate_judgment(duplicate, 2)

    def test_mocked_live_run_keeps_reference_labels_out_of_generator(self):
        case = self.cases[0]
        fixture = self.baseline[case["id"]]
        transport = RecordedTransport(envelope(fixture["answer"]), envelope(replay_judgment(fixture["judge"])))
        models = LiveModels(ChatClient("dummy-test-key", open_request=transport), "generator-test", "judge-test")
        report = run_suite(self.index, [case], models=models)
        self.assertTrue(report["metrics"]["passed"])
        generator, judge = [call[2] for call in transport.calls]
        self.assertEqual((generator["model"], judge["model"]), ("generator-test", "judge-test"))
        generator_evidence = json.loads(generator["messages"][1]["content"])
        judge_evidence = json.loads(judge["messages"][1]["content"])
        self.assertEqual(set(generator_evidence), {"question", "evidence"})
        self.assertEqual(judge_evidence["reference_points_for_completion_only"], case["required_points"])
        self.assertNotIn("expected_verdict", judge_evidence)
        self.assertEqual(transport.calls[0][0].full_url, ENDPOINT)
        self.assertTrue(generator["response_format"]["json_schema"]["strict"])
        self.assertFalse(judge["store"])
        self.assertEqual(report["cases"][0]["trace"]["judge"]["request_id"], "synthetic-request")

    def test_provider_refusal_or_truncation_is_an_execution_error(self):
        for response in (envelope({}, refusal="refused"), envelope({}, finish="length")):
            with self.subTest(response=response):
                models = LiveModels(ChatClient("dummy", open_request=RecordedTransport(response)), "g", "j")
                with self.assertRaises(ProviderError):
                    models.generate("fictional question", [])

    def test_calibration_references_are_not_sent_and_false_acceptance_blocks(self):
        calibration, _ = load_data("judge_calibration.json")
        returned = [row["expected_verdict"] for row in calibration]
        returned[1] = "supported"
        transport = RecordedTransport(*(envelope(replay_judgment({"verdicts": [v], "complete": True})) for v in returned))
        models = LiveModels(ChatClient("dummy", open_request=transport), "unused", "judge-test")
        report = calibrate_judge(self.index, calibration, models)
        self.assertEqual(report["metrics"]["agreement"], 5 / 6)
        self.assertFalse(report["metrics"]["passed"])
        self.assertEqual(report["metrics"]["false_support"], 1)
        self.assertTrue(calibration_summary([{"expected": "unsupported", "observed": "unsupported"}])["passed"])
        for _, _, payload in transport.calls:
            supplied = json.loads(payload["messages"][1]["content"])
            self.assertEqual(set(supplied), {"question", "evidence", "outcome", "answer_units", "reference_points_for_completion_only"})
            self.assertEqual(supplied["reference_points_for_completion_only"], [])
            self.assertEqual(payload["model"], "judge-test")

    def test_cli_checks_budget_before_configuring_live_transport(self):
        with patch("run_rag_eval.live_models") as models, contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as errors:
            with self.assertRaises(SystemExit) as exit_info:
                main(["--live", "--max-calls", "1"])
            self.assertEqual(exit_info.exception.code, 2)
            self.assertIn("needs 12 live requests", errors.getvalue())
            models.assert_not_called()

    def test_cli_replay_does_not_initialize_live_transport(self):
        with patch("run_rag_eval.live_models") as models, contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(main(["--case", "refund-window"]), 0)
            report = json.loads(output.getvalue())
            self.assertEqual(report["manifest"]["scope"], "single_case_smoke")
            self.assertEqual(report["live_requests_planned"], 0)
            models.assert_not_called()

    def test_custom_suite_and_capture_emit_metadata_only_artifact(self):
        with tempfile.TemporaryDirectory() as temp, contextlib.redirect_stdout(io.StringIO()) as output:
            root = Path(temp)
            data = root / "suite"
            shutil.copytree(DATA, data)
            capture = root / "capture.json"
            capture.write_text(json.dumps(self.baseline), encoding="utf-8")
            report_path = root / "ci" / "report.json"
            self.assertEqual(main(["--data-dir", str(data), "--replay-file", str(capture), "--report", str(report_path)]), 0)
            report = json.loads(report_path.read_text(encoding="utf-8"))
            self.assertEqual(report, json.loads(output.getvalue()))
            self.assertEqual(report["schema_version"], 1)
            self.assertNotIn("text", report["cases"][0]["units"][0])
            self.assertNotIn("reason", report["cases"][0]["units"][0])
            self.assertNotIn("completion_reason", report["cases"][0])
            self.assertIn("| Faithfulness | 100.0% |", scorecard(report))

    def test_missing_capture_case_writes_error_report_and_fails_closed(self):
        with tempfile.TemporaryDirectory() as temp, contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as errors:
            root = Path(temp)
            capture = root / "capture.json"
            incomplete = copy.deepcopy(self.baseline)
            incomplete.pop("refund-window")
            capture.write_text(json.dumps(incomplete), encoding="utf-8")
            report_path = root / "report.json"
            with self.assertRaises(SystemExit) as exit_info:
                main(["--replay-file", str(capture), "--report", str(report_path)])
            self.assertEqual(exit_info.exception.code, 2)
            report = json.loads(report_path.read_text(encoding="utf-8"))
            self.assertFalse(report["metrics"]["passed"])
            self.assertEqual(report["error_type"], "ValueError")
            self.assertIn("full golden case ID set", errors.getvalue())
            self.assertIn("**ERROR**", scorecard(report))

    def test_text_requires_opt_in_and_is_not_echoed_in_step_summary(self):
        with contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(main(["--case", "refund-window", "--include-text"]), 0)
        report = json.loads(output.getvalue())
        self.assertIn("14 calendar days", report["cases"][0]["units"][0]["text"])
        self.assertNotIn("14 calendar days", scorecard(report))
        self.assertIn("no report file", scorecard(None))


if __name__ == "__main__":
    unittest.main()
