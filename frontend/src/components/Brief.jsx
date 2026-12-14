import { useState } from "react";
import { slug } from "../App.jsx";

const OUTLOOKS = ["Favourable", "Competitive", "Hard to fill"];
const fmt = (n) => (typeof n === "number" ? n.toLocaleString("en-US") : n);
const pct = (x) => `${Math.round((x || 0) * 100)}%`;

function OutlookScale({ rating, reason }) {
  return (
    <section className="outlook" aria-label={`Hiring outlook: ${rating}`}>
      <h2>Why it is {rating.toLowerCase()}</h2>
      <div className="scale" role="img" aria-label={`Outlook is ${rating}, on a scale of Favourable, Competitive, Hard to fill`}>
        {OUTLOOKS.map((o) => (
          <div key={o} className={`seg ${slug(o)} ${o === rating ? "on" : ""}`}>
            <span>{o}</span>
          </div>
        ))}
      </div>
      <p className="outlook-reason">{reason}</p>
    </section>
  );
}

function PayBand({ comp, n }) {
  if (!comp?.median) {
    return (
      <div className="pay-empty">
        <p className="pay-none">
          {comp?.postings_with_disclosed_salary ?? 0} of {n} postings disclose pay
        </p>
        <p>
          Not enough salary data for a band. Employers here rarely publish pay, so a clear range in your ad would
          stand out.
        </p>
      </div>
    );
  }
  const lo = comp.min, hi = comp.max, span = hi - lo || 1;
  const at = (v) => `${((v - lo) / span) * 100}%`;
  return (
    <div className="pay">
      <p className="pay-median">
        <span className="pay-cur">{comp.currency}</span> {fmt(comp.median)}
        <span className="pay-unit">median yearly pay</span>
      </p>
      <div className="band" aria-hidden="true">
        <div className="band-iqr" style={{ left: at(comp.p25), width: `calc(${at(comp.p75)} - ${at(comp.p25)})` }} />
        <div className="band-median" style={{ left: at(comp.median) }} />
      </div>
      <div className="band-labels">
        <span>{fmt(comp.min)}</span>
        <span>{fmt(comp.max)}</span>
      </div>
      <p className="band-mid">
        Middle half of salaries: {comp.currency} {fmt(comp.p25)} to {fmt(comp.p75)}
      </p>
      <p className="muted">
        From {comp.postings_with_disclosed_salary} of {n} postings that state pay ({pct(comp.disclosure_share)}).
        Yearly, {comp.currency}.
      </p>
    </div>
  );
}

function SkillBars({ skills }) {
  const top = (skills?.top_skills || []).slice(0, 10);
  if (!top.length) return <p className="muted">No skills were listed in these postings.</p>;
  const max = top[0].share || 1;
  return (
    <ul className="skills">
      {top.map((s) => (
        <li key={s.skill}>
          <span className="skill-name">{s.skill}</span>
          <span className="skill-bar">
            <span style={{ width: `${(s.share / max) * 100}%` }} />
          </span>
          <span className="skill-val">{pct(s.share)}</span>
        </li>
      ))}
      <li className="skills-note">Share of the {skills.postings_with_skills} postings that list skills</li>
    </ul>
  );
}

function RunNotes({ notes, transcript }) {
  const plan = notes.search_plan;
  return (
    <details className="notes">
      <summary>How this brief was made</summary>
      <div className="notes-body">
        <div>
          <h3>Questions the agent asked</h3>
          {notes.questions_asked.length ? (
            <dl className="qa-log">
              {notes.questions_asked.map((qa, i) => (
                <div key={i}>
                  <dt>{qa.question}</dt>
                  <dd>{qa.answer}</dd>
                </div>
              ))}
            </dl>
          ) : (
            <p className="muted">None. The request was clear, so it went straight to searching.</p>
          )}
        </div>
        <div>
          <h3>Search</h3>
          <p>
            {notes.postings_fetched} postings fetched after removing duplicates, {notes.postings_analysed} analysed.
            Broadened {notes.broaden_retries} {notes.broaden_retries === 1 ? "time" : "times"}.
            {plan && <> Window: last {plan.max_days_old} days.</>}
          </p>
          <ul className="plain">
            {notes.searches.map((s, i) => (
              <li key={i}>{s}</li>
            ))}
          </ul>
        </div>
        {notes.assumptions.length > 0 && (
          <div>
            <h3>Assumptions</h3>
            <ul className="plain">
              {notes.assumptions.map((a, i) => (
                <li key={i}>{a}</li>
              ))}
            </ul>
          </div>
        )}
        {notes.warnings.length > 0 && (
          <div>
            <h3>Warnings</h3>
            <ul className="plain warn-list">
              {notes.warnings.map((w, i) => (
                <li key={i}>{w}</li>
              ))}
            </ul>
          </div>
        )}
        {transcript?.length > 0 && <p className="muted">Data: {notes.data_source}</p>}
      </div>
    </details>
  );
}

function download(name, text, type) {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const a = Object.assign(document.createElement("a"), { href: url, download: name });
  a.click();
  URL.revokeObjectURL(url);
}

function Glance({ brief, comp }) {
  const rec = brief.recommendations;
  const rating = brief.hiring_outlook.rating;
  return (
    <section className="glance" aria-label="At a glance">
      <div className="glance-item">
        <h2>How hard is this hire?</h2>
        <p className={`glance-answer tone-${slug(rating)}`}>{rating}</p>
        <p className="glance-why">{OUTLOOK_MEANING[rating]}</p>
      </div>
      <div className="glance-item">
        <h2>What should we pay?</h2>
        {rec.salary_band ? (
          <>
            <p className="glance-answer">
              {rec.salary_band.currency} {short(rec.salary_band.low)} to {short(rec.salary_band.high)}
            </p>
            <p className="glance-why">A year. The middle half of salaries that employers posted.</p>
          </>
        ) : (
          <>
            <p className="glance-answer quiet">Not shown by employers</p>
            <p className="glance-why">
              {comp?.postings_with_disclosed_salary ?? 0} postings list pay, too few for a fair range.
            </p>
          </>
        )}
      </div>
      <div className="glance-item">
        <h2>What should the ad lead with?</h2>
        <p className="glance-answer small">{rec.job_title}</p>
        <p className="chips">
          {rec.top_skills.slice(0, 4).map((s) => (
            <span key={s}>{s}</span>
          ))}
        </p>
      </div>
    </section>
  );
}

const OUTLOOK_MEANING = {
  Favourable: "Plenty of people for the jobs on offer. Standard pay should work.",
  Competitive: "Many employers want the same people. Pay and a strong ad matter.",
  "Hard to fill": "Few people, lots of demand. Expect a long search or higher pay.",
};

function short(n) {
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1).replace(/\.0$/, "")}M`;
  if (n >= 10_000) return `${Math.round(n / 1000)}k`;
  return fmt(n);
}

export default function Brief({ brief, markdown, transcript, onSave, saved }) {
  const [saveName, setSaveName] = useState("");
  const [savedAs, setSavedAs] = useState(null);
  const stats = brief.market_stats || {};
  const demand = stats.demand || {};
  const comp = stats.compensation || {};
  const n = demand.relevant_postings || 0;

  return (
    <article className="brief">
      <header className="brief-head">
        <h1>
          {brief.role}
          <span className="brief-where"> in {brief.location}</span>
        </h1>
        <p className="muted">
          Based on {n} live job postings from {demand.distinct_employers ?? "several"} employers.
          Generated {brief.generated_at}.
        </p>
      </header>

      <Glance brief={brief} comp={comp} />

      <section>
        <h2>The market in short</h2>
        <p className="summary">{brief.summary}</p>
      </section>

      <OutlookScale rating={brief.hiring_outlook.rating} reason={brief.hiring_outlook.reason} />

      <div className="grid">
        <section>
          <h2>Pay</h2>
          <PayBand comp={comp} n={n} />
        </section>
        <section>
          <h2>Skills employers ask for</h2>
          <SkillBars skills={stats.skills} />
        </section>
      </div>

      {demand.top_employers?.length > 0 && (
        <section className="employers">
          <h2>Who is hiring</h2>
          <p>
            {demand.top_employers.slice(0, 8).map((e, i) => (
              <span key={e.company}>
                {i > 0 && ", "}
                {e.company} <span className="muted">({e.postings})</span>
              </span>
            ))}
          </p>
          <p className="muted">
            {demand.posted_last_7_days} of {n} postings went up in the last week. The top five employers account
            for {pct(demand.top5_employer_share)} of postings.
          </p>
        </section>
      )}

      <section>
        <div className="insights-head">
          <h2>What the postings show</h2>
          <p className="legend">
            <span className="conf high">High</span> 30+ postings agree
            <span className="conf medium">Medium</span> some evidence
            <span className="conf low">Low</span> only a few postings
          </p>
        </div>
        <ul className="insights">
          {brief.insights.map((ins, i) => (
            <li key={i}>
              <p>{ins.statement}</p>
              <span className={`conf ${ins.confidence.toLowerCase()}`} title={confTitle(ins.confidence)}>
                {ins.confidence}
              </span>
              <span className="conf-n">{ins.posting_count} postings</span>
            </li>
          ))}
        </ul>
      </section>

      <RunNotes notes={brief.run_notes} transcript={transcript} />

      <footer className="brief-actions">
        <button onClick={() => download("brief.json", JSON.stringify(brief, null, 2), "application/json")}>
          Download JSON
        </button>
        <button onClick={() => download("brief.md", markdown || "", "text/markdown")}>Download Markdown</button>
        {!saved && onSave && !savedAs && (
          <form
            className="save"
            onSubmit={async (e) => {
              e.preventDefault();
              const name = saveName.trim() || `${brief.role}-${brief.location}`.toLowerCase().replace(/\W+/g, "_");
              await onSave(name);
              setSavedAs(name);
            }}
          >
            <input value={saveName} onChange={(e) => setSaveName(e.target.value)} placeholder="Name for this brief" />
            <button type="submit">Save brief</button>
          </form>
        )}
        {savedAs && <span className="muted">Saved. It's now under Saved briefs.</span>}
      </footer>
    </article>
  );
}

function confTitle(c) {
  return {
    High: "30 or more postings with consistent evidence",
    Medium: "10 to 29 postings, or mixed evidence",
    Low: "Fewer than 10 postings; directional only",
  }[c];
}
