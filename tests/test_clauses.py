import json
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from contractiq.clauses import segment_clauses
from contractiq.extract import Page, extract_pages, extract_text_from_pdf, join_pages
from contractiq.pipeline import detect_pdf_risks
from contractiq.risks import RiskResponseError


SAMPLE = str(Path(__file__).resolve().parents[1] / "data/samples/sample_contract.pdf")


@pytest.fixture
def pdf():
    with patch("contractiq.extract.PdfReader") as reader:
        def load(*texts):
            reader.return_value.pages = [Mock(extract_text=Mock(return_value=t)) for t in texts]
            return extract_pages(SAMPLE)
        yield load


@pytest.fixture
def analyse():
    with patch("contractiq.llm_client.create_client") as client:
        def run(quote, **extra):
            finding = dict(category="payment", severity="medium", evidence=quote,
                           explanation="Late fees apply.", recommendation="Cap fees.", **extra)
            block = Mock(type="text", text=json.dumps({"risks": [finding]}))
            client.return_value.messages.create.return_value = Mock(
                stop_reason="end_turn", content=[block]
            )
            return detect_pdf_risks(SAMPLE)
        yield run


def test_sample(analyse):
    pages = extract_pages(SAMPLE)
    clauses = segment_clauses(pages)
    text = extract_text_from_pdf(SAMPLE)
    assert join_pages(pages) == text
    assert clauses == segment_clauses(extract_pages(SAMPLE))
    assert len({c.clause_id for c in clauses}) == len(clauses) == 7
    assert all(text[c.start:c.end] == c.text for c in clauses)
    risk, = analyse("Late payments will incur interest of 5% per month.").risks
    ref, = risk.sources
    assert not risk.ambiguous
    assert ref.page_numbers == [1]
    assert ref.clause_ids == [clauses[2].clause_id]
    assert clauses[2].text.startswith("2.Payment.")
    assert text[ref.start:ref.end] == risk.evidence


def test_boundaries(pdf):
    pages = pdf("PAYMENT TERMS\n\nFees apply.\n\nPayment is due.\nSection 2 Liability\n"
                "Limits apply.\n2.1 Exceptions\nNo exceptions.\n(a) No refunds.")
    assert [c.text for c in segment_clauses(pages)] == [
        "PAYMENT TERMS\n\nFees apply.", "Payment is due.",
        "Section 2 Liability\nLimits apply.", "2.1 Exceptions\nNo exceptions.",
        "(a) No refunds.",
    ]


def test_continuation_and_blank_page(pdf, analyse):
    pages = pdf("1. Fees\nPayment is due", None, "within 30 days.\n2. Notice\nNotify us.")
    assert pages[1].text == ""
    first, second = segment_clauses(pages)
    assert first.page_numbers == [1, 3]
    assert second.page_numbers == [3]
    ref, = analyse("Payment is due within 30 days.").risks[0].sources
    assert ref.page_numbers == [1, 3]
    assert ref.clause_ids == [first.clause_id]
    assert analyse("within 30 days.").risks[0].sources[0].page_numbers == [3]


def test_multiple_clauses_in_one_quote(pdf, analyse):
    pdf("1. Fees\nFees apply.\n2. Refunds\nNone allowed.")
    risk, = analyse("Fees apply. 2. Refunds None allowed.").risks
    assert not risk.ambiguous
    assert risk.sources[0].clause_ids == ["C0001", "C0002"]


def test_repeated_evidence(pdf, analyse):
    pages = pdf("1. Fees\nClient’s obligation. Client’s obligation.", "2. Fees\nClient's obligation.")
    risk, = analyse("Client's obligation.").risks
    assert risk.model_dump()["ambiguous"]
    assert [s.page_numbers for s in risk.sources] == [[1], [1], [2]]
    assert [s.clause_ids for s in risk.sources] == [["C0001"], ["C0001"], ["C0002"]]
    assert len({s.start for s in risk.sources}) == 3
    assert all(join_pages(pages)[s.start:s.end].startswith("Client") for s in risk.sources)


def test_model_cannot_assign_sources(analyse):
    with pytest.raises(RiskResponseError):
        analyse("Late payments will incur interest of 5% per month.", sources=[])


def test_paragraph_after_short_numbered_sentence(pdf):
    clauses = segment_clauses(pdf("1. Fees apply.\n\nPayment is due."))
    assert [c.text for c in clauses] == ["1. Fees apply.", "Payment is due."]
