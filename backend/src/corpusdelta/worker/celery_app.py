from celery import Celery

from corpusdelta.core.config import get_settings
from corpusdelta.core.logging import configure_logging

settings = get_settings()
configure_logging(settings.log_level)

celery_app = Celery(
    "corpusdelta",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
)
celery_app.conf.update(
    accept_content=["json"],
    event_serializer="json",
    result_serializer="json",
    task_serializer="json",
    enable_utc=True,
    timezone="UTC",
    worker_send_task_events=True,
    task_send_sent_event=True,
    imports=(
        "corpusdelta.worker.tasks.ingest_document",
        "corpusdelta.worker.tasks.embed_document",
        "corpusdelta.worker.tasks.compare_temporal",
        "corpusdelta.worker.tasks.interpret_comparison",
    ),
    task_routes={
        "corpusdelta.interpret_comparison": {"queue": settings.celery_analysis_queue},
    },
)
