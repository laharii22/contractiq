import re
from dataclasses import dataclass

from contractiq.extract import Page, join_pages


@dataclass(frozen=True)
class Clause:
    clause_id: str
    text: str
    start: int
    end: int
    page_numbers: list[int]


def pages_for_span(pages: list[Page], start: int, end: int) -> list[int]:
    return [
        page.number for page in pages
        if page.start < end and page.end > start
        and page.text[max(0, start - page.start):end - page.start].strip()
    ]


_NUMBER = re.compile(r"^(?:\d+(?:\.\d+)*[.)](?!\d)|\d+(?:\.\d+)+\s|\([a-z0-9]+\)\s)", re.I)
_SECTION = re.compile(r"^(?:section|article|clause)\s+(?:\d+|[IVXLCDM]+)\b", re.I)


def _boundaries(page: Page):
    lines = list(re.finditer(r"(?m)^[ \t]*([^\s][^\r\n]*)", page.text))
    # Some PDF producers emit a blank line between every pair of words.
    fragmented = len(lines) >= 8 and sum(
        len(line[1].split()) == 1 for line in lines
    ) > 0.8 * len(lines)
    previous = None
    heading = False
    for line in lines:
        value = line[1].strip()
        numbered = _NUMBER.match(value) or _SECTION.match(value)
        title = (not fragmented and len(value.split()) <= 8
                 and not value.endswith((".", "!", "?"))
                 and (value.isupper() or value.rstrip(":").istitle()))
        paragraph = (previous is not None and not heading and not fragmented
                     and page.text[previous.end():line.start()].count("\n") >= 2)
        if numbered or title or paragraph:
            yield page.start + line.start(1)
        heading = bool(title or (
            numbered and len(value.split()) <= 4 and not value.endswith((".", "!", "?"))
        ))
        previous = line


def segment_clauses(pages: list[Page]) -> list[Clause]:
    """Split at structural boundaries, never solely because a page ended."""
    text = join_pages(pages)
    starts = [0, *(offset for page in pages for offset in _boundaries(page))]
    clauses = []
    for start, end in zip(starts, starts[1:] + [len(text)]):
        raw = text[start:end]
        if not raw.strip():
            continue
        start += len(raw) - len(raw.lstrip())
        end -= len(raw) - len(raw.rstrip())
        clauses.append(Clause(
            f"C{len(clauses) + 1:04d}", text[start:end], start, end,
            pages_for_span(pages, start, end),
        ))
    return clauses
