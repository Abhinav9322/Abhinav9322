from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, Depends

from app.core.config import get_settings
from app.api.dependencies import get_current_user_from_header
from app.models.schemas import AuthenticatedUser, ReindexResponse
from app.services.document_service import DocumentIngestionService
from app.workers.tasks import reindex_user_documents_task

router = APIRouter(prefix="/documents", tags=["documents"])
settings = get_settings()


@router.post("/reindex", response_model=ReindexResponse)
def reindex_documents(
    background_tasks: BackgroundTasks,
    user: AuthenticatedUser = Depends(get_current_user_from_header),
) -> ReindexResponse:
    if settings.resolved_task_dispatch_mode == "background":
        task_id = uuid4().hex
        background_tasks.add_task(
            DocumentIngestionService().ingest_namespace,
            user.tenant_id,
            user.user_id,
        )
        return ReindexResponse(
            task_id=task_id,
            message="Reindex task scheduled in background mode.",
        )

    task = reindex_user_documents_task.delay(user.model_dump())
    return ReindexResponse(
        task_id=task.id,
        message="Reindex task queued successfully.",
    )
