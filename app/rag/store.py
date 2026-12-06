"""VectorStore interface and SQLite + numpy LocalVectorStore implementation."""

from __future__ import annotations

import sqlite3
from abc import ABC, abstractmethod
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator, Sequence

import numpy as np

from app.rag.chunking import Chunk


@dataclass(frozen=True)
class DocumentRecord:
    """Stored metadata for an ingested PDF document."""

    id: str
    filename: str
    uploaded_at: str
    page_count: int
    chunk_count: int
    embedding_model: str = ""
    embedding_task_type: str = ""


@dataclass(frozen=True)
class SearchResult:
    """A retrieved document chunk with its provenance and similarity score."""

    document_id: str
    filename: str
    page_number: int
    chunk_index: int
    text: str
    score: float


class VectorStore(ABC):
    """Abstract vector store interface so backends (e.g. pgvector) can be swapped."""

    @abstractmethod
    def add_chunks(
        self,
        doc: DocumentRecord,
        chunks: Sequence[Chunk],
        embeddings: Sequence[Sequence[float]],
    ) -> None:
        """Persist document metadata, chunks, and their vector embeddings."""

    @abstractmethod
    def search(
        self,
        query_embedding: Sequence[float],
        top_k: int = 5,
        document_id: str | None = None,
    ) -> list[SearchResult]:
        """Return up to ``top_k`` chunks ranked by descending similarity."""

    @abstractmethod
    def list_documents(self) -> list[DocumentRecord]:
        """List all stored documents ordered newest first."""

    @abstractmethod
    def delete_document(self, document_id: str) -> bool:
        """Delete a document and its chunks; return True if a row was removed."""


_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS documents (
    id TEXT PRIMARY KEY,
    filename TEXT NOT NULL,
    uploaded_at TEXT NOT NULL,
    page_count INTEGER NOT NULL,
    chunk_count INTEGER NOT NULL,
    embedding_model TEXT NOT NULL DEFAULT '',
    embedding_task_type TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS chunks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    document_id TEXT NOT NULL,
    page_number INTEGER NOT NULL,
    chunk_index INTEGER NOT NULL,
    text TEXT NOT NULL,
    embedding BLOB NOT NULL,
    dim INTEGER NOT NULL,
    FOREIGN KEY (document_id) REFERENCES documents(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_chunks_document_id ON chunks(document_id);
"""


class LocalVectorStore(VectorStore):
    """SQLite-backed vector store using float32 BLOBs and numpy cosine similarity."""

    def __init__(self, db_path: str = "data/rag.sqlite") -> None:
        self.db_path = db_path
        self._memory_conn: sqlite3.Connection | None = None
        if db_path == ":memory:":
            self._memory_conn = sqlite3.connect(":memory:", check_same_thread=False)
            self._memory_conn.execute("PRAGMA foreign_keys = ON;")
        else:
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        if self._memory_conn is not None:
            yield self._memory_conn
            return
        conn = sqlite3.connect(self.db_path, timeout=10.0)
        try:
            conn.execute("PRAGMA foreign_keys = ON;")
            conn.execute("PRAGMA journal_mode = WAL;")
            yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(_SCHEMA_SQL)
            existing_cols = {
                row[1] for row in conn.execute("PRAGMA table_info(documents)").fetchall()
            }
            if "embedding_model" not in existing_cols:
                conn.execute(
                    "ALTER TABLE documents ADD COLUMN embedding_model TEXT NOT NULL DEFAULT ''"
                )
            if "embedding_task_type" not in existing_cols:
                conn.execute(
                    "ALTER TABLE documents ADD COLUMN embedding_task_type TEXT NOT NULL DEFAULT ''"
                )
            conn.commit()

    def add_chunks(
        self,
        doc: DocumentRecord,
        chunks: Sequence[Chunk],
        embeddings: Sequence[Sequence[float]],
    ) -> None:
        if len(chunks) != len(embeddings):
            raise ValueError("chunks and embeddings must have the same length")
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO documents (
                    id, filename, uploaded_at, page_count, chunk_count,
                    embedding_model, embedding_task_type
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    doc.id,
                    doc.filename,
                    doc.uploaded_at,
                    doc.page_count,
                    doc.chunk_count,
                    doc.embedding_model,
                    doc.embedding_task_type,
                ),
            )
            rows = []
            for chunk, vec in zip(chunks, embeddings):
                arr = np.asarray(vec, dtype=np.float32)
                rows.append(
                    (
                        chunk.document_id,
                        chunk.page_number,
                        chunk.chunk_index,
                        chunk.text,
                        arr.tobytes(),
                        int(arr.shape[0]),
                    )
                )
            conn.executemany(
                """
                INSERT INTO chunks (document_id, page_number, chunk_index, text, embedding, dim)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                rows,
            )
            conn.commit()

    def search(
        self,
        query_embedding: Sequence[float],
        top_k: int = 5,
        document_id: str | None = None,
    ) -> list[SearchResult]:
        if top_k <= 0:
            return []

        q = np.asarray(query_embedding, dtype=np.float32)
        q_norm = float(np.linalg.norm(q))

        sql = """
            SELECT c.document_id, d.filename, c.page_number, c.chunk_index, c.text, c.embedding, c.dim
            FROM chunks c
            JOIN documents d ON d.id = c.document_id
        """
        params: tuple = ()
        if document_id is not None:
            sql += " WHERE c.document_id = ?"
            params = (document_id,)

        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()

        if not rows:
            return []

        scored: list[SearchResult] = []
        for doc_id, filename, page_number, chunk_index, text, blob, dim in rows:
            vec = np.frombuffer(blob, dtype=np.float32, count=dim)
            if vec.shape != q.shape:
                raise ValueError(
                    f"Embedding dimension mismatch: stored {vec.shape[0]}, query {q.shape[0]}"
                )
            v_norm = float(np.linalg.norm(vec))
            if q_norm == 0.0 or v_norm == 0.0:
                score = 0.0
            else:
                score = float(np.dot(q, vec) / (q_norm * v_norm))
            scored.append(
                SearchResult(
                    document_id=doc_id,
                    filename=filename,
                    page_number=page_number,
                    chunk_index=chunk_index,
                    text=text,
                    score=score,
                )
            )

        scored.sort(key=lambda r: r.score, reverse=True)
        return scored[:top_k]

    def list_documents(self) -> list[DocumentRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, filename, uploaded_at, page_count, chunk_count,
                       embedding_model, embedding_task_type
                FROM documents
                ORDER BY uploaded_at DESC
                """
            ).fetchall()
        return [
            DocumentRecord(
                id=row[0],
                filename=row[1],
                uploaded_at=row[2],
                page_count=row[3],
                chunk_count=row[4],
                embedding_model=row[5],
                embedding_task_type=row[6],
            )
            for row in rows
        ]

    def delete_document(self, document_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM documents WHERE id = ?", (document_id,))
            conn.commit()
            return cur.rowcount > 0
