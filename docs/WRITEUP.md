# Talent Market Scout: write-up

## Architecture

The agent is one LangGraph `StateGraph` over a typed `ScoutState` (`src/scout/state.py`). I split
the work by **who is best at it**: the LLM makes judgement calls (is this request ambiguous? which
titles do employers use? which skills does this posting ask for? what's the outlook?), and plain
Python computes every number (counts, recency, salary median and middle 50%, skill shares,
confidence). The brief therefore can't contain a figure that doesn't trace back to postings.

```
intake → assess_request ─unclear→ ask_user ⏸ → assess_request
                        └clear→ plan_search → [review_plan ⏸] → fetch_agent ⇄ tools
→ collect_postings ─too few & retries left→ broaden_search → fetch_agent
                   └enough / retries used→ analyse_batch × N (Send) → merge_analysis → write_brief
```

**State design.** Fields are grouped by the node that owns them: request/clarification, plan/fetch,
analysis, output, run notes. Overwrite semantics are used for "current" values (`plan`, `postings`,
`stats`). Reducers are used where several writers append (`qa_log`, `searches`, `assumptions`,
`warnings`, and `batch_results`, which parallel `Send` workers write concurrently). `messages`
uses `add_messages` and is reset with `RemoveMessage(REMOVE_ALL_MESSAGES)` at the start of each
fetch attempt, so a broadened retry starts with a clean tool conversation.

**Routing decisions live in the graph** as conditional edges: `route_after_assess` (clarify or
skip), `route_after_fetch_agent` (more tool calls or done, capped at 4 LLM turns), and
`route_after_collect` (broaden, fan out with `Send`, or go straight to merge if nothing was found).

**Tool calling.** `search_jobs` is a LangChain `@tool` bound to the model in `fetch_agent`; a
`ToolNode` executes the calls. Behind the tool, `jobs.py` picks a provider: JSearch by default
(Google for Jobs data, free 200 requests/month), or Adzuna. I started on Adzuna, but new accounts
now get only 25 calls without a card, so I added JSearch behind the same posting format. Nothing
else in the graph changed. The model chooses titles, pages and parallel calls. The tool uses
`content_and_artifact`: the model reads a short summary (counts, sample titles), while the full
postings ride along as the ToolMessage artifact. That keeps 200+ descriptions out of the tool
loop's context. If the model makes no tool calls at all, `collect_postings` runs the plan directly
and notes it.

**Broadening** is a deterministic ladder rather than another LLM call: retry 1 adds broader titles
and a 60-day window, and retry 2 drops the city filter with a 90-day window. It's predictable,
cheap, and easy to explain in the run notes.

**Structured output.** Every LLM output is a Pydantic model obtained through
`with_structured_output` (Claude's native JSON-schema mode, which avoids forced tool choice, which
the newest Claude models reject). `llm.structured()` retries invalid output twice, feeding the
validation error back, then moves to `LLM_FALLBACK_MODEL`. In `write_brief`, code, not the LLM,
attaches `confidence` and `posting_count` to each insight. Any insight containing a number absent
from its fact is replaced by the fact's own wording.

**Lessons from real runs.** The first live run stalled: 40-posting extraction batches on Opus
took over 3 minutes and hit the request timeout on every retry. I cut batches to 20, ran
extraction at low reasoning effort (it's a repetitive task), and turned on streaming. A batch now
takes 40–70 seconds and batches run in parallel. Two smaller fixes came from reading real output:
sending each posting's requirements section rather than its first 1,000 characters (often company
boilerplate) roughly tripled the skills found per posting; and replacing ~200-character JSearch
ids with short `p1…pN` aliases stopped the model from mis-copying ids and dropping a whole batch.

**Confidence thresholds.** High: ≥30 postings and consistent evidence (pay IQR ≤ 60% of median; a
skill in ≥25% of postings). Medium: 10–29 postings, or ≥30 with mixed evidence. Low: <10. Thirty is
roughly where a median and quartiles stop jumping around when you add or remove a few postings;
below ten, one employer's batch of reposts can dominate.

**Long-term memory.** A LangGraph `Store` (SQLite-backed) keeps per-user preferences: currency and
work mode the user *explicitly* chose, plus last country and location. `intake` applies them and
logs that it did.

## Human-in-the-loop

`ask_user` calls `interrupt({"type": "clarify", "questions": [...]})`. The checkpointer
(`MemorySaver`) saves the state under the run's `thread_id`, and `graph.invoke` returns with
`__interrupt__`. The CLI or UI shows the questions and calls
`graph.invoke(Command(resume=answers), config)` on the **same thread_id**. LangGraph re-runs
`ask_user` from the top. This time `interrupt()` returns the answers, which go into `qa_log`. The
node has no side effects before `interrupt()`, so re-running it is safe.

After answering, the graph goes **back to `assess_request`** rather than straight on. A vague answer
("not sure") can get one more focused question; after two rounds the model must pick the most
common interpretation and list its assumptions, so a run never loops forever. A second, optional
pause (`review_plan`) lets the user approve or edit titles, location, window and target before any
API call.

## Failure modes (honest)

* **The outlook is a judgement on demand-side data only.** Job APIs have no candidate-supply data, so
  "Hard to fill" vs "Competitive" is inferred from volume, employer count, freshness and seniority
  mix. Two runs on borderline markets can disagree.
* **Salary coverage is thin in some markets.** JSearch often leaves salary fields empty, so I parse
  ranges stated in the description ("8–12 LPA", "$45–55/hour"); estimated salaries are excluded.
  That still leaves few data points in, for example, India. The band is omitted below 5 disclosed salaries.
  Period detection (hourly vs monthly) uses wording and magnitude heuristics and can misread odd
  values such as stipends.
* **Title-first relevance misses unusual titles** ("SDE II", "Member of Technical Staff") unless the
  plan includes them; and it can't fully catch staffing agencies posting generic titles.
* **Skill shares are lower bounds**: the LLM reads only the first 1,000 characters of each
  posting (qualifications first), so skills listed late are missed.
* **Free-tier sample size**: each JSearch page costs one of 200 monthly requests, so a run sees
  roughly 40–80 postings. Volume is a sample, not a market-wide count.
* **No FX conversion**: figures stay in the market currency, with a note.
* The assessment LLM may occasionally ask a question that wasn't strictly needed (for example a
  large state when the user meant the whole state). Over-asking is cheaper than a wrong brief, but
  it is friction.

## What's next

1. A second data source (for example a government labour-market API or another job board) to
   cross-check volume and add supply signals, so the outlook isn't demand-only.
2. An evaluation set: 20–30 role/location pairs with hand-checked briefs, plus regression checks on
   numeric traceability and outlook stability across runs.
3. Better relevance: embedding similarity between titles and the clarified role, instead of stem
   matching, and agency/repost detection.
4. Persistent checkpointer (SQLite/Postgres) so paused runs survive restarts, plus streaming
   progress events in the UI.
5. FX conversion via a rates API when the user's preferred currency differs from the market's.
