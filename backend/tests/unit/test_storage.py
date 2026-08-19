import io
import uuid
from pathlib import Path

import pytest

from corpusdelta.services.storage import (
    DocumentStorage,
    UploadTooLargeError,
    UploadValidationError,
)


class TrackingStream(io.BytesIO):
    def __init__(self, value: bytes) -> None:
        super().__init__(value)
        self.read_sizes: list[int] = []

    def read(self, size: int = -1) -> bytes:
        self.read_sizes.append(size)
        return super().read(size)


def storage(root: Path, *, maximum: int = 1024) -> DocumentStorage:
    return DocumentStorage(root, max_bytes=maximum, chunk_bytes=8)


def test_streams_pdf_in_configured_blocks_and_hashes(tmp_path: Path) -> None:
    stream = TrackingStream(b"%PDF-1.7\ncontent")
    document_id = uuid.uuid4()

    result = storage(tmp_path).store_pdf(document_id, stream)

    assert all(size == 8 for size in stream.read_sizes)
    assert result.size_bytes == 16
    assert len(result.sha256) == 64
    assert (tmp_path / str(document_id) / "source.pdf").read_bytes() == b"%PDF-1.7\ncontent"
    assert not (tmp_path / str(document_id) / "source.pdf.part").exists()


@pytest.mark.parametrize("payload", [b"", b"not a pdf"])
def test_rejects_invalid_content_and_cleans_directory(tmp_path: Path, payload: bytes) -> None:
    document_id = uuid.uuid4()

    with pytest.raises(UploadValidationError):
        storage(tmp_path).store_pdf(document_id, io.BytesIO(payload))

    assert not (tmp_path / str(document_id)).exists()


def test_rejects_oversize_upload_and_cleans_directory(tmp_path: Path) -> None:
    document_id = uuid.uuid4()

    with pytest.raises(UploadTooLargeError):
        storage(tmp_path, maximum=8).store_pdf(document_id, io.BytesIO(b"%PDF-1.7 too large"))

    assert not (tmp_path / str(document_id)).exists()


def test_resolve_rejects_path_escape(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="escapes"):
        storage(tmp_path).resolve("../secret")
