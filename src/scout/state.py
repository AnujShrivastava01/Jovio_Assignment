"""Typed graph state.

Every field is listed with the node(s) that write it. Fields annotated with a
reducer (operator.add / add_messages) are *appended to* when a node returns
them; all other fields are overwritten.
"""

from __future__ import annotations

import operator
from typing import Annotated, Any, Optional, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages


class ScoutState(TypedDict, total=False):
    # ---- input (set by the caller) -------------------------------------
    request: dict                 # HiringRequest as dict; updated by assess_request
    user_id: str                  # namespace for long-term preferences in the Store
    review_plan: bool             # if True, pause for the user to approve/edit the plan

    # ---- clarification (assess_request, ask_user) -----------------------
    clarity: Optional[dict]       # latest ClarityAssessment from the model
    clarify_rounds: int           # how many times we've paused to ask
    qa_log: Annotated[list[dict], operator.add]  # [{question, answer}] for run notes

    # ---- search (plan_search, review_plan, broaden_search) -------------
    plan: Optional[dict]          # SearchPlan as dict (current, possibly broadened)
    fetch_attempt: int            # 0 = initial search, 1..2 = broadened retries

    # ---- tool calling (fetch_agent, tools, collect_postings) -----------
    messages: Annotated[list[AnyMessage], add_messages]  # LLM <-> tool turns, reset per attempt
    tool_rounds: int              # LLM turns in the current attempt (caps the loop)
    postings: dict[str, dict]     # deduplicated postings keyed by job id (merged across attempts)
    relevant_count: int           # postings whose title matches the plan
    total_reported: int           # largest "total matches" the jobs API reported (Adzuna only)
    searches: Annotated[list[str], operator.add]  # every query executed, for run notes

    # ---- analysis (analyse_batch via Send, merge_analysis) -------------
    batch_results: Annotated[list[dict], operator.add]  # one entry per parallel batch
    stats: dict                   # computed demand / pay / skills numbers
    facts: list[dict]             # evidence items with confidence + posting counts

    # ---- output (write_brief) -------------------------------------------
    brief: dict                   # MarketBrief as dict
    brief_markdown: str

    # ---- run notes (any node) ------------------------------------------
    assumptions: Annotated[list[str], operator.add]
    warnings: Annotated[list[str], operator.add]


class BatchInput(TypedDict):
    """Private payload sent to each parallel `analyse_batch` worker via Send."""

    batch_id: int
    role: str
    postings: list[dict[str, Any]]
