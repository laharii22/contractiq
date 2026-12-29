from contractiq.extract import extract_text_from_pdf
from contractiq.llm_client import analyse_contract
from contractiq.risks import RiskReport, detect_risks


def analyse_pdf(pdf_path: str) -> str:
    # Helps in extracting text from the selected PDF
    text = extract_text_from_pdf(pdf_path)

    # Helps in analysing the extracted contract text
    result = analyse_contract(text)

    return result


def detect_pdf_risks(pdf_path: str) -> RiskReport:
    return detect_risks(extract_text_from_pdf(pdf_path))
