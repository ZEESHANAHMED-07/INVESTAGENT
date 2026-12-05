"""Pure-Python routing logic. No LLM, so it is cheap and unit-testable."""

MAX_STEPS = 10


def route_next(state: dict) -> str:
    """Return the name of the next node: a pending data source, or 'reporter'."""
    if state.get("steps", 0) > MAX_STEPS:
        return "reporter"  # loop guard: never spin forever
    completed = state.get("completed", [])
    needed = state.get("plan", {}).get("data_needed", [])
    for source in needed:
        if source not in completed:
            return source
    return "reporter"