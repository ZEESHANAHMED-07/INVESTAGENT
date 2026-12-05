from typing import TypedDict


class ResearchState(TypedDict, total=False):
    query: str
    plan: str
    findings: str
    report: str