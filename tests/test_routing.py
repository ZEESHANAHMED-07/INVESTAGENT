from app.graph.routing import MAX_STEPS, route_next


def plan(*sources):
    return {"data_needed": list(sources)}


def test_routes_to_first_pending_source():
    state = {"plan": plan("financials", "news"), "completed": []}
    assert route_next(state) == "financials"


def test_skips_completed_sources():
    state = {"plan": plan("financials", "news"), "completed": ["financials"]}
    assert route_next(state) == "news"


def test_goes_to_reporter_when_all_done():
    state = {"plan": plan("financials"), "completed": ["financials"]}
    assert route_next(state) == "reporter"


def test_empty_plan_goes_to_reporter():
    assert route_next({"plan": plan(), "completed": []}) == "reporter"


def test_loop_guard_forces_reporter():
    state = {"plan": plan("financials"), "completed": [], "steps": MAX_STEPS + 1}
    assert route_next(state) == "reporter"