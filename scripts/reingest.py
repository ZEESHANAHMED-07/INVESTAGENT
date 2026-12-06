"""Re-ingest PDF documents so stored chunks use RETRIEVAL_DOCUMENT embeddings."""

from __future__ import annotations

import argparse
from pathlib import Path

from app.rag.service import RagService, get_rag_service, sanitize_filename


def reingest_pdfs(service: RagService, pdf_paths: list[Path]) -> list[str]:
    """Delete any matching stored document by sanitized filename and re-ingest."""
    existing = service.list_documents()
    logs: list[str] = []
    for path in pdf_paths:
        if not path.is_file():
            raise FileNotFoundError(f"PDF not found: {path}")
        safe_name = sanitize_filename(path.name)
        for doc in existing:
            if doc.filename == safe_name:
                service.delete_document(doc.id)
                logs.append(f"Deleted old document id={doc.id} filename={doc.filename}")
        record = service.ingest_pdf(path.read_bytes(), path.name)
        logs.append(
            f"Ingested id={record.id} filename={record.filename} "
            f"pages={record.page_count} chunks={record.chunk_count}"
        )
    return logs


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Delete existing matching PDFs and re-ingest with RETRIEVAL_DOCUMENT embeddings."
    )
    parser.add_argument("pdfs", nargs="+", help="Path(s) to PDF files to re-ingest")
    args = parser.parse_args()

    service = get_rag_service()
    for line in reingest_pdfs(service, [Path(p) for p in args.pdfs]):
        print(line)


if __name__ == "__main__":
    main()
