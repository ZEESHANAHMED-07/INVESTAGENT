import pytest
from pydantic import ValidationError

from app.graph.schemas import Plan


def test_valid_plan():
    p = Plan(company="Reliance", tasks=["Check revenue"], data_needed=["financials"])
    assert p.company == "Reliance"


def test_empty_tasks_rejected():
    with pytest.raises(ValidationError):
        Plan(company="Reliance", tasks=[], data_needed=["financials"])


def test_unknown_data_source_rejected():
    with pytest.raises(ValidationError):
        Plan(company="Reliance", tasks=["x"], data_needed=["rumours"])