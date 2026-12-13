"""Deterministic analysis: dedupe, relevance, salary normalisation, statistics, facts.

Everything numeric in the brief is computed here, from the posting dicts, so it
can be traced back. The LLM is used only for what code can't do well (reading
descriptions to extract skills, and writing the narrative).
"""

from __future__ import annotations

import re
from collections import Counter
from datetime import datetime, timezone
from typing import Iterable

from .config import settings

# --------------------------------------------------------------------------- #
# Dedupe and relevance
# --------------------------------------------------------------------------- #
_WORD = re.compile(r"[a-z0-9+#]+")
_STOP = {"and", "the", "of", "for", "in", "a", "an", "to", "with", "-", "&"}


def _norm(s: str) -> str:
    return " ".join(_WORD.findall((s or "").lower()))


def _repost_key(p: dict) -> tuple:
    # Same title + employer + location + opening text = the same job syndicated twice.
    return (_norm(p["title"]), _norm(p["company"]), _norm(p["location"]), _norm(p.get("description", ""))[:120])


def dedupe(new: Iterable[dict], existing: dict[str, dict] | None = None) -> tuple[dict[str, dict], int]:
    """Merge postings by job id, then by a repost key to drop syndicated duplicates.

    Returns (merged dict, number of duplicates dropped).
    """
    merged = dict(existing or {})
    seen_keys = {_repost_key(p) for p in merged.values()}
    dropped = 0
    for p in new:
        pid = p.get("id")
        key = _repost_key(p)
        if not pid or pid in merged or key in seen_keys:
            dropped += 1
            continue
        merged[pid] = p
        seen_keys.add(key)
    return merged, dropped


def _stem(w: str) -> str:
    return w if len(w) <= 4 else w[: max(4, len(w) - 2)]


def title_matches(title: str, phrases: list[str], exclude: list[str]) -> bool:
    """True if every significant word of any phrase appears (stem match) in the title."""
    tokens = _WORD.findall((title or "").lower())
    if any(ex.lower() in tokens or ex.lower() in (title or "").lower() for ex in exclude if ex):
        return False
    for phrase in phrases:
        words = [w for w in _WORD.findall(phrase.lower()) if w not in _STOP]
        if words and all(any(t.startswith(_stem(w)) for t in tokens) for w in words):
            return True
    return False


_REQ_HEADING = re.compile(
    r"(requirements|qualifications|skills|what you('|’)ll need|what we('|’)re looking for|"
    r"must have|you have|who you are|experience required|technical skills|key skills)",
    re.I,
)


def excerpt(description: str, limit: int) -> str:
    """The part of a description most likely to list skills, within `limit` chars.

    Long descriptions often open with company boilerplate, so if there's a
    requirements-style heading we send a short opening plus that section.
    """
    text = description or ""
    if len(text) <= limit:
        return text
    m = _REQ_HEADING.search(text, 150)
    if not m:
        return text[:limit]
    head = text[:200].rsplit(" ", 1)[0]
    return head + " ... " + text[m.start(): m.start() + limit - len(head) - 5]


def relevant_postings(postings: dict[str, dict], plan: dict) -> list[dict]:
    phrases = list(plan.get("title_variants", [])) + list(plan.get("broader_titles", []))
    exclude = plan.get("exclude_keywords", [])
    return [p for p in postings.values() if title_matches(p["title"], phrases, exclude)]


# --------------------------------------------------------------------------- #
# Salary normalisation
# --------------------------------------------------------------------------- #
# Lowest plausible *annual* full-time salary per currency. Values below it are
# treated as hourly / daily / monthly figures and annualised.
ANNUAL_FLOOR = {
    "USD": 15000, "GBP": 10000, "EUR": 10000, "CAD": 15000, "AUD": 20000, "NZD": 20000,
    "SGD": 15000, "CHF": 20000, "INR": 100000, "BRL": 15000, "MXN": 60000, "PLN": 25000,
    "ZAR": 50000,
}
HOURS_PER_YEAR = 2080
DAYS_PER_YEAR = 260
_HOURLY_HINT = re.compile(r"per hour|/\s?hr\b|/\s?hour|hourly|an hour", re.I)
_DAILY_HINT = re.compile(r"per day|/\s?day|daily rate|day rate", re.I)
_MONTHLY_HINT = re.compile(r"per month|/\s?month|monthly|p\.m\.|lpa", re.I)


def annualise(value: float, currency: str, text: str = "") -> tuple[float, str]:
    """Return (annual value, detected period)."""
    floor = ANNUAL_FLOOR.get(currency, 15000)
    if value >= floor:
        return value, "annual"
    if _HOURLY_HINT.search(text) or value < floor / 100:
        return value * HOURS_PER_YEAR, "hourly"
    if _DAILY_HINT.search(text) or value < floor / 8:
        return value * DAYS_PER_YEAR, "daily"
    return value * 12, "monthly"


def posting_salary(p: dict, currency: str) -> tuple[float | None, str | None]:
    """Annual midpoint for an employer-disclosed salary, else (None, reason)."""
    if p.get("salary_is_predicted"):
        return None, "predicted"
    if p.get("salary_currency") and p["salary_currency"].upper() != currency:
        return None, "other_currency"
    lo, hi = p.get("salary_min"), p.get("salary_max")
    if not lo and not hi:
        return None, "missing"
    lo = lo or hi
    hi = hi or lo
    if hi < lo:
        lo, hi = hi, lo
    text = f"{p.get('title', '')} {p.get('description', '')}"
    mid, period = annualise((lo + hi) / 2, currency, text)
    floor = ANNUAL_FLOOR.get(currency, 15000)
    if not (floor * 0.5 <= mid <= floor * 60):
        return None, "implausible"
    return mid, period


def percentile(values: list[float], q: float) -> float:
    s = sorted(values)
    if not s:
        raise ValueError("no values")
    k = (len(s) - 1) * q
    f = int(k)
    c = min(f + 1, len(s) - 1)
    return s[f] + (s[c] - s[f]) * (k - f)


def round_money(v: float, currency: str) -> int:
    step = 10000 if v >= 1_000_000 else 1000 if v >= 20000 else 100
    return int(round(v / step) * step)


# --------------------------------------------------------------------------- #
# Skills canonicalisation
# --------------------------------------------------------------------------- #
SKILL_ALIASES = {
    "postgres": "PostgreSQL", "postgresql": "PostgreSQL", "psql": "PostgreSQL",
    "ms excel": "Microsoft Excel", "excel": "Microsoft Excel", "advanced excel": "Microsoft Excel",
    "microsoft excel": "Microsoft Excel", "powerbi": "Power BI", "power bi": "Power BI",
    "ms power bi": "Power BI", "js": "JavaScript", "javascript": "JavaScript",
    "ts": "TypeScript", "typescript": "TypeScript", "node": "Node.js", "nodejs": "Node.js",
    "node js": "Node.js", "react js": "React", "reactjs": "React", "react": "React",
    "amazon web services": "AWS", "aws": "AWS", "gcp": "Google Cloud", "google cloud platform": "Google Cloud",
    "google cloud": "Google Cloud", "azure": "Microsoft Azure", "microsoft azure": "Microsoft Azure",
    "k8s": "Kubernetes", "kubernetes": "Kubernetes", "golang": "Go", "go": "Go",
    "ml": "Machine Learning", "machine learning": "Machine Learning", "sql": "SQL",
    "structured query language": "SQL", "py": "Python", "python": "Python", "python3": "Python",
    "tableau": "Tableau", "c sharp": "C#", "c#": "C#", ".net": ".NET", "dotnet": ".NET",
    "ci cd": "CI/CD", "cicd": "CI/CD", "ci/cd": "CI/CD", "autocad": "AutoCAD",
    "ms office": "Microsoft Office", "microsoft office": "Microsoft Office",
    "rn license": "RN License", "registered nurse license": "RN License",
}


def _skill_key(s: str) -> str:
    return re.sub(r"[^a-z0-9+#/]+", " ", s.lower()).strip()


def canonical_skill(s: str) -> str:
    key = _skill_key(s)
    if key in SKILL_ALIASES:
        return SKILL_ALIASES[key]
    compact = key.replace(" ", "")
    if compact in SKILL_ALIASES:
        return SKILL_ALIASES[compact]
    return s.strip()


def count_skills(extractions: list[dict], relevant_ids: set[str]) -> tuple[Counter, int]:
    """Count each canonical skill once per relevant posting.

    Returns (Counter of skill -> postings, number of postings with >=1 skill).
    """
    counts: Counter = Counter()
    display: dict[str, Counter] = {}
    with_skills = 0
    for e in extractions:
        if e["posting_id"] not in relevant_ids:
            continue
        keys = {}
        for raw in e.get("skills", []):
            if not raw or not raw.strip():
                continue
            canon = canonical_skill(raw)
            k = _skill_key(canon).replace(" ", "")
            keys[k] = canon
        if keys:
            with_skills += 1
        for k, canon in keys.items():
            counts[k] += 1
            display.setdefault(k, Counter())[canon] += 1
    named = Counter({display[k].most_common(1)[0][0]: n for k, n in counts.items()})
    return named, with_skills


# --------------------------------------------------------------------------- #
# Statistics and facts
# --------------------------------------------------------------------------- #
def confidence(n: int, consistent: bool = True) -> str:
    """High: >=30 postings and consistent; Medium: >=10, or >=30 but mixed; else Low."""
    if n >= settings.high_conf_n and consistent:
        return "High"
    if n >= settings.medium_conf_n:
        return "Medium"
    return "Low"


def _age_days(created: str, now: datetime) -> float | None:
    try:
        dt = datetime.fromisoformat(created.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return max(0.0, (now - dt).total_seconds() / 86400)
    except (ValueError, AttributeError):
        return None


def compute_stats(
    postings: list[dict],
    extractions: list[dict],
    currency: str,
    total_reported: int | None = None,
    now: datetime | None = None,
) -> tuple[dict, list[dict], list[str]]:
    """Compute market statistics and evidence facts from the final posting set.

    `postings` must already be the relevant, deduplicated set (after the LLM's
    relevance check). Returns (stats, facts, assumptions).
    """
    now = now or datetime.now(timezone.utc)
    n = len(postings)
    assumptions: list[str] = []
    facts: list[dict] = []

    # ---- demand -------------------------------------------------------
    ages = [a for a in (_age_days(p["created"], now) for p in postings) if a is not None]
    last7 = sum(1 for a in ages if a <= 7)
    last14 = sum(1 for a in ages if a <= 14)
    employers = Counter(p["company"] for p in postings if p["company"] and p["company"] != "Unknown")
    top_employers = employers.most_common(8)
    top5_share = sum(c for _, c in employers.most_common(5)) / n if n else 0
    titles = Counter(p["title"].strip() for p in postings)
    remote = sum(1 for p in postings if re.search(r"\bremote\b", f"{p['title']} {p['location']} {p['description']}", re.I))
    seniority = Counter(e.get("seniority") or "unknown" for e in extractions
                        if e["posting_id"] in {p["id"] for p in postings})

    demand = {
        "relevant_postings": n,
        "total_matches_reported": total_reported,
        "posted_last_7_days": last7,
        "posted_last_14_days": last14,
        "median_age_days": round(percentile(ages, 0.5), 1) if ages else None,
        "distinct_employers": len(employers),
        "top_employers": [{"company": c, "postings": k} for c, k in top_employers],
        "top5_employer_share": round(top5_share, 2),
        "top_titles": [{"title": t, "postings": k} for t, k in titles.most_common(5)],
        "remote_mentions": remote,
        "seniority_mix": dict(seniority.most_common()),
    }

    facts.append({
        "id": "demand_volume", "dimension": "demand",
        "value": f"{n} relevant postings analysed"
                 + (f"; the jobs API reports {total_reported} total matches for the main search" if total_reported else ""),
        "posting_count": n, "confidence": confidence(n),
    })
    if ages:
        facts.append({
            "id": "demand_recency", "dimension": "demand",
            "value": f"{last7} of {len(ages)} postings ({last7 / len(ages):.0%}) were posted in the last 7 days; "
                     f"median posting age {demand['median_age_days']} days",
            "posting_count": len(ages), "confidence": confidence(len(ages)),
        })
    if top_employers:
        names = ", ".join(f"{c} ({k})" for c, k in top_employers[:5])
        facts.append({
            "id": "demand_employers", "dimension": "demand",
            "value": f"{len(employers)} distinct employers; top hirers: {names}; "
                     f"top 5 account for {top5_share:.0%} of postings",
            "posting_count": n, "confidence": confidence(n),
        })
    if titles:
        t, k = titles.most_common(1)[0]
        facts.append({
            "id": "demand_titles", "dimension": "demand",
            "value": f"Most common title: '{t}' ({k} postings); others: "
                     + ", ".join(f"'{x}' ({y})" for x, y in titles.most_common(4)[1:]),
            "posting_count": n, "confidence": confidence(n, consistent=k >= 3),
        })
    if n and remote:
        facts.append({
            "id": "demand_remote", "dimension": "demand",
            "value": f"{remote} of {n} postings ({remote / n:.0%}) mention remote work",
            "posting_count": n, "confidence": confidence(n),
        })

    # ---- compensation -------------------------------------------------
    salaries: list[float] = []
    periods: Counter = Counter()
    reasons: Counter = Counter()
    from_text = 0
    for p in postings:
        val, tag = posting_salary(p, currency)
        if val is None:
            reasons[tag] += 1
        else:
            salaries.append(val)
            # If the API told us the pay period, it was already converted to yearly.
            stated = (p.get("salary_period") or "").lower()
            periods[{"hour": "hourly", "day": "daily", "week": "weekly", "month": "monthly"}.get(stated, tag)] += 1
            from_text += bool(p.get("salary_from_text"))
    disclosed = len(salaries)
    comp: dict = {
        "currency": currency, "period": "annual",
        "postings_with_disclosed_salary": disclosed,
        "disclosure_share": round(disclosed / n, 2) if n else 0,
        "excluded": dict(reasons),
        "period_conversions": {k: v for k, v in periods.items() if k != "annual"},
    }
    if from_text:
        assumptions.append(f"Read {from_text} salaries from the job description text because the structured salary field was empty.")
    if any(periods.get(k) for k in ("hourly", "daily", "weekly", "monthly")):
        assumptions.append(
            f"Converted non-annual salaries to annual ({dict(comp['period_conversions'])}) using "
            f"{HOURS_PER_YEAR} hours, {DAYS_PER_YEAR} days, 52 weeks or 12 months per year; where the "
            "period wasn't stated it was inferred from wording and size."
        )
    if reasons.get("other_currency"):
        assumptions.append(f"Excluded {reasons['other_currency']} salaries quoted in a currency other than {currency}.")
    if reasons.get("predicted"):
        assumptions.append(
            f"Excluded {reasons['predicted']} salaries that the jobs API estimated itself (not employer-disclosed)."
        )
    if disclosed:
        med = percentile(salaries, 0.5)
        p25 = percentile(salaries, 0.25)
        p75 = percentile(salaries, 0.75)
        spread = (p75 - p25) / med if med else 1
        comp.update({
            "median": round_money(med, currency),
            "p25": round_money(p25, currency),
            "p75": round_money(p75, currency),
            "min": round_money(min(salaries), currency),
            "max": round_money(max(salaries), currency),
            "iqr_to_median": round(spread, 2),
        })
        facts.append({
            "id": "comp_range", "dimension": "compensation",
            "value": f"Median disclosed salary {currency} {comp['median']:,}/year; middle 50% "
                     f"{currency} {comp['p25']:,}-{comp['p75']:,} (from {disclosed} postings)",
            "posting_count": disclosed,
            "confidence": confidence(disclosed, consistent=spread <= 0.6),
        })
    facts.append({
        "id": "comp_disclosure", "dimension": "compensation",
        "value": f"{disclosed} of {n} postings ({comp['disclosure_share']:.0%}) disclose an employer salary",
        "posting_count": n, "confidence": confidence(n),
    })

    # ---- skills ---------------------------------------------------------
    rel_ids = {p["id"] for p in postings}
    skill_counts, with_skills = count_skills(extractions, rel_ids)
    top_skills = skill_counts.most_common(15)
    skills = {
        "postings_with_skills": with_skills,
        "top_skills": [
            {"skill": s, "postings": k, "share": round(k / with_skills, 2) if with_skills else 0}
            for s, k in top_skills
        ],
    }
    if top_skills:
        facts.append({
            "id": "skills_top", "dimension": "skills",
            "value": "Most-requested skills (share of postings that list skills): "
                     + ", ".join(f"{s} {k / with_skills:.0%} ({k})" for s, k in top_skills[:8]),
            "posting_count": with_skills, "confidence": confidence(with_skills),
        })
        for i, (s, k) in enumerate(top_skills[:3]):
            facts.append({
                "id": f"skill_{i + 1}", "dimension": "skills",
                "value": f"{s} is requested in {k} of {with_skills} postings ({k / with_skills:.0%})",
                "posting_count": k,
                "confidence": confidence(with_skills, consistent=k / with_skills >= 0.25),
            })

    stats = {"demand": demand, "compensation": comp, "skills": skills,
             "outlook_signals": outlook_signals(demand, comp, total_reported)}
    return stats, facts, assumptions


def outlook_signals(demand: dict, comp: dict, total_reported: int | None) -> dict:
    """Heuristic, demand-side signals handed to the LLM for the outlook decision.

    We only see demand (postings), not talent supply, so this is a proxy.
    """
    n = demand["relevant_postings"]
    total = total_reported or n
    fresh = demand["posted_last_7_days"] / n if n else 0
    senior = sum(v for k, v in demand["seniority_mix"].items() if k in ("senior", "lead"))
    senior_share = senior / n if n else 0
    if total >= 1000 or (n >= 100 and demand["distinct_employers"] >= 50):
        suggestion = "Competitive"
    elif total < 40 and senior_share >= 0.4:
        suggestion = "Hard to fill"
    elif total < 40:
        suggestion = "Favourable"
    else:
        suggestion = "Competitive" if fresh >= 0.4 else "Favourable"
    return {
        "total_matches": total,
        "fresh_share_7d": round(fresh, 2),
        "distinct_employers": demand["distinct_employers"],
        "senior_or_lead_share": round(senior_share, 2),
        "salary_spread_iqr_to_median": comp.get("iqr_to_median"),
        "heuristic_suggestion": suggestion,
        "note": "Demand-side proxy only; no talent-supply data available.",
    }
