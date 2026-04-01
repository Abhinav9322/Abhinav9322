from app.core.logging import configure_logging
from app.services.document_service import DocumentIngestionService

configure_logging()


def main() -> None:
    service = DocumentIngestionService()
    chunk_count = service.ingest_namespace("default", "demo-user")
    print(f"Indexed {chunk_count} chunks for default/demo-user")


if __name__ == "__main__":
    main()

