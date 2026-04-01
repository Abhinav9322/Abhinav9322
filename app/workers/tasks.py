import logging

from app.core.logging import configure_logging
from app.models.schemas import AuthenticatedUser
from app.services.chat_orchestrator import ChatOrchestrator
from app.services.document_service import DocumentIngestionService
from app.workers.celery_app import celery_app

configure_logging()
logger = logging.getLogger(__name__)


@celery_app.task(name="chat.generate_answer")
def generate_answer_task(payload: dict) -> dict:
    user = AuthenticatedUser.model_validate(payload["user"])
    ChatOrchestrator().stream_answer(
        user=user,
        question=payload["question"],
        channel=payload["channel"],
        trace_id=payload.get("trace_id"),
    )
    return {"status": "completed"}


@celery_app.task(name="documents.reindex_user")
def reindex_user_documents_task(user_payload: dict) -> dict:
    user = AuthenticatedUser.model_validate(user_payload)
    chunk_count = DocumentIngestionService().ingest_namespace(user.tenant_id, user.user_id)
    logger.info(
        "Reindexed documents for tenant=%s user=%s chunks=%s",
        user.tenant_id,
        user.user_id,
        chunk_count,
    )
    return {"status": "completed", "chunks_indexed": chunk_count}

