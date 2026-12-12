"""LangGraph wiring: nodes, edges, the two routing decisions, checkpointer and store."""

from __future__ import annotations

from pathlib import Path

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import ToolNode
from langgraph.store.base import BaseStore
from langgraph.store.memory import InMemoryStore

from . import nodes
from .state import ScoutState
from .tools import TOOLS


def build_graph(
    checkpointer: BaseCheckpointSaver | None = None,
    store: BaseStore | None = None,
):
    g = StateGraph(ScoutState)

    g.add_node("intake", nodes.intake)
    g.add_node("assess_request", nodes.assess_request)
    g.add_node("ask_user", nodes.ask_user)               # interrupt(): clarifying questions
    g.add_node("plan_search", nodes.plan_search)
    g.add_node("review_plan", nodes.review_plan)         # interrupt(): optional plan approval
    g.add_node("fetch_agent", nodes.fetch_agent)         # LLM with the jobs tool bound
    g.add_node("tools", ToolNode(TOOLS))                 # executes the model's tool calls
    g.add_node("collect_postings", nodes.collect_postings)
    g.add_node("broaden_search", nodes.broaden_search)
    g.add_node("analyse_batch", nodes.analyse_batch)     # fanned out in parallel with Send
    g.add_node("merge_analysis", nodes.merge_analysis)
    g.add_node("write_brief", nodes.write_brief)

    g.add_edge(START, "intake")
    g.add_edge("intake", "assess_request")
    # Decision 1: is the request clear?
    g.add_conditional_edges("assess_request", nodes.route_after_assess,
                            {"ask_user": "ask_user", "plan_search": "plan_search"})
    g.add_edge("ask_user", "assess_request")  # re-assess with the answers (handles vague answers)
    g.add_conditional_edges("plan_search", nodes.route_after_plan,
                            {"review_plan": "review_plan", "fetch_agent": "fetch_agent"})
    g.add_edge("review_plan", "fetch_agent")
    # Tool-calling loop
    g.add_conditional_edges("fetch_agent", nodes.route_after_fetch_agent,
                            {"tools": "tools", "collect_postings": "collect_postings"})
    g.add_edge("tools", "fetch_agent")
    # Decision 2: enough postings? (returns a node name, or a list of Send for the fan-out)
    g.add_conditional_edges("collect_postings", nodes.route_after_collect,
                            ["broaden_search", "analyse_batch", "merge_analysis"])
    g.add_edge("broaden_search", "fetch_agent")
    g.add_edge("analyse_batch", "merge_analysis")
    g.add_edge("merge_analysis", "write_brief")
    g.add_edge("write_brief", END)

    return g.compile(checkpointer=checkpointer or MemorySaver(), store=store or InMemoryStore())


def persistent_store(path: str | Path = "data/memory.sqlite") -> BaseStore:
    """SQLite-backed Store so preferences survive process restarts (stretch goal)."""
    import sqlite3

    from langgraph.store.sqlite import SqliteStore

    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
    store = SqliteStore(conn)
    store.setup()
    return store
