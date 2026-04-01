import logging
from pathlib import Path

import docx2txt
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter
from pypdf import PdfReader
from pptx import Presentation

from app.core.config import get_settings
from app.core.constants import SUPPORTED_EXTENSIONS
from app.services.keyword_index import build_keyword_index
from app.services.vector_store import build_vector_store

logger = logging.getLogger(__name__)


class DocumentIngestionService:
    def __init__(self) -> None:
        self.settings = get_settings()
        self.text_splitter = RecursiveCharacterTextSplitter.from_tiktoken_encoder(
            chunk_size=self.settings.chunk_size_tokens,
            chunk_overlap=self.settings.chunk_overlap_tokens,
        )

    def namespace_docs_path(self, tenant_id: str, user_id: str) -> Path:
        return self.settings.docs_root / tenant_id / user_id

    def namespace_index_path(self, tenant_id: str, user_id: str) -> Path:
        return self.settings.index_root / tenant_id / user_id

    def ingest_namespace(self, tenant_id: str, user_id: str) -> int:
        docs_path = self.namespace_docs_path(tenant_id, user_id)
        raw_documents = self._load_raw_documents(docs_path)
        chunked_documents = self.text_splitter.split_documents(raw_documents)

        for index, document in enumerate(chunked_documents):
            document.metadata["chunk_id"] = index
            document.metadata["tenant_id"] = tenant_id
            document.metadata["user_id"] = user_id

        index_path = self.namespace_index_path(tenant_id, user_id)
        build_keyword_index(chunked_documents, index_path)

        if self.settings.resolved_embedding_provider != "keyword":
            try:
                build_vector_store(chunked_documents, index_path)
            except Exception:
                logger.exception(
                    "Vector index build failed for tenant=%s user=%s. Keyword index is still available.",
                    tenant_id,
                    user_id,
                )
        return len(chunked_documents)

    def _load_raw_documents(self, docs_path: Path) -> list[Document]:
        if not docs_path.exists():
            raise FileNotFoundError(f"Document folder does not exist: {docs_path}")

        documents: list[Document] = []
        for file_path in sorted(docs_path.iterdir()):
            if file_path.suffix.lower() not in SUPPORTED_EXTENSIONS:
                continue
            documents.extend(self._load_file(file_path))

        if not documents:
            raise FileNotFoundError(f"No supported documents found in {docs_path}")
        return documents

    def _load_file(self, file_path: Path) -> list[Document]:
        suffix = file_path.suffix.lower()
        if suffix == ".pdf":
            return self._load_pdf(file_path)
        if suffix == ".pptx":
            return self._load_pptx(file_path)
        if suffix == ".docx":
            return self._load_docx(file_path)
        return []

    def _load_pdf(self, file_path: Path) -> list[Document]:
        reader = PdfReader(str(file_path))
        documents: list[Document] = []
        for page_number, page in enumerate(reader.pages, start=1):
            text = (page.extract_text() or "").strip()
            if not text:
                continue
            documents.append(
                Document(
                    page_content=text,
                    metadata={"source": file_path.name, "page_number": page_number},
                )
            )
        return documents

    def _load_pptx(self, file_path: Path) -> list[Document]:
        presentation = Presentation(str(file_path))
        documents: list[Document] = []
        for slide_number, slide in enumerate(presentation.slides, start=1):
            slide_parts: list[str] = []
            for shape in slide.shapes:
                text = getattr(shape, "text", "")
                if text:
                    slide_parts.append(text.strip())
            content = "\n".join(part for part in slide_parts if part).strip()
            if not content:
                continue
            documents.append(
                Document(
                    page_content=content,
                    metadata={"source": file_path.name, "slide_number": slide_number},
                )
            )
        return documents

    def _load_docx(self, file_path: Path) -> list[Document]:
        text = docx2txt.process(str(file_path)).strip()
        if not text:
            return []
        return [Document(page_content=text, metadata={"source": file_path.name})]
