from celery.schedules import crontab

from backend.config import settings

_ingest_expires = max(settings.INGESTION_INTERVAL_SECS - 30, 60)
_news_expires = max(settings.NEWS_INTERVAL_SECS - 30, 60)

beat_schedule = {
    "ingest-markets": {
        "task": "backend.worker.tasks.ingest_all",
        "schedule": settings.INGESTION_INTERVAL_SECS,
        "options": {"expires": _ingest_expires},
    },
    "ingest-news": {
        "task": "backend.worker.tasks.ingest_news",
        "schedule": settings.NEWS_INTERVAL_SECS,
        "options": {"expires": _news_expires},
    },
    "track-outcomes": {
        "task": "backend.worker.tasks.track_outcomes",
        "schedule": settings.OUTCOME_INTERVAL_SECS,
    },
    "fetch-resolutions": {
        "task": "backend.worker.tasks.fetch_resolutions",
        "schedule": settings.RESOLUTION_INTERVAL_SECS,
    },
    "extract-patterns": {
        "task": "backend.worker.tasks.extract_patterns",
        "schedule": crontab(hour=2, minute=0, day_of_week=0),
    },
}
