import importlib
import uuid
from unittest.mock import Mock

import pytest
from celery.exceptions import Retry

from corpusdelta.services.comparison_engine import DeterministicComparisonError

task_module = importlib.import_module("corpusdelta.worker.tasks.compare_temporal")


def test_transient_comparison_failure_retries(monkeypatch: pytest.MonkeyPatch) -> None:
    service = Mock()
    service.process.side_effect = OSError("temporary")
    terminal = Mock()
    monkeypatch.setattr(task_module, "TemporalComparisonService", Mock(return_value=service))
    monkeypatch.setattr(task_module, "mark_comparison_failed", terminal)
    monkeypatch.setattr(task_module.random, "uniform", Mock(return_value=1.0))
    with pytest.raises(Retry):
        task_module.compare_temporal.apply(args=[str(uuid.uuid4())], throw=True)
    terminal.assert_not_called()


def test_deterministic_comparison_failure_is_terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    service = Mock()
    service.process.side_effect = DeterministicComparisonError("invalid comparison")
    terminal = Mock()
    monkeypatch.setattr(task_module, "TemporalComparisonService", Mock(return_value=service))
    monkeypatch.setattr(task_module, "mark_comparison_failed", terminal)
    comparison_id = uuid.uuid4()
    task_module.compare_temporal.apply(args=[str(comparison_id)], throw=True)
    terminal.assert_called_once_with(comparison_id, "invalid comparison")


def test_ready_comparison_auto_dispatches_interpretation(monkeypatch: pytest.MonkeyPatch) -> None:
    service = Mock()
    dispatch = Mock()
    monkeypatch.setattr(task_module, "TemporalComparisonService", Mock(return_value=service))
    monkeypatch.setattr(task_module, "request_interpretation", dispatch)
    comparison_id = uuid.uuid4()

    task_module.compare_temporal.apply(args=[str(comparison_id)], throw=True)

    service.process.assert_called_once_with(comparison_id)
    dispatch.assert_called_once()
    assert dispatch.call_args.args[0] == comparison_id


def test_auto_interpretation_failure_does_not_fail_ready_comparison(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = Mock()
    dispatch = Mock(side_effect=RuntimeError("broker detail"))
    terminal = Mock()
    monkeypatch.setattr(task_module, "TemporalComparisonService", Mock(return_value=service))
    monkeypatch.setattr(task_module, "request_interpretation", dispatch)
    monkeypatch.setattr(task_module, "mark_comparison_failed", terminal)

    task_module.compare_temporal.apply(args=[str(uuid.uuid4())], throw=True)

    terminal.assert_not_called()
