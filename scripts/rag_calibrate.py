"""Offline/CLI retrieval score calibration script (not imported by app)."""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from app.rag.service import RagService, get_rag_service


@dataclass(frozen=True)
class CalibrationRow:
    question: str
    answerable: bool
    top_score: float
    top_page: int | None
    hit_at_k: bool | None


@dataclass(frozen=True)
class CalibrationSummary:
    max_unanswerable: float | None
    min_answerable: float | None
    separable: bool
    suggested_threshold: float | None
    message: str


def suggest_threshold(
    answerable_top_scores: Sequence[float],
    unanswerable_top_scores: Sequence[float],
) -> CalibrationSummary:
    """Compute highest unanswerable vs lowest answerable score and suggest midpoint if separable."""
    min_ans = min(answerable_top_scores) if answerable_top_scores else None
    max_unans = max(unanswerable_top_scores) if unanswerable_top_scores else None

    if min_ans is None or max_unans is None:
        return CalibrationSummary(
            max_unanswerable=max_unans,
            min_answerable=min_ans,
            separable=False,
            suggested_threshold=None,
            message="Need both answerable and unanswerable questions to suggest a separating threshold.",
        )

    if min_ans > max_unans:
        midpoint = round((max_unans + min_ans) / 2.0, 4)
        return CalibrationSummary(
            max_unanswerable=max_unans,
            min_answerable=min_ans,
            separable=True,
            suggested_threshold=midpoint,
            message=(
                f"Suggested RAG_MIN_SIMILARITY={midpoint:.4f} "
                f"(cleanly separates unanswerable max {max_unans:.4f} from answerable min {min_ans:.4f})."
            ),
        )

    return CalibrationSummary(
        max_unanswerable=max_unans,
        min_answerable=min_ans,
        separable=False,
        suggested_threshold=None,
        message=(
            f"No single threshold separates answerable (min {min_ans:.4f}) "
            f"from unanswerable (max {max_unans:.4f}) questions."
        ),
    )


def evaluate_calibration(
    service: RagService,
    user_id: str,
    document_id: str,
    questions: list[dict],
    top_k: int = 5,
) -> tuple[list[CalibrationRow], CalibrationSummary]:
    """Run threshold=0.0 retrieval across labeled questions and summarize score separation."""
    rows: list[CalibrationRow] = []
    answerable_scores: list[float] = []
    unanswerable_scores: list[float] = []

    for item in questions:
        question = str(item["question"])
        answerable = bool(item["answerable"])
        expected_pages = set(item.get("expected_pages") or [])

        # Use min_score=0.0 and wide relative_margin=2.0 so raw cosine scores and hit@k are observed.
        results = service.retrieve(
            question,
            user_id=user_id,
            top_k=top_k,
            document_id=document_id,
            min_score=0.0,
            relative_margin=2.0,
        )
        top_score = results[0].score if results else 0.0
        top_page = results[0].page_number if results else None

        if answerable:
            hit = any(r.page_number in expected_pages for r in results)
            answerable_scores.append(top_score)
        else:
            hit = None
            unanswerable_scores.append(top_score)

        rows.append(
            CalibrationRow(
                question=question,
                answerable=answerable,
                top_score=top_score,
                top_page=top_page,
                hit_at_k=hit,
            )
        )

    summary = suggest_threshold(answerable_scores, unanswerable_scores)
    return rows, summary


def format_calibration_report(
    rows: list[CalibrationRow],
    summary: CalibrationSummary,
    top_k: int,
) -> str:
    """Render calibration rows and threshold recommendation as a readable table."""
    lines = [
        f"{'Question':<48} | {'Ans':<5} | {'TopScore':>8} | {'TopPage':>7} | {f'Hit@{top_k}':<6}",
        "-" * 86,
    ]
    for r in rows:
        q_short = (r.question[:45] + "...") if len(r.question) > 48 else r.question
        ans_str = "yes" if r.answerable else "no"
        page_str = str(r.top_page) if r.top_page is not None else "-"
        hit_str = "-" if r.hit_at_k is None else ("YES" if r.hit_at_k else "NO")
        lines.append(
            f"{q_short:<48} | {ans_str:<5} | {r.top_score:>8.4f} | {page_str:>7} | {hit_str:<6}"
        )

    lines.append("")
    max_u = f"{summary.max_unanswerable:.4f}" if summary.max_unanswerable is not None else "N/A"
    min_a = f"{summary.min_answerable:.4f}" if summary.min_answerable is not None else "N/A"
    lines.append(f"Highest unanswerable top-score: {max_u}")
    lines.append(f"Lowest answerable top-score:    {min_a}")
    lines.append(summary.message)
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Calibrate RAG_MIN_SIMILARITY on a document using labeled questions."
    )
    parser.add_argument("user_id", help="Owner user ID of the document")
    parser.add_argument("document_id", help="Ingested document ID to evaluate")
    parser.add_argument("questions_file", help="Path to JSON file of labeled questions")
    parser.add_argument("--top-k", type=int, default=5, help="Top-k results per query (1..10)")
    args = parser.parse_args()

    questions = json.loads(Path(args.questions_file).read_text(encoding="utf-8"))
    service = get_rag_service()
    rows, summary = evaluate_calibration(
        service,
        user_id=args.user_id,
        document_id=args.document_id,
        questions=questions,
        top_k=args.top_k,
    )
    print(format_calibration_report(rows, summary, top_k=args.top_k))


if __name__ == "__main__":
    main()
