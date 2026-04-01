import logging
import re
import time

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from app.core.config import get_settings
from app.core.constants import FALLBACK_MESSAGE
from app.models.schemas import AuthenticatedUser, Citation
from app.services.chat_history import RedisChatHistory
from app.services.keyword_index import keyword_search
from app.services.llm import get_chat_model
from app.services.redis_pubsub import RedisEventPublisher
from app.services.vector_store import load_vector_store

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = f"""
You are a strict retrieval assistant for enterprise documents.
Answer only from the supplied document context and recent conversation history.
If the answer is missing, uncertain, or the question is unrelated to the supplied context,
reply with exactly this sentence and nothing else: "{FALLBACK_MESSAGE}"
Do not use outside knowledge. Keep answers concise and factual.
""".strip()


def format_location(metadata: dict) -> str:
    if page_number := metadata.get("page_number"):
        return f"page {page_number}"
    if slide_number := metadata.get("slide_number"):
        return f"slide {slide_number}"
    return "document"


def build_citations(documents: list) -> list[Citation]:
    seen: set[tuple[str, str, int | None]] = set()
    citations: list[Citation] = []
    for document in documents:
        source = document.metadata.get("source", "unknown")
        location = format_location(document.metadata)
        chunk_id = document.metadata.get("chunk_id")
        key = (source, location, chunk_id)
        if key in seen:
            continue
        seen.add(key)
        citations.append(Citation(source=source, location=location, chunk_id=chunk_id))
    return citations


def format_context(documents: list) -> str:
    blocks: list[str] = []
    for document in documents:
        source = document.metadata.get("source", "unknown")
        location = format_location(document.metadata)
        content = document.page_content.strip()
        blocks.append(f"[Source: {source} | {location}]\n{content}")
    return "\n\n".join(blocks)


def extract_chunk_text(chunk) -> str:
    content = chunk.content
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
                continue
            text = getattr(item, "text", "")
            if text:
                parts.append(text)
        return "".join(parts)
    return ""


def stream_text_chunks(text: str, publisher: RedisEventPublisher, channel: str, trace_id: str | None) -> None:
    words = text.split()
    for start in range(0, len(words), 18):
        piece = " ".join(words[start : start + 18]).strip()
        if not piece:
            continue
        publisher.publish_json(
            channel,
            {
                "type": "delta",
                "content": piece + " ",
                "trace_id": trace_id,
            },
        )


def build_extractive_answer(question: str, documents: list) -> str:
    def is_noisy_sentence(sentence: str) -> bool:
        compact = re.sub(r"\s+", "", sentence)
        if not compact:
            return True
        digit_ratio = sum(character.isdigit() for character in compact) / len(compact)
        alpha_words = re.findall(r"[a-zA-Z]{3,}", sentence)
        if len(alpha_words) < 6:
            return True
        if digit_ratio > 0.15:
            return True
        lowered_sentence = sentence.lower()
        if any(
            marker in lowered_sentence
            for marker in {"issn", "acknowledgement", "table", "vol.", "ijpsr", "research"}
        ):
            return True
        return False

    keywords = {
        token
        for token in re.findall(r"\b[a-zA-Z]{3,}\b", question.lower())
        if token not in {"what", "which", "when", "where", "about", "from", "with", "that", "this"}
    }
    for document in documents:
        ranked_sentences: list[tuple[int, str]] = []
        for sentence in re.split(r"(?<=[.!?])\s+|\n+", document.page_content):
            clean_sentence = sentence.strip()
            if not clean_sentence:
                continue
            if is_noisy_sentence(clean_sentence):
                continue
            lowered = clean_sentence.lower()
            score = sum(1 for keyword in keywords if keyword in lowered)
            if score > 0:
                ranked_sentences.append((score, clean_sentence))

        if not ranked_sentences:
            continue

        ranked_sentences.sort(key=lambda item: (-item[0], len(item[1])))
        selected: list[str] = []
        seen: set[str] = set()
        for _, sentence in ranked_sentences:
            if sentence in seen:
                continue
            seen.add(sentence)
            selected.append(sentence)
            if len(selected) == 3:
                break

        if selected:
            return " ".join(selected)

    return ""


def provider_error_message(error: Exception) -> str:
    message = str(error).lower()
    if "insufficient_quota" in message or "quota" in message or "429" in message:
        return "OpenAI quota exceeded. Switch to extractive mode or add billing/quota."
    if "winerror 10013" in message or "connection error" in message or "connecterror" in message:
        return "Network access to OpenAI is blocked. Switch to extractive mode or fix firewall/network access."
    return "External AI provider failed. The app will use document extractive mode instead."


class ChatOrchestrator:
    def __init__(self) -> None:
        self.settings = get_settings()
        self.chat_history = RedisChatHistory()
        self.publisher = RedisEventPublisher()

    def _build_messages(
        self,
        history: list[dict[str, str]],
        documents: list,
        question: str,
    ) -> list:
        messages = [SystemMessage(content=SYSTEM_PROMPT)]

        for item in history:
            if item["role"] == "assistant":
                messages.append(AIMessage(content=item["content"]))
            else:
                messages.append(HumanMessage(content=item["content"]))

        messages.append(
            HumanMessage(
                content=(
                    "Answer the question using only the document context below.\n\n"
                    f"Context:\n{format_context(documents)}\n\n"
                    f"Question: {question}"
                )
            )
        )
        return messages

    def _publish_final(
        self,
        channel: str,
        answer: str,
        trace_id: str | None,
        citations: list[Citation],
        latency_ms: int,
    ) -> None:
        self.publisher.publish_json(
            channel,
            {
                "type": "final",
                "content": answer,
                "trace_id": trace_id,
                "citations": [citation.model_dump() for citation in citations],
                "latency_ms": latency_ms,
            },
        )
        self.publisher.publish_json(
            channel,
            {"type": "typing", "value": False, "trace_id": trace_id},
        )

    def stream_answer(self, user: AuthenticatedUser, question: str, channel: str, trace_id: str | None = None) -> None:
        started_at = time.perf_counter()
        self.publisher.publish_json(channel, {"type": "typing", "value": True, "trace_id": trace_id})
        history = self.chat_history.get_recent_messages(
            user.tenant_id,
            user.user_id,
            self.settings.chat_history_window,
        )
        self.chat_history.append_message(user.tenant_id, user.user_id, "user", question)

        if self.settings.resolved_embedding_provider == "keyword":
            try:
                documents = keyword_search(question, user.tenant_id, user.user_id, self.settings.retriever_k)
            except FileNotFoundError:
                latency_ms = int((time.perf_counter() - started_at) * 1000)
                self.publisher.publish_json(
                    channel,
                    {
                        "type": "error",
                        "message": "Keyword index not found. Reindex your documents first.",
                        "trace_id": trace_id,
                    },
                )
                self._publish_final(channel, FALLBACK_MESSAGE, trace_id, [], latency_ms)
                return
        else:
            try:
                vector_store = load_vector_store(user.tenant_id, user.user_id)
                documents = vector_store.similarity_search(question, k=self.settings.retriever_k)
            except FileNotFoundError:
                logger.warning("Missing vector index for tenant=%s user=%s", user.tenant_id, user.user_id)
                try:
                    documents = keyword_search(question, user.tenant_id, user.user_id, self.settings.retriever_k)
                except FileNotFoundError:
                    latency_ms = int((time.perf_counter() - started_at) * 1000)
                    self.publisher.publish_json(
                        channel,
                        {
                            "type": "error",
                            "message": "Vector index not found. Reindex your documents first.",
                            "trace_id": trace_id,
                        },
                    )
                    self._publish_final(channel, FALLBACK_MESSAGE, trace_id, [], latency_ms)
                    return
            except Exception as exc:
                logger.exception("Retrieval failed for tenant=%s user=%s", user.tenant_id, user.user_id)
                self.publisher.publish_json(
                    channel,
                    {
                        "type": "error",
                        "message": provider_error_message(exc),
                        "trace_id": trace_id,
                    },
                )
                try:
                    documents = keyword_search(question, user.tenant_id, user.user_id, self.settings.retriever_k)
                except Exception:
                    latency_ms = int((time.perf_counter() - started_at) * 1000)
                    self._publish_final(channel, FALLBACK_MESSAGE, trace_id, [], latency_ms)
                    return

        if not documents:
            latency_ms = int((time.perf_counter() - started_at) * 1000)
            self._publish_final(channel, FALLBACK_MESSAGE, trace_id, [], latency_ms)
            return

        messages = self._build_messages(history=history, documents=documents, question=question)

        if self.settings.resolved_llm_provider == "extractive":
            answer = build_extractive_answer(question, documents) or FALLBACK_MESSAGE
            if answer != FALLBACK_MESSAGE:
                stream_text_chunks(answer, self.publisher, channel, trace_id)
            else:
                self.publisher.publish_json(
                    channel,
                    {
                        "type": "error",
                        "message": "Answer generation failed. Check the LLM configuration.",
                        "trace_id": trace_id,
                    },
                )
        else:
            try:
                llm = get_chat_model()
                answer_parts: list[str] = []
                for chunk in llm.stream(messages):
                    text = extract_chunk_text(chunk)
                    if not text:
                        continue
                    answer_parts.append(text)
                    self.publisher.publish_json(
                        channel,
                        {
                            "type": "delta",
                            "content": text,
                            "trace_id": trace_id,
                        },
                    )
                answer = "".join(answer_parts).strip() or FALLBACK_MESSAGE
            except Exception as exc:
                logger.exception("Answer generation failed for tenant=%s user=%s", user.tenant_id, user.user_id)
                self.publisher.publish_json(
                    channel,
                    {
                        "type": "error",
                        "message": provider_error_message(exc),
                        "trace_id": trace_id,
                    },
                )
                answer = build_extractive_answer(question, documents) or FALLBACK_MESSAGE
                if answer != FALLBACK_MESSAGE:
                    stream_text_chunks(answer, self.publisher, channel, trace_id)
                else:
                    self.publisher.publish_json(
                        channel,
                        {
                            "type": "error",
                            "message": "Answer generation failed. Check the LLM configuration.",
                            "trace_id": trace_id,
                        },
                    )

        if FALLBACK_MESSAGE.lower() in answer.lower():
            answer = FALLBACK_MESSAGE

        citations = [] if answer == FALLBACK_MESSAGE else build_citations(documents)
        self.chat_history.append_message(user.tenant_id, user.user_id, "assistant", answer)

        latency_ms = int((time.perf_counter() - started_at) * 1000)
        logger.info(
            "Answered question tenant=%s user=%s latency_ms=%s docs=%s",
            user.tenant_id,
            user.user_id,
            latency_ms,
            len(documents),
        )
        self._publish_final(channel, answer, trace_id, citations, latency_ms)
