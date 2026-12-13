import logging
import time
from functools import wraps

from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.graph import StateGraph, START, END

from app.config import settings
from app.graph.doc_summary import (
    assemble_grounded_report,
    build_document_query,
    build_planner_prompt,
    build_reporter_prompt,
    normalize_plan_company,
    summarize_documents,
)
from app.graph.pricing import summarize_prices
from app.graph.quant_summary import summarize_indicators
from app.graph.routing import route_next
from app.graph.schemas import Plan
from app.graph.state import ResearchState
from app.graph.utils import text_of
from app.mcp_client import ToolCallError, call_tool_sync

logger = logging.getLogger("investagent.graph")

llm = ChatGoogleGenerativeAI(
    model=settings.gemini_model,
    google_api_key=settings.google_api_key,
    timeout=settings.llm_timeout_seconds,
    max_retries=settings.llm_max_retries,
)
planner_llm = llm.with_structured_output(Plan)

SOURCES = ["financials", "price_history", "technical_indicators", "documents", "news"]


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
    prompt = build_planner_prompt(
        query=state["query"],
        preferences=state.get("preferences"),
        history_context=state.get("history_context"),
    )
    plan: Plan = planner_llm.invoke(prompt)
    plan_dict = plan.model_dump()
    plan_dict["company"] = normalize_plan_company(plan_dict.get("company"))
    return {"plan": plan_dict, "findings": {}, "completed": [], "steps": 0}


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


@timed_node
def worker_documents(state: ResearchState) -> dict:
    user_id = (state.get("user_id") or "").strip()
    if not user_id:
        return _record(
            state,
            "documents",
            "NOT AVAILABLE: missing authenticated user context for document search.",
        )

    query = build_document_query(state["plan"], state.get("query", ""))
    doc_ids: list[str] = list(state.get("document_ids") or [])
    try:
        data = call_tool_sync(
            "search_financial_documents",
            {"query": query, "user_id": user_id, "top_k": 5},
        )
        summary = summarize_documents(data)
        if summary is None:
            note = data.get("note") or "no relevant passages found in uploaded financial documents."
            text = f"NOT AVAILABLE: {note}"
        else:
            doc_ids = sorted(
                {
                    *doc_ids,
                    *(item["document_id"] for item in (data.get("results") or []) if "document_id" in item),
                }
            )
            text = "[TOOL DATA via MCP search_financial_documents] " + summary
    except ToolCallError as e:
        logger.warning("documents tool failed user_id=%s error=%s", user_id, e)
        text = f"NOT AVAILABLE: document search tool failed ({e})"
    return {**_record(state, "documents", text), "document_ids": doc_ids}


@timed_node
def worker_price_history(state: ResearchState) -> dict:
    ticker = state["plan"].get("ticker")
    if not ticker:
        return _record(state, "price_history", "NOT AVAILABLE: no ticker could be determined for this company.")
    include_note = "technical_indicators" not in (state["plan"].get("data_needed") or [])
    try:
        data = call_tool_sync("get_historical_prices", {"ticker": ticker, "period": "6mo"})
        text = "[TOOL DATA via MCP get_historical_prices] " + summarize_prices(
            data, include_indicators_note=include_note
        )
    except ToolCallError as e:
        logger.warning("price_history tool failed ticker=%s error=%s", ticker, e)
        text = f"NOT AVAILABLE: price tool failed for ticker {ticker} ({e})"
    return _record(state, "price_history", text)


@timed_node
def worker_technical_indicators(state: ResearchState) -> dict:
    ticker = state["plan"].get("ticker")
    if not ticker:
        return _record(
            state,
            "technical_indicators",
            "NOT AVAILABLE: no ticker could be determined for this company.",
        )
    try:
        data = call_tool_sync("calculate_technical_indicators", {"ticker": ticker, "period": "1y"})
        text = "[TOOL DATA via MCP calculate_technical_indicators] " + summarize_indicators(data)
    except ToolCallError as e:
        logger.warning("technical_indicators tool failed ticker=%s error=%s", ticker, e)
        text = f"NOT AVAILABLE: technical indicator tool failed for ticker {ticker} ({e})"
    return _record(state, "technical_indicators", text)


@timed_node
def reporter(state: ResearchState) -> dict:
    findings = state.get("findings", {})
    prompt = build_reporter_prompt(
        company=state["plan"]["company"],
        findings=findings,
        preferences=state.get("preferences"),
        history_context=state.get("history_context"),
    )
    msg = llm.invoke(prompt)
    return {"report": assemble_grounded_report(text_of(msg), findings)}


def build_graph():
    g = StateGraph(ResearchState)
    g.add_node("planner", planner)
    g.add_node("supervisor", supervisor)
    g.add_node("financials", _llm_worker("financials", "Summarize key financial and profitability points."))
    g.add_node("news", _llm_worker("news", "Summarize general themes in recent news and market sentiment."))
    g.add_node("price_history", worker_price_history)
    g.add_node("technical_indicators", worker_technical_indicators)
    g.add_node("documents", worker_documents)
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