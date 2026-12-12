"""The jobs API exposed to the model as a LangChain tool.

The tool uses response_format="content_and_artifact":
* `content` (what the model reads) is a compact summary, so the model's context
  is not flooded with hundreds of descriptions;
* `artifact` (what the graph keeps) is the full list of normalised postings,
  which the `collect_postings` node pulls out of the ToolMessages.
"""

from __future__ import annotations

import json

from langchain_core.tools import tool

from . import adzuna


@tool(response_format="content_and_artifact")
def search_jobs(
    what: str,
    where: str = "",
    country: str = "us",
    max_days_old: int = 30,
    pages: int = 2,
) -> tuple[str, list[dict]]:
    """Search live job postings on Adzuna.

    Args:
        what: Job title or keywords, e.g. "data analyst". Use one title variant per call.
        where: City or region, e.g. "Bangalore" or "Texas". Empty string searches the whole country.
        country: Two-letter Adzuna country code (us, gb, in, ca, au, de, fr, nl, sg, ...).
        max_days_old: Only return postings newer than this many days.
        pages: Pages of 50 results to fetch (1-4). Use more pages for common roles.
    """
    try:
        total, postings = adzuna.search(what, where, country, max_days_old, pages)
    except adzuna.JobsAPIError as e:
        return json.dumps({"error": str(e), "returned": 0}), []

    titles: dict[str, int] = {}
    for p in postings:
        titles[p["title"]] = titles.get(p["title"], 0) + 1
    summary = {
        "query": {"what": what, "where": where, "country": country, "max_days_old": max_days_old},
        "total_matches_reported": total,
        "returned": len(postings),
        "sample_titles": sorted(titles, key=titles.get, reverse=True)[:10],
    }
    return json.dumps(summary), postings


TOOLS = [search_jobs]
