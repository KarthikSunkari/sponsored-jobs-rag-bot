# Evaluating the two-stage retrieval pipeline

The matcher has two stages: pgvector recall (cosine similarity, top 50) and a Groq
GPT-OSS 20B rescoring pass (top 20). Each stage can fail differently, so each is
measured separately against the only ground truth that matters for this tool: the
jobs I actually decided to apply to.

## Labels

Every digest I review produces labels for free: `apply` or `skip`.

1. `python -m evals.export_matches --profile SDE --out-dir evals/data` exports the
   scored matches and a `labels_template.csv` with title, company and URL.
2. Fill the `label` column as I review, then save it as `evals/data/labels.csv`.
   Label the decision I actually made, never the model's score.
3. CSVs are gitignored, so personal decisions stay out of the repository; only the
   aggregate report is committed.

## Metrics

| Stage | Metric | Question it answers |
| --- | --- | --- |
| 1 · vector recall | recall@50, MAP | Do jobs I'd apply to make it into the candidate pool, and how high? |
| 2 · LLM rerank | precision@20 and nDCG@20, LLM order vs cosine order on the same pool | Does the rerank put my applies higher than cosine alone would? |
| 2 · LLM as judge | agreement and Cohen's kappa at the 60-point digest threshold | Does a "60+" score match my own apply decision beyond chance? |
| 2 · confidence | calibration table and expected calibration error | When the model scores a job 90, do I apply about 90% of the time? |

Run:

```bash
python -m evals.retrieval_eval --matches evals/data/matches.csv \
    --labels evals/data/labels.csv --out evals/results/latest.md
pytest tests/test_eval_metrics.py
```

## Known biases, stated up front

- **Selection bias in stage 1.** I can only label jobs the pipeline showed me, so
  recall@50 is measured within the retrieved pool, not against every job on the
  market. Adding a sample of unretrieved jobs (random draws below the similarity
  threshold) to the labeling sheet is the fix, and is on the roadmap.
- **One rater.** Labels reflect one person's preferences, including sponsorship and
  location constraints. That is the point of a personal tool, but kappa is
  agreement with me, not with a general notion of relevance.
- **Skipped is not irrelevant.** I sometimes skip good matches for time. Labels
  record what I did; the notes column can capture why.

## Status

- [x] Metric library with unit tests (`evals/metrics.py`, `tests/test_eval_metrics.py`)
- [x] CSV-based evaluator and Markdown report (`evals/retrieval_eval.py`)
- [x] Export and labeling sheet (`evals/export_matches.py`)
- [ ] First labeled batch (target: 200+ decisions) and committed report
- [ ] Random below-threshold sample to measure true stage-1 recall
- [ ] Threshold sweep for the digest cutoff using the calibration results
- [ ] Eval run in GitHub Actions on a frozen, anonymized label snapshot
