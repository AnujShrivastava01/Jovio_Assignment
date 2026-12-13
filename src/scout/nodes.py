"""Graph nodes and routing functions.

Node order (see graph.py):
  intake -> assess_request -(unclear)-> ask_user [interrupt] -> assess_request
                           -(clear)---> plan_search -> review_plan [optional interrupt]
  -> fetch_agent <-> tools (LLM tool-calling loop) -> collect_postings
  -(too few, retries left)-> broaden_search -> fetch_agent
  -(enough / retries used)-> analyse_batch x N (parallel, Send) -> merge_analysis -> write_brief
"""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone

from langchain_core.messages import AIMessage, HumanMessage, RemoveMessage, SystemMessage, ToolMessage
from langgraph.graph.message import REMOVE_ALL_MESSAGES
from langgraph.store.base import BaseStore
from langgraph.types import Send, interrupt

from . import analysis, jobs, llm, prompts
from .config import settings
from .memory import load_prefs, save_prefs
from .render import to_markdown
from .schemas import (
    QA,
    BatchExtraction,
    BriefNarrative,
    ClarityAssessment,
    HiringOutlook,
    HiringRequest,
    Insight,
    MarketBrief,
    Recommendations,
    RunNotes,
    SalaryBand,
    SearchPlan,
    SearchPlanDraft,
)
from .state import BatchInput, ScoutState
from .tools import TOOLS

log = logging.getLogger(__name__)


def _clamp(v: int, lo: int, hi: int) -> int:
    try:
        return max(lo, min(hi, int(v)))
    except (TypeError, ValueError):
        return lo


# =========================================================================== #
# 1. Intake
# =========================================================================== #
def intake(state: ScoutState, *, store: BaseStore) -> dict:
    """Validate the request, apply saved preferences, initialise counters."""
    req = HiringRequest.model_validate(state.get("request") or {})
    req.role = req.role.strip()
    req.location = (req.location or "").strip()
    prefs = load_prefs(store, state.get("user_id", "default"))
    stated = {"currency": req.currency, "work_mode": req.work_mode}  # what the user actually said
    assumptions = []
    if not req.currency and prefs.get("currency"):
        req.currency = prefs["currency"]
        assumptions.append(f"Used saved currency preference: {req.currency}.")
    if not req.work_mode and prefs.get("work_mode"):
        req.work_mode = prefs["work_mode"]
        assumptions.append(f"Used saved work-mode preference: {req.work_mode}.")
    return {
        "request": {**req.model_dump(), "original_role": req.role, "original_location": req.location,
                    "saved_prefs": prefs, "stated": stated},
        "clarify_rounds": 0,
        "fetch_attempt": 0,
        "tool_rounds": 0,
        "postings": {},
        "relevant_count": 0,
        "total_reported": 0,
        "assumptions": assumptions,
    }


# =========================================================================== #
# 2. Clarify (human-in-the-loop)
# =========================================================================== #
def assess_request(state: ScoutState) -> dict:
    """Ask the model whether the request is specific enough; normalise it."""
    req = state["request"]
    rounds = state.get("clarify_rounds", 0)
    payload = {
        "role": req["original_role"],
        "location": req["original_location"],
        "seniority": req.get("seniority"),
        "work_mode": req.get("work_mode"),
        "currency": req.get("currency"),
        "notes": req.get("notes"),
        "saved_preferences": req.get("saved_prefs") or {},
        "clarifying_answers_so_far": state.get("qa_log", []),
    }
    msgs = [SystemMessage(prompts.ASSESS_SYSTEM)]
    if rounds >= settings.max_clarify_rounds:
        msgs.append(SystemMessage(prompts.ASSESS_FORCE_DECIDE))
    msgs.append(HumanMessage("Hiring request:\n" + json.dumps(payload, indent=2)))

    try:
        a = llm.structured(ClarityAssessment, msgs)
    except llm.LLMError as e:
        # Don't block the run: search with the request as given and say so.
        a = ClarityAssessment(
            is_clear=True, reasoning="Assessment failed; using the request as given.",
            interpreted_role=req["original_role"], interpreted_location=req["original_location"],
            country_code=(req.get("saved_prefs") or {}).get("country_code", "us"),
            assumptions=["Could not assess the request with the LLM; searched it as given."],
        )
        return {"clarity": a.model_dump(), "warnings": [f"Request assessment failed: {e}"],
                "assumptions": a.assumptions, "request": _apply_assessment(req, a)}

    a.questions = [q.strip() for q in a.questions if q.strip()][:3]
    if not a.is_clear and not a.questions:
        a.is_clear = True  # nothing to ask, so proceed on the model's interpretation
    if rounds >= settings.max_clarify_rounds and not a.is_clear:
        a.is_clear = True
        a.assumptions.append("Proceeded after the maximum clarification rounds with the most common interpretation.")
    return {"clarity": a.model_dump(), "request": _apply_assessment(req, a),
            "assumptions": a.assumptions if a.is_clear else []}


def _apply_assessment(req: dict, a: ClarityAssessment) -> dict:
    country = jobs.supported_country(a.country_code)
    return {
        **req,
        "role": a.interpreted_role or req["original_role"],
        "location": a.interpreted_location,
        "country_code": country,
        "seniority": req.get("seniority") or a.seniority,
        "work_mode": req.get("work_mode") or a.work_mode,
        "currency": req.get("currency") or jobs.COUNTRY_CURRENCY.get(country, "USD"),
        "market_currency": jobs.COUNTRY_CURRENCY.get(country, "USD"),
    }


def route_after_assess(state: ScoutState) -> str:
    return "plan_search" if state["clarity"]["is_clear"] else "ask_user"


def ask_user(state: ScoutState) -> dict:
    """Pause the graph and wait for the user's answers.

    `interrupt()` saves state via the checkpointer and surfaces the questions to
    the caller. The caller resumes with `Command(resume=answers)`; this node then
    re-runs from the top and `interrupt()` returns the answers instead of pausing.
    Accepts answers as a dict {question: answer}, a list (same order), or a string.
    """
    clarity = state["clarity"]
    questions = clarity["questions"][:3]
    answers = interrupt({"type": "clarify", "questions": questions, "reasoning": clarity["reasoning"]})

    if isinstance(answers, dict):
        pairs = [(q, answers.get(q) or answers.get(str(i)) or answers.get(str(i + 1)) or "")
                 for i, q in enumerate(questions)]
    elif isinstance(answers, (list, tuple)):
        pairs = [(q, answers[i] if i < len(answers) else "") for i, q in enumerate(questions)]
    else:
        text = str(answers or "")
        pairs = [(" / ".join(questions), text)]
    qa = [QA(question=q, answer=(str(a).strip() or "(no answer)")).model_dump() for q, a in pairs]
    return {"qa_log": qa, "clarify_rounds": state.get("clarify_rounds", 0) + 1}


# =========================================================================== #
# 3. Plan and gather postings
# =========================================================================== #
def plan_search(state: ScoutState) -> dict:
    req = state["request"]
    context = {k: req.get(k) for k in ("role", "location", "country_code", "seniority", "work_mode", "notes")}
    context["clarifying_answers"] = state.get("qa_log", [])
    warnings = []
    try:
        d = llm.structured(SearchPlanDraft, [
            SystemMessage(prompts.PLAN_SYSTEM),
            HumanMessage("Clarified request:\n" + json.dumps(context, indent=2)),
        ])
    except llm.LLMError as e:
        warnings.append(f"Search planning failed ({e}); used a default plan.")
        d = SearchPlanDraft(title_variants=[req["role"]], broader_titles=[], exclude_keywords=[],
                            max_days_old=30, target_postings=100, rationale="Default plan.")

    titles = list(dict.fromkeys(t.strip() for t in d.title_variants if t.strip()))[:5] or [req["role"]]
    plan = SearchPlan(
        title_variants=titles,
        broader_titles=[t.strip() for t in d.broader_titles if t.strip()][:3],
        exclude_keywords=[k.strip().lower() for k in d.exclude_keywords if k.strip()][:10],
        max_days_old=_clamp(d.max_days_old, 7, 60),
        target_postings=_clamp(d.target_postings, 30, settings.max_postings),
        rationale=d.rationale,
        location=req.get("location", ""),
        country_code=req.get("country_code", "us"),
    )
    return {"plan": plan.model_dump(), "tool_rounds": 0, "warnings": warnings}


def route_after_plan(state: ScoutState) -> str:
    return "review_plan" if state.get("review_plan") else "fetch_agent"


def review_plan(state: ScoutState) -> dict:
    """Optional second pause: user approves or edits the plan before fetching.

    Resume with "approve" (or True/None) to keep it, or a dict of edits, e.g.
    {"title_variants": [...], "location": "Austin", "max_days_old": 45}.
    """
    plan = state["plan"]
    decision = interrupt({"type": "review_plan", "plan": plan})
    if not isinstance(decision, dict):
        return {}
    edits = {}
    for key in ("title_variants", "broader_titles", "exclude_keywords"):
        if isinstance(decision.get(key), list):
            edits[key] = [str(x).strip() for x in decision[key] if str(x).strip()][:6]
    if isinstance(decision.get("location"), str):
        edits["location"] = decision["location"].strip()
    if decision.get("country_code"):
        edits["country_code"] = jobs.supported_country(decision["country_code"])
    if decision.get("max_days_old") is not None:
        edits["max_days_old"] = _clamp(decision["max_days_old"], 1, 90)
    if decision.get("target_postings") is not None:
        edits["target_postings"] = _clamp(decision["target_postings"], 10, settings.max_postings)
    if not edits.get("title_variants", True):
        edits.pop("title_variants")
    note = [f"User edited the search plan: {sorted(edits)}"] if edits else []
    return {"plan": {**plan, **edits}, "assumptions": note}


def _plan_message(plan: dict, attempt: int) -> str:
    scope = "" if plan["location"] else f"  (empty: search all of {plan['country_code'].upper()})"
    return (
        f"Search plan (attempt {attempt + 1}):\n"
        f"- title variants: {plan['title_variants']}\n"
        f"- where: {plan['location']!r}{scope}\n"
        f"- country: {plan['country_code']}\n"
        f"- max_days_old: {plan['max_days_old']}\n"
        f"- target postings: {plan['target_postings']}\n"
        "Fetch postings now."
    )


def fetch_agent(state: ScoutState) -> dict:
    """One LLM turn with the jobs tool bound. The model decides which calls to make."""
    rounds = state.get("tool_rounds", 0)
    update: list = []
    if rounds == 0:
        convo = [SystemMessage(prompts.FETCH_SYSTEM),
                 HumanMessage(_plan_message(state["plan"], state.get("fetch_attempt", 0)))]
        update = [RemoveMessage(id=REMOVE_ALL_MESSAGES), *convo]  # fresh conversation per attempt
    else:
        convo = list(state["messages"])
    try:
        ai = llm.tool_model(TOOLS).invoke(convo)
    except Exception as e:
        log.warning("fetch_agent model call failed: %s", e)
        ai = AIMessage(content=f"(model error: {e})")
    return {"messages": update + [ai], "tool_rounds": rounds + 1}


def route_after_fetch_agent(state: ScoutState) -> str:
    last = state["messages"][-1] if state.get("messages") else None
    if isinstance(last, AIMessage) and last.tool_calls and state.get("tool_rounds", 0) <= settings.max_tool_rounds:
        return "tools"
    return "collect_postings"


def collect_postings(state: ScoutState) -> dict:
    """Pull postings out of this attempt's ToolMessages, dedupe, count relevant ones."""
    plan = state["plan"]
    new: list[dict] = []
    searches: list[str] = []
    errors: list[str] = []
    total = state.get("total_reported", 0)
    n_tool_msgs = 0
    for m in state.get("messages", []):
        if isinstance(m, ToolMessage):
            n_tool_msgs += 1
            try:
                summary = json.loads(m.content) if isinstance(m.content, str) else {}
            except json.JSONDecodeError:
                summary = {}
            if summary.get("error"):
                errors.append(summary["error"])
            if summary.get("query"):
                q = summary["query"]
                searches.append(f"{q['what']!r} in {q['where'] or 'whole country'} "
                                f"({q['country']}, {q['max_days_old']}d): {summary.get('returned', 0)} returned")
            total = max(total, int(summary.get("total_matches_reported") or 0))
            if isinstance(m.artifact, list):
                new.extend(m.artifact)

    warnings = []
    if n_tool_msgs == 0:
        # The model made no tool calls: run the plan directly so the run still has data.
        warnings.append("The model made no tool calls on this attempt; ran the search plan directly.")
        for title in plan["title_variants"]:
            try:
                t, posts = jobs.search(title, plan["location"], plan["country_code"], plan["max_days_old"], 1)
                total = max(total, t or 0)
                new.extend(posts)
                searches.append(f"{title!r} in {plan['location'] or 'whole country'} (direct): {len(posts)} returned")
            except jobs.JobsAPIError as e:
                errors.append(str(e))
    if errors:
        warnings.append("Jobs API errors: " + "; ".join(sorted(set(errors)))[:400])

    merged, dropped = analysis.dedupe(new, state.get("postings") or {})
    if len(merged) > settings.max_postings * 2:  # bound memory; keep the most recent
        keep = sorted(merged.values(), key=lambda p: p["created"], reverse=True)[: settings.max_postings * 2]
        merged = {p["id"]: p for p in keep}
    relevant = analysis.relevant_postings(merged, plan)
    return {
        "postings": merged,
        "relevant_count": len(relevant),
        "total_reported": total,
        "searches": searches,
        "warnings": warnings,
        "assumptions": [f"Removed {dropped} duplicate postings."] if dropped else [],
    }


def route_after_collect(state: ScoutState):
    """Decision 2: enough postings? Else broaden (max twice). Else fan out analysis."""
    if state.get("relevant_count", 0) < settings.min_postings and \
            state.get("fetch_attempt", 0) < settings.max_broaden_retries:
        return "broaden_search"
    relevant = analysis.relevant_postings(state.get("postings") or {}, state["plan"])
    if not relevant:
        return "merge_analysis"
    relevant.sort(key=lambda p: p["created"], reverse=True)
    relevant = relevant[: settings.max_postings]
    size = settings.batch_size
    role = state["request"]["role"]
    return [
        Send("analyse_batch", BatchInput(
            batch_id=i // size, role=role,
            postings=[{"id": p["id"], "title": p["title"], "company": p["company"],
                       "description": analysis.excerpt(p["description"], settings.description_chars)}
                      for p in relevant[i: i + size]],
        ))
        for i in range(0, len(relevant), size)
    ]


def broaden_search(state: ScoutState) -> dict:
    """Deterministic broadening ladder (predictable, explainable):

    attempt 1: add broader titles and widen recency to 60 days;
    attempt 2: drop the city filter (whole country) and widen recency to 90 days.
    """
    plan = dict(state["plan"])
    attempt = state.get("fetch_attempt", 0) + 1
    if attempt == 1:
        plan["title_variants"] = list(dict.fromkeys(plan["title_variants"] + plan.get("broader_titles", [])))[:7]
        plan["max_days_old"] = max(plan["max_days_old"], 60)
        change = "added broader titles and widened the window to 60 days"
    else:
        old = plan["location"] or "whole country"
        plan["location"] = ""
        plan["max_days_old"] = 90
        change = f"widened location from {old!r} to the whole country and the window to 90 days"
    return {
        "plan": plan,
        "fetch_attempt": attempt,
        "tool_rounds": 0,
        "assumptions": [f"Only {state.get('relevant_count', 0)} relevant postings found; broadened search "
                        f"(retry {attempt}): {change}."],
    }


# =========================================================================== #
# 4. Analyse (parallel batches) and merge
# =========================================================================== #
def analyse_batch(payload: BatchInput) -> dict:
    """Extract skills/relevance/seniority for one batch of postings."""
    posts = payload["postings"]
    # Real job ids can be ~200 random characters, which models sometimes copy back
    # wrong. Give the model short ids (p1, p2, ...) and map them back here.
    alias = {f"p{i + 1}": p["id"] for i, p in enumerate(posts)}
    ids = set(alias.values())
    text = "\n\n".join(
        f"[posting_id={short}]\nTitle: {p['title']}\nCompany: {p['company']}\nDescription: {p['description']}"
        for short, p in zip(alias, posts)
    )
    error = None
    try:
        out = llm.structured(BatchExtraction, [
            SystemMessage(prompts.EXTRACT_SYSTEM),
            HumanMessage(f"Target role: {payload['role']}\n\nPostings ({len(posts)}):\n\n{text}"),
        ], effort="low")  # repetitive extraction; deep reasoning only slows it down
        extractions = []
        for e in out.postings:
            real = alias.get(e.posting_id.strip())
            if real:
                extractions.append({**e.model_dump(), "posting_id": real})
    except llm.LLMError as e:
        error = str(e)
        extractions = []
    got = {e["posting_id"] for e in extractions}
    # Postings the model skipped stay in the counts (relevant by title), with no skills.
    extractions += [{"posting_id": pid, "relevant": True, "skills": [], "seniority": "unknown"}
                    for pid in ids - got]
    return {"batch_results": [{"batch_id": payload["batch_id"], "extractions": extractions,
                               "missing": len(ids - got), "error": error}]}


def merge_analysis(state: ScoutState) -> dict:
    plan = state["plan"]
    req = state["request"]
    results = state.get("batch_results", [])
    extractions = [e for r in results for e in r["extractions"]]
    llm_irrelevant = {e["posting_id"] for e in extractions if not e.get("relevant", True)}
    candidates = analysis.relevant_postings(state.get("postings") or {}, plan)
    analysed_ids = {e["posting_id"] for e in extractions}
    final = [p for p in candidates if p["id"] in analysed_ids and p["id"] not in llm_irrelevant]

    currency = req.get("market_currency", "USD")
    stats, facts, assumptions = analysis.compute_stats(final, extractions, currency, state.get("total_reported"))

    warnings = []
    errs = [r for r in results if r.get("error")]
    if errs:
        warnings.append(f"{len(errs)} of {len(results)} analysis batches failed; their postings count toward "
                        "volume/pay but have no skills.")
    missing = sum(r.get("missing", 0) for r in results)
    if missing:
        warnings.append(f"The model skipped {missing} postings during skill extraction.")
    if llm_irrelevant:
        assumptions.append(f"The model judged {len(llm_irrelevant)} title-matched postings to be a different role; excluded.")
    if len(final) < settings.min_postings:
        warnings.append(f"Only {len(final)} relevant postings after {state.get('fetch_attempt', 0)} broadened "
                        f"retries; findings are thin and confidence is reduced accordingly.")
    if req.get("currency") and req["currency"].upper() != currency:
        assumptions.append(f"Requested currency {req['currency']} differs from the market currency {currency}; "
                           f"figures are reported in {currency} without FX conversion.")
    return {"stats": stats, "facts": facts, "assumptions": assumptions, "warnings": warnings}


# =========================================================================== #
# 5. Write the brief
# =========================================================================== #
_NUM = re.compile(r"\d[\d,]*\.?\d*")


def _numbers_supported(statement: str, evidence: str) -> bool:
    """Every number in an insight must appear in its fact (or the stats)."""
    ev = evidence.replace(",", "")
    for raw in _NUM.findall(statement):
        n = raw.replace(",", "").rstrip(".")
        if n and n not in ev:
            return False
    return True


def write_brief(state: ScoutState, *, store: BaseStore) -> dict:
    req = state["request"]
    stats = state.get("stats") or {}
    facts = state.get("facts") or []
    fact_by_id = {f["id"]: f for f in facts}
    demand = stats.get("demand", {})
    comp = stats.get("compensation", {})
    skills = stats.get("skills", {})
    signals = stats.get("outlook_signals", {})
    n = demand.get("relevant_postings", 0)
    warnings: list[str] = []
    location = req.get("location") or f"{req.get('country_code', '').upper()} (nationwide)"

    narrative = None
    if n:
        context = {
            "request": {k: req.get(k) for k in ("role", "location", "country_code", "seniority", "work_mode")},
            "facts": facts,
            "statistics": stats,
        }
        try:
            narrative = llm.structured(BriefNarrative, [
                SystemMessage(prompts.BRIEF_SYSTEM),
                HumanMessage(json.dumps(context, indent=2, default=str)),
            ])
        except llm.LLMError as e:
            warnings.append(f"Narrative generation failed ({e}); used a template summary.")

    # ---- insights: confidence and counts always come from the computed facts ----
    insights: list[Insight] = []
    stats_text = json.dumps(stats, default=str)
    used = set()
    for d in (narrative.insights if narrative else []):
        f = fact_by_id.get(d.fact_id)
        if not f or d.fact_id in used:
            continue
        used.add(d.fact_id)
        stmt = d.statement.strip()
        if not _numbers_supported(stmt, f["value"] + " " + stats_text):
            warnings.append(f"Replaced an insight whose numbers did not match fact '{f['id']}'.")
            stmt = f["value"]
        insights.append(Insight(statement=stmt, dimension=f["dimension"],
                                confidence=f["confidence"], posting_count=f["posting_count"]))
    if not insights:
        insights = [Insight(statement=f["value"], dimension=f["dimension"], confidence=f["confidence"],
                            posting_count=f["posting_count"]) for f in facts]

    # ---- recommendations ----
    top_skill_names = [s["skill"] for s in skills.get("top_skills", [])]
    lower = {s.lower(): s for s in top_skill_names}
    lead = [lower[s.lower()] for s in (narrative.lead_skills if narrative else []) if s.lower() in lower]
    lead = list(dict.fromkeys(lead))[:6] or top_skill_names[:5]
    band = None
    if comp.get("postings_with_disclosed_salary", 0) >= 5 and comp.get("p25"):
        band = SalaryBand(low=comp["p25"], high=comp["p75"], currency=comp["currency"],
                          basis=f"middle 50% of {comp['postings_with_disclosed_salary']} employer-disclosed salaries")
    top_title = (demand.get("top_titles") or [{"title": req["role"]}])[0]["title"]
    title = (narrative.recommended_title if narrative else None) or top_title

    # ---- outlook ----
    if narrative:
        outlook = HiringOutlook(rating=narrative.hiring_outlook, reason=narrative.outlook_reason)
    else:
        outlook = HiringOutlook(
            rating=signals.get("heuristic_suggestion", "Hard to fill" if n == 0 else "Competitive"),
            reason=("No relevant postings were found, so demand could not be measured; treat as niche."
                    if n == 0 else f"Heuristic from {n} postings and {demand.get('distinct_employers', 0)} employers."),
        )
    if n < settings.medium_conf_n and "thin" not in outlook.reason.lower():
        outlook.reason += " (Based on thin evidence; directional only.)"

    if narrative:
        summary = narrative.summary
    elif n:
        summary = (f"We analysed {n} relevant postings for {req['role']} in {location}. "
                   + (f"Median disclosed pay is {comp['currency']} {comp['median']:,} per year. " if comp.get("median") else "")
                   + (f"Top skills: {', '.join(top_skill_names[:3])}." if top_skill_names else ""))
    else:
        summary = (f"No relevant live postings were found for {req['role']} in {location}, even after "
                   "broadening the search. The role may be niche here, or titled differently; a manual check is advised.")

    all_warnings = list(dict.fromkeys(state.get("warnings", []) + warnings))
    notes = RunNotes(
        data_source={"jsearch": "JSearch (Google for Jobs)", "adzuna": "Adzuna"}[jobs.provider_name()],
        questions_asked=[QA(**qa) for qa in state.get("qa_log", [])],
        search_plan={k: state["plan"].get(k) for k in ("title_variants", "location", "country_code",
                                                       "max_days_old", "target_postings")} if state.get("plan") else None,
        searches=state.get("searches", []),
        broaden_retries=state.get("fetch_attempt", 0),
        postings_fetched=len(state.get("postings") or {}),
        postings_analysed=n,
        assumptions=list(dict.fromkeys(state.get("assumptions", []))),
        warnings=all_warnings,
    )
    brief = MarketBrief(
        role=req["role"],
        location=location,
        generated_at=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        summary=summary,
        insights=insights,
        recommendations=Recommendations(job_title=title, salary_band=band, top_skills=lead),
        hiring_outlook=outlook,
        market_stats=stats,
        run_notes=notes,
    ).model_dump()

    stated = req.get("stated") or {}
    save_prefs(store, state.get("user_id", "default"), {
        "currency": stated.get("currency"),  # only remember what the user explicitly chose
        "country_code": req.get("country_code"),
        "work_mode": stated.get("work_mode"),
        "last_location": req.get("location"),
    })
    return {"brief": brief, "brief_markdown": to_markdown(brief), "warnings": warnings}
