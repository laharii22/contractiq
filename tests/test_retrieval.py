import json
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from contractiq.clauses import Clause
from contractiq.pipeline import answer_question, index_pdf
from contractiq.retrieval import ClauseIndex


SAMPLE = str(Path(__file__).resolve().parents[1] / "data/samples/sample_contract.pdf")


def embedding(text):
    words = text.lower().split()
    if "interest" in words or "penalty" in words:
        return [3, 0]
    if "fees" in words:
        return [1, 1]
    return [0, 1]


@pytest.fixture
def index():
    texts = ["fees fees", "interest fees apply", "private unrelated clause"]
    return ClauseIndex([
        Clause(str(i), text, 0, len(text), [i]) for i, text in enumerate(texts, 1)
    ], embedding)


def test_keyword(index):
    hits = index.search("FEES?", mode="keyword")
    assert [h.clause.clause_id for h in hits] == ["1", "2"]
    assert hits[0].score > hits[1].score > 0
    assert index.search("penalty", mode="keyword") == []
    assert index.vectors is None


def test_semantic(index):
    hits = index.search("penalty", mode="semantic")
    assert [h.clause.clause_id for h in hits] == ["2", "1"]
    assert hits[0].score == pytest.approx(1)
    assert hits[1].score == pytest.approx(2 ** -0.5)


def test_rrf_before_cutoff(index):
    hits = index.search("fees penalty", k=1)
    assert len(hits) == 1
    assert hits[0].score == pytest.approx(1 / 61 + 1 / 62)
    assert hits[0].clause.clause_id == "1"  # tied ranks use document order


@pytest.mark.parametrize("mode", ["keyword", "semantic", "hybrid"])
def test_sample(mode):
    index = index_pdf(SAMPLE, embedding)
    hit, = index.search("late interest", mode=mode, k=1)
    assert hit.clause.clause_id == "C0003"
    assert hit.clause.page_numbers == [1]
    assert "5%" in hit.clause.text


@patch("contractiq.pipeline.request_message")
def test_targeted_question(request, index):
    request.return_value = Mock(stop_reason="end_turn", content=[Mock(type="text", text="See 2.")])
    result = answer_question(index, "penalty", k=1)
    assert result.answer == "See 2."
    assert result.context[0].clause.clause_id == "2"
    assert json.loads(request.call_args.args[0]) == {
        "question": "penalty",
        "clauses": [{"id": "2", "pages": [2], "text": "interest fees apply"}],
    }
    request.return_value.stop_reason = "max_tokens"
    with pytest.raises(RuntimeError):
        answer_question(index, "penalty")


@patch("contractiq.pipeline.request_message")
def test_no_context(request):
    assert not answer_question(ClauseIndex([], embedding), "fees").context
    request.assert_not_called()


def test_bad_inputs(index):
    with pytest.raises(ValueError):
        index.search(" ")
    with pytest.raises(ValueError):
        index.search("fees", k=0)
    with pytest.raises(ValueError):
        ClauseIndex(index.clauses, lambda _: [0, 0]).search("fees")


@patch("contractiq.pipeline.MiniLM")
def test_lazy_model_and_cached_clause_vectors(model):
    model.return_value.side_effect = embedding
    index = index_pdf(SAMPLE)
    index.search("interest", mode="keyword")
    model.assert_not_called()
    index.search("interest")
    index.search("penalty")
    model.assert_called_once_with()
    assert model.return_value.call_count == len(index.clauses) + 2
