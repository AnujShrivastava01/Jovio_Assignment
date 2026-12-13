"""Quick check that your JSearch key works and see what the response looks like.

    python scripts/check_jsearch.py "data analyst" Bangalore in

Uses 1 request from your monthly quota. Never prints your key.
"""

from __future__ import annotations

import json
import sys

from scout import jsearch
from scout.config import settings
from scout.jobs_common import http_get


def main() -> int:
    what = sys.argv[1] if len(sys.argv) > 1 else "data analyst"
    where = sys.argv[2] if len(sys.argv) > 2 else "Bangalore"
    country = sys.argv[3] if len(sys.argv) > 3 else "in"
    if not settings.jsearch_api_key:
        print("JSEARCH_API_KEY is empty in .env")
        return 1

    payload = http_get(
        jsearch.URL,
        {"query": f"{what} in {where}", "country": country, "num_pages": 1, "date_posted": "month"},
        headers={"X-RapidAPI-Key": settings.jsearch_api_key, "X-RapidAPI-Host": jsearch.HOST},
        name="JSearch",
    )
    jobs, cursor = jsearch._jobs_and_cursor(payload)
    print("top-level keys :", list(payload))
    print("data type      :", type(payload.get("data")).__name__)
    print("jobs returned  :", len(jobs), "| cursor:", bool(cursor))
    if jobs:
        first = jobs[0]
        print("job fields     :", sorted(first))
        p = jsearch.normalise_posting(first, "check")
        print("\nmapped posting :")
        print(json.dumps({k: (v[:200] + "..." if isinstance(v, str) and len(v) > 200 else v)
                          for k, v in p.items()}, indent=2, ensure_ascii=False))
        with_pay = sum(1 for j in jobs if jsearch.normalise_posting(j, "c")["salary_min"])
        print(f"\npostings with a salary (fields or text): {with_pay} of {len(jobs)}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
