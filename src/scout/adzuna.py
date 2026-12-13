"""Adzuna Jobs API client.

Docs: https://developer.adzuna.com/docs/search
Note: new Adzuna accounts get only 25 test calls until a card is added.
"""

from __future__ import annotations

from .config import settings
from .jobs_common import JobsAPIError, clean, http_get, normalise_country, to_float

BASE_URL = "https://api.adzuna.com/v1/api/jobs/{country}/search/{page}"
SUPPORTED_COUNTRIES = {
    "gb", "us", "at", "au", "be", "br", "ca", "ch", "de", "es",
    "fr", "in", "it", "mx", "nl", "nz", "pl", "sg", "za",
}
RESULTS_PER_PAGE = 50
MAX_PAGES = 4


def normalise_posting(raw: dict, source_query: str) -> dict:
    """Map a raw Adzuna result to our flat posting dict."""
    return {
        "id": "az-" + str(raw.get("id", "")),
        "title": clean(raw.get("title")),
        "company": clean((raw.get("company") or {}).get("display_name")) or "Unknown",
        "location": clean((raw.get("location") or {}).get("display_name")),
        "created": raw.get("created") or "",
        "description": clean(raw.get("description")),
        "salary_min": to_float(raw.get("salary_min")),
        "salary_max": to_float(raw.get("salary_max")),
        # Adzuna marks salaries it estimated itself; those are not employer-disclosed.
        "salary_is_predicted": str(raw.get("salary_is_predicted", "0")) == "1",
        "salary_currency": None,
        "salary_period": None,  # unknown: inferred later from wording and size
        "url": raw.get("redirect_url", ""),
        "source_query": source_query,
    }


def search(what: str, where: str = "", country: str = "us", max_days_old: int = 30,
           pages: int = 2) -> tuple[int | None, list[dict]]:
    """Return (total matches reported by Adzuna, normalised postings)."""
    if not (settings.adzuna_app_id and settings.adzuna_app_key):
        raise JobsAPIError("ADZUNA_APP_ID / ADZUNA_APP_KEY are not set (see .env.example).")
    country = normalise_country(country, SUPPORTED_COUNTRIES)
    pages = max(1, min(int(pages), MAX_PAGES))
    query = f"{what!r} in {where or 'all of ' + country.upper()} (last {max_days_old}d)"

    total = 0
    postings: list[dict] = []
    for page in range(1, pages + 1):
        params = {
            "app_id": settings.adzuna_app_id,
            "app_key": settings.adzuna_app_key,
            "results_per_page": RESULTS_PER_PAGE,
            "what": what,
            "max_days_old": max_days_old,
            "sort_by": "date",
            "content-type": "application/json",
        }
        if where:
            params["where"] = where
        data = http_get(BASE_URL.format(country=country, page=page), params, name="Adzuna")
        total = int(data.get("count") or 0)
        results = data.get("results") or []
        postings.extend(normalise_posting(r, query) for r in results)
        if len(results) < RESULTS_PER_PAGE:
            break
    return total, postings
