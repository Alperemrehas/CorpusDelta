import hashlib
import os
import shutil
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO


class UploadValidationError(ValueError):
    pass


class UploadTooLargeError(UploadValidationError):
    pass


@dataclass(frozen=True)
class StoredUpload:
    relative_path: str
    size_bytes: int
    sha256: str


class DocumentStorage:
    def __init__(self, root: Path, *, max_bytes: int, chunk_bytes: int) -> None:
        self.root = root
        self.max_bytes = max_bytes
        self.chunk_bytes = chunk_bytes

    def document_dir(self, document_id: uuid.UUID) -> Path:
        return self.root / str(document_id)

    def resolve(self, relative_path: str) -> Path:
        candidate = (self.root / relative_path).resolve()
        root = self.root.resolve()
        if not candidate.is_relative_to(root):
            raise ValueError("Artifact path escapes the storage root")
        return candidate

    def store_pdf(self, document_id: uuid.UUID, stream: BinaryIO) -> StoredUpload:
        directory = self.document_dir(document_id)
        directory.mkdir(parents=True, exist_ok=False)
        partial = directory / "source.pdf.part"
        destination = directory / "source.pdf"
        digest = hashlib.sha256()
        total = 0
        signature = b""
        try:
            with partial.open("xb") as output:
                while block := stream.read(self.chunk_bytes):
                    if not signature:
                        signature = block[:5]
                    total += len(block)
                    if total > self.max_bytes:
                        raise UploadTooLargeError("PDF exceeds the configured upload limit")
                    digest.update(block)
                    output.write(block)
                output.flush()
                os.fsync(output.fileno())
            if total == 0:
                raise UploadValidationError("PDF is empty")
            if signature != b"%PDF-":
                raise UploadValidationError("File content is not a PDF")
            partial.replace(destination)
        except Exception:
            self.remove_document(document_id)
            raise
        return StoredUpload(
            relative_path=f"{document_id}/source.pdf",
            size_bytes=total,
            sha256=digest.hexdigest(),
        )

    def atomic_docling_path(self, document_id: uuid.UUID) -> tuple[Path, Path]:
        directory = self.document_dir(document_id)
        return directory / "docling.json.part", directory / "docling.json"

    def remove_partial_artifacts(self, document_id: uuid.UUID) -> None:
        partial, _ = self.atomic_docling_path(document_id)
        partial.unlink(missing_ok=True)

    def remove_derived_artifacts(self, document_id: uuid.UUID) -> None:
        partial, destination = self.atomic_docling_path(document_id)
        partial.unlink(missing_ok=True)
        destination.unlink(missing_ok=True)

    def remove_document(self, document_id: uuid.UUID) -> None:
        shutil.rmtree(self.document_dir(document_id), ignore_errors=True)
