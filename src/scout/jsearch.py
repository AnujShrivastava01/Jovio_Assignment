"""JSearch (OpenWeb Ninja, via RapidAPI) client.

JSearch pulls postings from Google for Jobs (LinkedIn, Indeed, Glassdoor and
more). The free plan has 200 requests a month, and every page of 10 results
costs one request, so we keep page counts small.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone

from .config import settings
from .jobs_common import JobsAPIError, clean, http_get, normalise_country, to_float

URL = "https://jsearch.p.rapidapi.com/search-v2"  # v5 endpoint; the old /search now 404s
HOST = "jsearch.p.rapidapi.com"
RESULTS_PER_PAGE = 10

PERIOD_TO_YEAR = {"HOUR": 2080, "DAY": 260, "WEEK": 52, "MONTH": 12, "YEAR": 1}
SYMBOL_CURRENCY = {"$": "USD", "£": "GBP", "€": "EUR", "₹": "INR"}


def date_window(max_days_old: int) -> str:
    """Map our day window onto JSearch's date_posted buckets."""
    if max_days_old <= 1:
        return "today"
    if max_days_old <= 3:
        return "3days"
    if max_days_old <= 7:
        return "week"
    if max_days_old <= 31:
        return "month"
    return "all"


# ---- salary from the description, when the structured fields are empty -----
_NUM = r"(\d[\d,]*(?:\.\d+)?)\s*(k|K|lakh|lakhs|L)?"
_RANGE = re.compile(
    rf"(?P<sym>[$£€₹])\s?{_NUM}\s*(?:-|–|to)\s*[$£€₹]?\s?{_NUM}"
    r"\s*(?P<per>per hour|an hour|/hr|/hour|hourly|per year|a year|/yr|/year|annually|per annum|per month|a month|/month|monthly)?",
    re.I,
)
_LPA = re.compile(r"(\d+(?:\.\d+)?)\s*(?:-|–|to)\s*(\d+(?:\.\d+)?)\s*(?:LPA|lakhs? per annum|lakhs?\b)", re.I)


def _amount(num: str, unit: str | None) -> float:
    v = float(num.replace(",", ""))
    unit = (unit or "").lower()
    if unit == "k":
        v *= 1000
    elif unit in ("lakh", "lakhs", "l"):
        v *= 100000
    return v


def salary_from_text(text: str) -> tuple[float, float, str | None, str | None] | None:
    """Find an employer-stated pay range in free text.

    Returns (low, high, currency, period) with period in PERIOD_TO_YEAR keys or None.
    """
    m = _LPA.search(text)
    if m:
        return float(m.group(1)) * 100000, float(m.group(2)) * 100000, "INR", "YEAR"
    m = _RANGE.search(text)
    if not m:
        return None
    lo = _amount(m.group(2), m.group(3))
    hi = _amount(m.group(4), m.group(5))
    per = (m.group("per") or "").lower()
    period = ("HOUR" if "h" in per and "month" not in per else
              "MONTH" if "month" in per else
              "YEAR" if per else None)
    return lo, hi, SYMBOL_CURRENCY.get(m.group("sym")), period


def _annual(v: float | None, period: str | None) -> float | None:
    if v is None:
        return None
    return v * PERIOD_TO_YEAR.get((period or "").upper(), 1) if period else v


def _created(raw: dict) -> str:
    if raw.get("job_posted_at_datetime_utc"):
        return raw["job_posted_at_datetime_utc"]
    ts = raw.get("job_posted_at_timestamp")
    if ts:
        try:
            return datetime.fromtimestamp(int(ts), tz=timezone.utc).isoformat()
        except (TypeError, ValueError, OSError):
            pass
    return ""


def normalise_posting(raw: dict, source_query: str) -> dict:
    """Map a raw JSearch job to our flat posting dict."""
    full = clean(raw.get("job_description"))
    quals = (raw.get("job_highlights") or {}).get("Qualifications") or []
    # Put the qualifications first: they hold the skills, and the LLM only sees the start.
    description = ("Qualifications: " + " | ".join(map(clean, quals)) + "\n" if quals else "") + full

    lo, hi = to_float(raw.get("job_min_salary")), to_float(raw.get("job_max_salary"))
    period = raw.get("job_salary_period")
    currency = raw.get("job_salary_currency")
    stated_in_text = False
    if not lo and not hi:
        # v5 sometimes gives pay only as a display string, e.g. "$45K–$60K a year".
        found = salary_from_text(raw.get("job_salary_string") or "") or salary_from_text(full)
        if found:
            lo, hi, currency, period = found[0], found[1], found[2] or currency, found[3]
            stated_in_text = True

    city = ", ".join(x for x in (raw.get("job_city"), raw.get("job_state")) if x)
    location = city or raw.get("job_location") or raw.get("job_country") or ""
    if raw.get("job_is_remote"):
        location += " (remote)"
    return {
        "id": "js-" + str(raw.get("job_id", "")),
        "title": clean(raw.get("job_title")),
        "company": clean(raw.get("employer_name")) or "Unknown",
        "location": location,
        "created": _created(raw),
        "description": description,
        # Converted to annual when JSearch (or the text) tells us the period;
        # otherwise analysis infers the period from the size of the number.
        "salary_min": _annual(lo, period),
        "salary_max": _annual(hi, period),
        "salary_is_predicted": False,
        "salary_currency": (currency or "").upper() or None,
        "salary_period": (period or "").upper() or None,
        "salary_from_text": stated_in_text,
        "url": raw.get("job_apply_link") or raw.get("job_google_link") or "",
        "source_query": source_query,
    }


def _jobs_and_cursor(payload: dict) -> tuple[list[dict], str | None]:
    """Pull the job list (and next-page cursor) out of a response.

    Older JSearch versions return {"data": [jobs]}; v5 can return
    {"data": {"jobs": [...], "cursor": "..."}}. Handle both.
    """
    data = payload.get("data")
    if isinstance(data, list):
        return data, payload.get("cursor")
    if isinstance(data, dict):
        for key in ("jobs", "results", "data", "items"):
            if isinstance(data.get(key), list):
                return data[key], data.get("cursor") or data.get("next_cursor")
    return [], None


def search(what: str, where: str = "", country: str = "us", max_days_old: int = 30,
           pages: int = 2) -> tuple[int | None, list[dict]]:
    """Return (None, normalised postings). JSearch doesn't report a total count."""
    if not settings.jsearch_api_key:
        raise JobsAPIError("JSEARCH_API_KEY is not set (see .env.example).")
    country = normalise_country(country)
    pages = max(1, min(int(pages), settings.jsearch_max_pages))
    query_text = f"{what} in {where}" if where else what
    label = f"{what!r} in {where or 'all of ' + country.upper()} (last {max_days_old}d)"
    headers = {"X-RapidAPI-Key": settings.jsearch_api_key, "X-RapidAPI-Host": HOST}
    base = {"query": query_text, "country": country, "date_posted": date_window(max_days_old)}

    # First call asks for all pages at once (num_pages). If the API pages with a
    # cursor instead and returned less, follow the cursor for the remaining pages.
    raw_jobs: list[dict] = []
    params = {**base, "page": 1, "num_pages": pages}
    used = 0
    while used < pages:
        payload = http_get(URL, params, headers=headers, name="JSearch")
        if str(payload.get("status", "OK")).upper() != "OK":
            raise JobsAPIError(f"JSearch returned an error: {str(payload.get('error') or payload)[:200]}")
        jobs, cursor = _jobs_and_cursor(payload)
        raw_jobs.extend(jobs)
        used += max(1, -(-len(jobs) // RESULTS_PER_PAGE)) if used == 0 else 1
        if not cursor or not jobs or len(raw_jobs) >= pages * RESULTS_PER_PAGE:
            break
        params = {**base, "cursor": cursor, "num_pages": 1}
    return None, [normalise_posting(r, label) for r in raw_jobs]
