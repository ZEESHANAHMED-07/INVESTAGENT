import logging
import time
from functools import wraps

from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.graph import StateGraph, START, END

from app.config import settings
from app.graph.doc_summary import (
    build_document_query,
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
    plan: Plan = planner_llm.invoke(
        "You are a research planner for an educational investment research tool. "
        "Break this request into 1-5 short research tasks and list which data "
        "sources are needed. Include 'technical_indicators' whenever the user asks "
        "for technical analysis, price trends, momentum, moving averages, RSI, MACD, "
        "or Bollinger Bands. Include 'documents' whenever the user asks about annual "
        "reports, filings, earnings releases, or uploaded PDFs/documents. If the request "
        "names a company, set company to that name; if the request does NOT name a "
        "company (for example, it refers generically to 'the uploaded report' or "
        "'the document'), set company to the exact string 'the uploaded document' and "
        "never invent a placeholder company name. If the company is listed on NSE and "
        "you are confident of its ticker, give it with the .NS suffix; otherwise leave "
        "ticker null.\n"
        f"Request: {state['query']}"
    )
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
    query = build_document_query(state["plan"], state.get("query", ""))
    try:
        data = call_tool_sync("search_financial_documents", {"query": query, "top_k": 5})
        summary = summarize_documents(data)
        if summary is None:
            note = data.get("note") or "no relevant passages found in uploaded financial documents."
            text = f"NOT AVAILABLE: {note}"
        else:
            text = "[TOOL DATA via MCP search_financial_documents] " + summary
    except ToolCallError as e:
        logger.warning("documents tool failed error=%s", e)
        text = f"NOT AVAILABLE: document search tool failed ({e})"
    return _record(state, "documents", text)


@timed_node
def worker_price_history(state: ResearchState) -> dict:
    ticker = state["plan"].get("ticker")
    if not ticker:
        return _record(state, "price_history", "NOT AVAILABLE: no ticker could be determined for this company.")
    try:
        data = call_tool_sync("get_historical_prices", {"ticker": ticker, "period": "6mo"})
        text = "[TOOL DATA via MCP get_historical_prices] " + summarize_prices(data)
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
    prompt = build_reporter_prompt(
        company=state["plan"]["company"],
        findings=state.get("findings", {}),
    )
    msg = llm.invoke(prompt)
    return {"report": text_of(msg)}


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