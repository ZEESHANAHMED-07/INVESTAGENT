"""Offline retrieval evaluation using a deterministic concept embedder."""

import io
import math

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app.rag.embeddings import Embedder
from app.rag.service import RagService
from app.rag.store import LocalVectorStore


class ConceptEmbedder(Embedder):
    """Deterministic multi-concept embedder for offline retrieval evaluation."""

    CONCEPT_GROUPS = (
        ("infosys", "infy"),
        ("tcs", "tata"),
        ("revenue", "sales", "topline"),
        ("growth", "increase", "expanded"),
        ("margin", "operating", "ebitda"),
        ("cash", "flow", "liquidity"),
        ("debt", "borrowing", "leverage"),
        ("dividend", "payout", "shareholder"),
        ("cloud", "cobalt", "ai"),
        ("headcount", "employees", "attrition"),
        ("capex", "capital", "expenditure"),
        ("guidance", "outlook", "forecast"),
    )

    def _embed(self, text: str) -> list[float]:
        low = text.lower()
        vec = [float(sum(1 for term in group if term in low)) for group in self.CONCEPT_GROUPS]
        norm = math.sqrt(sum(v * v for v in vec))
        if norm == 0.0:
            return [0.0] * len(self.CONCEPT_GROUPS)
        return [v / norm for v in vec]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._embed(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._embed(text)


def _make_pdf(pages: list[str]) -> bytes:
    writer = PdfWriter()
    for text in pages:
        page = writer.add_blank_page(612, 792)
        font = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)})}
        )
        escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        stream = DecodedStreamObject()
        stream.set_data(f"BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET".encode("latin-1"))
        page[NameObject("/Contents")] = writer._add_object(stream)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def test_offline_retrieval_recall_and_unanswerable():
    store = LocalVectorStore(":memory:")
    service = RagService(store=store, embedder=ConceptEmbedder(), min_similarity=0.35)

    # 2 synthetic documents, 5 pages / chunks each = 10 chunks total
    infy_pdf = _make_pdf(
        [
            "Infosys annual revenue growth reached 11.4 percent in constant currency.",
            "Infosys operating margin stood at 21.1 percent with disciplined cost control.",
            "Infosys free cash flow conversion remained strong with healthy liquidity.",
            "Infosys cloud and AI programs drove digital deal wins during the year.",
            "Infosys total employee headcount and attrition stabilized across delivery centers.",
        ]
    )
    tcs_pdf = _make_pdf(
        [
            "TCS zero debt balance sheet with no long term borrowing on books.",
            "TCS declared a generous dividend payout to return surplus to shareholders.",
            "TCS capital expenditure capex focused on data center infrastructure.",
            "TCS management guidance highlighted cautious near term demand outlook.",
            "TCS topline sales expanded steadily in banking and financial services.",
        ]
    )

    service.ingest_pdf(infy_pdf, "infosys_fy26.pdf", user_id="test-user")
    service.ingest_pdf(tcs_pdf, "tcs_fy26.pdf", user_id="test-user")

    answerable = [
        ("What was Infosys revenue growth?", ("infosys_fy26.pdf", 1)),
        ("What was Infosys operating margin?", ("infosys_fy26.pdf", 2)),
        ("How was Infosys cash flow and liquidity?", ("infosys_fy26.pdf", 3)),
        ("What did Infosys report for cloud and AI?", ("infosys_fy26.pdf", 4)),
        ("What is TCS debt and borrowing position?", ("tcs_fy26.pdf", 1)),
        ("What did TCS say about dividend payout?", ("tcs_fy26.pdf", 2)),
    ]

    hits_at_1 = 0
    hits_at_3 = 0
    for question, expected in answerable:
        results = service.retrieve(question, top_k=3, user_id="test-user")
        pairs = [(r.filename, r.page_number) for r in results]
        if pairs and pairs[0] == expected:
            hits_at_1 += 1
        if expected in pairs:
            hits_at_3 += 1

    recall_at_1 = hits_at_1 / len(answerable)
    recall_at_3 = hits_at_3 / len(answerable)

    unanswerable = [
        "What is the CEO favorite restaurant in Bengaluru?",
        "How many satellites did SpaceX launch last quarter?",
    ]
    unanswerable_rejected = 0
    for question in unanswerable:
        hits = service.retrieve(question, top_k=3, user_id="test-user")
        assert hits == [], f"Expected no hits above threshold for {question!r}, got {hits}"
        unanswerable_rejected += 1

    print(
        f"\n[Retrieval Eval] corpus_chunks=10 docs=2 questions={len(answerable)} "
        f"recall@1={recall_at_1:.2f} recall@3={recall_at_3:.2f} "
        f"unanswerable_rejected={unanswerable_rejected}/{len(unanswerable)}"
    )

    assert recall_at_1 >= 0.80
    assert recall_at_3 == 1.00
