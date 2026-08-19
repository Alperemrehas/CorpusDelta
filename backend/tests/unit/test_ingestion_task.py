import importlib
import uuid
from unittest.mock import Mock

import pytest
from celery.exceptions import Retry

from corpusdelta.services.docling_adapter import DeterministicIngestionError

task_module = importlib.import_module("corpusdelta.worker.tasks.ingest_document")


def test_transient_failure_retries_without_terminal_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = Mock()
    service.process.side_effect = OSError("temporary storage failure")
    terminal_failure = Mock()
    monkeypatch.setattr(task_module, "IngestionService", Mock(return_value=service))
    monkeypatch.setattr(task_module, "mark_terminal_failure", terminal_failure)
    monkeypatch.setattr(task_module.random, "uniform", Mock(return_value=1.0))

    with pytest.raises(Retry):
        task_module.ingest_document.apply(args=[str(uuid.uuid4())], throw=True)

    terminal_failure.assert_not_called()


def test_deterministic_failure_is_terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    service = Mock()
    service.process.side_effect = DeterministicIngestionError("Invalid PDF structure")
    terminal_failure = Mock()
    monkeypatch.setattr(task_module, "IngestionService", Mock(return_value=service))
    monkeypatch.setattr(task_module, "mark_terminal_failure", terminal_failure)

    document_id = uuid.uuid4()
    task_module.ingest_document.apply(args=[str(document_id)], throw=True)

    terminal_failure.assert_called_once_with(document_id, "Invalid PDF structure")
