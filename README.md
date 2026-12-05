# K11 RAG Eval

**Catch grounded-answer regressions before they ship.** K11 RAG Eval is a CLI and GitHub Action that separates retrieval misses, unsupported or contradicted claims, and incomplete answers. Replay reviewed captures on pull requests without model credentials. Run paid generation and an independent model judge on demand.

[User manual](docs/user-manual.md) | [GitHub Marketplace](https://github.com/marketplace/actions/k11-rag-eval)

| Signal | What it tells you |
| --- | --- |
| Retrieval recall@3 | Were the expected current passages in the generator's context? |
| Citation and faithfulness | Did each answer unit rely on its exact cited passage? |
| Flagged claim rate | How many units were unsupported or contradicted by the evidence? |
| Task completion | Did the response answer or abstain as expected, and cover the required points? |

This is an **offline-first Action**, not a hosted app. It needs no write permission, webhook service, or subscription to run the offline gate. A replay verifies the captured artifacts and current local retrieval; it does not regenerate answers when a PR changes a prompt. Refresh reviewed captures deliberately, and use live runs for fresh model evidence.

## Try It Locally

Use Python 3.11+ from this repository. No third-party packages or API keys are needed for these commands.

```bash
python -B -m unittest discover -v
python -B run_rag_eval.py --report reports/baseline.json
python -B run_rag_eval.py --regressed --report reports/rejected.json  # expected exit 1
```

| Synthetic replay | Cases passed | Retrieval recall@3 | Faithfulness | Flagged claims | Gate |
| --- | ---: | ---: | ---: | ---: | --- |
| Baseline | 6/6 | 6/6 | 8/8 | 0/8 | Pass |
| Known regression | 2/6 | 6/6 | 5/8 | 3/8 | Reject |

The regressed replay demonstrates why good retrieval alone isn't a release signal. Structured output controls format, deterministic checks enforce citation scope and expected outcome, and a judge evaluates the support and completeness of live answers. See the [benchmark format](docs/benchmark.md) to bring your own approved data.

## Offline Pull Request Gate

The repository's [offline workflow](.github/workflows/offline.yml) runs tests, verifies the negative control, and exercises the reusable `action.yml` on PRs and pushes to `main`. No OpenAI secret is read. The Action writes a step-summary scorecard and uploads a metadata-only JSON report, including on quality failure. Set the **Offline tests and RAG gate** check as required on your protected branch where your plan supports it.

Use the `v0.1.1` release below from a GitHub-hosted Linux runner. Pin the verified full release commit SHA for controlled CI.

```yaml
name: RAG regression gate
on: pull_request
permissions:
  contents: read
jobs:
  rag:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          persist-credentials: false
      - uses: K11-Software-Solutions/k11techlab-rag-eval@v0.1.1
        with:
          data-dir: rag-benchmark
          replay-file: rag-benchmark/candidate.json
          artifact-name: rag-eval-report
```

Omit `data-dir` and `replay-file` to try the bundled demo. The Action exposes `report-json` as a runner path for later steps. It fails the job if any selected case fails or evidence is invalid. Its check can complement [K11 Release Gate](https://github.com/K11-Software-Solutions/k11techlab-release-gate-action) and [LLM Eval Agent](https://github.com/K11-Software-Solutions/llm-eval-agent-app); it does not claim those products consume this JSON schema natively.

## Run With Live Models

Create these under **Settings > Secrets and variables > Actions** in this repo:

| Kind | Name | Value |
| --- | --- | --- |
| Repository secret | `OPENAI_API_KEY` | An approved API project key with a budget configured with the provider |
| Repository variable | `RAG_GENERATOR_MODEL` | A permitted [Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs) model ID |
| Repository variable | `RAG_JUDGE_MODEL` | A different permitted Structured Outputs model ID |

In **Actions > Live RAG Eval > Run workflow**, select `main` and one scope:

| Scope | Maximum requests | Result |
| --- | ---: | --- |
| `smoke` | 2 | One generated refund answer and one judge review |
| `judge-calibration` | 6 | Judge-only comparison with separate human-authored claim labels |
| `suite` | 12 | Six questions, one generator and one judge call each |

The [live workflow](.github/workflows/live.yml) only runs on manual dispatch from `main`. It serializes live runs, uses no retries, and supplies the key only to the evaluation step. The main-branch condition is not a substitute for trusted write access: users who can change workflows in a repo with repository secrets can misuse those secrets. On a supported plan, put the key in a protected `rag-live` environment restricted to `main` and reference that environment on the live job. Do not add live credentials to fork or PR validation. [GitHub environment availability](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments)

The same commands work locally after setting the variables and secret in your shell. Never commit a key.

```bash
python -B run_rag_eval.py --live --case refund-window --max-calls 2 --report reports/live-smoke.json
python -B run_rag_eval.py --live --calibrate --max-calls 6 --report reports/judge.json
python -B run_rag_eval.py --live --max-calls 12 --report reports/live-suite.json
```

Live requests go to OpenAI and can incur charges. Scope budgets count requests, not a guaranteed dollar amount; completion-token caps are set separately. Reports omit answer text and judge reasons unless you explicitly pass `--include-text` locally. They still contain IDs, labels, metrics, model IDs, and provider request metadata. Only send approved evidence; reducing report text does not prevent the provider from seeing what you submit.

## Exit Codes and Limits

`0` = selected scope passed. `1` = quality gate rejected. `2` = configuration, data, transport, or schema error. A single smoke pass is not a suite result. The default corpus uses local BM25, not vector search or an external chatbot endpoint. Live calibration evaluates supported, unsupported and contradicted claim labels; a small calibration set does not establish production reliability or score completeness. See the [launch brief](docs/marketplace.md) for product positioning and the release checklist.

## License

[Apache License 2.0](LICENSE).
