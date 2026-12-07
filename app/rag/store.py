"""VectorStore interface and SQLite + numpy LocalVectorStore with user isolation."""

from __future__ import annotations

import sqlite3
from abc import ABC, abstractmethod
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator, Sequence

import numpy as np

from app.rag.chunking import Chunk

LEGACY_OWNER_ID = "__legacy__"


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
    user_id: str = LEGACY_OWNER_ID


@dataclass(frozen=True)
class SearchResult:
    """A retrieved document chunk with its provenance and similarity score."""

    document_id: str
    filename: str
    page_number: int
    chunk_index: int
    text: str
    score: float


def _require_owner(user_id: str) -> str:
    if not user_id or not user_id.strip():
        raise ValueError("user_id is required for document store operations")
    return user_id.strip()


class VectorStore(ABC):
    """Abstract vector store interface enforcing per-user document isolation."""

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
        *,
        user_id: str,
        document_id: str | None = None,
    ) -> list[SearchResult]:
        """Return up to ``top_k`` chunks owned by ``user_id`` ranked by similarity."""

    @abstractmethod
    def list_documents(self, user_id: str) -> list[DocumentRecord]:
        """List stored documents owned by ``user_id``, ordered newest first."""

    @abstractmethod
    def get_document(self, document_id: str, user_id: str) -> DocumentRecord | None:
        """Return ``document_id`` only if owned by ``user_id``."""

    @abstractmethod
    def delete_document(self, document_id: str, user_id: str) -> bool:
        """Delete a document owned by ``user_id``; return True if removed."""


_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS documents (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL DEFAULT '__legacy__',
    filename TEXT NOT NULL,
    uploaded_at TEXT NOT NULL,
    page_count INTEGER NOT NULL,
    chunk_count INTEGER NOT NULL,
    embedding_model TEXT NOT NULL DEFAULT '',
    embedding_task_type TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_documents_user_id ON documents(user_id);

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
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS documents (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL DEFAULT '__legacy__',
                    filename TEXT NOT NULL,
                    uploaded_at TEXT NOT NULL,
                    page_count INTEGER NOT NULL,
                    chunk_count INTEGER NOT NULL,
                    embedding_model TEXT NOT NULL DEFAULT '',
                    embedding_task_type TEXT NOT NULL DEFAULT ''
                )
                """
            )
            existing_cols = {
                row[1] for row in conn.execute("PRAGMA table_info(documents)").fetchall()
            }
            if "user_id" not in existing_cols:
                conn.execute(
                    "ALTER TABLE documents ADD COLUMN user_id TEXT NOT NULL DEFAULT '__legacy__'"
                )
            if "embedding_model" not in existing_cols:
                conn.execute(
                    "ALTER TABLE documents ADD COLUMN embedding_model TEXT NOT NULL DEFAULT ''"
                )
            if "embedding_task_type" not in existing_cols:
                conn.execute(
                    "ALTER TABLE documents ADD COLUMN embedding_task_type TEXT NOT NULL DEFAULT ''"
                )
            conn.executescript(_SCHEMA_SQL)
            conn.commit()

    def add_chunks(
        self,
        doc: DocumentRecord,
        chunks: Sequence[Chunk],
        embeddings: Sequence[Sequence[float]],
    ) -> None:
        owner = _require_owner(doc.user_id)
        if len(chunks) != len(embeddings):
            raise ValueError("chunks and embeddings must have the same length")
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO documents (
                    id, user_id, filename, uploaded_at, page_count, chunk_count,
                    embedding_model, embedding_task_type
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    doc.id,
                    owner,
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
        *,
        user_id: str,
        document_id: str | None = None,
    ) -> list[SearchResult]:
        owner = _require_owner(user_id)
        if top_k <= 0:
            return []

        q = np.asarray(query_embedding, dtype=np.float32)
        q_norm = float(np.linalg.norm(q))

        sql = """
            SELECT c.document_id, d.filename, c.page_number, c.chunk_index, c.text, c.embedding, c.dim
            FROM chunks c
            JOIN documents d ON d.id = c.document_id
            WHERE d.user_id = ?
        """
        params: list[str] = [owner]
        if document_id is not None:
            sql += " AND c.document_id = ?"
            params.append(document_id)

        with self._connect() as conn:
            rows = conn.execute(sql, tuple(params)).fetchall()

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

    def _row_to_doc(self, row: Sequence) -> DocumentRecord:
        return DocumentRecord(
            id=row[0],
            filename=row[1],
            uploaded_at=row[2],
            page_count=row[3],
            chunk_count=row[4],
            embedding_model=row[5],
            embedding_task_type=row[6],
            user_id=row[7],
        )

    def list_documents(self, user_id: str) -> list[DocumentRecord]:
        owner = _require_owner(user_id)
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, filename, uploaded_at, page_count, chunk_count,
                       embedding_model, embedding_task_type, user_id
                FROM documents
                WHERE user_id = ?
                ORDER BY uploaded_at DESC
                """,
                (owner,),
            ).fetchall()
        return [self._row_to_doc(row) for row in rows]

    def list_legacy_documents(self) -> list[DocumentRecord]:
        """Admin-only helper returning pre-auth documents owned by __legacy__."""
        return self.list_documents(LEGACY_OWNER_ID)

    def get_document(self, document_id: str, user_id: str) -> DocumentRecord | None:
        owner = _require_owner(user_id)
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT id, filename, uploaded_at, page_count, chunk_count,
                       embedding_model, embedding_task_type, user_id
                FROM documents
                WHERE id = ? AND user_id = ?
                """,
                (document_id, owner),
            ).fetchone()
        return self._row_to_doc(row) if row is not None else None

    def delete_document(self, document_id: str, user_id: str) -> bool:
        owner = _require_owner(user_id)
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM documents WHERE id = ? AND user_id = ?",
                (document_id, owner),
            )
            conn.commit()
            return cur.rowcount > 0
