# K11 RAG Eval Launch Brief

## Positioning

- **Name:** K11 RAG Eval
- **Tagline:** Catch grounded-answer regressions before they ship.
- **Audience:** Teams shipping document-grounded assistants that need a lightweight CI gate, reproducible failures, and an auditable reason to block a change.

**Short listing copy:** Diagnose retrieval misses, unsupported claims, and incomplete answers in separate checks. Replay reviewed RAG evidence on pull requests without sending data to an LLM. Run live generation and an independent judge manually, using your own provider key and request budget.

**Long listing copy:** RAG failures are easier to fix when retrieval, citation validity, claim grounding, and task completion are not blended into one score. K11 RAG Eval adds a Markdown scorecard and a JSON artifact to GitHub Actions. Offline checks work on reviewed captures with no OpenAI key. An explicit live workflow can generate answers and grade them on current evidence or run a small judge calibration set. Use the bundled synthetic demo to see a known regression rejected, then bring an approved corpus and case set.

## Place in the Product Line

| Tool | Lead with |
| --- | --- |
| [LLM Eval Agent](https://github.com/K11-Software-Solutions/llm-eval-agent-app) | A hosted GitHub App and Check Runs for broader model evaluations. |
| **K11 RAG Eval** | An offline-first Action and CLI for retrieval, citations, claim support, and answer completion. No webhooks or hosted account required for replay. |
| [K11 Release Gate](https://github.com/K11-Software-Solutions/k11techlab-release-gate-action) | A policy-based release decision across evidence sources. Use alongside the RAG check; no native JSON ingestion is claimed here. |

## Demo Script

1. Show the offline scorecard and report artifact on a passing workflow. Highlight the separate retrieval and faithfulness rows.
2. Run the bundled bad replay. Retrieval still recovers every reviewed passage, but 3 of 8 claims are flagged and only 2 of 6 cases pass. The gate rejects it.
3. Open the matching rule, claim, and source ID. Explain why a fabricated contact, contradicted refund window, and missing required fact have different diagnoses.
4. Show the manual workflow and its `smoke`, `suite`, and `judge-calibration` options. Make the number of paid requests explicit. Do not claim live quality until a successful live run is recorded.

## Public Release Checklist

- Confirm organization approval, code ownership, intended distribution terms, and public visibility before publishing a release.
- Run the reusable action from a separate permitted consumer repo. Run a live smoke and calibration with an approved budget, then verify the report has no sensitive values.
- Keep PR replay separate from any workflow with secrets. Use a protected environment for paid evaluation when available. Require review of changes to case labels, criteria, workflow, and runner.
- Review the branding and generate screenshots from real workflow runs with synthetic fixtures. Check the listing name and current [GitHub Marketplace requirements](https://docs.github.com/en/actions/how-tos/create-and-publish-actions/publish-in-github-marketplace). GitHub requires a public action repo, one action metadata file at the root, and publication from a release.
- Publish the Marketplace listing only after the visibility and licensing decision. Add a pinned example and release notes; do not label the tool a hosted app, security certification, or production guarantee.

**Announcement draft:** We built K11 RAG Eval to answer a question a single chatbot score can't: did retrieval fail, did the answer make an unsupported claim, or did it leave the task unfinished? Start with an offline PR check and readable evidence artifact, then opt in to live generation and judge calibration when you need fresh model results.
