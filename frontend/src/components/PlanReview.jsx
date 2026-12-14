import { useState } from "react";

export default function PlanReview({ plan, onApprove }) {
  const [titles, setTitles] = useState(plan.title_variants.join(", "));
  const [location, setLocation] = useState(plan.location);
  const [country, setCountry] = useState(plan.country_code);
  const [days, setDays] = useState(plan.max_days_old);
  const [sending, setSending] = useState(false);

  async function submit(e) {
    e.preventDefault();
    setSending(true);
    await onApprove({
      title_variants: titles.split(",").map((t) => t.trim()).filter(Boolean),
      location,
      country_code: country,
      max_days_old: Number(days),
    });
  }

  return (
    <form className="plan" onSubmit={submit}>
      <h1 className="run-title">Check the search plan</h1>
      <p className="run-sub">{plan.rationale}</p>
      <label>
        Job titles to search (comma separated)
        <input value={titles} onChange={(e) => setTitles(e.target.value)} />
      </label>
      <div className="plan-row">
        <label>
          Location (blank searches the whole country)
          <input value={location} onChange={(e) => setLocation(e.target.value)} />
        </label>
        <label>
          Country code
          <input value={country} onChange={(e) => setCountry(e.target.value)} maxLength={2} />
        </label>
        <label>
          Posted in the last (days)
          <input type="number" min="1" max="90" value={days} onChange={(e) => setDays(e.target.value)} />
        </label>
      </div>
      <button className="primary" type="submit" disabled={sending}>
        {sending ? "Searching..." : "Approve and search"}
      </button>
    </form>
  );
}
