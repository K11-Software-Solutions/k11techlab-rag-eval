# K11 RAG Eval User Manual

**Version:** [v0.1.1](https://github.com/K11-Software-Solutions/k11techlab-rag-eval/releases/tag/v0.1.1) | **Distribution:** [GitHub Marketplace](https://github.com/marketplace/actions/k11-rag-eval)

K11 RAG Eval checks whether a retrieval-augmented generation (RAG) answer found the expected evidence, cited the right passages, and actually answered the question. Start with the bundled synthetic benchmark, then use reviewed evidence from your own application.

- [First run](#1-first-run)
- [Use it on pull requests](#2-use-it-on-pull-requests)
- [Read the scorecard](#3-read-the-scorecard)
- [Bring your own benchmark](#4-bring-your-own-benchmark)
- [Make the check required](#5-make-the-check-required)
- [Run live generation and judging](#6-run-live-generation-and-judging)
- [Troubleshooting](#7-troubleshooting)

## 1. First Run

Use Python 3.11 or newer. The offline demo needs no third-party Python packages, OpenAI key, or model calls. From a terminal where you want the demo checkout:

```sh
git clone --branch v0.1.1 --depth 1 https://github.com/K11-Software-Solutions/k11techlab-rag-eval.git
cd k11techlab-rag-eval
python -B run_rag_eval.py --report reports/baseline.json
python -B run_rag_eval.py --regressed --report reports/regressed.json
```

The baseline should exit `0`. The second command should exit `1`: it's a negative control, a deliberately bad replay that proves the gate can reject a regression. Running it does not change the baseline fixtures.

| Bundled replay | Cases passed | Expected chunks found | Supported claims | Flagged claims |
| --- | ---: | ---: | ---: | ---: |
| Baseline | 6/6 | 6/6 | 8/8 | 0/8 |
| Known regression | 2/6 | 6/6 | 5/8 | 3/8 |

In the bad replay, retrieval still finds the correct refund policy, but the saved response says **30 days** instead of **14 days**. The report identifies a contradicted claim. Other failed cases include an invented benefit, an incomplete answer, and a response that should have abstained.

## 2. Use It on Pull Requests

In your repository, add `.github/workflows/rag-eval.yml`. This starter uses the bundled benchmark. It runs on a GitHub-hosted Ubuntu runner with read-only repository permissions. The full commit SHA pins the published `v0.1.1` code.

```yaml
name: RAG regression gate
on: pull_request
permissions:
  contents: read
jobs:
  rag:
    name: RAG eval (offline)
    runs-on: ubuntu-latest
    timeout-minutes: 5
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          persist-credentials: false
      - uses: K11-Software-Solutions/k11techlab-rag-eval@04b506e6f53d0ba05a95acc52467400550e5f5af # v0.1.1
        with:
          artifact-name: rag-eval-report
```

Open a test PR and look for **RAG eval (offline)** under **Checks**. Open the workflow run for its summary and download **rag-eval-report** under **Artifacts**. The demo evaluates synthetic data, not your PR's application behavior. Configure your own benchmark before making this a merge gate.

## 3. Read the Scorecard

| Signal | What to look at when it changes |
| --- | --- |
| Retrieval recall@3 | Did local retrieval find the required current chunks? Check `retrieved_ids` and `required_evidence_missing` on the failed case. |
| Citation validity | Is the exact cited chunk in that case's retrieved context? `citation_not_retrieved:<n>` points to the one-based answer unit. |
| Faithfulness and flagged claims | Is each claim supported, unsupported, or contradicted by the cited evidence? Read the `units` verdicts and `issues`. A claim can be unsupported by the supplied evidence without being false everywhere. |
| Task completion | Did the reply answer or abstain as expected, and did the completion label pass? Inspect `expected_outcome`, `actual_outcome`, `wrong_outcome`, or `incomplete_answer`. |

**PASS** means every selected case passed. **REJECT** means at least one case failed its checks. **ERROR** means the evaluator could not produce passing evidence, for example because of malformed input. The corresponding CLI exit codes are `0`, `1`, and `2`. The judge-calibration scope has its own agreement and false-support criteria.

The default JSON artifact records case IDs, dispositions, verdicts, and input hashes without answer text or judge explanations. Treat IDs and metadata as potentially sensitive. The Action tries to publish the scorecard and upload the report even on a failed evaluation; the artifact is retained for seven days when successfully uploaded.

## 4. Bring Your Own Benchmark

Copy the structure of the [bundled data](../data/) into a directory such as `rag-benchmark/` in your application repo. Use approved, non-sensitive fixtures and start with a few cases: a grounded answer, a multi-part answer, and a question that should abstain. The [benchmark reference](benchmark.md) has the required fields and a candidate JSON example.

| File | Role |
| --- | --- |
| `documents.json` | Approved source documents. Current documents enter the local paragraph-level BM25 index; archived documents do not. |
| `golden.json` | Reviewed questions, expected outcomes, required chunk IDs, and expected completion points. Paragraph references look like `refund-policy#1`. |
| `candidate.json` | Captured responses plus reviewed, ordered claim verdicts and a completion flag. The top-level keys must exactly match the golden case IDs. |

In the workflow above, replace the Action's `with:` block with:

```yaml
with:
  data-dir: rag-benchmark
  replay-file: rag-benchmark/candidate.json
  artifact-name: rag-eval-report
```

Paths are relative to the calling repository's checkout. If you specify `data-dir` alone, the runner expects a `replays.json` with a `baseline` map in that directory. A separate `replay-file` takes the case map directly. For multiple jobs or matrix entries, use a distinct `artifact-name` for each upload. Later steps in the same job can use the Action's `report-json` output if you assign the Action step an `id`.

**What PR replay measures:** The Action recomputes local retrieval from the checked-out corpus and checks the saved candidate against that context and the golden cases. It uses the supplied claim and completion labels; it does not run a judge, regenerate a response, or invoke your external chatbot or vector store. When a PR changes a prompt, model, or external pipeline, produce a fresh candidate capture and review its labels, or run a separate trusted live evaluation that exercises the change. Keep evaluation labels, workflows, and golden cases under review so a PR cannot quietly make the test easier.

## 5. Make the Check Required

1. Run the custom benchmark on a test PR and confirm a valid baseline passes. Deliberately exercise a reviewed failing capture in a test branch and confirm the job fails.
2. Once the check has appeared, use a [branch ruleset or protection rule](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/available-rules-for-rulesets#require-status-checks-to-pass-before-merging) for the protected branch. Require the exact check name shown on the PR. In this starter the job name is **RAG eval (offline)**.
3. Verify a red check prevents merging on a test PR subject to the rule. Keep job names unique and avoid path filters that skip required runs. If your repository uses GitHub's merge queue, also configure the workflow for `merge_group`.

The Action makes the check pass or fail. GitHub's repository policy determines whether that check blocks a merge.

## 6. Run Live Generation and Judging

The Marketplace Action always runs offline. For fresh model evidence using the bundled local retriever, use the separate [Live RAG Eval workflow](../.github/workflows/live.yml) in a trusted checkout with write access. If using your own copy of this repository, enable Actions and have this workflow on the default branch. The supplied job only runs on `main`.

Under **Settings > Secrets and variables > Actions**, set `OPENAI_API_KEY` as a secret with an approved provider budget. Set `RAG_GENERATOR_MODEL` and `RAG_JUDGE_MODEL` as repository variables, using different model IDs that support Structured Outputs for generation plus judging. Judge calibration needs only the judge model. Keep the key out of PR workflows and use a protected environment where available.

Open **Actions > Live RAG Eval > Run workflow**, select `main`, and choose:

| Scope | Bundled cases | Maximum requests |
| --- | ---: | ---: |
| `smoke` | One refund question, with one generator and one judge call | 2 |
| `judge-calibration` | Six labeled claims, evaluated by the judge only | 6 |
| `suite` | Six questions, each generated and judged | 12 |

Live requests send inputs to OpenAI and can incur charges. Use approved data. Request caps are not dollar caps. A smoke pass is not a suite pass, and calibration on six examples is not proof that a judge generalizes. For local live commands, see [Run With Live Models](../README.md#run-with-live-models).

## 7. Troubleshooting

| Symptom | What to check |
| --- | --- |
| Demo is green but my app changed | A bundled demo or stale capture doesn't exercise your application. Verify the benchmark paths and use fresh reviewed captures for behavior changes. |
| `replay capture must match the full golden case ID set` | Include all golden IDs exactly once in the candidate map, even if you're running a single case locally. Remove extra or stale IDs. |
| Required chunk missing after a corpus change | Check the current/archived status, paragraph IDs after re-chunking, and which passages the local retriever actually returned. Update gold only when the approved source changes. |
| Check failed but the PR can still merge | Inspect the rule target, exact check name, enforcement mode, and any bypass on the account used for testing. |
| No report or `ERROR` | Confirm the evaluator step started and produced JSON. Check workflow logs for the underlying failure, and verify that Actions artifact uploads are allowed. |
| No **Run workflow** button or the live job is skipped | Check workflow location on the default branch, write access, and that the selected ref is `main` for the included workflow. |
