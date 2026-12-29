import json
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from contractiq.extract import Page
from contractiq.pipeline import detect_pdf_risks
from contractiq.risks import RiskResponseError, detect_risks


QUOTE = "The buyer must pay £100\nper day of delay."
FINDING = {
    "category": "payment",
    "severity": "high",
    "evidence": QUOTE,
    "explanation": "The buyer faces uncapped late fees.",
    "recommendation": "Cap total late fees.",
}


@pytest.fixture
def api():
    with patch("contractiq.llm_client.create_client") as client:
        create = client.return_value.messages.create
        create.return_value = Mock(
            stop_reason="end_turn",
            content=[Mock(type="text", text='{"risks":[]}')],
        )
        yield create


@pytest.mark.parametrize("category,severity", [
    ("payment", "high"), ("liability", "medium"), ("termination", "low"),
    ("automatic renewal", "medium"), ("confidentiality", "low"),
    ("indemnity", "high"),
])
def test_supported_fields(api, category, severity):
    finding = dict(FINDING, category=category, severity=severity)
    api.return_value.content[0].text = json.dumps({"risks": [finding]})
    contract = "Terms\n" + QUOTE
    report = detect_risks(contract)
    assert report.risks[0].model_dump() == finding
    args = api.call_args.kwargs
    assert args["messages"] == [{"role": "user", "content": contract}]
    assert category in args["system"]


def test_pdf_without_findings(api):
    with patch("contractiq.pipeline.extract_pages", return_value=[Page(1, QUOTE, 0)]):
        report = detect_pdf_risks("example.pdf")
    assert report.status == "complete"
    assert report.risks == report.rejected_findings == []
    api.assert_called_once()


def test_blank_contract(api):
    with pytest.raises(ValueError, match="empty"):
        detect_risks("  ")
    api.assert_not_called()


@pytest.mark.parametrize("payload", [
    "bad JSON", '{"risks":[', "{}", '{"risks":null}', '{"risks":[{}]}',
    *[json.dumps({"risks": [dict(FINDING, **change)]}) for change in [
        {"category": "other"}, {"severity": "critical"}, {"evidence": " "},
        {"explanation": ""}, {"recommendation": None}, {"extra": True},
    ]],
])
def test_invalid_payload(api, payload):
    api.return_value.content[0].text = payload
    with pytest.raises(RiskResponseError, match="Invalid"):
        detect_risks(QUOTE)


@pytest.mark.parametrize("quote", ["Invented", QUOTE.replace("must ", "")])
def test_keep_verified_finding_on_unmatched_evidence(api, quote):
    api.return_value.content[0].text = json.dumps({
        "risks": [FINDING, dict(FINDING, evidence=quote)]
    })
    report = detect_risks(QUOTE)
    assert report.status == "partial"
    assert [risk.model_dump() for risk in report.risks] == [FINDING]
    rejected, = report.rejected_findings
    assert rejected.finding_number == 2
    assert rejected.reason == "unmatched_evidence"
    assert rejected.finding.evidence == quote


@pytest.mark.parametrize("content", [[], [Mock(type="tool_use")], [Mock(), Mock()]])
def test_unexpected_blocks(api, content):
    api.return_value.content = content
    with pytest.raises(RiskResponseError):
        detect_risks(QUOTE)


def test_truncation_even_with_valid_json(api):
    api.return_value.stop_reason = "max_tokens"
    with pytest.raises(RiskResponseError, match="Incomplete"):
        detect_risks(QUOTE)


def test_summary_baseline(api):
    from contractiq.llm_client import analyse_contract

    api.return_value.content[0].text = "Summary"
    assert analyse_contract(QUOTE) == "Summary"
    args = api.call_args.kwargs
    assert args["max_tokens"] == 100
    assert "Summarise" in args["messages"][0]["content"]
    assert "system" not in args


def test_space_matches_line_break_and_returns_source(api):
    finding = dict(FINDING, evidence=QUOTE.replace("\n", " "))
    api.return_value.content[0].text = json.dumps({"risks": [finding]})
    assert detect_risks(QUOTE).risks[0].evidence == QUOTE


SAMPLE = Path(__file__).resolve().parents[1] / "data/samples/sample_contract.pdf"
LIVE_QUOTES = [
    ("payment", "Late payments will incur interest of 5% per month."),
    ("liability", "The client accepts unlimited liability for any loss arising "
     "from use of the service. The provider's liability is limited to $100."),
    ("termination", "To end this agreement the client must give at least "
     "60 days written notice."),
    ("automatic renewal", "This agreement renews automatically for successive "
     "2-year terms unless the client gives 90 days notice before the end of the term."),
    ("liability", "The provider's liability is limited to $100."),
]


@pytest.mark.parametrize("wrapper", ["{}", "```json\n{}\n```", "```\r\n{}\r\n```"])
def test_live_quotes_against_sample_pdf(api, wrapper):
    from contractiq.extract import extract_text_from_pdf

    source = extract_text_from_pdf(str(SAMPLE))
    findings = [dict(FINDING, category=c, evidence=q) for c, q in LIVE_QUOTES]
    api.return_value.content[0].text = wrapper.format(json.dumps({"risks": findings}))
    report = detect_pdf_risks(str(SAMPLE))
    assert api.call_args.kwargs["messages"][0]["content"] == source
    assert report.status == "complete"
    assert report.rejected_findings == []
    assert len(report.risks) == len(findings)
    for risk, (_, quote) in zip(report.risks, LIVE_QUOTES):
        assert risk.evidence in source
        assert " ".join(risk.evidence.split()) == quote.replace("'", "’")


@pytest.mark.parametrize("payload", [
    '```json\n{"risks":[]}','```json\n{"risks":[\n```',
    '```python\n{"risks":[]}\n```', 'Intro\n```json\n{"risks":[]}\n```',
    '```json\n{"risks":[]}\n```\nExtra',
    '```json\n{"risks":[]}\n```\n```json\n{"risks":[]}\n```',
    '{"risks":[]} {"risks":[]}', '```json\n{"risks":[{}]}\n```',
])
def test_invalid_response_envelope(api, payload):
    api.return_value.content[0].text = payload
    with pytest.raises(RiskResponseError, match="Invalid"):
        detect_risks(QUOTE)


@pytest.mark.parametrize("quote", [
    "The client agrees to arbitration.",
    LIVE_QUOTES[0][1].replace("5%", "15%"),
    LIVE_QUOTES[2][1].replace("at least ", ""),
    LIVE_QUOTES[2][1].replace("must", "must not"),
    LIVE_QUOTES[3][1].replace("90", "9"),
    LIVE_QUOTES[1][1].replace("unlimited", "limited"),
    "limited liability for any loss arising from use of the service.",
    "00.",
])
def test_reject_altered_sample_quotes(api, quote):
    api.return_value.content[0].text = json.dumps({"risks": [dict(FINDING, evidence=quote)]})
    report = detect_pdf_risks(str(SAMPLE))
    assert report.status == "failed"
    assert report.risks == []
    assert report.rejected_findings[0].reason == "unmatched_evidence"


@pytest.mark.parametrize("include_valid", [True, False])
def test_checks_all_findings_and_redacts_rejections(api, caplog, include_valid):
    bad = dict(FINDING, evidence="Private fabricated clause")
    findings = [bad, bad]
    if include_valid:
        findings.append(FINDING)
    api.return_value.content[0].text = json.dumps({"risks": findings})
    report = detect_risks(QUOTE)
    output = report.model_dump()
    assert output["status"] == ("partial" if include_valid else "failed")
    assert output["risks"] == ([FINDING] if include_valid else [])
    assert output["rejected_findings"] == [
        {"finding_number": number, "reason": "unmatched_evidence"}
        for number in (1, 2)
    ]
    assert bad["evidence"] not in report.model_dump_json()
    for content in (bad["evidence"], "The buyer must pay"):
        assert content not in repr(report)
        assert content not in caplog.text


@pytest.mark.parametrize("extra", [{"status": "complete"}, {"rejected_findings": []}])
def test_model_cannot_supply_validation_results(api, extra):
    api.return_value.content[0].text = json.dumps({"risks": [FINDING], **extra})
    with pytest.raises(RiskResponseError):
        detect_risks(QUOTE)


def test_schema_error_still_invalidates_response(api):
    api.return_value.content[0].text = json.dumps({"risks": [FINDING, {}]})
    with pytest.raises(RiskResponseError):
        detect_risks(QUOTE)
