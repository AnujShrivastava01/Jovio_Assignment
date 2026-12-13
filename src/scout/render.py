"""Render a MarketBrief dict as readable Markdown."""

from __future__ import annotations

_BADGE = {"High": "🟢 High", "Medium": "🟡 Medium", "Low": "⚪ Low"}


def to_markdown(b: dict) -> str:
    rec = b["recommendations"]
    out = b["hiring_outlook"]
    notes = b["run_notes"]
    stats = b.get("market_stats", {})
    lines = [
        f"# Talent Market Brief: {b['role']} — {b['location']}",
        f"_Generated {b['generated_at']} from live job postings ({b['run_notes'].get('data_source') or 'jobs API'})._",
        "",
        "## Summary",
        b["summary"],
        "",
        f"## Hiring outlook: **{out['rating']}**",
        out["reason"],
        "",
        "## Key insights",
        "| # | Insight | Confidence | Postings |",
        "|---|---|---|---|",
    ]
    for i, ins in enumerate(b["insights"], 1):
        stmt = ins["statement"].replace("|", "\\|")
        lines.append(f"| {i} | {stmt} | {_BADGE.get(ins['confidence'], ins['confidence'])} | {ins['posting_count']} |")

    lines += ["", "## Recommendations", f"- **Job title:** {rec['job_title']}"]
    band = rec.get("salary_band")
    if band:
        lines.append(
            f"- **Salary band:** {band['currency']} {band['low']:,} – {band['high']:,} per year "
            f"_({band['basis']})_"
        )
    else:
        lines.append("- **Salary band:** not enough disclosed salaries to recommend one")
    lines.append("- **Lead the JD with:** " + (", ".join(rec["top_skills"]) or "n/a"))

    demand = stats.get("demand", {})
    comp = stats.get("compensation", {})
    skills = stats.get("skills", {})
    if demand:
        lines += ["", "## Market data", "### Demand"]
        lines.append(f"- Relevant postings analysed: {demand.get('relevant_postings')}")
        if demand.get("total_matches_reported"):
            lines.append(f"- Total matches reported by the jobs API (main query): {demand['total_matches_reported']}")
        lines.append(f"- Posted in last 7 / 14 days: {demand.get('posted_last_7_days')} / {demand.get('posted_last_14_days')}")
        if demand.get("top_employers"):
            lines.append("- Top employers: " + ", ".join(f"{e['company']} ({e['postings']})" for e in demand["top_employers"][:6]))
    if comp:
        lines += ["", "### Compensation (annual, " + comp.get("currency", "") + ")"]
        if comp.get("median"):
            lines.append(f"- Median {comp['median']:,}; middle 50% {comp['p25']:,} – {comp['p75']:,}; "
                         f"range {comp['min']:,} – {comp['max']:,}")
        lines.append(f"- Postings disclosing salary: {comp.get('postings_with_disclosed_salary')} "
                     f"({comp.get('disclosure_share', 0):.0%})")
    if skills.get("top_skills"):
        lines += ["", "### Top skills (counted once per posting)", "| Skill | Postings | Share |", "|---|---|---|"]
        for s in skills["top_skills"][:12]:
            lines.append(f"| {s['skill']} | {s['postings']} | {s['share']:.0%} |")

    lines += ["", "## Run notes"]
    if notes["questions_asked"]:
        lines.append("**Clarifying questions**")
        for qa in notes["questions_asked"]:
            lines.append(f"- Q: {qa['question']}  \n  A: {qa['answer']}")
    else:
        lines.append("- No clarifying questions were needed.")
    lines.append(f"- Postings fetched (deduplicated): {notes['postings_fetched']}; analysed: {notes['postings_analysed']}")
    lines.append(f"- Search broadened {notes['broaden_retries']} time(s)")
    if notes["searches"]:
        lines.append("- Searches run: " + "; ".join(notes["searches"][:12]))
    if notes["assumptions"]:
        lines.append("**Assumptions**")
        lines += [f"- {a}" for a in notes["assumptions"]]
    if notes["warnings"]:
        lines.append("**Warnings**")
        lines += [f"- ⚠️ {w}" for w in notes["warnings"]]
    lines += ["", "_Confidence: High = 30+ postings with consistent evidence; Medium = 10–29 postings or mixed "
              "evidence; Low = fewer than 10 postings (directional only)._"]
    return "\n".join(lines) + "\n"
