import os
from pathlib import Path

import pytest

from corpusdelta.core.config import get_settings
from corpusdelta.services.docling_adapter import DoclingDocumentParser
from corpusdelta.services.storage import DocumentStorage

pytestmark = pytest.mark.docling


@pytest.fixture(autouse=True)
def require_docling_environment() -> None:
    if os.getenv("RUN_DOCLING_TESTS") != "1":
        pytest.skip("Set RUN_DOCLING_TESTS=1 after preparing the tokenizer cache")


def write_smoke_pdf(path: Path) -> None:
    streams = [
        "BT /F1 20 Tf 72 740 Td (Sample Report) Tj 0 -40 Td /F1 14 Tf (Overview) Tj "
        "0 -30 Td /F1 11 Tf (This is evidence on the first page.) Tj ET "
        "72 620 m 300 620 l 300 560 l 72 560 l h S 72 590 m 300 590 l S "
        "180 620 m 180 560 l S BT /F1 10 Tf 80 600 Td (Metric) Tj 110 0 Td (Value) Tj "
        "-110 -30 Td (Revenue) Tj 110 0 Td (42) Tj ET",
        "BT /F1 18 Tf 72 740 Td (Details) Tj 0 -40 Td /F1 11 Tf "
        "(Second page evidence for provenance.) Tj ET",
    ]
    objects = ["<< /Type /Catalog /Pages 2 0 R >>", ""]
    page_ids: list[int] = []
    for stream in streams:
        content_id = len(objects) + 1
        objects.append(f"<< /Length {len(stream.encode())} >>\nstream\n{stream}\nendstream")
        page_id = len(objects) + 1
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            "/Resources << /Font << /F1 << /Type /Font /Subtype /Type1 "
            "/BaseFont /Helvetica >> >> >> "
            f"/Contents {content_id} 0 R >>"
        )
        page_ids.append(page_id)
    objects[1] = (
        f"<< /Type /Pages /Kids [{' '.join(f'{value} 0 R' for value in page_ids)}] /Count 2 >>"
    )
    output = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for number, value in enumerate(objects, 1):
        offsets.append(len(output))
        output.extend(f"{number} 0 obj\n{value}\nendobj\n".encode())
    xref = len(output)
    output.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode())
    for offset in offsets[1:]:
        output.extend(f"{offset:010d} 00000 n \n".encode())
    output.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    )
    path.write_bytes(output)


def test_real_docling_conversion_and_chunking(tmp_path: Path) -> None:
    settings = get_settings().model_copy(
        update={"document_storage_root": str(tmp_path / "documents")}
    )
    storage = DocumentStorage(
        Path(settings.document_storage_root),
        max_bytes=settings.max_upload_bytes,
        chunk_bytes=settings.upload_stream_chunk_bytes,
    )
    import uuid

    document_id = uuid.uuid4()
    directory = storage.document_dir(document_id)
    directory.mkdir(parents=True)
    write_smoke_pdf(directory / "source.pdf")

    parsed = DoclingDocumentParser(settings, storage).parse(
        document_id, "Sample Report", f"{document_id}/source.pdf"
    )

    from docling_core.types.doc import DoclingDocument

    assert parsed.page_count == 2
    assert parsed.sections
    assert any(section.provenance for section in parsed.sections)
    assert parsed.tables
    assert all(table.provenance for table in parsed.tables)
    assert parsed.chunks
    assert any(chunk.page_numbers for chunk in parsed.chunks)
    assert any(chunk.doc_item_refs for chunk in parsed.chunks)
    assert parsed.metadata["tokenizer_model"] == "google/embeddinggemma-300m"
    canonical_path = directory / "docling.json"
    assert canonical_path.exists()
    assert DoclingDocument.load_from_json(canonical_path).pages
