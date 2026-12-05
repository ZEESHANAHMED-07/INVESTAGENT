import logging
import time
from functools import wraps

from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.graph import StateGraph, START, END

from app.config import settings
from app.graph.routing import route_next
from app.graph.schemas import Plan
from app.graph.state import ResearchState
from app.graph.utils import text_of

logger = logging.getLogger("investagent.graph")

llm = ChatGoogleGenerativeAI(
    model=settings.gemini_model,
    google_api_key=settings.google_api_key,
    temperature=0,
    timeout=settings.llm_timeout_seconds,
    max_retries=settings.llm_max_retries,
)
planner_llm = llm.with_structured_output(Plan)

SOURCES = ["financials", "price_history", "documents", "news"]


def timed_node(fn):
    """Log how long each graph node takes, and whether it failed."""

    @wraps(fn)
    def wrapper(state):
        start = time.perf_counter()
        try:
            result = fn(state)
            logger.info("node=%s ok duration=%.2fs", fn.__name__, time.perf_counter() - start)
            return result
        except Exception:
            logger.exception("node=%s FAILED duration=%.2fs", fn.__name__, time.perf_counter() - start)
            raise

    return wrapper


@timed_node
def planner(state: ResearchState) -> dict:
    plan: Plan = planner_llm.invoke(
        "You are a research planner for an educational investment research tool. "
        "Break this request into 1-5 short research tasks and list which data "
        "sources are needed.\n"
        f"Request: {state['query']}"
    )
    return {"plan": plan.model_dump(), "findings": {}, "completed": [], "steps": 0}


@timed_node
def supervisor(state: ResearchState) -> dict:
    # The routing decision itself happens in route_next (conditional edge).
    return {"steps": state.get("steps", 0) + 1}


def _record(state: ResearchState, source: str, text: str) -> dict:
    return {
        "findings": {**state.get("findings", {}), source: text},
        "completed": [*state.get("completed", []), source],
    }


def _llm_worker(source: str, instruction: str):
    def worker(state: ResearchState) -> dict:
        plan = state["plan"]
        tasks = "\n".join(f"- {t}" for t in plan["tasks"])
        msg = llm.invoke(
            f"{instruction} Use only general knowledge and clearly mark anything "
            "uncertain. Do not invent specific numbers.\n"
            f"Company: {plan['company']}\nTasks:\n{tasks}"
        )
        text = "[UNVERIFIED - general model knowledge, no live data source] " + text_of(msg)
        return _record(state, source, text)

    worker.__name__ = f"worker_{source}"
    return timed_node(worker)


def _unavailable_worker(source: str):
    def worker(state: ResearchState) -> dict:
        return _record(state, source, "NOT AVAILABLE: no data source is connected for this yet.")

    worker.__name__ = f"worker_{source}"
    return timed_node(worker)


@timed_node
def reporter(state: ResearchState) -> dict:
    findings = state.get("findings", {})
    missing = [s for s, t in findings.items() if t.startswith("NOT AVAILABLE")]
    sections = "\n\n".join(f"## {src}\n{text}" for src, text in findings.items())
    msg = llm.invoke(
        "Write a short structured research note with sections: Summary, Key Points, "
        "Data Gaps, Limitations. This is educational, not investment advice. "
        "Use only the findings below. Findings marked UNVERIFIED must be described "
        "as unverified. Explicitly list sources that were NOT AVAILABLE as data gaps; "
        "never fill them in yourself.\n"
        f"Company: {state['plan']['company']}\n"
        f"Unavailable sources: {missing or 'none'}\n\n"
        f"{sections or '(no findings)'}"
    )
    return {"report": text_of(msg)}


def build_graph():
    g = StateGraph(ResearchState)
    g.add_node("planner", planner)
    g.add_node("supervisor", supervisor)
    g.add_node("financials", _llm_worker("financials", "Summarize key financial and profitability points."))
    g.add_node("news", _llm_worker("news", "Summarize general themes in recent news and market sentiment."))
    g.add_node("price_history", _unavailable_worker("price_history"))
    g.add_node("documents", _unavailable_worker("documents"))
    g.add_node("reporter", reporter)

    g.add_edge(START, "planner")
    g.add_edge("planner", "supervisor")
    g.add_conditional_edges(
        "supervisor",
        route_next,
        {**{s: s for s in SOURCES}, "reporter": "reporter"},
    )
    for s in SOURCES:
        g.add_edge(s, "supervisor")  # workers report back to the supervisor
    g.add_edge("reporter", END)
    return g.compile()


graph = build_graph()