"""Minimal Streamlit web UI that handles both pauses (clarify + plan review).

    streamlit run app.py
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).parent / "src"))

# On Streamlit Community Cloud, keys come from st.secrets; mirror them into env
# before the scout config module reads the environment.
try:
    for k, v in st.secrets.items():
        if isinstance(v, str):
            os.environ.setdefault(k, v)
except Exception:
    pass

from scout import runner  # noqa: E402
from scout.config import missing_keys, settings  # noqa: E402
from scout.graph import build_graph, persistent_store  # noqa: E402

st.set_page_config(page_title="Talent Market Scout", page_icon="🔎", layout="wide")


@st.cache_resource
def get_graph():
    # One compiled graph (and MemorySaver checkpointer) per server process; each
    # run uses its own thread_id, so paused runs resume independently.
    return build_graph(store=persistent_store())


graph = get_graph()
ss = st.session_state
ss.setdefault("result", None)
ss.setdefault("transcript", [])
ss.setdefault("error", None)

SAMPLES = Path(__file__).parent / "samples"


def saved_runs() -> dict[str, Path]:
    return {d.name: d for d in sorted(SAMPLES.iterdir()) if (d / "brief.json").exists()} if SAMPLES.exists() else {}


def show_brief(brief: dict, markdown: str, key: str = "live"):
    outlook = brief["hiring_outlook"]
    colour = {"Favourable": "green", "Competitive": "orange", "Hard to fill": "red"}[outlook["rating"]]
    st.markdown(f"### Hiring outlook: :{colour}[{outlook['rating']}]")
    c1, c2, c3 = st.columns(3)
    demand, comp = brief["market_stats"].get("demand", {}), brief["market_stats"].get("compensation", {})
    c1.metric("Relevant postings", demand.get("relevant_postings", 0))
    c2.metric(f"Median salary ({comp.get('currency', '')}/yr)", f"{comp['median']:,}" if comp.get("median") else "n/a")
    c3.metric("Disclose pay", f"{comp.get('disclosure_share', 0):.0%}")
    st.markdown(markdown)
    d1, d2 = st.columns(2)
    d1.download_button("Download brief.json", json.dumps(brief, indent=2, ensure_ascii=False),
                       "brief.json", "application/json", key=f"dj-{key}")
    d2.download_button("Download brief.md", markdown, "brief.md", "text/markdown", key=f"dm-{key}")
    with st.expander("Raw JSON"):
        st.json(brief)


# ---------------------------------------------------------------- sidebar
with st.sidebar:
    mode = st.radio("Mode", ["New run", "View saved runs"], horizontal=True,
                    help="Saved runs are briefs from earlier real runs (samples/). Viewing them uses no API credits.")
    st.header("Settings")
    user_id = st.text_input("User id (for remembered preferences)", value="default")
    review = st.checkbox("Let me approve the search plan before fetching", value=False)
    st.caption(f"Model: `{settings.llm_provider}:{settings.llm_model}`")
    missing = missing_keys()
    if missing:
        st.error("Missing: " + ", ".join(missing) + " (set them in .env or Streamlit secrets)")
    else:
        st.caption("✅ API keys configured")
    if st.button("Start over"):
        ss.result, ss.transcript, ss.error = None, [], None
        st.rerun()
    with st.expander("Agent graph"):
        st.code(graph.get_graph().draw_mermaid(), language="text")

st.title("🔎 Talent Market Scout")
st.caption("Turns a hiring request into an evidence-backed market brief from live job postings.")


if mode == "View saved runs":
    runs = saved_runs()
    if not runs:
        st.info("No saved runs yet. Generate them with: python -m scout <role> <location> --save samples/<name>")
        st.stop()
    name = st.selectbox("Saved run", list(runs))
    folder = runs[name]
    brief = json.loads((folder / "brief.json").read_text(encoding="utf-8"))
    transcript_file = folder / "transcript.json"
    if transcript_file.exists():
        transcript = json.loads(transcript_file.read_text(encoding="utf-8"))
        req = next((t["value"] for t in transcript if t["event"] == "request"), {})
        st.markdown(f"**Request:** {req.get('role', '')}" + (f", {req['location']}" if req.get("location") else ""))
        pauses = [t for t in transcript if t["event"] in ("clarify", "review_plan")]
        if pauses:
            with st.expander("Human-in-the-loop: what the agent asked", expanded=True):
                for t in pauses:
                    if t["event"] == "clarify":
                        for q, a in zip(t["asked"]["questions"], t["answer"]):
                            st.markdown(f"**Q:** {q}  \n**A:** {a}")
                    else:
                        st.markdown(f"**Plan review:** {t['answer']}")
        else:
            st.caption("The request was clear, so the agent went straight through without pausing.")
    show_brief(brief, (folder / "brief.md").read_text(encoding="utf-8"), key=name)
    st.stop()


def run(fn, *args):
    ss.error = None
    try:
        with st.spinner("Working: searching postings and analysing the market (this can take a minute)..."):
            ss.result = fn(graph, *args)
    except Exception as e:  # surface the error instead of a blank page
        ss.error = f"{type(e).__name__}: {e}"


result: runner.StepResult | None = ss.result

# ---------------------------------------------------------------- request form
if result is None:
    with st.form("request"):
        c1, c2 = st.columns(2)
        role = c1.text_input("Role *", placeholder="e.g. Data Analyst, or just 'Engineer'")
        location = c2.text_input("Location", placeholder="e.g. Bangalore, Texas, London")
        c3, c4, c5 = st.columns(3)
        seniority = c3.selectbox("Seniority", ["", "junior", "mid", "senior", "lead"])
        work_mode = c4.selectbox("Work mode", ["", "remote", "hybrid", "on-site"])
        currency = c5.text_input("Currency (optional)", placeholder="e.g. INR")
        notes = st.text_input("Other details (optional)")
        if st.form_submit_button("Scout the market", type="primary") and role.strip():
            req = {"role": role, "location": location, "seniority": seniority or None,
                   "work_mode": work_mode or None, "currency": currency or None, "notes": notes or None}
            ss.transcript = [{"event": "request", "value": req}]
            run(lambda g: runner.start(g, req, user_id=user_id, review_plan=review))
            st.rerun()

# ---------------------------------------------------------------- pause 1: clarify
elif result.interrupt and result.interrupt["type"] == "clarify":
    p = result.interrupt
    st.info("The agent needs a bit more detail before it searches.")
    if p.get("reasoning"):
        st.caption(p["reasoning"])
    with st.form("clarify"):
        answers = [st.text_input(q, key=f"q{i}") for i, q in enumerate(p["questions"])]
        if st.form_submit_button("Continue", type="primary"):
            ss.transcript.append({"event": "clarify", "asked": p, "answer": answers})
            run(runner.resume, result.thread_id, answers)
            st.rerun()

# ---------------------------------------------------------------- pause 2: plan review
elif result.interrupt and result.interrupt["type"] == "review_plan":
    plan = result.interrupt["plan"]
    st.info("Review the search plan. Edit anything, then approve.")
    st.caption(plan.get("rationale", ""))
    with st.form("plan"):
        titles = st.text_input("Title variants (comma-separated)", ", ".join(plan["title_variants"]))
        loc = st.text_input("Location (blank = whole country)", plan["location"])
        country = st.text_input("Country code", plan["country_code"])
        c1, c2 = st.columns(2)
        days = c1.number_input("Max days old", 1, 90, int(plan["max_days_old"]))
        target = c2.number_input("Target postings", 10, settings.max_postings, int(plan["target_postings"]))
        if st.form_submit_button("Approve and fetch", type="primary"):
            edits = {"title_variants": [t.strip() for t in titles.split(",") if t.strip()],
                     "location": loc, "country_code": country,
                     "max_days_old": int(days), "target_postings": int(target)}
            ss.transcript.append({"event": "review_plan", "asked": result.interrupt, "answer": edits})
            run(runner.resume, result.thread_id, edits)
            st.rerun()

# ---------------------------------------------------------------- final brief
else:
    show_brief(result.brief, result.markdown)

if ss.error:
    st.error(ss.error)
