import { useState } from "react";
import { accessCode } from "../api.js";

const EXAMPLES = [
  ["Data Analyst", "Bangalore"],
  ["Engineer", "Texas"],
  ["Registered Nurse", "London"],
];

export default function RequestForm({ onStart, disabled, needsCode }) {
  const [code, setCode] = useState(accessCode.get());
  const [role, setRole] = useState("");
  const [location, setLocation] = useState("");
  const [more, setMore] = useState(false);
  const [seniority, setSeniority] = useState("");
  const [workMode, setWorkMode] = useState("");
  const [currency, setCurrency] = useState("");
  const [notes, setNotes] = useState("");
  const [reviewPlan, setReviewPlan] = useState(false);
  const [busy, setBusy] = useState(false);

  async function submit(e) {
    e.preventDefault();
    if (!role.trim()) return;
    if (needsCode) accessCode.set(code.trim());
    setBusy(true);
    await onStart(
      {
        role: role.trim(),
        location: location.trim(),
        seniority: seniority || null,
        work_mode: workMode || null,
        currency: currency.trim() || null,
        notes: notes.trim() || null,
      },
      reviewPlan
    );
    setBusy(false);
  }

  return (
    <form className="ask" onSubmit={submit}>
      <h1 className="ask-title">Who are you hiring, and where?</h1>
      <p className="ask-sub">
        The agent reads live job postings and tells you how competitive the role is, what it pays and which
        skills to lead with. If the request is vague, it asks first.
      </p>

      <div className="sentence">
        <label className="slot">
          <span className="sr-only">Role</span>
          <input
            value={role}
            onChange={(e) => setRole(e.target.value)}
            placeholder="Data Analyst"
            autoFocus
            required
          />
        </label>
        <span className="sentence-join">in</span>
        <label className="slot">
          <span className="sr-only">Location</span>
          <input value={location} onChange={(e) => setLocation(e.target.value)} placeholder="Bangalore" />
        </label>
      </div>

      <div className="examples">
        <span>Try</span>
        {EXAMPLES.map(([r, l]) => (
          <button
            type="button"
            key={r + l}
            onClick={() => {
              setRole(r);
              setLocation(l);
            }}
          >
            {r}, {l}
          </button>
        ))}
      </div>

      <button type="button" className="more-toggle" aria-expanded={more} onClick={() => setMore(!more)}>
        {more ? "Hide details" : "Add seniority, work mode or currency"}
      </button>

      {more && (
        <div className="more">
          <label>
            Seniority
            <select value={seniority} onChange={(e) => setSeniority(e.target.value)}>
              <option value="">Any</option>
              <option>junior</option>
              <option>mid</option>
              <option>senior</option>
              <option>lead</option>
            </select>
          </label>
          <label>
            Work mode
            <select value={workMode} onChange={(e) => setWorkMode(e.target.value)}>
              <option value="">Any</option>
              <option>remote</option>
              <option>hybrid</option>
              <option>on-site</option>
            </select>
          </label>
          <label>
            Currency
            <input value={currency} onChange={(e) => setCurrency(e.target.value)} placeholder="INR" />
          </label>
          <label className="wide">
            Anything else
            <input value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="e.g. fintech experience preferred" />
          </label>
          <label className="check wide">
            <input type="checkbox" checked={reviewPlan} onChange={(e) => setReviewPlan(e.target.checked)} />
            Let me check the search plan before it searches
          </label>
        </div>
      )}

      {needsCode && (
        <label className="code">
          Access code
          <input type="password" value={code} onChange={(e) => setCode(e.target.value)} placeholder="Ask Anuj for the code" />
          <span>Live searches use paid APIs, so they need a code. Saved briefs are open to everyone.</span>
        </label>
      )}

      <button className="primary" type="submit" disabled={busy || disabled || !role.trim() || (needsCode && !code.trim())}>
        {busy ? "Starting..." : "Scout the market"}
      </button>
      <p className="hint">A run takes about two minutes.</p>
    </form>
  );
}
