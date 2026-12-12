# Talent Market Scout Agent

A human-in-the-loop agent built with **LangGraph** and **LangChain** that turns a hiring request
("Data Analyst, Bangalore") into an evidence-backed talent market brief: how many jobs are open,
what they pay, which skills employers want, and how hard the role will be to hire.

It asks clarifying questions when a request is ambiguous ("Engineer, Texas"), gathers live postings
from the **Adzuna** jobs API through LLM tool calling, broadens the search when results are thin,
analyses postings in parallel batches, and writes a structured brief as **JSON + Markdown**. Every
number in the brief is computed in code from the fetched postings.

## Features

| Requirement | Where |
|---|---|
| `StateGraph` with a typed state | [`src/scout/state.py`](src/scout/state.py), [`src/scout/graph.py`](src/scout/graph.py) |
| Clarifying pause with `interrupt()` and `Command(resume=...)` | `ask_user` in [`nodes.py`](src/scout/nodes.py), [`runner.py`](src/scout/runner.py) |
| Checkpointer (`MemorySaver`) so a paused run resumes on the same thread | `build_graph()` |
| Conditional edges: clarify or skip; enough postings or broaden | `route_after_assess`, `route_after_collect` |
| Jobs API as a LangChain `@tool` bound to the model | [`tools.py`](src/scout/tools.py), `fetch_agent` + `ToolNode` |
| Brief produced through Pydantic models | [`schemas.py`](src/scout/schemas.py), `llm.structured()` |
| **Extras:** web UI that handles both pauses | [`app.py`](app.py) (Streamlit) |
| Second pause: approve or edit the search plan | `review_plan` node (`--review-plan`) |
| Parallel batch analysis with `Send` | `route_after_collect` then `analyse_batch` |
| Retries and a fallback model on malformed output | `llm.structured()` |
| **Stretch:** long-term memory with a LangGraph `Store` | [`memory.py`](src/scout/memory.py) (SQLite-backed `SqliteStore`) |

## How it works

```mermaid
graph TD
    START([start]) --> intake
    intake --> assess_request
    assess_request -.->|unclear| ask_user["ask_user ⏸ interrupt"]
    ask_user --> assess_request
    assess_request -.->|clear| plan_search
    plan_search -.->|review on| review_plan["review_plan ⏸ interrupt"]
    plan_search -.->|review off| fetch_agent
    review_plan --> fetch_agent
    fetch_agent -.->|tool calls| tools["tools (search_jobs)"]
    tools --> fetch_agent
    fetch_agent -.->|done| collect_postings
    collect_postings -.->|too few, retries left| broaden_search
    broaden_search --> fetch_agent
    collect_postings -.->|"enough / retries used (Send × N)"| analyse_batch
    collect_postings -.->|no postings| merge_analysis
    analyse_batch --> merge_analysis
    merge_analysis --> write_brief
    write_brief --> END([end])
```

1. **intake**: validates the request and applies saved preferences (such as currency) from the Store.
2. **assess_request**: the LLM decides if the role family and location are specific enough, and normalises them (role, location, Adzuna country code).
3. **ask_user**: `interrupt()` with 1–3 questions. After resume, the graph goes *back* to `assess_request`, so a vague answer can get one follow-up. After 2 rounds the agent proceeds on stated assumptions.
4. **plan_search**: the LLM drafts title variants, broader titles, exclude words, a recency window and a target count (clamped in code).
5. **fetch_agent ⇄ tools**: the LLM, with `search_jobs` bound, decides which calls to make (one per title variant, how many pages). The tool returns a compact summary to the model and the full postings as an **artifact** kept by the graph.
6. **collect_postings**: dedupes by Adzuna id and by repost key, then counts title-relevant postings.
7. **broaden_search** (at most 2 times): retry 1 adds broader titles and widens the window to 60 days; retry 2 drops the city filter and widens the window to 90 days.
8. **analyse_batch** (parallel via `Send`, 40 postings per batch): the LLM extracts skills (canonical names), relevance and seniority per posting.
9. **merge_analysis**: computes the statistics deterministically: volume, recency, top employers, salary median and middle 50% (annualised, employer-disclosed only), skills counted once per posting with variants merged, and confidence tags.
10. **write_brief**: the LLM writes the summary, insights, recommendations and outlook from the computed facts. Code then attaches confidence and posting counts to each insight and rejects insights whose numbers don't match their fact.

## Setup

Requires Python 3.11+.

```bash
git clone <this repo> && cd <repo>
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt     # also installs this package (src/scout)
cp .env.example .env                # then fill in the keys
```

Keys (in `.env`, never committed):

* **LLM:** `ANTHROPIC_API_KEY` (default provider, Claude). To use OpenAI or Gemini instead, set `LLM_PROVIDER=openai` or `google_genai`, set `LLM_MODEL`, and `pip install langchain-openai` or `langchain-google-genai`.
* **Jobs:** `ADZUNA_APP_ID` and `ADZUNA_APP_KEY`: free at <https://developer.adzuna.com/>.

## Run

**CLI**

```bash
python -m scout "Data Analyst" "Bangalore"
python -m scout "Engineer" "Texas"                     # triggers the clarifying pause
python -m scout "Nurse" "London" --review-plan         # also pause to approve/edit the search plan
python -m scout "Data Analyst" "Bangalore" --save samples/01_clear_data_analyst_bangalore
```

Options: `--seniority`, `--work-mode remote|hybrid|on-site`, `--currency`, `--notes`, `--user <id>` (preferences namespace), `-v` (logs).

**Web UI**

```bash
streamlit run app.py
```

Enter a request. If the agent pauses, answer its questions (or edit the plan) and it resumes on the same thread. Download the brief as JSON or Markdown at the end.

**Tests** (offline: a scripted LLM and a fake Adzuna, no keys needed)

```bash
pytest -q
```

## Output

`brief.json` follows `MarketBrief` in [`schemas.py`](src/scout/schemas.py):

* `summary`: 2–3 sentences
* `insights[]`: `statement`, `dimension` (demand / compensation / skills), `confidence` (High / Medium / Low), `posting_count`
* `recommendations`: `job_title`, `salary_band` (middle 50% of disclosed pay, annual), `top_skills`
* `hiring_outlook`: `rating` (Favourable / Competitive / Hard to fill) and `reason`
* `market_stats`: all the computed numbers behind the insights
* `run_notes`: questions and answers, search plan, searches run, broaden retries, postings fetched and analysed, assumptions, warnings

**Confidence thresholds.** High means at least 30 postings behind the finding *and* consistent evidence (for pay: an interquartile range of at most 60% of the median; for a single skill: present in at least 25% of postings). Medium means 10–29 postings, or 30+ with mixed evidence. Low means fewer than 10 postings. The reasoning is in [`docs/WRITEUP.md`](docs/WRITEUP.md).

Sample runs are in [`samples/`](samples/).

## Project layout

```
app.py                 Streamlit UI (handles both interrupts)
src/scout/
  config.py            settings from env / .env
  state.py             typed graph state (ScoutState) and the Send payload
  schemas.py           Pydantic models: LLM outputs + final MarketBrief
  prompts.py           all prompts
  llm.py               model factory, structured output with retries and fallback
  adzuna.py            Adzuna client: retries/backoff, normalisation
  tools.py             @tool search_jobs (content + artifact)
  analysis.py          dedupe, relevance, salary normalisation, stats, confidence
  nodes.py             graph nodes and routing functions
  graph.py             StateGraph wiring, checkpointer, store
  memory.py            long-term preferences in the Store
  render.py            Markdown rendering
  runner.py            start/resume helpers shared by CLI and UI
  __main__.py          CLI
tests/                 offline end-to-end and unit tests
docs/WRITEUP.md        one-page write-up
```

## Known limitations

* **Demand-side only.** Adzuna shows job postings, not candidate supply. The hiring outlook is a judgement from demand signals (volume, employer count, freshness, seniority mix), not a supply/demand ratio.
* **Salary coverage depends on disclosure.** Adzuna-estimated salaries (`salary_is_predicted`) are excluded, so some markets (such as India) can have few disclosed salaries. Hourly, daily and monthly figures are annualised by wording and magnitude, which can misread unusual values.
* **No currency conversion.** Figures are in the market's currency. If a different currency is requested or remembered, the brief says so instead of applying an FX rate.
* **Relevance is title-based first.** Postings must title-match a planned variant before the LLM checks them. Unusual titles (such as "SDE II" for "Software Engineer") can be missed unless the plan includes them. The plan-review pause lets a user add them.
* **Descriptions are truncated** by Adzuna (~500 characters), so skill extraction sees partial requirements, and skill shares understate true prevalence.
* **Country coverage** is limited to Adzuna's 19 countries; unsupported countries fall back to `us`.
* `MemorySaver` keeps paused runs in process memory: a server restart loses paused (not finished) runs. Preferences persist in `data/memory.sqlite`.

## Troubleshooting

* `ADZUNA_APP_ID / ADZUNA_APP_KEY are not set`: fill in `.env`.
* If you run this from a shell that sets `ANTHROPIC_BASE_URL` (for example inside another tool), unset it so the SDK talks to the public API.
