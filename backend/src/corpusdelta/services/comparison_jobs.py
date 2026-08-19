from celery.exceptions import CeleryError
from kombu.exceptions import KombuError
from sqlalchemy.orm import Session

from corpusdelta.models.comparison import Comparison
from corpusdelta.worker.celery_app import celery_app


def enqueue_comparison(comparison: Comparison, session: Session) -> bool:
    try:
        task = celery_app.send_task("corpusdelta.compare_temporal", args=[str(comparison.id)])
    except (CeleryError, KombuError, OSError):
        return False
    comparison.celery_task_id = task.id
    session.commit()
    return True
