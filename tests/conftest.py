"""Offline fakes: a scripted LLM and a synthetic jobs API, so the whole graph runs without keys."""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone

import pytest
from langchain_core.messages import AIMessage, ToolMessage

from scout import jobs, llm
from scout.schemas import (
    BatchExtraction,
    BriefNarrative,
    ClarityAssessment,
    InsightDraft,
    PostingSkills,
    SearchPlanDraft,
)

NOW = datetime.now(timezone.utc)


def make_postings(n: int, title: str = "Data Analyst", prefix: str = "p", currency_scale: float = 1.0) -> list[dict]:
    out = []
    for i in range(n):
        disclosed = i % 2 == 0
        out.append({
            "id": f"{prefix}{i}",
            "title": f"{'Senior ' if i % 5 == 0 else ''}{title}",
            "company": f"Company {i % 7}",
            "location": "Bangalore, Karnataka",
            "created": (NOW - timedelta(days=i % 20)).isoformat(),
            "description": f"Opening #{i}. We need SQL, Postgres and Python. " + ("PostgreSQL experience a plus." if i % 3 == 0 else ""),
            "salary_min": (600000 + 10000 * (i % 10)) * currency_scale if disclosed else None,
            "salary_max": (900000 + 10000 * (i % 10)) * currency_scale if disclosed else None,
            "salary_is_predicted": False,
            "contract_time": "full_time", "contract_type": None, "category": "IT Jobs",
            "url": f"https://example.com/{prefix}{i}", "source_query": title,
        })
    return out


class FakeJobsAPI:
    """Synthetic jobs API (stands in for JSearch/Adzuna). `per_query` postings per call; `fail` raises JobsAPIError."""

    def __init__(self, per_query: int = 60, fail: bool = False):
        self.per_query = per_query
        self.fail = fail
        self.calls: list[tuple] = []

    def __call__(self, what, where="", country="us", max_days_old=30, pages=2):
        self.calls.append((what, where, country, max_days_old, pages))
        if self.fail:
            raise jobs.JobsAPIError("Jobs API request failed after 4 attempts (HTTP 429).")
        slug = re.sub(r"\W+", "", what.lower())
        return self.per_query * 3, make_postings(self.per_query, title=what.title(), prefix=f"{slug}{where}{max_days_old}-")


class FakeToolModel:
    """Calls search_jobs once per title variant found in the plan message, then stops."""

    def invoke(self, convo):
        if any(isinstance(m, ToolMessage) for m in convo):
            return AIMessage(content="Fetched postings for all title variants.")
        plan_msg = convo[-1].content
        titles = json.loads(re.search(r"title variants: (\[.*?\])", plan_msg).group(1).replace("'", '"'))
        where = re.search(r"- where: '([^']*)'", plan_msg)
        days = int(re.search(r"max_days_old: (\d+)", plan_msg).group(1))
        country = re.search(r"- country: (\w+)", plan_msg).group(1)
        return AIMessage(content="", tool_calls=[
            {"name": "search_jobs", "id": f"call_{i}", "type": "tool_call",
             "args": {"what": t, "where": where.group(1) if where else "", "country": country,
                      "max_days_old": days, "pages": 1}}
            for i, t in enumerate(titles)
        ])


def fake_structured(schema, messages, retries=2, effort=None):
    text = "\n".join(str(m.content) for m in messages)
    if schema is ClarityAssessment:
        req = json.loads(text.split("Hiring request:\n", 1)[1])
        answered = bool(req["clarifying_answers_so_far"])
        if req["role"].strip().lower() == "engineer" and not answered and "MUST" not in text:
            return ClarityAssessment(
                is_clear=False, reasoning="Engineer and Texas are both ambiguous.",
                questions=["Which kind of engineer: software, civil, or mechanical?",
                           "All of Texas, or a specific city like Austin or Houston?"],
                interpreted_role="Engineer", interpreted_location="Texas", country_code="us")
        role = req["role"]
        loc = req["location"]
        if answered:
            ans = " ".join(qa["answer"] for qa in req["clarifying_answers_so_far"]).lower()
            role = "Software Engineer" if "software" in ans else role
            loc = "Austin" if "austin" in ans else loc
        country = "in" if "bangalore" in loc.lower() else "us"
        return ClarityAssessment(is_clear=True, reasoning="Clear.", interpreted_role=role,
                                 interpreted_location=loc, country_code=country)
    if schema is SearchPlanDraft:
        role = json.loads(text.split("Clarified request:\n", 1)[1])["role"]
        return SearchPlanDraft(title_variants=[role, f"Junior {role}"], broader_titles=[f"{role.split()[-1]}"],
                               exclude_keywords=["civil"], max_days_old=30, target_postings=100,
                               rationale="test")
    if schema is BatchExtraction:
        ids = re.findall(r"\[posting_id=([^\]]+)\]", text)
        return BatchExtraction(postings=[
            PostingSkills(posting_id=pid, relevant=True,
                          skills=["SQL", "Postgres", "PostgreSQL", "Python"] + (["Tableau"] if k % 2 else []),
                          seniority="senior" if k % 5 == 0 else "mid")
            for k, pid in enumerate(ids)
        ])
    if schema is BriefNarrative:
        facts = json.loads(text[text.index("{"):])["facts"]
        return BriefNarrative(
            summary="Test summary.",
            insights=[InsightDraft(fact_id=f["id"], statement=f["value"]) for f in facts[:6]],
            recommended_title="Data Analyst", lead_skills=["SQL", "Python", "PostgreSQL", "NotASkill"],
            hiring_outlook="Competitive", outlook_reason="Many employers are hiring.")
    raise AssertionError(f"unexpected schema {schema}")


@pytest.fixture
def fakes(monkeypatch):
    from scout import tools
    tools._CACHE.clear()
    api = FakeJobsAPI()
    monkeypatch.setattr(jobs, "search", api)
    monkeypatch.setattr(llm, "structured", fake_structured)
    monkeypatch.setattr(llm, "tool_model", lambda tools: FakeToolModel())
    return api
