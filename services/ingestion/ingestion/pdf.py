"""PDF in, passages out. Knows nothing about HTTP or databases."""

from dataclasses import dataclass
from io import BytesIO

from langchain_text_splitters import RecursiveCharacterTextSplitter
from pypdf import PdfReader


class UnreadablePdf(Exception):
    """The PDF cannot be used. The message is shown to the user."""


@dataclass(frozen=True)
class Passage:
    text: str
    page: int


# About 150 words. The overlap keeps a sentence whole when it crosses a cut.
_splitter = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=150)


def read_pages(content: bytes) -> list[str]:
    """Return the text of each page, in order."""
    try:
        pages = [page.extract_text() for page in PdfReader(BytesIO(content)).pages]
    except Exception as error:  # pypdf raises many types on damaged files
        raise UnreadablePdf("The PDF is damaged or password-protected") from error
    # PostgreSQL and the embedding model cannot use NUL characters
    pages = [text.replace("\x00", "") for text in pages]
    if not any(text.strip() for text in pages):
        raise UnreadablePdf("The PDF has no selectable text. It may be a scan")
    return pages


def split_pages(pages: list[str]) -> list[Passage]:
    """Split each page on its own, so every passage has one exact page number."""
    return [
        Passage(text, number)
        for number, page in enumerate(pages, start=1)
        for text in _splitter.split_text(page)
    ]
