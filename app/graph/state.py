from typing import TypedDict


class ResearchState(TypedDict, total=False):
    query: str
    plan: dict
    findings: str
    report: str