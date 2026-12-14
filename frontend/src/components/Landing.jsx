import { useEffect, useState } from "react";
import { api } from "../api.js";
import { slug } from "../App.jsx";

const OUTLOOKS = ["Favourable", "Competitive", "Hard to fill"];
const fmt = (n) => (typeof n === "number" ? n.toLocaleString("en-US") : n);

// Shown until the real saved brief loads (and if no saved brief exists).
const FALLBACK = {
  role: "Software Engineer",
  location: "Austin, TX",
  hiring_outlook: { rating: "Competitive" },
  market_stats: {
    demand: { relevant_postings: 61, distinct_employers: 55, posted_last_7_days: 37 },
    compensation: { currency: "USD", median: 149000, p25: 130000, p75: 182000, min: 63000, max: 306000 },
    skills: { top_skills: [{ skill: "Python", share: 0.25 }, { skill: "REST APIs", share: 0.19 }, { skill: "Java", share: 0.17 }] },
  },
};

function PreviewBrief({ brief }) {
  const s = brief.market_stats;
  const c = s.compensation || {};
  const span = (c.max - c.min) || 1;
  const at = (v) => `${((v - c.min) / span) * 100}%`;
  return (
    <figure className="preview" aria-label="Example of a finished brief">
      <div className="preview-top">
        <p className="preview-role">{brief.role}</p>
        <p className="preview-loc">{brief.location}</p>
      </div>
      <div className="preview-scale">
        {OUTLOOKS.map((o) => (
          <span key={o} className={`pseg ${slug(o)} ${o === brief.hiring_outlook.rating ? "on" : ""}`}>{o}</span>
        ))}
      </div>
      {c.median ? (
        <div className="preview-pay">
          <p>
            <span className="pp-num">{c.currency} {fmt(c.median)}</span>
            <span className="pp-lab">typical yearly pay</span>
          </p>
          <div className="pp-band">
            <span className="pp-iqr" style={{ left: at(c.p25), width: `calc(${at(c.p75)} - ${at(c.p25)})` }} />
          </div>
        </div>
      ) : null}
      <ul className="preview-skills">
        {(s.skills?.top_skills || []).slice(0, 3).map((k) => (
          <li key={k.skill}>
            <span>{k.skill}</span>
            <span className="ps-bar"><span style={{ width: `${Math.min(100, Math.round(k.share * 300))}%` }} /></span>
          </li>
        ))}
      </ul>
      <figcaption>
        From {s.demand.relevant_postings} live postings by {s.demand.distinct_employers} employers
      </figcaption>
    </figure>
  );
}

// Scroll to a section without touching the URL hash (the hash is used for page routing).
function jump(id) {
  return (e) => {
    e.preventDefault();
    document.getElementById(id)?.scrollIntoView({ behavior: "smooth" });
  };
}

export default function Landing({ onStart, onOpenSample, demo }) {
  const [samples, setSamples] = useState([]);
  const [hero, setHero] = useState(FALLBACK);

  useEffect(() => {
    api.samples().then((list) => {
      setSamples(list);
      const pick = list.find((s) => s.outlook === "Competitive") || list[0];
      if (pick) api.sample(pick.name).then((d) => setHero(d.brief)).catch(() => {});
    }).catch(() => {});
  }, []);

  return (
    <div className="landing">
      <header className="lnav">
        <a className="lbrand" href="#/">
          <svg viewBox="0 0 32 32" aria-hidden="true">
            <rect x="5" y="17" width="5" height="10" rx="1.5" />
            <rect x="13.5" y="11" width="5" height="16" rx="1.5" />
            <rect x="22" y="5" width="5" height="22" rx="1.5" className="tall" />
          </svg>
          Talent Market Scout
        </a>
        <nav>
          <a href="#how" onClick={jump("how")}>How it works</a>
          <a href="#brief" onClick={jump("brief")}>What you get</a>
          <a href="#samples" onClick={jump("samples")}>Sample briefs</a>
          <button className="lcta small" onClick={onStart}>Try it</button>
        </nav>
      </header>

      <section className="hero">
        <div className="hero-copy">
          <h1>Know the hiring market before the client call.</h1>
          <p>
            Type a role and a city. Talent Market Scout reads today's job postings and hands you a short brief: how hard
            the hire will be, what it pays, and which skills the job ad should lead with.
          </p>
          <div className="hero-actions">
            <button className="lcta" onClick={onStart}>Create a brief</button>
            <a className="lghost" href="#samples" onClick={jump("samples")}>See a real example</a>
          </div>
          <p className="hero-note">
            {demo
              ? "This online demo shows real briefs made earlier. Run it locally with your own keys to search any role."
              : "Takes about two minutes instead of a few hours."}
          </p>
        </div>
        <PreviewBrief brief={hero} />
      </section>

      <section className="questions">
        <p className="q-intro">Every hiring campaign starts with the same three questions from the client.</p>
        <div className="q-grid">
          <div><h2>How hard is this hire?</h2><p>Favourable, Competitive or Hard to fill, with the reason in one line.</p></div>
          <div><h2>What should we pay?</h2><p>The typical salary and the range most employers offer, from postings that show pay.</p></div>
          <div><h2>What should the ad say?</h2><p>The job title employers use and the skills they ask for most.</p></div>
        </div>
      </section>

      <section className="how" id="how">
        <h2>How it works</h2>
        <ol className="steps">
          <li>
            <h3>You ask</h3>
            <p>"Data Analyst in Bangalore." Add seniority, remote or currency if you like.</p>
          </li>
          <li className="step-ask">
            <h3>It checks with you</h3>
            <p>If the request is vague, like "Engineer in Texas", it asks one or two quick questions before searching.</p>
          </li>
          <li>
            <h3>It reads the postings</h3>
            <p>It searches live job sites, removes duplicates, and widens the search on its own if there are too few.</p>
          </li>
          <li>
            <h3>You get the brief</h3>
            <p>A one-page summary you can hand to the client, plus the numbers behind it.</p>
          </li>
        </ol>
      </section>

      <section className="trust" id="brief">
        <div className="trust-copy">
          <h2>Every number comes from real postings.</h2>
          <p>
            The AI reads the job ads and writes the summary, but the counts, salaries and percentages are calculated
            directly from the postings it found. Each finding says how many postings back it up and how much to trust it.
          </p>
        </div>
        <ul className="trust-list">
          <li><span className="conf high">High confidence</span> 30 or more postings agree. Safe to share.</li>
          <li><span className="conf medium">Medium confidence</span> Some evidence. Share with a caveat.</li>
          <li><span className="conf low">Low confidence</span> Only a few postings. A hint, not a fact.</li>
        </ul>
        <p className="trust-foot">
          When the data is thin, the brief says so. If no employer shows pay, you'll see that, not a made-up number.
        </p>
      </section>

      <section className="samples" id="samples">
        <h2>Two real briefs</h2>
        <p className="samples-sub">Both made from live job postings. Open one to see the full brief.</p>
        <div className="sample-row">
          {samples.map((s) => (
            <button key={s.name} className="sample" onClick={() => onOpenSample(s.name)}>
              <span className={`sample-tag ${slug(s.outlook)}`}>{s.outlook}</span>
              <span className="sample-role">{s.role}</span>
              <span className="sample-loc">{s.location}</span>
              <span className="sample-open">Open brief</span>
            </button>
          ))}
          {samples.length === 0 && <p className="samples-sub">Saved briefs will show up here.</p>}
        </div>
      </section>

      <section className="closing">
        <h2>Try it on the next role your client asks about.</h2>
        <button className="lcta" onClick={onStart}>Create a brief</button>
      </section>

      <footer className="lfoot">
        <p>Built by Anuj Shrivastava for the Joveo AI Enablement assessment.</p>
        <a href="https://github.com/AnujShrivastava01/Jovio_Assignment">Source code on GitHub</a>
      </footer>
    </div>
  );
}
