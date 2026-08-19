import logging
import os
import uuid
from typing import Any

from corpusdelta.core.config import Settings
from corpusdelta.services.extraction import (
    ExtractedChunk,
    ExtractedSection,
    ExtractedTable,
    ParsedDocument,
    append_pages,
    provenance_payload,
)
from corpusdelta.services.storage import DocumentStorage

logger = logging.getLogger(__name__)


class DeterministicIngestionError(RuntimeError):
    pass


class TokenizerUnavailableError(DeterministicIngestionError):
    pass


class DoclingDocumentParser:
    def __init__(self, settings: Settings, storage: DocumentStorage) -> None:
        self.settings = settings
        self.storage = storage

    def parse(self, document_id: uuid.UUID, title: str, source_path: str) -> ParsedDocument:
        try:
            from docling.datamodel.base_models import ConversionStatus
            from docling.document_converter import DocumentConverter
        except ImportError as error:
            raise DeterministicIngestionError("Docling is not installed in the worker") from error

        try:
            result = DocumentConverter().convert(self.storage.resolve(source_path))
        except OSError:
            raise
        except Exception as error:
            raise DeterministicIngestionError("PDF conversion failed") from error
        if result.status != ConversionStatus.SUCCESS:
            raise DeterministicIngestionError(f"PDF conversion ended with status {result.status}")

        document = result.document
        partial, destination = self.storage.atomic_docling_path(document_id)
        try:
            document.save_as_json(filename=partial)
            os.replace(partial, destination)
            sections, item_sections = self._extract_sections(document, title)
            tables = self._extract_tables(document, item_sections)
            chunks = self._extract_chunks(document, item_sections)
        except TokenizerUnavailableError:
            self.storage.remove_derived_artifacts(document_id)
            raise
        except OSError:
            self.storage.remove_derived_artifacts(document_id)
            raise
        except Exception as error:
            self.storage.remove_derived_artifacts(document_id)
            raise DeterministicIngestionError("Structured extraction failed") from error

        metadata = {
            "tokenizer_model": self.settings.chunk_tokenizer_model,
            "chunk_max_tokens": self.settings.chunk_max_tokens,
            "section_count": len(sections),
            "table_count": len(tables),
            "chunk_count": len(chunks),
        }
        return ParsedDocument(
            page_count=len(document.pages),
            metadata=metadata,
            docling_relative_path=f"{document_id}/docling.json",
            sections=sections,
            tables=tables,
            chunks=chunks,
        )

    def _extract_sections(
        self, document: Any, title: str
    ) -> tuple[list[ExtractedSection], dict[str, uuid.UUID]]:
        from docling_core.types.doc.items.text import SectionHeaderItem, TextItem, TitleItem

        root = ExtractedSection(id=uuid.uuid4(), ordinal=0, title=title, level=0)
        sections = [root]
        stack: list[ExtractedSection] = [root]
        current = root
        item_sections: dict[str, uuid.UUID] = {}

        for item, nesting_level in document.iterate_items():
            item_ref = str(getattr(item, "self_ref", "")) or None
            if isinstance(item, (TitleItem, SectionHeaderItem)):
                heading_level = max(
                    1, int(getattr(item, "level", nesting_level) or nesting_level or 1)
                )
                while len(stack) > 1 and stack[-1].level >= heading_level:
                    stack.pop()
                parent = stack[-1]
                current = ExtractedSection(
                    id=uuid.uuid4(),
                    ordinal=len(sections),
                    title=item.text.strip() or "Untitled section",
                    level=heading_level,
                    parent_id=parent.id,
                    docling_ref=item_ref,
                )
                append_pages(current, item)
                sections.append(current)
                stack.append(current)
            elif isinstance(item, TextItem):
                text = item.text.strip()
                if text:
                    current.text = f"{current.text}\n\n{text}".strip()
                    append_pages(current, item)
            if item_ref:
                item_sections[item_ref] = current.id
        return sections, item_sections

    def _extract_tables(
        self, document: Any, item_sections: dict[str, uuid.UUID]
    ) -> list[ExtractedTable]:
        tables: list[ExtractedTable] = []
        for ordinal, table in enumerate(document.tables):
            provenance, page_start, page_end = provenance_payload(table)
            dataframe = table.export_to_dataframe(doc=document)
            rows = dataframe.where(dataframe.notna(), None).values.tolist()
            headers = [self._json_value(value) for value in dataframe.columns.tolist()]
            caption = self._caption_text(table, document)
            tables.append(
                ExtractedTable(
                    ordinal=ordinal,
                    docling_ref=str(getattr(table, "self_ref", "")) or None,
                    caption=caption,
                    page_start=page_start,
                    page_end=page_end,
                    headers=headers,
                    structured_data=[[self._json_value(value) for value in row] for row in rows],
                    markdown=table.export_to_markdown(doc=document),
                    provenance=provenance,
                    section_id=item_sections.get(str(getattr(table, "self_ref", ""))),
                )
            )
        return tables

    def _extract_chunks(
        self, document: Any, item_sections: dict[str, uuid.UUID]
    ) -> list[ExtractedChunk]:
        try:
            os.environ["HF_HOME"] = self.settings.hf_home
            from docling_core.transforms.chunker.hybrid_chunker import HybridChunker
            from docling_core.transforms.chunker.tokenizer.huggingface import HuggingFaceTokenizer

            tokenizer = HuggingFaceTokenizer.from_pretrained(
                model_name=self.settings.chunk_tokenizer_model,
                max_tokens=self.settings.chunk_max_tokens,
            )
        except Exception as error:
            raise TokenizerUnavailableError(
                f"Configured tokenizer '{self.settings.chunk_tokenizer_model}' is unavailable"
            ) from error

        chunker = HybridChunker(tokenizer=tokenizer)
        chunks: list[ExtractedChunk] = []
        for ordinal, chunk in enumerate(chunker.chunk(dl_doc=document)):
            items = list(getattr(chunk.meta, "doc_items", []))
            refs = [str(item.self_ref) for item in items]
            pages = sorted({prov.page_no for item in items for prov in getattr(item, "prov", [])})
            section_ids = {item_sections[ref] for ref in refs if ref in item_sections}
            chunks.append(
                ExtractedChunk(
                    ordinal=ordinal,
                    raw_text=chunk.text,
                    contextualized_text=chunker.contextualize(chunk),
                    token_count=tokenizer.count_tokens(chunker.contextualize(chunk)),
                    headings=list(getattr(chunk.meta, "headings", []) or []),
                    captions=list(getattr(chunk.meta, "captions", []) or []),
                    page_numbers=pages,
                    doc_item_refs=refs,
                    section_id=next(iter(section_ids)) if len(section_ids) == 1 else None,
                )
            )
        return chunks

    @staticmethod
    def _caption_text(table: Any, document: Any) -> str | None:
        captions: list[str] = []
        for reference in getattr(table, "captions", []):
            try:
                caption = reference.resolve(document)
                if text := getattr(caption, "text", "").strip():
                    captions.append(text)
            except Exception:
                logger.warning("Unable to resolve table caption reference", exc_info=True)
        return "\n".join(captions) or None

    @staticmethod
    def _json_value(value: Any) -> Any:
        if value is None or isinstance(value, (str, int, float, bool)):
            return value
        return str(value)
