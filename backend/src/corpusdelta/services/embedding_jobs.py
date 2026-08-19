from celery.exceptions import CeleryError
from kombu.exceptions import KombuError
from sqlalchemy.orm import Session

from corpusdelta.models.document import Document
from corpusdelta.worker.celery_app import celery_app


def enqueue_embedding(document: Document, session: Session) -> bool:
    try:
        task = celery_app.send_task("corpusdelta.embed_document", args=[str(document.id)])
    except (CeleryError, KombuError, OSError):
        return False
    document.embedding_task_id = task.id
    session.commit()
    return True
