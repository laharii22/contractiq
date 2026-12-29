from dataclasses import dataclass
from pathlib import Path

from pypdf import PdfReader


@dataclass(frozen=True)
class Page:
    number: int
    text: str
    start: int

    @property
    def end(self) -> int:
        return self.start + len(self.text)


def extract_pages(pdf_path: str) -> list[Page]:
    """Offsets refer to the original newline-joined PDF text."""
    path = Path(pdf_path)
    if not path.exists():
        raise FileNotFoundError(f"File not found: {path}")

    pages = []
    offset = 0
    for number, page in enumerate(PdfReader(path).pages, 1):
        text = page.extract_text() or ""
        pages.append(Page(number, text, offset))
        offset += len(text) + 1
    return pages


def join_pages(pages: list[Page]) -> str:
    return "\n".join(page.text for page in pages)


def extract_text_from_pdf(pdf_path: str) -> str:
    return join_pages(extract_pages(pdf_path))


if __name__ == "__main__":
    import sys

    print(extract_text_from_pdf(sys.argv[1])[:1000])
