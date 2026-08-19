import uuid
from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass
class ExtractedSection:
    id: uuid.UUID
    ordinal: int
    title: str
    level: int
    text: str = ""
    parent_id: uuid.UUID | None = None
    docling_ref: str | None = None
    page_start: int | None = None
    page_end: int | None = None
    provenance: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class ExtractedTable:
    ordinal: int
    docling_ref: str | None
    caption: str | None
    page_start: int | None
    page_end: int | None
    headers: list[Any]
    structured_data: list[Any]
    markdown: str
    provenance: list[dict[str, Any]]
    section_id: uuid.UUID | None = None


@dataclass
class ExtractedChunk:
    ordinal: int
    raw_text: str
    contextualized_text: str
    token_count: int
    headings: list[str]
    captions: list[str]
    page_numbers: list[int]
    doc_item_refs: list[str]
    section_id: uuid.UUID | None = None


@dataclass
class ParsedDocument:
    page_count: int
    metadata: dict[str, Any]
    docling_relative_path: str
    sections: list[ExtractedSection]
    tables: list[ExtractedTable]
    chunks: list[ExtractedChunk]


class DocumentParser(Protocol):
    def parse(self, document_id: uuid.UUID, title: str, source_path: str) -> ParsedDocument: ...


def provenance_payload(item: Any) -> tuple[list[dict[str, Any]], int | None, int | None]:
    payload = [entry.model_dump(mode="json") for entry in getattr(item, "prov", [])]
    pages = sorted(
        {int(entry.get("page_no")) for entry in payload if entry.get("page_no") is not None}
    )
    return payload, (pages[0] if pages else None), (pages[-1] if pages else None)


def append_pages(section: ExtractedSection, item: Any) -> None:
    provenance, start, end = provenance_payload(item)
    section.provenance.extend(provenance)
    if start is not None:
        section.page_start = start if section.page_start is None else min(section.page_start, start)
    if end is not None:
        section.page_end = end if section.page_end is None else max(section.page_end, end)
