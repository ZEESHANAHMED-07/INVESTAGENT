from typing import TypedDict


class ResearchState(TypedDict, total=False):
    query: str
    plan: dict
    findings: dict      # source name -> text
    completed: list     # sources already handled
    steps: int          # supervisor visits, used as a loop guard
    report: str