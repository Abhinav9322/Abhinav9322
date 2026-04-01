import asyncio
import contextlib
import json
import logging
import uuid

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pydantic import ValidationError

from app.core.config import get_settings
from app.core.security import decode_access_token
from app.models.schemas import QuestionMessage
from app.services.chat_orchestrator import ChatOrchestrator
from app.services.redis_pubsub import get_async_redis
from app.workers.tasks import generate_answer_task

router = APIRouter()
logger = logging.getLogger(__name__)


@router.websocket("/ws/chat")
async def chat_socket(websocket: WebSocket) -> None:
    settings = get_settings()
    token = websocket.query_params.get("token")
    if not token:
        await websocket.close(code=1008, reason="Missing token.")
        return

    try:
        user = decode_access_token(token)
    except Exception:
        await websocket.close(code=1008, reason="Invalid token.")
        return

    await websocket.accept()
    connection_id = uuid.uuid4().hex
    channel = f"{settings.ws_channel_prefix}:{connection_id}"

    redis = get_async_redis()
    pubsub = redis.pubsub()
    await pubsub.subscribe(channel)

    await websocket.send_json(
        {
            "type": "connected",
            "message": "WebSocket connected successfully.",
            "connection_id": connection_id,
        }
    )

    background_jobs: set[asyncio.Task] = set()

    async def relay_pubsub_events() -> None:
        while True:
            message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
            if message and message.get("data"):
                await websocket.send_json(json.loads(message["data"]))
            await asyncio.sleep(0.05)

    async def run_locally(question: str, trace_id: str) -> None:
        logger.info("Running chat task in background mode trace_id=%s", trace_id)
        await asyncio.to_thread(
            ChatOrchestrator().stream_answer,
            user,
            question,
            channel,
            trace_id,
        )

    relay_task = asyncio.create_task(relay_pubsub_events())

    try:
        while True:
            try:
                payload = QuestionMessage.model_validate(await websocket.receive_json())
            except ValidationError:
                await websocket.send_json({"type": "error", "message": "Invalid WebSocket payload."})
                continue

            question = payload.question.strip()
            if not question:
                await websocket.send_json({"type": "error", "message": "Question cannot be empty."})
                continue

            trace_id = uuid.uuid4().hex
            if settings.resolved_task_dispatch_mode == "background":
                job = asyncio.create_task(run_locally(question, trace_id))
                background_jobs.add(job)
                job.add_done_callback(background_jobs.discard)
            else:
                generate_answer_task.delay(
                    {
                        "channel": channel,
                        "trace_id": trace_id,
                        "question": question,
                        "user": user.model_dump(),
                    }
                )
            await websocket.send_json(
                {
                    "type": "queued",
                    "trace_id": trace_id,
                    "message": f"Question accepted via {settings.resolved_task_dispatch_mode} mode.",
                }
            )
    except WebSocketDisconnect:
        pass
    finally:
        relay_task.cancel()
        for job in background_jobs:
            job.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await relay_task
        for job in background_jobs:
            with contextlib.suppress(asyncio.CancelledError):
                await job
        await pubsub.unsubscribe(channel)
        await pubsub.aclose()
