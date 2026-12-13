"""Evaluate both retrieval stages against real apply/skip decisions.

Inputs are two CSV files so the eval is reproducible and does not need database
credentials:

* ``matches.csv``: ``job_id,cosine_similarity,llama_score`` exported from
  ``job_matches`` for one resume profile. ``llama_score`` may be blank for jobs that
  stage 2 never rescored.
* ``labels.csv``: ``job_id,label`` where label is ``apply`` or ``skip``, recorded by
  the person reviewing the digest. Only labeled jobs are scored.

Usage::

    python -m evals.retrieval_eval --matches matches.csv --labels labels.csv \
        --out evals/results/latest.md
"""
from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

from evals.metrics import (
    average_precision,
    calibration_table,
    cohen_kappa,
    expected_calibration_error,
    ndcg_at_k,
    precision_at_k,
    recall_at_k,
)

APPLY_LABELS = {"apply", "applied", "1", "yes", "true"}
SKIP_LABELS = {"skip", "skipped", "0", "no", "false"}


@dataclass(frozen=True)
class Candidate:
    job_id: str
    cosine: float
    llm_score: Optional[float]
    applied: bool


def load_candidates(matches_path: Path, labels_path: Path) -> List[Candidate]:
    labels: Dict[str, bool] = {}
    with labels_path.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            value = row["label"].strip().lower()
            if value in APPLY_LABELS:
                labels[row["job_id"].strip()] = True
            elif value in SKIP_LABELS:
                labels[row["job_id"].strip()] = False
            else:
                raise ValueError(f"Unknown label {row['label']!r} for job {row['job_id']}")

    candidates = []
    with matches_path.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            job_id = row["job_id"].strip()
            if job_id not in labels:
                continue
            score = (row.get("llama_score") or "").strip()
            candidates.append(
                Candidate(
                    job_id=job_id,
                    cosine=float(row["cosine_similarity"]),
                    llm_score=float(score) if score else None,
                    applied=labels[job_id],
                )
            )
    return candidates


def evaluate(
    candidates: List[Candidate],
    recall_k: int = 50,
    precision_k: int = 20,
    judge_threshold: float = 60.0,
) -> Dict[str, object]:
    relevant = {c.job_id for c in candidates if c.applied}
    by_cosine = [c.job_id for c in sorted(candidates, key=lambda c: c.cosine, reverse=True)]

    rescored = [c for c in candidates if c.llm_score is not None]
    rescored_relevant = {c.job_id for c in rescored if c.applied}
    by_llm = [c.job_id for c in sorted(rescored, key=lambda c: c.llm_score, reverse=True)]
    rescored_by_cosine = [
        c.job_id for c in sorted(rescored, key=lambda c: c.cosine, reverse=True)
    ]

    judged = [c.llm_score >= judge_threshold for c in rescored]
    actual = [c.applied for c in rescored]

    return {
        "labeled": len(candidates),
        "applied": len(relevant),
        "rescored": len(rescored),
        f"stage1_recall@{recall_k}": recall_at_k(by_cosine, relevant, recall_k),
        "stage1_map": average_precision(by_cosine, relevant),
        # Same rescored pool ordered two ways: did the LLM rerank help over cosine?
        f"stage2_precision@{precision_k}_cosine_order": precision_at_k(
            rescored_by_cosine, rescored_relevant, precision_k
        ),
        f"stage2_precision@{precision_k}_llm_order": precision_at_k(
            by_llm, rescored_relevant, precision_k
        ),
        f"stage2_ndcg@{precision_k}_cosine_order": ndcg_at_k(
            rescored_by_cosine, rescored_relevant, precision_k
        ),
        f"stage2_ndcg@{precision_k}_llm_order": ndcg_at_k(
            by_llm, rescored_relevant, precision_k
        ),
        "judge_threshold": judge_threshold,
        "judge_agreement": (
            sum(1 for j, a in zip(judged, actual) if j == a) / len(actual) if actual else 0.0
        ),
        "judge_kappa": cohen_kappa(judged, actual),
        "judge_ece": expected_calibration_error([c.llm_score for c in rescored], actual),
        "calibration": calibration_table([c.llm_score for c in rescored], actual),
    }


def to_markdown(results: Dict[str, object]) -> str:
    lines = [
        "# Two-stage retrieval evaluation",
        "",
        f"Labeled jobs: {results['labeled']} | applied: {results['applied']} | "
        f"rescored by the LLM: {results['rescored']}",
        "",
        "| Metric | Value |",
        "| --- | ---: |",
    ]
    for key, value in results.items():
        if key in {"labeled", "applied", "rescored", "calibration"}:
            continue
        lines.append(f"| {key} | {value:.3f} |" if isinstance(value, float) else f"| {key} | {value} |")
    lines += ["", "## Calibration (LLM score bucket vs observed apply rate)", "",
              "| Score | Jobs | Apply rate |", "| --- | ---: | ---: |"]
    for bucket, count, rate in results["calibration"]:
        lines.append(f"| {bucket} | {count} | {rate:.2f} |")
    return "\n".join(lines) + "\n"


def main(argv: Optional[List[str]] = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--matches", type=Path, required=True)
    parser.add_argument("--labels", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=Path("evals/results/latest.md"))
    parser.add_argument("--judge-threshold", type=float, default=60.0)
    args = parser.parse_args(argv)

    results = evaluate(load_candidates(args.matches, args.labels), judge_threshold=args.judge_threshold)
    report = to_markdown(results)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(report, encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
