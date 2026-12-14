// Small wrapper around the Python API (src/scout/server.py).
//
// The static build (npm run build:static, used for Vercel) has no server. It
// reads the saved briefs from /demo/*.json instead and turns live searches off.
const STATIC = import.meta.env.VITE_STATIC_DEMO === "true";

async function call(path, options = {}) {
  const res = await fetch(`/api${path}`, {
    ...options,
    headers: { "Content-Type": "application/json" },
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(body.detail || `Request failed (HTTP ${res.status})`);
  return body;
}

async function file(path) {
  const res = await fetch(path);
  if (!res.ok) throw new Error("This saved brief couldn't be loaded.");
  return res.json();
}

const offline = () =>
  Promise.reject(new Error("This online demo only shows saved briefs. Run the project locally to search."));

const staticApi = {
  health: async () => ({ demo_mode: true, static: true, missing_keys: [] }),
  samples: () => file("/demo/samples.json"),
  sample: (name) => file(`/demo/samples/${encodeURIComponent(name)}.json`),
  start: offline,
  run: offline,
  resume: offline,
  save: offline,
};

const serverApi = {
  health: () => call("/health"),
  samples: () => call("/samples"),
  sample: (name) => call(`/samples/${encodeURIComponent(name)}`),
  start: (request, reviewPlan) =>
    call("/runs", { method: "POST", body: JSON.stringify({ request, review_plan: reviewPlan }) }),
  run: (id) => call(`/runs/${id}`),
  resume: (id, value) => call(`/runs/${id}/resume`, { method: "POST", body: JSON.stringify({ value }) }),
  save: (id, name) => call(`/runs/${id}/save?name=${encodeURIComponent(name)}`, { method: "POST" }),
};

export const api = STATIC ? staticApi : serverApi;
