import { useCallback, useEffect, useState } from "react";
import { api } from "./api.js";
import RequestForm from "./components/RequestForm.jsx";
import Progress from "./components/Progress.jsx";
import Clarify from "./components/Clarify.jsx";
import PlanReview from "./components/PlanReview.jsx";
import Brief from "./components/Brief.jsx";
import Landing from "./components/Landing.jsx";
import RunLocally from "./components/RunLocally.jsx";

// Simple hash routes: #/ is the landing page, #/app is the tool, #/app/sample/<name> opens a saved brief.
const readRoute = () => (window.location.hash || "#/").slice(1);

export default function App() {
  const [route, setRoute] = useState(readRoute());
  useEffect(() => {
    const on = () => { setRoute(readRoute()); window.scrollTo(0, 0); };
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  const [health, setHealth] = useState(null);
  const [samples, setSamples] = useState([]);
  const [view, setView] = useState({ kind: "new" }); // new | run | sample
  const [run, setRun] = useState(null);
  const [error, setError] = useState(null);

  const loadSamples = useCallback(() => api.samples().then(setSamples).catch(() => {}), []);

  useEffect(() => {
    api.health().then(setHealth).catch(() => setHealth({ offline: true }));
    loadSamples();
  }, [loadSamples]);

  // Poll the run while the agent is working.
  useEffect(() => {
    if (view.kind !== "run" || !run || run.status !== "running") return;
    const t = setInterval(() => {
      api.run(run.id).then(setRun).catch((e) => setError(e.message));
    }, 1200);
    return () => clearInterval(t);
  }, [view.kind, run]);

  async function start(request, reviewPlan) {
    setError(null);
    try {
      const { id } = await api.start(request, reviewPlan);
      setRun({ id, status: "running", steps: [], request });
      setView({ kind: "run", request });
    } catch (e) {
      setError(e.message);
    }
  }

  async function resume(value) {
    setError(null);
    try {
      await api.resume(run.id, value);
      setRun({ ...run, status: "running", interrupt: null });
    } catch (e) {
      setError(e.message);
    }
  }

  async function openSample(name) {
    setError(null);
    try {
      const s = await api.sample(name);
      setView({ kind: "sample", name, data: s });
    } catch (e) {
      setError(e.message);
    }
  }

  // Open a saved brief straight from the URL (e.g. links on the landing page).
  useEffect(() => {
    const m = route.match(/^\/app\/sample\/(.+)$/);
    if (m && !(view.kind === "sample" && view.name === decodeURIComponent(m[1]))) openSample(decodeURIComponent(m[1]));
    // Plain #/app (e.g. after pressing Back) means the new-brief page, unless a run is in progress.
    if (route === "/app" && view.kind === "sample") setView({ kind: "new" });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [route]);

  const missing = health?.missing_keys?.length ? health.missing_keys : null;

  if (!route.startsWith("/app")) {
    return (
      <Landing
        demo={!!health?.demo_mode}
        onStart={() => { window.location.hash = "#/app"; setView({ kind: "new" }); }}
        onOpenSample={(name) => { window.location.hash = `#/app/sample/${encodeURIComponent(name)}`; }}
      />
    );
  }

  return (
    <div className="shell">
      <aside className="rail">
        <a className="brand" href="#/" title="Back to the home page">
          <svg viewBox="0 0 32 32" aria-hidden="true">
            <rect x="5" y="17" width="5" height="10" rx="1.5" />
            <rect x="13.5" y="11" width="5" height="16" rx="1.5" />
            <rect x="22" y="5" width="5" height="22" rx="1.5" className="tall" />
          </svg>
          <span>Talent Market Scout</span>
        </a>

        <button className="new-brief" onClick={() => { window.location.hash = "#/app"; setView({ kind: "new" }); setRun(null); }}>
          New brief
        </button>

        <nav aria-label="Saved briefs">
          <h2>Saved briefs</h2>
          {samples.length === 0 && <p className="rail-empty">Briefs you save appear here.</p>}
          <ul>
            {samples.map((s) => (
              <li key={s.name}>
                <button
                  className={view.kind === "sample" && view.name === s.name ? "active" : ""}
                  onClick={() => { window.location.hash = `#/app/sample/${encodeURIComponent(s.name)}`; }}
                >
                  <span className="rail-role">{s.role}</span>
                  <span className="rail-loc">{s.location}</span>
                  <span className={`dot ${slug(s.outlook)}`} title={s.outlook} />
                </button>
              </li>
            ))}
          </ul>
        </nav>

        <footer className="rail-foot">
          {health?.offline && <p className="warn">Can't reach the API. Start it with python -m scout.server</p>}
          {health?.demo_mode && <p>Online demo: saved briefs only. Run it locally to search your own roles.</p>}
          {!health?.demo_mode && missing && <p className="warn">Missing in .env: {missing.join(", ")}</p>}
          {health && !health.offline && !health.demo_mode && (
            <p>
              Model {health.model}
              <br />
              Jobs data from {health.jobs_provider === "adzuna" ? "Adzuna" : "JSearch"}
            </p>
          )}
        </footer>
      </aside>

      <main className="main">
        {error && (
          <div className="error" role="alert">
            {error}
          </div>
        )}

        {view.kind === "new" && (
          health?.demo_mode || missing ? (
            <RunLocally
              demo={!!health?.demo_mode}
              missing={missing || []}
              samples={samples}
              onOpenSample={(name) => { window.location.hash = `#/app/sample/${encodeURIComponent(name)}`; }}
            />
          ) : (
            <RequestForm onStart={start} disabled={!health || health.offline} />
          )
        )}

        {view.kind === "run" && run && (
          <>
            {run.status === "running" && <Progress request={view.request} steps={run.steps} />}
            {run.status === "paused" && run.interrupt?.type === "clarify" && (
              <Clarify request={view.request} interrupt={run.interrupt} steps={run.steps} onAnswer={resume} />
            )}
            {run.status === "paused" && run.interrupt?.type === "review_plan" && (
              <PlanReview plan={run.interrupt.plan} onApprove={resume} />
            )}
            {run.status === "error" && (
              <div className="error" role="alert">
                The run stopped: {run.error}
              </div>
            )}
            {run.status === "done" && run.brief && (
              <Brief
                brief={run.brief}
                markdown={run.markdown}
                transcript={run.transcript}
                onSave={async (name) => {
                  await api.save(run.id, name);
                  loadSamples();
                }}
              />
            )}
          </>
        )}

        {view.kind === "sample" && (
          <Brief brief={view.data.brief} markdown={view.data.markdown} transcript={view.data.transcript} saved />
        )}
      </main>
    </div>
  );
}

export function slug(outlook) {
  return (outlook || "").toLowerCase().replace(/\s+/g, "-");
}
