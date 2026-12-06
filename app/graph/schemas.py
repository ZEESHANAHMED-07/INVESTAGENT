from typing import Literal

from pydantic import BaseModel, Field

DataSource = Literal[
    "financials",
    "price_history",
    "technical_indicators",
    "documents",
    "news",
]


class Plan(BaseModel):
    """Structured output of the planner node."""

    company: str = Field(
        description=(
            "Company name the user wants researched, or 'the uploaded document' "
            "if no company is named in the request"
        )
    )
    ticker: str | None = Field(
        default=None,
        description="NSE ticker with .NS suffix (e.g. INFY.NS) ONLY if you are confident of it, otherwise null",
    )
    tasks: list[str] = Field(
        min_length=1, max_length=5, description="Short research tasks, in order"
    )
    data_needed: list[DataSource] = Field(
        description="Which data sources are needed for these tasks"
    )