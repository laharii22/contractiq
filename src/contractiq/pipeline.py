from pydantic import BaseModel, Field, computed_field

from contractiq.clauses import pages_for_span, segment_clauses
from contractiq.extract import extract_pages, extract_text_from_pdf, join_pages
from contractiq.inconsistencies import PotentialInconsistency, detect_inconsistencies
from contractiq.llm_client import analyse_contract
from contractiq.risks import EvidenceIndex, RiskFinding, RiskReport, detect_risks


def analyse_pdf(pdf_path: str) -> str:
    # Helps in extracting text from the selected PDF
    text = extract_text_from_pdf(pdf_path)

    # Helps in analysing the extracted contract text
    result = analyse_contract(text)

    return result


class SourceReference(BaseModel):
    clause_ids: list[str]
    page_numbers: list[int]
    start: int
    end: int


class PdfFinding(RiskFinding):
    sources: list[SourceReference] = Field(min_length=1)

    @computed_field
    @property
    def ambiguous(self) -> bool:
        return len(self.sources) > 1


class PdfRiskReport(RiskReport):
    risks: list[PdfFinding] = Field(repr=False)


def detect_pdf_risks(pdf_path: str) -> PdfRiskReport:
    pages = extract_pages(pdf_path)
    text = join_pages(pages)
    report = detect_risks(text)
    clauses = segment_clauses(pages)
    evidence = EvidenceIndex(text)
    findings = []
    for risk in report.risks:
        sources = [
            SourceReference(
                clause_ids=[c.clause_id for c in clauses if c.start < end and c.end > start],
                page_numbers=pages_for_span(pages, start, end),
                start=start,
                end=end,
            )
            for start, end in evidence.matches(risk.evidence)
        ]
        findings.append(PdfFinding(**risk.model_dump(), sources=sources))
    return PdfRiskReport(risks=findings, rejected_findings=report.rejected_findings)


def detect_pdf_inconsistencies(pdf_path: str) -> list[PotentialInconsistency]:
    """Review comparable terms locally, without requesting AI analysis."""
    return detect_inconsistencies(segment_clauses(extract_pages(pdf_path)))
