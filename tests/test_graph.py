"""End-to-end graph tests with fakes (no network, no API keys)."""

from __future__ import annotations

from langgraph.store.memory import InMemoryStore

from scout import llm, runner
from scout.graph import build_graph
from scout.schemas import MarketBrief


def test_clear_request_goes_straight_through(fakes):
    g = build_graph()
    r = runner.start(g, {"role": "Data Analyst", "location": "Bangalore"})
    assert r.done, "a clear request must not pause"
    brief = MarketBrief.model_validate(r.brief)
    assert brief.run_notes.questions_asked == []
    assert brief.market_stats["compensation"]["currency"] == "INR"
    assert brief.market_stats["demand"]["relevant_postings"] == 120
    assert brief.recommendations.salary_band is not None
    assert "NotASkill" not in brief.recommendations.top_skills  # lead skills must come from the data
    assert all(i.confidence in ("High", "Medium", "Low") for i in brief.insights)
    assert "# Talent Market Brief" in r.markdown


def test_ambiguous_request_pauses_and_resumes(fakes):
    g = build_graph()
    r = runner.start(g, {"role": "Engineer", "location": "Texas"})
    assert not r.done and r.interrupt["type"] == "clarify"
    assert 1 <= len(r.interrupt["questions"]) <= 3
    r2 = runner.resume(g, r.thread_id, ["Software engineer", "Austin"])
    assert r2.done
    notes = r2.brief["run_notes"]
    assert [qa["answer"] for qa in notes["questions_asked"]] == ["Software engineer", "Austin"]
    assert r2.brief["role"] == "Software Engineer"
    assert r2.brief["location"] == "Austin"


def test_vague_answer_is_capped_and_assumed(fakes):
    g = build_graph()
    r = runner.start(g, {"role": "Engineer", "location": "Texas"})
    r = runner.resume(g, r.thread_id, ["not sure", "anywhere"])
    assert r.done  # proceeds on an assumption instead of looping forever


def test_niche_role_broadens_at_most_twice(fakes):
    fakes.per_query = 3  # far below MIN_POSTINGS
    g = build_graph()
    r = runner.start(g, {"role": "Data Analyst", "location": "Bangalore"})
    assert r.done
    notes = r.brief["run_notes"]
    assert notes["broaden_retries"] == 2
    assert any("Only" in w and "relevant postings" in w for w in notes["warnings"])
    # second retry drops the city filter
    assert fakes.calls[-1][1] == ""


def test_api_failure_does_not_crash(fakes):
    fakes.fail = True
    g = build_graph()
    r = runner.start(g, {"role": "Data Analyst", "location": "Bangalore"})
    assert r.done
    assert r.brief["market_stats"] == {} or r.brief["market_stats"]["demand"]["relevant_postings"] == 0
    assert any("Jobs API errors" in w for w in r.brief["run_notes"]["warnings"])
    assert r.brief["hiring_outlook"]["rating"] in ("Favourable", "Competitive", "Hard to fill")


def test_large_volume_is_batched(fakes, monkeypatch):
    fakes.per_query = 130  # two title variants -> 260 postings
    seen_batches = []
    real = llm.structured

    def spy(schema, messages, retries=2):
        if schema.__name__ == "BatchExtraction":
            seen_batches.append(1)
        return real(schema, messages, retries)

    monkeypatch.setattr(llm, "structured", spy)
    g = build_graph()
    r = runner.start(g, {"role": "Data Analyst", "location": "Bangalore"})
    assert r.done
    assert r.brief["market_stats"]["demand"]["relevant_postings"] > 200
    assert len(seen_batches) >= 6  # 260 / 40 per batch, run in parallel via Send


def test_failed_batch_is_reported_not_fatal(fakes, monkeypatch):
    real = llm.structured

    def flaky(schema, messages, retries=2):
        if schema.__name__ == "BatchExtraction":
            raise llm.LLMError("malformed output")
        return real(schema, messages, retries)

    monkeypatch.setattr(llm, "structured", flaky)
    r = runner.start(build_graph(), {"role": "Data Analyst", "location": "Bangalore"})
    assert r.done
    assert any("analysis batches failed" in w for w in r.brief["run_notes"]["warnings"])


def test_plan_review_pause_applies_edits(fakes):
    g = build_graph()
    r = runner.start(g, {"role": "Data Analyst", "location": "Bangalore"}, review_plan=True)
    assert r.interrupt["type"] == "review_plan"
    r = runner.resume(g, r.thread_id, {"title_variants": ["BI Analyst"], "max_days_old": 14})
    assert r.done
    assert {c[0] for c in fakes.calls} == {"BI Analyst"}
    assert r.brief["run_notes"]["search_plan"]["max_days_old"] == 14


def test_currency_preference_is_remembered(fakes):
    store = InMemoryStore()
    g = build_graph(store=store)
    runner.start(g, {"role": "Data Analyst", "location": "Bangalore", "currency": "INR"}, user_id="csm1")
    r = runner.start(g, {"role": "Data Analyst", "location": "Bangalore"}, user_id="csm1")
    assert any("saved currency preference: INR" in a for a in r.brief["run_notes"]["assumptions"])
