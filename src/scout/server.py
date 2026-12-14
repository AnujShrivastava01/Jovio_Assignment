"""HTTP API for the React frontend.

    python -m scout.server            # serves the API and the built UI on http://localhost:8000

Each run executes the graph in a background thread. The frontend polls
GET /api/runs/{id} to show which step the agent is on, the questions when it
pauses, and the brief when it finishes. Resuming sends Command(resume=...) on
the same thread_id, exactly like the CLI.
"""

from __future__ import annotations

import hmac
import json
import os
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from langgraph.types import Command
from pydantic import BaseModel

from .config import missing_keys, settings
from .graph import build_graph, persistent_store
from .runner import save_run

ROOT = Path(__file__).resolve().parents[2]
SAMPLES = ROOT / "samples"
DIST = ROOT / "frontend" / "dist"

# What each node means, in words a CSM would use.
STEP_LABELS = {
    "intake": "Reading the request",
    "assess_request": "Checking if the request is clear",
    "ask_user": "Waiting for your answers",
    "plan_search": "Planning the search",
    "review_plan": "Waiting for plan approval",
    "fetch_agent": "Deciding what to search",
    "tools": "Searching live job postings",
    "collect_postings": "Removing duplicates and counting relevant postings",
    "broaden_search": "Too few postings, broadening the search",
    "analyse_batch": "Reading postings for skills and seniority",
    "merge_analysis": "Calculating pay, demand and skill numbers",
    "write_brief": "Writing the brief",
}


class StartBody(BaseModel):
    request: dict
    review_plan: bool = False
    user_id: str = "default"


class ResumeBody(BaseModel):
    value: Any


# On a public deployment, set ACCESS_CODE so strangers can't spend your API credits.
# Saved briefs stay open to everyone; starting or resuming a live run needs the code.
ACCESS_CODE = os.getenv("ACCESS_CODE", "")


def _check_code(code: str | None) -> None:
    if ACCESS_CODE and not hmac.compare_digest((code or "").encode(), ACCESS_CODE.encode()):
        raise HTTPException(401, "Enter the access code to run a new search. Saved briefs are open to everyone.")


app = FastAPI(title="Talent Market Scout")
graph = build_graph(store=persistent_store())
RUNS: dict[str, dict] = {}
LOCK = threading.Lock()


def _update(run_id: str, **fields) -> None:
    with LOCK:
        RUNS[run_id].update(fields)


def _add_step(run_id: str, node: str, detail: str = "") -> None:
    with LOCK:
        steps = RUNS[run_id]["steps"]
        label = STEP_LABELS.get(node, node)
        # Collapse repeats (e.g. parallel analysis batches) into one line with a count.
        if steps and steps[-1]["node"] == node:
            steps[-1]["count"] += 1
            steps[-1]["detail"] = detail or steps[-1]["detail"]
        else:
            steps.append({"node": node, "label": label, "detail": detail, "count": 1, "at": time.time()})


def _detail(node: str, update: Any) -> str:
    if not isinstance(update, dict):
        return ""
    if node == "collect_postings":
        return f"{update.get('relevant_count', 0)} relevant of {len(update.get('postings') or {})} postings"
    if node == "plan_search" and update.get("plan"):
        return ", ".join(update["plan"]["title_variants"])
    if node == "assess_request" and update.get("clarity"):
        return "clear" if update["clarity"]["is_clear"] else "needs a few answers"
    if node == "broaden_search":
        return (update.get("assumptions") or [""])[0]
    return ""


def _drive(run_id: str, payload: Any) -> None:
    """Run the graph until it pauses or finishes, recording each step."""
    config = {"configurable": {"thread_id": run_id}, "recursion_limit": 60}
    try:
        for chunk in graph.stream(payload, config, stream_mode="updates"):
            for node, update in chunk.items():
                if node != "__interrupt__":
                    _add_step(run_id, node, _detail(node, update))
        state = graph.get_state(config)
        if state.interrupts:
            _update(run_id, status="paused", interrupt=state.interrupts[0].value)
        else:
            values = state.values
            _update(run_id, status="done", interrupt=None,
                    brief=values.get("brief"), markdown=values.get("brief_markdown"))
    except Exception as e:  # report it to the UI instead of dying silently
        _update(run_id, status="error", error=f"{type(e).__name__}: {e}")


def _public(run: dict) -> dict:
    return {k: v for k, v in run.items() if k != "thread"}


@app.get("/api/health")
def health() -> dict:
    return {"missing_keys": missing_keys(), "model": settings.llm_model,
            "provider": settings.llm_provider, "jobs_provider": settings.jobs_provider,
            "access_required": bool(ACCESS_CODE)}


@app.get("/api/graph")
def graph_diagram() -> dict:
    return {"mermaid": graph.get_graph().draw_mermaid()}


@app.post("/api/runs")
def start_run(body: StartBody, x_access_code: str | None = Header(None)) -> dict:
    _check_code(x_access_code)
    if missing := missing_keys():
        raise HTTPException(400, f"Missing settings: {', '.join(missing)}. Add them to .env.")
    if not (body.request.get("role") or "").strip():
        raise HTTPException(400, "Enter a role to search for.")
    run_id = uuid.uuid4().hex[:12]
    RUNS[run_id] = {"id": run_id, "status": "running", "steps": [], "interrupt": None,
                    "brief": None, "markdown": None, "error": None,
                    "transcript": [{"event": "request", "value": body.request}]}
    payload = {"request": body.request, "user_id": body.user_id, "review_plan": body.review_plan}
    threading.Thread(target=_drive, args=(run_id, payload), daemon=True).start()
    return {"id": run_id}


@app.get("/api/runs/{run_id}")
def get_run(run_id: str) -> dict:
    if run_id not in RUNS:
        raise HTTPException(404, "This run isn't on the server any more. Start a new one.")
    with LOCK:
        return json.loads(json.dumps(_public(RUNS[run_id]), default=str))


@app.post("/api/runs/{run_id}/resume")
def resume_run(run_id: str, body: ResumeBody, x_access_code: str | None = Header(None)) -> dict:
    _check_code(x_access_code)
    run = RUNS.get(run_id)
    if not run:
        raise HTTPException(404, "This run isn't on the server any more. Start a new one.")
    if run["status"] != "paused":
        raise HTTPException(409, "This run isn't waiting for input.")
    run["transcript"].append({"event": run["interrupt"]["type"], "asked": run["interrupt"], "answer": body.value})
    _update(run_id, status="running", interrupt=None)
    threading.Thread(target=_drive, args=(run_id, Command(resume=body.value)), daemon=True).start()
    return {"id": run_id}


@app.post("/api/runs/{run_id}/save")
def save(run_id: str, name: str, x_access_code: str | None = Header(None)) -> dict:
    """Save a finished run into samples/<name>/ so it shows up in saved runs."""
    _check_code(x_access_code)
    run = RUNS.get(run_id)
    if not run or run["status"] != "done":
        raise HTTPException(409, "Only finished runs can be saved.")
    safe = "".join(c for c in name if c.isalnum() or c in "-_") or run_id
    from types import SimpleNamespace
    save_run(SimpleNamespace(brief=run["brief"], markdown=run["markdown"]), SAMPLES / safe, run["transcript"])
    return {"saved": safe}


@app.get("/api/samples")
def list_samples() -> list[dict]:
    out = []
    if SAMPLES.exists():
        for d in sorted(SAMPLES.iterdir()):
            f = d / "brief.json"
            if f.exists():
                b = json.loads(f.read_text(encoding="utf-8"))
                out.append({"name": d.name, "role": b["role"], "location": b["location"],
                            "outlook": b["hiring_outlook"]["rating"], "generated_at": b["generated_at"]})
    return out


@app.get("/api/samples/{name}")
def get_sample(name: str) -> dict:
    d = (SAMPLES / name).resolve()
    if d.parent != SAMPLES.resolve() or not (d / "brief.json").exists():
        raise HTTPException(404, "No saved run with that name.")
    read = lambda f: (d / f).read_text(encoding="utf-8") if (d / f).exists() else None  # noqa: E731
    return {"name": name, "brief": json.loads(read("brief.json")), "markdown": read("brief.md"),
            "transcript": json.loads(read("transcript.json") or "[]")}


# Serve the built React app (frontend/dist) if it exists.
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/"):
            raise HTTPException(404, "Not found.")
        root = DIST.resolve()
        f = (root / path).resolve()
        # Only serve files that are really inside frontend/dist (blocks ../ tricks).
        if path and f.is_file() and f.is_relative_to(root):
            return FileResponse(f)
        return FileResponse(root / "index.html")


def main() -> None:
    import uvicorn

    # Hosting platforms (Render, Railway, ...) pass PORT and need HOST=0.0.0.0.
    host = os.getenv("HOST", "127.0.0.1")
    port = int(os.getenv("PORT", "8000"))
    print(f"Talent Market Scout running at http://localhost:{port}")
    uvicorn.run(app, host=host, port=port, log_level="warning")


if __name__ == "__main__":
    main()
