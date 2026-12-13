import math

import pytest

from evals.metrics import (
    average_precision,
    calibration_table,
    cohen_kappa,
    expected_calibration_error,
    ndcg_at_k,
    precision_at_k,
    recall_at_k,
)
from evals.retrieval_eval import Candidate, evaluate, load_candidates, to_markdown


def test_recall_and_precision_at_k():
    ranked = ["a", "b", "c", "d"]
    relevant = {"b", "d", "z"}
    assert recall_at_k(ranked, relevant, 2) == pytest.approx(1 / 3)
    assert recall_at_k(ranked, relevant, 4) == pytest.approx(2 / 3)
    assert precision_at_k(ranked, relevant, 2) == pytest.approx(0.5)
    assert precision_at_k([], relevant, 5) == 0.0
    assert recall_at_k(ranked, set(), 2) == 0.0


def test_ndcg_rewards_relevant_items_ranked_higher():
    relevant = {"a"}
    assert ndcg_at_k(["a", "b"], relevant, 2) == pytest.approx(1.0)
    assert ndcg_at_k(["b", "a"], relevant, 2) == pytest.approx(1 / math.log2(3))
    assert ndcg_at_k(["b", "c"], relevant, 2) == 0.0


def test_average_precision():
    assert average_precision(["a", "x", "b"], {"a", "b"}) == pytest.approx((1 + 2 / 3) / 2)


def test_cohen_kappa_perfect_and_chance():
    assert cohen_kappa([True, False, True], [True, False, True]) == pytest.approx(1.0)
    assert cohen_kappa([True, True, False, False], [True, False, True, False]) == pytest.approx(0.0)
    with pytest.raises(ValueError):
        cohen_kappa([True], [True, False])


def test_calibration_and_ece():
    scores = [10, 15, 90, 95]
    labels = [False, False, True, True]
    table = calibration_table(scores, labels, bins=5)
    assert table == [("0-20", 2, 0.0), ("80-100", 2, 1.0)]
    assert expected_calibration_error(scores, labels, bins=5) == pytest.approx(0.5 * 0.125 + 0.5 * 0.075)


def test_llm_rerank_is_compared_on_the_same_pool():
    candidates = [
        Candidate("1", cosine=0.9, llm_score=20, applied=False),
        Candidate("2", cosine=0.8, llm_score=90, applied=True),
        Candidate("3", cosine=0.7, llm_score=None, applied=True),
    ]
    results = evaluate(candidates, recall_k=1, precision_k=1)
    assert results["labeled"] == 3
    assert results["rescored"] == 2
    assert results["stage1_recall@1"] == 0.0
    assert results["stage2_precision@1_cosine_order"] == 0.0
    assert results["stage2_precision@1_llm_order"] == 1.0
    assert results["judge_agreement"] == 1.0
    assert "Two-stage retrieval evaluation" in to_markdown(results)


def test_load_candidates_skips_unlabeled_and_rejects_unknown_labels(tmp_path):
    matches = tmp_path / "matches.csv"
    matches.write_text(
        "job_id,cosine_similarity,llama_score\n1,0.9,80\n2,0.5,\n3,0.4,30\n", encoding="utf-8"
    )
    labels = tmp_path / "labels.csv"
    labels.write_text("job_id,label\n1,apply\n2,skip\n", encoding="utf-8")
    loaded = load_candidates(matches, labels)
    assert [c.job_id for c in loaded] == ["1", "2"]
    assert loaded[1].llm_score is None

    labels.write_text("job_id,label\n1,maybe\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load_candidates(matches, labels)
