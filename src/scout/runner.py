"""Small driver shared by the CLI and the web UI.

`step()` runs the graph until it either finishes or pauses at an interrupt, and
returns a uniform result. Resuming uses Command(resume=...) on the same
thread_id, so the checkpointer restores the paused state.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from langgraph.types import Command


@dataclass
class StepResult:
    thread_id: str
    interrupt: dict | None = None  # {"type": "clarify"|"review_plan", ...}
    brief: dict | None = None
    markdown: str | None = None
    state: dict = field(default_factory=dict)

    @property
    def done(self) -> bool:
        return self.interrupt is None


def _config(thread_id: str) -> dict:
    return {"configurable": {"thread_id": thread_id}, "recursion_limit": 60}


def _result(graph, thread_id: str, out: dict) -> StepResult:
    interrupts = out.get("__interrupt__") or []
    if interrupts:
        return StepResult(thread_id, interrupt=interrupts[0].value, state=out)
    return StepResult(thread_id, brief=out.get("brief"), markdown=out.get("brief_markdown"), state=out)


def start(graph, request: dict, *, user_id: str = "default", review_plan: bool = False,
          thread_id: str | None = None) -> StepResult:
    thread_id = thread_id or uuid.uuid4().hex[:12]
    out = graph.invoke({"request": request, "user_id": user_id, "review_plan": review_plan},
                       _config(thread_id))
    return _result(graph, thread_id, out)


def resume(graph, thread_id: str, value: Any) -> StepResult:
    out = graph.invoke(Command(resume=value), _config(thread_id))
    return _result(graph, thread_id, out)


def save_run(result: StepResult, folder: str | Path, transcript: list[dict]) -> Path:
    """Write brief.json, brief.md and the HITL transcript to `folder`."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "brief.json").write_text(json.dumps(result.brief, indent=2, ensure_ascii=False), encoding="utf-8")
    (folder / "brief.md").write_text(result.markdown or "", encoding="utf-8")
    (folder / "transcript.json").write_text(json.dumps(transcript, indent=2, ensure_ascii=False), encoding="utf-8")
    return folder
