import pickle
from pathlib import Path

from langchain_core.documents import Document
from sklearn.feature_extraction.text import TfidfVectorizer

from app.core.config import get_settings


def keyword_index_path(tenant_id: str, user_id: str) -> Path:
    settings = get_settings()
    return settings.index_root / tenant_id / user_id / "keyword_index.pkl"


def build_keyword_index(documents: list[Document], index_path: Path) -> None:
    index_path.mkdir(parents=True, exist_ok=True)
    vectorizer = TfidfVectorizer(stop_words="english", ngram_range=(1, 2))
    matrix = vectorizer.fit_transform([document.page_content for document in documents])
    payload = {
        "vectorizer": vectorizer,
        "matrix": matrix,
        "documents": documents,
    }
    with (index_path / "keyword_index.pkl").open("wb") as file_handle:
        pickle.dump(payload, file_handle)


def keyword_search(question: str, tenant_id: str, user_id: str, k: int) -> list[Document]:
    file_path = keyword_index_path(tenant_id, user_id)
    if not file_path.exists():
        raise FileNotFoundError(f"Missing keyword index at {file_path}")

    with file_path.open("rb") as file_handle:
        payload = pickle.load(file_handle)

    vectorizer = payload["vectorizer"]
    matrix = payload["matrix"]
    documents: list[Document] = payload["documents"]

    query_vector = vectorizer.transform([question])
    scores = (matrix @ query_vector.T).toarray().ravel()
    ranked_indices = scores.argsort()[::-1]

    results: list[Document] = []
    for index in ranked_indices:
        if scores[index] <= 0:
            continue
        results.append(documents[index])
        if len(results) >= k:
            break
    return results

