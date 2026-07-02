from celery import Celery

from backend.config import settings
from backend.worker.beat_schedule import beat_schedule

celery_app = Celery(
    "arbitex",
    broker=settings.REDIS_URL,
    backend=settings.REDIS_URL,
    include=["backend.worker.tasks"],
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    worker_prefetch_multiplier=1,
    task_acks_late=True,
    beat_schedule=beat_schedule,
    task_default_queue="default",
    task_routes={
        "backend.worker.tasks.ingest_all": {"queue": "ingest"},
        "backend.worker.tasks.ingest_news": {"queue": "ingest"},
    },
)
