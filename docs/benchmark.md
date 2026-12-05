# Bring Your Own RAG Benchmark

Use only approved, non-sensitive documents and reviewed cases. Copy the bundled [data directory](../data) to make a new suite, then replace the synthetic records. Do not copy credentials or production transcripts into the repo.

## Required Inputs

| File | What belongs in it |
| --- | --- |
| `documents.json` | Array of `{id, title, status, text}`. Unique IDs use lowercase letters, digits, and hyphens; `status` is `current` or `archived`. Blank lines in `text` separate paragraphs. IDs such as `refund-policy#1` identify paragraphs and must change in the reference when you re-chunk. |
| `golden.json` | Array of `{id, slice, question, outcome, required_chunks, required_points}`. Expected outcome is `answer` or `abstain`. Answer cases specify approved current evidence and human-reviewed completion points. Abstentions have two empty requirement lists. |
| `replays.json` or a `--replay-file` | Offline only. The bundled format has a `baseline` map and optional `regressed_overrides` used only for the negative-control flag. A separate candidate capture is a top-level map keyed by the full golden case ID set. |
| `judge_calibration.json` | Needed only for calibration. Review isolated questions, `chunk_ids`, one `citation`, one claim `text`, and an `expected_verdict` per `id`. Verdicts are `supported`, `unsupported`, and `contradicted`. |

Candidate replay entry (the key `refund-window` must exist in your golden file):

```json
{
  "refund-window": {
    "answer": {
      "outcome": "answer",
      "units": [
        {"text": "Request within 14 calendar days of purchase.", "citation": "refund-policy#1"},
        {"text": "There is no refund service fee.", "citation": "refund-policy#1"}
      ]
    },
    "judge": {"verdicts": ["supported", "supported"], "complete": true}
  }
}
```

Each answer unit needs one citation and one reviewed verdict, in order. To abstain, use `"outcome": "abstain"` and empty `units` and `verdicts`. Completion is a boolean assessed against the reference, independent of grounding. Schema validation alone cannot prove that your supplied verdict labels are correct. Limit label edits to reviewed changes; do not regenerate both predictions and reference annotations in a way that lets a candidate mark its own answers.

```bash
python -B run_rag_eval.py --data-dir rag-benchmark \
  --replay-file rag-benchmark/candidate.json --report reports/candidate.json
```

## What the Gate Checks

1. Only current documents enter local paragraph BM25; `retrieval_recall_at_3` measures required paragraphs recovered across cases, not general retrieval quality.
2. The exact citation must be present in that case's retrieved context. A model's `supported` verdict cannot waive a missing citation.
3. The judge evaluates claim support and completeness separately. A complete answer with an extra invented detail is still rejected.
4. Expected and observed `answer` / `abstain` outcomes must match. A provider refusal is an error, not an accepted abstention.

The artifact records case, corpus and replay SHA-256 hashes, case IDs, failed checks, verdicts and metrics. In live mode it also records provider request metadata when available. A missing denominator is `null`. Flagged claim rate is unsupported plus contradicted units divided by all answer units; an unsupported statement is not necessarily false outside the corpus.

## Run Lifecycle

- Review the corpus and golden set independently from the current candidate. Re-read the gold labels when a policy changes.
- Replay a current, reviewed capture in CI. A prompt or model change without a refreshed capture is not new behavioral evidence. Put fresh live comparisons on a trusted workflow with an approved provider budget.
- Compare like for like: stable case set, corpus, retrieval version, generator and judge versions, and settings. Inspect slices and sample counts before drawing conclusions from an aggregate.
- Restrict artifact access and use non-sensitive IDs. Omitting response prose by default is data minimization, not a redaction guarantee. Reintroduce full answer text only for explicitly approved debugging.
