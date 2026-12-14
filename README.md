<div align="center">

# 📊 Talent Market Scout

### Know the hiring market before the client call.

A human-in-the-loop AI agent that turns a hiring request like **"Data Analyst, Bangalore"** into an
evidence-backed market brief: **how hard the hire will be, what it pays, and which skills the job ad
should lead with**, built from live job postings.

![Python](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-agent-1C3C3C)
![LangChain](https://img.shields.io/badge/LangChain-tools-1C3C3C)
![Claude](https://img.shields.io/badge/LLM-Claude-6C5CE7)
![React](https://img.shields.io/badge/UI-React-61DAFB?logo=react&logoColor=black)
![FastAPI](https://img.shields.io/badge/API-FastAPI-009688?logo=fastapi&logoColor=white)
![Tests](https://img.shields.io/badge/tests-39%20passing-23866a)

<img src="docs/images/landing.jpg" alt="Talent Market Scout home page" width="900" />

</div>

---

## The problem

Every hiring campaign starts with the same three questions from the client:

| ❓ | Question | Today |
|---|---|---|
| 1 | **How hard is this hire?** | A recruiter guesses from experience |
| 2 | **What should we pay?** | Hours of manual searching |
| 3 | **What should the job ad say?** | Rarely backed by real data |

## The solution

Type a role and a city. Talent Market Scout:

1. **Checks your request.** If it's vague ("Engineer, Texas"), it **pauses and asks** a quick question, then carries on from where it stopped.
2. **Reads live job postings.** The AI decides what to search for, removes duplicates, and **widens the search by itself** if there are too few results (at most twice).
3. **Counts what employers want.** Pay ranges, skills and demand are **calculated in code from real postings**, so no number is made up.
4. **Hands you a one-page brief** that answers the three questions at a glance, with a confidence level on every finding.

> **Example (a real run):** *"Engineer, Texas"* → asked *"Which kind of engineer?"* and *"Which part of Texas?"* → answered *software, Austin* → **Competitive**, **USD 130k–182k a year**, lead with **Python, REST APIs, Java**. Based on 61 postings from 55 employers.

---

## ⚡ Quick start

```bash
git clone https://github.com/AnujShrivastava01/Jovio_Assignment.git && cd Jovio_Assignment
python -m venv .venv && .venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env                                     # add your keys (see below)
python -m scout.server                                   # open http://localhost:8000
```

**Keys** (in `.env`, never committed):

| Key | Where to get it | Cost |
|---|---|---|
| `ANTHROPIC_API_KEY` | [console.anthropic.com](https://console.anthropic.com) | About $0.30–0.50 per run on `claude-sonnet-5-5` |
| `JSEARCH_API_KEY` | [RapidAPI → JSearch](https://rapidapi.com/letscrape-6bRBa3QguO5/api/jsearch) → subscribe to **Basic** | Free: 200 requests a month, no card (about 8–10 per run) |

> No keys yet? The **saved briefs** in the app open without any API calls, and the tests run fully offline.

---

## 🖥️ Three ways to use it

| | Command | Best for |
|---|---|---|
| **Web app (React)** | `python -m scout.server` | Demos: live step-by-step progress, questions in the page, the full visual brief |
| **Command line** | `python -m scout "Engineer" "Texas"` | Quick runs; add `--save samples/my_run` to keep the brief |
| **Simple UI (Streamlit)** | `streamlit run app.py` | A lightweight alternative |

Command line options: `--review-plan` (approve or edit the search before it runs), `--seniority`, `--work-mode remote|hybrid|on-site`, `--currency`, `--user <id>`.

---

## 🧭 How it works

```mermaid
flowchart LR
    A([Hiring request]) --> B{Is it clear?}
    B -- no --> Q[[Pause: ask the user]]
    Q -- answers --> B
    B -- yes --> P[Plan the search]
    P --> S[Search live jobs<br/>tool calls]
    S --> E{Enough postings?}
    E -- too few --> W[Broaden the search<br/>max 2 times]
    W --> S
    E -- yes --> N[Analyse in parallel<br/>skills, pay, demand]
    N --> R([Market brief<br/>JSON + Markdown])
```

**The key design idea: the AI judges, the code counts.** Claude decides whether a request is clear,
which job titles to search, and which skills each posting asks for, and it writes the summary. Every
number (posting counts, salary median and range, skill shares, confidence) is computed in Python
from the postings. If an AI-written sentence contains a number that doesn't match the data, it's
replaced.

<details>
<summary><b>Technical details: graph, state and each step</b></summary>

<br/>

| Assessment requirement | How it's done |
|---|---|
| `StateGraph` with a typed state | [`state.py`](src/scout/state.py), wired in [`graph.py`](src/scout/graph.py) |
| Pause with `interrupt()` and `Command(resume=...)` | `ask_user` in [`nodes.py`](src/scout/nodes.py) |
| Checkpointer so a paused run resumes | `MemorySaver` in `build_graph()` |
| Conditional edges for both decisions | `route_after_assess`, `route_after_collect` |
| Jobs API as a LangChain `@tool` bound to the model | [`tools.py`](src/scout/tools.py), `fetch_agent` + `ToolNode` |
| Brief built from Pydantic models | [`schemas.py`](src/scout/schemas.py), `llm.structured()` |
| ➕ Web UI that handles the pause | [`frontend/`](frontend/) + [`server.py`](src/scout/server.py) |
| ➕ Second pause to approve the search plan | `review_plan` node |
| ➕ Parallel batch analysis with `Send` | `route_after_collect` → `analyse_batch` |
| ➕ Retries and fallback model | `llm.structured()` |
| ⭐ Long-term memory with a LangGraph `Store` | [`memory.py`](src/scout/memory.py) (SQLite) |

**Steps (graph nodes)**

1. **intake**: validates the request and applies saved preferences from the Store.
2. **assess_request**: the model decides if the role and location are specific enough.
3. **ask_user**: `interrupt()` with 1–3 questions; resuming goes back to `assess_request`, so a vague answer gets one follow-up, then it proceeds on stated assumptions.
4. **plan_search**: title variants, broader titles, words to exclude, date window.
5. **fetch_agent ⇄ tools**: the model calls `search_jobs`; the tool returns a short summary to the model and the full postings as an artifact kept by the graph. Repeated searches reuse cached results.
6. **collect_postings**: removes duplicates and counts relevant postings.
7. **broaden_search**: retry 1 adds broader titles and a 60-day window; retry 2 searches the whole country over 90 days.
8. **analyse_batch** (parallel, 20 per batch, low reasoning effort): skills, relevance and seniority per posting.
9. **merge_analysis**: all statistics and confidence levels, computed in code.
10. **write_brief**: the summary and recommendations, checked against the facts.

**Confidence levels.** High: 30+ postings with consistent evidence. Medium: 10–29 postings, or mixed evidence. Low: fewer than 10 (a hint only). The reasoning is in [`docs/WRITEUP.md`](docs/WRITEUP.md).

</details>

---

## 📁 Sample runs

Real briefs from live postings, in [`samples/`](samples/). Each folder has `brief.json`, `brief.md` and `transcript.json` (the questions asked and the answers given).

| Request | Paused? | Outlook | Pay (yearly) | Lead skills |
|---|---|---|---|---|
| [Data Analyst, Bangalore](samples/01_clear_data_analyst_bangalore/brief.md) | No, it was clear | Favourable | Not shown by employers (0 of 37) | SQL, Power BI, Python |
| [Engineer, Texas](samples/02_ambiguous_engineer_texas/brief.md) | Yes: *which engineer? which city?* | Competitive | USD 130k–182k | Python, REST APIs, Java |

---

## 🚀 Live demo and deployment

There are two ways to see it:

| | What you can do | API keys |
|---|---|---|
| **Online demo** | Browse the real saved briefs, the questions the agent asked, and the full brief layout | None. Nothing is stored on the server |
| **Run it locally** ([Quick start](#-quick-start)) | Search any role and city, answer the agent's questions live, save new briefs | Your own Anthropic and JSearch keys |

The online demo runs with `DEMO_MODE=true`: saved briefs are open to everyone, new searches are
switched off, and the page explains how to run it locally. Nobody can use anyone else's credits.

**Deploy the demo on Vercel (recommended: free, never sleeps, loads instantly)**

The online demo is a static site: the saved briefs are exported to JSON at build time, so there's no
server and nothing to keep awake.

1. On [vercel.com](https://vercel.com), sign in with GitHub → **Add New → Project** → import this repo.
2. Leave every setting as it is ([`vercel.json`](vercel.json) already sets the build) → **Deploy**.
3. In about a minute you get a `.vercel.app` link. No environment variables are needed.

To build it yourself: `cd frontend && npm install && npm run build:static` (output in `frontend/dist-static`).

**Or on Render** (runs the full Python server in demo mode; free instances sleep when idle):
**New → Blueprint** → pick this repo → **Apply**. [`render.yaml`](render.yaml) already sets
`DEMO_MODE=true`. Other Docker hosts (Railway, Fly.io, Cloud Run, Hugging Face Spaces) work the same way with the [`Dockerfile`](Dockerfile).

> To show a new brief online, run it locally with `--save samples/<name>` (or **Save brief** in the web app), commit the folder, and push. Vercel and Render redeploy automatically and pick it up.

---

<details>
<summary><b>Project layout</b></summary>

```
frontend/              React UI (Vite); built files in frontend/dist
app.py                 Streamlit UI (simpler alternative)
src/scout/
  state.py             typed graph state and the Send payload
  graph.py             StateGraph wiring, checkpointer, store
  nodes.py             graph nodes and routing decisions
  schemas.py           Pydantic models for LLM outputs and the brief
  prompts.py           all prompts
  llm.py               model setup, structured output, retries, fallback
  tools.py             @tool search_jobs
  jobs.py, jsearch.py, adzuna.py, jobs_common.py   jobs API clients
  analysis.py          dedupe, relevance, salary maths, stats, confidence
  memory.py            long-term preferences in the Store
  server.py            API for the web UI
  runner.py, render.py, __main__.py               CLI and output helpers
tests/                 39 offline tests (fake LLM and fake jobs API)
docs/WRITEUP.md        detailed write-up
vercel.json            static demo on Vercel (saved briefs only)
Dockerfile, render.yaml                           full server on Render or any Docker host
```

To change the UI: `cd frontend && npm install && npm run dev` (proxies `/api` to the Python server), then `npm run build`.

</details>

<details>
<summary><b>Brief format (JSON)</b></summary>

`brief.json` follows `MarketBrief` in [`schemas.py`](src/scout/schemas.py):

* `summary`: 2–3 sentences
* `insights[]`: `statement`, `dimension` (demand / compensation / skills), `confidence`, `posting_count`
* `recommendations`: `job_title`, `salary_band` (middle half of disclosed pay, yearly), `top_skills`
* `hiring_outlook`: `rating` (Favourable / Competitive / Hard to fill) and `reason`
* `market_stats`: every computed number behind the insights
* `run_notes`: questions and answers, searches run, retries, postings analysed, assumptions, warnings

</details>

<details>
<summary><b>Known limitations</b></summary>

* **Demand only.** Job postings show demand, not how many candidates exist, so the outlook is an informed estimate.
* **Pay depends on disclosure.** Many employers (especially in India) don't post salaries. The agent also reads pay written in descriptions ("8–12 LPA", "$45–55/hour"), excludes estimated salaries, and says so when there isn't enough data.
* **No currency conversion.** Figures stay in the local currency, with a note.
* **Unusual titles** (for example "SDE II") can be missed unless the plan includes them; the plan-review pause lets you add them.
* **It's a sample.** The free API tier gives roughly 40–80 postings per run, not a full market count.
* **Paused runs live in memory.** A server restart loses paused (not finished) runs. Preferences persist in SQLite.

</details>

<details>
<summary><b>Troubleshooting</b></summary>

* **`JSEARCH_API_KEY is not set`**: fill in `.env`.
* **HTTP 403 from JSearch**: subscribe to the Basic plan on the JSearch page in RapidAPI, not just create an account.
* **HTTP 429**: monthly quota used up or too many requests; the client retries, then reports it in the brief's warnings.
* **Using Adzuna instead:** set `JOBS_PROVIDER=adzuna` plus `ADZUNA_APP_ID` and `ADZUNA_APP_KEY`. New Adzuna accounts get only 25 calls without a card.
* **Other LLMs:** set `LLM_PROVIDER=openai` or `google_genai` with `LLM_MODEL`, and install `langchain-openai` or `langchain-google-genai`.

</details>

<div align="center">
<br/>
Built by <b>Anuj Shrivastava</b> for the Joveo AI Enablement assessment.
</div>
