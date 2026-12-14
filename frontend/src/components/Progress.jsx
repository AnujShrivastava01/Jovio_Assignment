export function StepTrail({ steps, live }) {
  return (
    <ol className="trail">
      {steps.map((s, i) => {
        const current = live && i === steps.length - 1;
        return (
          <li key={i} className={current ? "current" : "done"}>
            <span className="trail-mark" aria-hidden="true" />
            <span className="trail-label">
              {s.label}
              {s.count > 1 && <span className="trail-count"> ×{s.count}</span>}
            </span>
            {s.detail && <span className="trail-detail">{s.detail}</span>}
          </li>
        );
      })}
    </ol>
  );
}

export default function Progress({ request, steps }) {
  return (
    <section className="progress" aria-live="polite">
      <h1 className="run-title">
        {request.role}
        {request.location && <span> in {request.location}</span>}
      </h1>
      <p className="run-sub">The agent is working. Each line below is a step in its graph.</p>
      <StepTrail steps={steps.length ? steps : [{ label: "Starting", count: 1 }]} live />
    </section>
  );
}
