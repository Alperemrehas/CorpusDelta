"""Core-only Celery entry point for the dedicated interpretation worker."""

from corpusdelta.worker.celery_app import celery_app

celery_app.conf.imports = ("corpusdelta.worker.tasks.interpret_comparison",)
