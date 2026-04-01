# Real-time Document Chatbot

FastAPI + WebSocket + Celery + Redis + LangChain starter for a production-oriented document chatbot that answers only from files stored in `storage/docs/<tenant>/<user>`.

## What is included

- JWT login for WebSocket authentication
- User and tenant isolated document namespaces
- FAISS-based local vector index for small scale
- Redis pub/sub to bridge Celery workers and WebSocket servers
- Incremental token streaming over WebSocket
- Redis chat history memory
- Strict document-only guardrail with fallback message
- Prometheus metrics endpoint at `/metrics`
- Sample seeded files copied into `storage/docs/default/demo-user`

## Folder structure

```text
document_chatbot/
├── app/
│   ├── api/
│   ├── core/
│   ├── models/
│   ├── services/
│   ├── websocket/
│   └── workers/
├── client/
├── scripts/
├── storage/
│   ├── docs/
│   └── indexes/
├── tests/
├── .env.example
├── docker-compose.yml
├── Dockerfile
└── requirements.txt
```

## Document-only behavior

The worker prompt is locked to document context. If the answer is not supported by the indexed PDF, PPTX, or DOCX content, the assistant responds with:

`Pls ask relevant question from the pdf only`

## Supported file types

- `.pdf`
- `.pptx`
- `.docx`

Add or replace files under:

`storage/docs/<tenant>/<user>/`

Then reindex that namespace.

## Quick start

1. Create `.env` from `.env.example`.
2. Set `OPENAI_API_KEY`.
3. Start services:

```bash
docker compose up --build
```

4. Build the first local FAISS index:

```bash
python scripts/ingest_docs.py
```

5. Open `http://localhost:8000`.

## Windows local worker note

If you run Celery directly from PowerShell instead of Docker, use the Windows-safe worker pool:

```bash
celery -A app.workers.celery_app.celery_app worker --loglevel=info -P solo
```

This repository now also defaults Celery to `solo` on Windows automatically, because the default prefork pool can receive tasks without actually executing them.

## Local development mode

On Windows, chat dispatch now defaults to `background` mode inside the FastAPI app. That means:

- WebSocket chat works even if Celery is not running
- Reindexing can also run without Celery
- Production can switch back to worker-based execution with `TASK_DISPATCH_MODE=celery`

If your `.env` contains `TASK_DISPATCH_MODE=celery`, change it to:

```bash
TASK_DISPATCH_MODE=background
```

Then restart the FastAPI server.

## API flow

1. `POST /api/auth/login`
2. `POST /api/documents/reindex`
3. `GET /ws/chat?token=<jwt>`
4. Send `{"type":"question","question":"..."}` over WebSocket

## Production notes

- Authentication: replace seeded users with your DB or external IdP, but keep JWT claims for `tenant_id` and `user_id`.
- Scalability: keep WebSocket nodes stateless, scale API and worker pods horizontally behind a load balancer, and use Redis pub/sub so any worker can stream back to any socket host.
- Vector DB: FAISS is fine for small deployments. Swap the `vector_store.py` implementation for Pinecone, Weaviate, or Qdrant when you need multi-node persistence and operational tooling.
- Chunking: default chunk size is 600 tokens with 90 token overlap, which fits the requested 300-800 token range and about 15 percent overlap.
- Observability: `/metrics` is enabled. Add LangSmith tracing and centralized logs in deployment.
- Guardrails: the system prompt forbids outside knowledge and the fallback message is enforced when context is missing.

## Sample user

- Username: `demo@example.com`
- Password: `ChangeMe123!`
