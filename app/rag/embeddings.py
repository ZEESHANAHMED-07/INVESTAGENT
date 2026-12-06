"""Embedding interface and Gemini implementation via langchain-google-genai."""

from __future__ import annotations

import logging
import time
from abc import ABC, abstractmethod
from typing import Callable, TypeVar

from langchain_google_genai import GoogleGenerativeAIEmbeddings

logger = logging.getLogger("investagent.rag.embeddings")

_T = TypeVar("_T")


class Embedder(ABC):
    """Minimal embedding interface so tests and providers can be swapped cleanly."""

    @abstractmethod
    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Embed a batch of document chunk strings."""

    @abstractmethod
    def embed_query(self, text: str) -> list[float]:
        """Embed a single search query string."""


class GeminiEmbedder(Embedder):
    """Gemini embeddings using GoogleGenerativeAIEmbeddings with batching & retries."""

    document_task_type = "RETRIEVAL_DOCUMENT"
    query_task_type = "RETRIEVAL_QUERY"

    def __init__(
        self,
        model: str,
        api_key: str,
        timeout_seconds: int = 30,
        max_retries: int = 2,
        batch_size: int = 50,
    ) -> None:
        self.model = model
        self.api_key = api_key
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self.batch_size = batch_size
        self._client: GoogleGenerativeAIEmbeddings | None = None

    def _get_client(self) -> GoogleGenerativeAIEmbeddings:
        if self._client is None:
            self._client = GoogleGenerativeAIEmbeddings(
                model=self.model,
                google_api_key=self.api_key,
                client_args={"timeout": self.timeout_seconds},
            )
        return self._client

    def _with_retry(self, fn: Callable[[], _T], op: str) -> _T:
        last_exc: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                return fn()
            except Exception as e:
                last_exc = e
                if attempt < self.max_retries:
                    delay = 0.5 * (2**attempt)
                    logger.warning(
                        "embedding %s failed attempt=%d/%d error=%s; retrying in %.1fs",
                        op,
                        attempt + 1,
                        self.max_retries + 1,
                        type(e).__name__,
                        delay,
                    )
                    time.sleep(delay)
        assert last_exc is not None
        raise last_exc

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Embed document chunks with ``task_type='RETRIEVAL_DOCUMENT'``.

        Note: ``GoogleGenerativeAIEmbeddings.embed_documents`` forwards ``task_type``
        to ``google.genai.types.EmbedContentConfig`` and also defaults to
        ``RETRIEVAL_DOCUMENT`` when omitted; passing it explicitly makes the
        asymmetric document embedding contract explicit and verifiable.
        """
        if not texts:
            return []
        client = self._get_client()
        vectors: list[list[float]] = []
        for start in range(0, len(texts), self.batch_size):
            batch = texts[start : start + self.batch_size]
            batch_vecs = self._with_retry(
                lambda b=batch: client.embed_documents(
                    b,
                    batch_size=len(b),
                    task_type=self.document_task_type,
                ),
                op="embed_documents",
            )
            vectors.extend(batch_vecs)
        return vectors

    def embed_query(self, text: str) -> list[float]:
        """Embed a search query with ``task_type='RETRIEVAL_QUERY'``.

        Note: ``GoogleGenerativeAIEmbeddings.embed_query`` forwards ``task_type``
        to ``google.genai.types.EmbedContentConfig`` and defaults to
        ``RETRIEVAL_QUERY`` when omitted.
        """
        client = self._get_client()
        return self._with_retry(
            lambda: client.embed_query(text, task_type=self.query_task_type),
            op="embed_query",
        )
