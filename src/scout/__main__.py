"""Command-line interface.

    python -m scout "Data Analyst" "Bangalore"
    python -m scout "Engineer" "Texas" --review-plan --save samples/engineer_texas
"""

from __future__ import annotations

import argparse
import json
import logging
import sys

from . import runner
from .config import missing_keys
from .graph import build_graph, persistent_store


def _ask_clarify(payload: dict) -> list[str]:
    print("\n🤔 The agent needs a bit more detail:")
    if payload.get("reasoning"):
        print(f"   ({payload['reasoning']})")
    answers = []
    for i, q in enumerate(payload["questions"], 1):
        answers.append(input(f"  {i}. {q}\n     > ").strip())
    return answers


def _ask_plan(payload: dict) -> object:
    plan = payload["plan"]
    print("\n📝 Proposed search plan:")
    print(f"   titles       : {', '.join(plan['title_variants'])}")
    print(f"   location     : {plan['location'] or '(whole country)'} [{plan['country_code']}]")
    print(f"   last N days  : {plan['max_days_old']}")
    print(f"   target       : {plan['target_postings']} postings")
    raw = input("   Press Enter to approve, or type edits as JSON "
                '(e.g. {"location": "Austin", "max_days_old": 45}):\n   > ').strip()
    if not raw:
        return "approve"
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        print("   (not valid JSON; approving the plan as is)")
        return "approve"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="scout", description="Talent Market Scout Agent")
    p.add_argument("role", help='e.g. "Data Analyst"')
    p.add_argument("location", nargs="?", default="", help='e.g. "Bangalore" (optional)')
    p.add_argument("--seniority")
    p.add_argument("--work-mode", choices=["remote", "hybrid", "on-site"])
    p.add_argument("--currency")
    p.add_argument("--notes")
    p.add_argument("--review-plan", action="store_true", help="pause to approve/edit the search plan")
    p.add_argument("--user", default="default", help="user id for remembered preferences")
    p.add_argument("--save", help="folder to write brief.json, brief.md and transcript.json")
    p.add_argument("-v", "--verbose", action="store_true")
    args = p.parse_args(argv)

    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING,
                        format="%(levelname)s %(name)s: %(message)s")
    sys.stdout.reconfigure(encoding="utf-8")  # emoji-safe on Windows consoles

    if missing := missing_keys():
        print(f"Missing settings: {', '.join(missing)}. Copy .env.example to .env and fill them in.")
        return 2

    graph = build_graph(store=persistent_store())
    request = {"role": args.role, "location": args.location, "seniority": args.seniority,
               "work_mode": args.work_mode, "currency": args.currency, "notes": args.notes}
    transcript: list[dict] = [{"event": "request", "value": request}]

    print(f"🔎 Scouting the market for {args.role!r} {('in ' + args.location) if args.location else ''}...")
    result = runner.start(graph, request, user_id=args.user, review_plan=args.review_plan)
    while not result.done:
        payload = result.interrupt
        if payload["type"] == "clarify":
            answer = _ask_clarify(payload)
        else:
            answer = _ask_plan(payload)
        transcript.append({"event": payload["type"], "asked": payload, "answer": answer})
        print("   ...resuming")
        result = runner.resume(graph, result.thread_id, answer)

    print("\n" + (result.markdown or "No brief produced."))
    if args.save:
        folder = runner.save_run(result, args.save, transcript)
        print(f"💾 Saved to {folder}/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
