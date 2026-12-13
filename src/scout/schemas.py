"""Pydantic models.

Two kinds live here:
* LLM output schemas (ClarityAssessment, SearchPlanDraft, BatchExtraction,
  BriefNarrative). These are passed to `with_structured_output`, so the model is
  constrained to produce them; nothing is parsed out of free text.
* The final MarketBrief, assembled in code from computed numbers plus the
  LLM's narrative, so every number traces back to postings.

Schemas avoid numeric/length constraints the provider's JSON-schema mode may not
support; bounds are enforced in code after parsing instead.
"""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

Confidence = Literal["High", "Medium", "Low"]
Outlook = Literal["Favourable", "Competitive", "Hard to fill"]
Dimension = Literal["demand", "compensation", "skills"]


# --------------------------------------------------------------------------- #
# Input
# --------------------------------------------------------------------------- #
class HiringRequest(BaseModel):
    role: str
    location: str = ""
    seniority: Optional[str] = None
    work_mode: Optional[str] = Field(None, description="remote, hybrid or on-site")
    currency: Optional[str] = None
    notes: Optional[str] = None


# --------------------------------------------------------------------------- #
# LLM output schemas
# --------------------------------------------------------------------------- #
class ClarityAssessment(BaseModel):
    """The model's verdict on whether the request is specific enough to search."""

    is_clear: bool = Field(
        description="True only if role family AND searchable location are unambiguous."
    )
    reasoning: str = Field(description="One or two sentences explaining the verdict.")
    questions: list[str] = Field(
        default_factory=list,
        description="1-3 short, targeted questions when is_clear is false; empty otherwise.",
    )
    interpreted_role: str = Field(description="Best current reading of the job title.")
    interpreted_location: str = Field(
        description="Searchable location (city or region). Empty string means whole country."
    )
    country_code: str = Field(
        description="Two-letter ISO country code, e.g. us, gb, in, ca, au, de."
    )
    seniority: Optional[str] = None
    work_mode: Optional[str] = None
    assumptions: list[str] = Field(
        default_factory=list,
        description="Assumptions made to fill gaps (recorded in the run notes).",
    )


class SearchPlanDraft(BaseModel):
    """Search plan proposed by the model; bounds are clamped in code."""

    title_variants: list[str] = Field(
        description="2-5 job-title search phrases employers actually use for this role."
    )
    broader_titles: list[str] = Field(
        description="1-3 broader or adjacent titles to use only if results are thin."
    )
    exclude_keywords: list[str] = Field(
        default_factory=list,
        description="Title words that signal an irrelevant posting (e.g. 'civil' for software).",
    )
    max_days_old: int = Field(description="Posting recency window in days (14-60 typical).")
    target_postings: int = Field(description="How many postings to aim for (50-300).")
    rationale: str = Field(description="One sentence on why these titles and window.")


class SearchPlan(SearchPlanDraft):
    location: str
    country_code: str


class PostingSkills(BaseModel):
    posting_id: str
    relevant: bool = Field(description="False if the posting is clearly a different role.")
    skills: list[str] = Field(
        description="Concrete skills/tools/certifications required or preferred, canonical names."
    )
    seniority: Optional[Literal["intern", "junior", "mid", "senior", "lead", "unknown"]] = None


class BatchExtraction(BaseModel):
    postings: list[PostingSkills]


class InsightDraft(BaseModel):
    fact_id: str = Field(description="id of the fact this insight is based on")
    statement: str = Field(description="One sentence, using only numbers from that fact.")


class BriefNarrative(BaseModel):
    summary: str = Field(description="2-3 sentences on the market for this role and location.")
    insights: list[InsightDraft]
    recommended_title: str
    lead_skills: list[str] = Field(description="3-6 skills to lead the job description with.")
    hiring_outlook: Outlook
    outlook_reason: str = Field(description="One line, citing the evidence.")


# --------------------------------------------------------------------------- #
# Final brief
# --------------------------------------------------------------------------- #
class Insight(BaseModel):
    statement: str
    dimension: Dimension
    confidence: Confidence
    posting_count: int = Field(description="Postings behind this finding")


class SalaryBand(BaseModel):
    low: int
    high: int
    currency: str
    period: Literal["annual"] = "annual"
    basis: str = Field(description="How the band was derived")


class Recommendations(BaseModel):
    job_title: str
    salary_band: Optional[SalaryBand]
    top_skills: list[str]


class HiringOutlook(BaseModel):
    rating: Outlook
    reason: str


class QA(BaseModel):
    question: str
    answer: str


class RunNotes(BaseModel):
    data_source: str = ""
    questions_asked: list[QA]
    search_plan: Optional[dict] = None
    searches: list[str]
    broaden_retries: int
    postings_fetched: int
    postings_analysed: int
    assumptions: list[str]
    warnings: list[str]


class MarketBrief(BaseModel):
    role: str
    location: str
    generated_at: str
    summary: str
    insights: list[Insight]
    recommendations: Recommendations
    hiring_outlook: HiringOutlook
    market_stats: dict
    run_notes: RunNotes
