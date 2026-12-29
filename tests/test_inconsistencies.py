from pathlib import Path

import pytest

from contractiq.clauses import segment_clauses
from contractiq.extract import Page, extract_text_from_pdf
from contractiq.inconsistencies import detect_inconsistencies
from contractiq.pipeline import detect_pdf_inconsistencies


def compare(left, right):
    clauses = segment_clauses([
        Page(1, "1. " + left, 0), Page(2, "2. " + right, len(left) + 4),
    ])
    assert len(clauses) == 2
    return detect_inconsistencies(clauses)


def test_sample_termination():
    path = str(Path(__file__).resolve().parents[1] / "data/samples/sample_contract.pdf")
    finding, = detect_pdf_inconsistencies(path)
    assert finding.category == "termination_notice"
    assert "client" in finding.explanation
    assert (finding.first.clause_id, finding.second.clause_id) == ("C0004", "C0007")
    source = extract_text_from_pdf(path)
    for clause, days in [(finding.first, "30"), (finding.second, "60")]:
        assert clause.page_numbers == [1]
        assert source[clause.start:clause.end] == clause.text
        assert days + " days written notice" in " ".join(clause.text.split())


NOTICE = "Either party may terminate this agreement with 30 days written notice."
PAY = "The client shall pay invoices within 14 days of receipt."
CAP = "The provider’s liability is limited to $1,000."
RENEW = "This agreement renews automatically for successive 2-year terms"
OPT = RENEW + " unless the client gives 90 days notice before renewal."


@pytest.mark.parametrize("category,left,right", [
    ("termination_notice", NOTICE, NOTICE.replace("30", "60")),
    ("payment_deadline", PAY, PAY.replace("14", "30")),
    ("payment_deadline", "Payment is due within 30 days.", "Payment is due within 60 days."),
    ("renewal", RENEW + ".", RENEW.replace("2-year", "3-year") + "."),
    ("renewal", RENEW + ".", "This agreement does not renew automatically."),
    ("renewal", OPT, OPT.replace("90", "60")),
    ("liability_limit", CAP, CAP.replace("$1,000", "$500")),
    ("liability_limit", CAP, "The provider's liability is unlimited."),
])
def test_comparable(category, left, right):
    result, = compare(left, right)
    assert result.category == category
    assert result.first.text == "1. " + left
    assert result.second.text == "2. " + right
    assert result.first.page_numbers == [1]
    assert result.second.page_numbers == [2]
    assert "Potential inconsistency" in result.explanation


@pytest.mark.parametrize("left,right", [
    (NOTICE, NOTICE.replace("30", "60")[:-1] + " for breach."),
    (NOTICE, "Except in default, " + NOTICE.replace("30", "60")),
    (NOTICE, OPT),
    (NOTICE, NOTICE.replace("30 days", "60 business days")),
    (NOTICE, NOTICE.replace("30", "60").replace("this agreement", "the order")),
    (PAY, PAY.replace("14", "30").replace("client", "provider")),
    (PAY, PAY.replace("14", "30").replace("invoices", "rent")),
    (PAY, PAY.replace("14", "30").replace("receipt", "delivery")),
    (PAY, PAY.replace("14", "30")[:-1] + " unless disputed."),
    (PAY, PAY.replace("14", "30") + " This applies only to deposits."),
    (PAY, PAY),
    (OPT, OPT.replace("90", "60").replace("client", "provider")),
    (OPT, OPT.replace("90", "60").replace("before renewal", "before expiry")),
    (CAP, CAP.replace("$1,000", "$500").replace("provider", "client")),
    (CAP, CAP.replace("$1,000", "£500")),
    (CAP, CAP.replace("$1,000", "$1000.00")),
    (CAP, CAP.replace("$1,000", "$500 per claim")),
    (CAP, CAP.replace("$1,000", "$500 except for fraud")),
])
def test_exclusions(left, right):
    assert compare(left, right) == []
