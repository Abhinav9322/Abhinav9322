import platform

from celery import Celery

from app.core.config import get_settings

settings = get_settings()

celery_app = Celery(
    "document_chatbot",
    broker=settings.redis_url,
    backend=settings.redis_url,
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    task_track_started=True,
    worker_prefetch_multiplier=1,
    worker_pool="solo" if platform.system() == "Windows" else "prefork",
)

# Automatically discover and register tasks from the app
celery_app.autodiscover_tasks(["app.workers"])
