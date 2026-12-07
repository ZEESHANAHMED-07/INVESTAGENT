from typing import Any, TypedDict


class ResearchState(TypedDict, total=False):
    query: str
    user_id: str
    thread_id: str
    preferences: dict[str, Any]
    history_context: list[dict[str, Any]]
    document_ids: list[str]
    plan: dict
    findings: dict      # source name -> text
    completed: list     # sources already handled
    steps: int          # supervisor visits, used as a loop guard
    report: str
