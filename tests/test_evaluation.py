import json

import pytest
from pypdf import PdfReader

from contractiq.evaluation import (
    DATA, MODES, conflict_counts, conflict_metrics, evaluate, render_pdf, retrieval_metrics,
)
from contractiq.pipeline import detect_pdf_inconsistencies


def load(name):
    return json.loads((DATA / f"{name}.json").read_text())


def test_synthetic_contract_split_and_references():
    dev, test = [load(split)["contracts"] for split in ("dev", "test")]
    contracts = dev + test
    assert len({c["id"] for c in contracts}) == len(contracts) >= 12
    assert len({tuple(c["clauses"]) for c in contracts}) == len(contracts)
    assert sum(len(c["questions"]) for c in contracts) >= 50
    for c in contracts:
        assert len(c["clauses"]) == 6
        ids = {f"C{i:04}" for i in range(1, 7)}
        assert {q["kind"] for q in c["questions"]} == {"direct", "multi", "paraphrase"}
        for q in c["questions"]:
            assert q["relevant"] and set(q["relevant"]) <= ids
            assert (len(set(q["relevant"])) > 1) == (q["kind"] == "multi")
        assert all(r["clause"] in ids for r in c["risks"])
        assert all(a != b and {a, b} <= ids for _, a, b in c["conflicts"])


def test_metrics():
    assert retrieval_metrics(["a", "b", "c"], ["b", "c"], 2) == {
        "precision": .5, "recall": .5, "rr": .5,
    }
    assert retrieval_metrics(["a", "b"], ["b"], 1)["rr"] == .5
    assert retrieval_metrics([], ["a"], 3) == dict(precision=0, recall=0, rr=0)
    assert retrieval_metrics(["a"], ["a"], 3)["precision"] == 1 / 3
    counts = conflict_counts([("x", "b", "a"), ("z", "a", "c")],
                             [("x", "a", "b"), ("y", "a", "c")])
    assert counts == dict(tp=1, fp=1, fn=1)
    assert conflict_metrics([counts])["f1"] == .5
    assert conflict_metrics([])["f1"] == 0


def test_real_two_page_pdf(tmp_path):
    contract = load("dev")["contracts"][0]
    path = tmp_path / "synthetic.pdf"
    render_pdf(contract, path)
    assert len(PdfReader(path).pages) == 2
    assert "liability" in PdfReader(path).pages[1].extract_text()
    finding, = detect_pdf_inconsistencies(str(path))
    assert finding.category == "payment_deadline"


def test_benchmark_offline(tmp_path):
    results = evaluate(load("dev")["contracts"][:1], lambda text: [1, len(text)], tmp_path)
    assert len(results["searches"]) == 15
    assert set(results["retrieval"]) == set(MODES)
    assert all(r["ms"] >= 0 for r in results["searches"])


def test_saved_development_rankings():
    data = {c["id"]: c for c in load("dev")["contracts"]}
    results = load("dev-results")
    assert results["split"] == "dev"
    for mode in MODES:
        rows = [r for r in results["searches"] if r["mode"] == mode]
        assert {(r["contract"], r["question"]) for r in rows} == {
            (name, i) for name, c in data.items() for i in range(1, len(c["questions"]) + 1)
        }
        metrics = results["retrieval"][mode]
        for r in rows:
            q = data[r["contract"]]["questions"][r["question"] - 1]
            expected = retrieval_metrics(r["ranking"], q["relevant"], results["k"])
            assert all(r[key] == value for key, value in expected.items())
        for metric, key in [("precision_at_k", "precision"), ("recall_at_k", "recall"),
                            ("mrr", "rr"), ("mean_ms", "ms")]:
            assert metrics[metric] == pytest.approx(sum(r[key] for r in rows) / len(rows))
    counts = [conflict_counts(r["predicted"], data[r["contract"]]["conflicts"])
              for r in results["conflicts"]]
    assert conflict_metrics(counts) == results["inconsistency"]
