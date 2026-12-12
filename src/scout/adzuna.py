"""Thin Adzuna Jobs API client with retries and normalisation.

Docs: https://developer.adzuna.com/docs/search
"""

from __future__ import annotations

import html
import re
import time
from typing import Any

import httpx

from .config import settings

BASE_URL = "https://api.adzuna.com/v1/api/jobs/{country}/search/{page}"

SUPPORTED_COUNTRIES = {
    "gb", "us", "at", "au", "be", "br", "ca", "ch", "de", "es",
    "fr", "in", "it", "mx", "nl", "nz", "pl", "sg", "za",
}
COUNTRY_CURRENCY = {
    "gb": "GBP", "us": "USD", "at": "EUR", "au": "AUD", "be": "EUR", "br": "BRL",
    "ca": "CAD", "ch": "CHF", "de": "EUR", "es": "EUR", "fr": "EUR", "in": "INR",
    "it": "EUR", "mx": "MXN", "nl": "EUR", "nz": "NZD", "pl": "PLN", "sg": "SGD",
    "za": "ZAR",
}
_ALIASES = {"uk": "gb", "usa": "us", "united states": "us", "india": "in"}

RESULTS_PER_PAGE = 50
MAX_PAGES = 4
_TAG = re.compile(r"<[^>]+>")


class JobsAPIError(RuntimeError):
    """Raised when the jobs API fails after all retries (or is misconfigured)."""


def normalise_country(code: str | None) -> str:
    c = (code or "").strip().lower()
    c = _ALIASES.get(c, c)
    return c if c in SUPPORTED_COUNTRIES else "us"


def _clean(text: Any) -> str:
    return html.unescape(_TAG.sub("", str(text or ""))).strip()


def _to_float(v: Any) -> float | None:
    try:
        f = float(v)
        return f if f > 0 else None
    except (TypeError, ValueError):
        return None


def normalise_posting(raw: dict, source_query: str) -> dict:
    """Map a raw Adzuna result to our flat posting dict."""
    return {
        "id": str(raw.get("id", "")),
        "title": _clean(raw.get("title")),
        "company": _clean((raw.get("company") or {}).get("display_name")) or "Unknown",
        "location": _clean((raw.get("location") or {}).get("display_name")),
        "created": raw.get("created") or "",
        "description": _clean(raw.get("description")),
        "salary_min": _to_float(raw.get("salary_min")),
        "salary_max": _to_float(raw.get("salary_max")),
        # Adzuna marks salaries it estimated itself; those are not employer-disclosed.
        "salary_is_predicted": str(raw.get("salary_is_predicted", "0")) == "1",
        "contract_time": raw.get("contract_time"),
        "contract_type": raw.get("contract_type"),
        "category": _clean((raw.get("category") or {}).get("label")),
        "url": raw.get("redirect_url", ""),
        "source_query": source_query,
    }


def _get(url: str, params: dict, attempts: int = 4, timeout: float = 20.0) -> dict:
    """GET with exponential backoff on 429 / 5xx / network errors."""
    delay = 1.0
    last_err = "unknown error"
    for attempt in range(1, attempts + 1):
        try:
            resp = httpx.get(url, params=params, timeout=timeout)
            if resp.status_code == 200:
                return resp.json()
            if resp.status_code in (401, 403):
                raise JobsAPIError(f"Adzuna rejected the credentials (HTTP {resp.status_code}).")
            if resp.status_code == 400:
                raise JobsAPIError(f"Adzuna rejected the query (HTTP 400): {resp.text[:200]}")
            last_err = f"HTTP {resp.status_code}"
            if resp.status_code == 429:
                retry_after = resp.headers.get("retry-after")
                if retry_after and retry_after.isdigit():
                    delay = max(delay, float(retry_after))
        except (httpx.TimeoutException, httpx.TransportError) as e:
            last_err = f"{type(e).__name__}: {e}"
        except ValueError as e:  # bad JSON
            last_err = f"invalid JSON: {e}"
        if attempt < attempts:
            time.sleep(min(delay, 10))
            delay *= 2
    raise JobsAPIError(f"Adzuna request failed after {attempts} attempts ({last_err}).")


def search(
    what: str,
    where: str = "",
    country: str = "us",
    max_days_old: int = 30,
    pages: int = 2,
) -> tuple[int, list[dict]]:
    """Return (total matches reported by Adzuna, normalised postings)."""
    if not (settings.adzuna_app_id and settings.adzuna_app_key):
        raise JobsAPIError("ADZUNA_APP_ID / ADZUNA_APP_KEY are not set (see .env.example).")
    country = normalise_country(country)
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
        data = _get(BASE_URL.format(country=country, page=page), params)
        total = int(data.get("count") or 0)
        results = data.get("results") or []
        postings.extend(normalise_posting(r, query) for r in results)
        if len(results) < RESULTS_PER_PAGE:
            break
    return total, postings
