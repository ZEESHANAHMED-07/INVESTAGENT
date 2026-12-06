"""Diagnostic script for Steps 1-3: direct API, wrapper wiring, and stored vectors.

Run from project root:
    .\\.venv\\Scripts\\python.exe -m scripts.diagnose_embeddings
"""

from __future__ import annotations

import logging
import sqlite3
from pathlib import Path

import numpy as np
from google import genai
from google.genai import types

from app.config import settings
from app.rag.embeddings import GeminiEmbedder


def _compare(label: str, a: list[float], b: list[float]) -> tuple[float, float]:
    va = np.asarray(a, dtype=np.float64)
    vb = np.asarray(b, dtype=np.float64)
    max_diff = float(np.max(np.abs(va - vb)))
    cos = float(np.dot(va, vb) / (np.linalg.norm(va) * np.linalg.norm(vb)))
    print(f"  {label}: len=({len(a)}, {len(b)}) max_abs_diff={max_diff:.8f} cosine_sim={cos:.8f}")
    return max_diff, cos


def main() -> None:
    sample_text = "What was the company's revenue growth in FY26?"
    print(f"Model: {settings.embedding_model}")
    print(f"Configured rag_db_path: {settings.rag_db_path} (resolved: {Path(settings.rag_db_path).resolve()})")

    # --- Step 1: Direct google-genai API calls ---
    print("\n=== STEP 1: Direct google-genai API ===")
    client = genai.Client(api_key=settings.google_api_key)

    def direct_embed(text: str, task_type: str | None) -> list[float]:
        cfg = types.EmbedContentConfig(task_type=task_type) if task_type else None
        resp = client.models.embed_content(
            model=settings.embedding_model,
            contents=text,
            config=cfg,
        )
        return list(resp.embeddings[0].values)

    v_none = direct_embed(sample_text, None)
    v_query = direct_embed(sample_text, "RETRIEVAL_QUERY")
    v_doc = direct_embed(sample_text, "RETRIEVAL_DOCUMENT")
    print(f"  Vector lengths: none={len(v_none)}, RETRIEVAL_QUERY={len(v_query)}, RETRIEVAL_DOCUMENT={len(v_doc)}")
    d_nq, _ = _compare("none vs RETRIEVAL_QUERY", v_none, v_query)
    d_nd, _ = _compare("none vs RETRIEVAL_DOCUMENT", v_none, v_doc)
    d_qd, _ = _compare("RETRIEVAL_QUERY vs RETRIEVAL_DOCUMENT", v_query, v_doc)
    api_varies = max(d_nq, d_nd, d_qd) > 1e-6
    print(f"  API output varies with task_type: {api_varies}")

    # --- Step 2: GeminiEmbedder wiring check ---
    print("\n=== STEP 2: GeminiEmbedder Wiring ===")
    wiring_logger = logging.getLogger("diagnose.wiring")
    wiring_logger.setLevel(logging.DEBUG)
    if not wiring_logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(levelname)s %(name)s | %(message)s"))
        wiring_logger.addHandler(handler)
        wiring_logger.propagate = False
    embedder = GeminiEmbedder(
        model=settings.embedding_model,
        api_key=settings.google_api_key,
        timeout_seconds=settings.llm_timeout_seconds,
        max_retries=settings.llm_max_retries,
    )
    lc_client = embedder._get_client()
    orig_build_config = lc_client._build_config

    def debug_build_config(*, task_type=None, title=None, output_dimensionality=None):
        logging.getLogger("diagnose.wiring").debug(
            "langchain EmbedContentConfig kwargs: task_type=%r title=%r output_dimensionality=%r",
            task_type,
            title,
            output_dimensionality,
        )
        return orig_build_config(
            task_type=task_type,
            title=title,
            output_dimensionality=output_dimensionality,
        )

    lc_client._build_config = debug_build_config  # type: ignore[method-assign]
    w_query = embedder.embed_query(sample_text)
    w_doc = embedder.embed_documents([sample_text])[0]

    _compare("wrapper.embed_query vs direct RETRIEVAL_QUERY", w_query, v_query)
    _compare("wrapper.embed_query vs direct none", w_query, v_none)
    _compare("wrapper.embed_documents vs direct RETRIEVAL_DOCUMENT", w_doc, v_doc)
    _compare("wrapper.embed_documents vs direct none", w_doc, v_none)

    # --- Step 3: Stored Data Check (read-only) ---
    print("\n=== STEP 3: Stored Data Check (Read-Only) ===")
    db_path = Path(settings.rag_db_path).resolve()
    if not db_path.exists():
        print(f"  Database does not exist at {db_path}")
        return

    conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
    try:
        docs = conn.execute(
            "SELECT id, filename, uploaded_at, page_count, chunk_count FROM documents ORDER BY uploaded_at DESC"
        ).fetchall()
        print(f"  Stored documents ({len(docs)}):")
        for doc_id, fname, uploaded_at, pcount, ccount in docs:
            print(f"    id={doc_id} filename={fname} pages={pcount} chunks={ccount} uploaded_at={uploaded_at}")

        row = conn.execute(
            "SELECT document_id, page_number, chunk_index, text, embedding, dim FROM chunks LIMIT 1"
        ).fetchone()
        total_chunks = conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
        print(f"  Total stored chunks: {total_chunks}")
        if row is None:
            print("  No chunks found in database.")
            return

        doc_id, page_num, chunk_idx, chunk_text, blob, dim = row
        stored_vec = np.frombuffer(blob, dtype=np.float32, count=dim).astype(np.float64).tolist()
        print(f"  Inspecting chunk doc_id={doc_id} page={page_num} idx={chunk_idx} dim={dim} text_len={len(chunk_text)}")

        fresh_doc_vec = embedder.embed_documents([chunk_text])[0]
        fresh_none_vec = direct_embed(chunk_text, None)
        _compare("stored_chunk vs fresh RETRIEVAL_DOCUMENT", stored_vec, fresh_doc_vec)
        _compare("stored_chunk vs fresh none(no task_type)", stored_vec, fresh_none_vec)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
