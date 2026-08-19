import importlib
import uuid
from unittest.mock import Mock

import pytest
from celery.exceptions import Retry

from corpusdelta.services.analysis_lifecycle import InterpretationAnalysisError
from corpusdelta.services.analysis_llm import TransientAnalysisLLMError

task_module = importlib.import_module("corpusdelta.worker.tasks.interpret_comparison")


def test_transient_analysis_failure_retries(monkeypatch: pytest.MonkeyPatch) -> None:
    service = Mock()
    service.process.side_effect = TransientAnalysisLLMError("busy")
    terminal = Mock()
    monkeypatch.setattr(task_module, "InterpretationAnalysisService", Mock(return_value=service))
    monkeypatch.setattr(task_module, "mark_interpretation_failed", terminal)
    monkeypatch.setattr(task_module.random, "uniform", Mock(return_value=1.0))

    with pytest.raises(Retry):
        task_module.interpret_comparison.apply(args=[str(uuid.uuid4())], throw=True)

    terminal.assert_not_called()


def test_terminal_analysis_failure_marks_candidate_only(monkeypatch: pytest.MonkeyPatch) -> None:
    service = Mock()
    service.process.side_effect = InterpretationAnalysisError("invalid deterministic input")
    terminal = Mock()
    monkeypatch.setattr(task_module, "InterpretationAnalysisService", Mock(return_value=service))
    monkeypatch.setattr(task_module, "mark_interpretation_failed", terminal)
    interpretation_id = uuid.uuid4()

    task_module.interpret_comparison.apply(args=[str(interpretation_id)], throw=True)

    terminal.assert_called_once_with(interpretation_id, "invalid deterministic input")


def test_unexpected_analysis_failure_is_sanitized(monkeypatch: pytest.MonkeyPatch) -> None:
    service = Mock()
    service.process.side_effect = RuntimeError("secret implementation detail")
    terminal = Mock()
    monkeypatch.setattr(task_module, "InterpretationAnalysisService", Mock(return_value=service))
    monkeypatch.setattr(task_module, "mark_interpretation_failed", terminal)
    interpretation_id = uuid.uuid4()

    task_module.interpret_comparison.apply(args=[str(interpretation_id)], throw=True)

    terminal.assert_called_once_with(interpretation_id, "AI interpretation failed")
