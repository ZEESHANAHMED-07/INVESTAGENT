import logging
import time
from functools import wraps

from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.graph import StateGraph, START, END

from app.config import settings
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
    return {"plan": plan.model_dump()}


@timed_node
def researcher(state: ResearchState) -> dict:
    # Placeholder: in Phase 4 this will call MCP tools for real data.
    plan = state["plan"]
    tasks = "\n".join(f"- {t}" for t in plan["tasks"])
    msg = llm.invoke(
        "Using only general knowledge, and clearly marking anything uncertain, "
        f"summarize key points about {plan['company']} for these tasks:\n{tasks}"
    )
    return {"findings": text_of(msg)}


@timed_node
def reporter(state: ResearchState) -> dict:
    msg = llm.invoke(
        "Write a short structured research note (Summary, Key Points, Limitations). "
        "This is educational, not investment advice.\n"
        f"Findings:\n{state['findings']}"
    )
    return {"report": text_of(msg)}


def build_graph():
    g = StateGraph(ResearchState)
    g.add_node("planner", planner)
    g.add_node("researcher", researcher)
    g.add_node("reporter", reporter)
    g.add_edge(START, "planner")
    g.add_edge("planner", "researcher")
    g.add_edge("researcher", "reporter")
    g.add_edge("reporter", END)
    return g.compile()


graph = build_graph()