from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.graph import StateGraph, START, END

from app.config import settings
from app.graph.state import ResearchState

llm = ChatGoogleGenerativeAI(
    model=settings.gemini_model,
    google_api_key=settings.google_api_key,
    temperature=0,
)


def planner(state: ResearchState) -> dict:
    msg = llm.invoke(
        "You are a research planner. List 3 short research steps for this request. "
        f"Request: {state['query']}"
    )
    return {"plan": msg.content}


def researcher(state: ResearchState) -> dict:
    # Placeholder: in Phase 4 this will call MCP tools for real data.
    msg = llm.invoke(
        "Using only general knowledge, and clearly marking anything uncertain, "
        f"summarize key points for this plan:\n{state['plan']}"
    )
    return {"findings": msg.content}


def reporter(state: ResearchState) -> dict:
    msg = llm.invoke(
        "Write a short structured research note (Summary, Key Points, Limitations). "
        "This is educational, not investment advice.\n"
        f"Findings:\n{state['findings']}"
    )
    return {"report": msg.content}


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