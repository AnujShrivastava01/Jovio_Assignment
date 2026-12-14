// Small wrapper around the Python API (src/scout/server.py).
// The access code (only needed on a public deployment) is kept for this browser tab.
export const accessCode = {
  get: () => sessionStorage.getItem("scout-access-code") || "",
  set: (v) => sessionStorage.setItem("scout-access-code", v),
};

async function call(path, options = {}) {
  const res = await fetch(`/api${path}`, {
    ...options,
    headers: { "Content-Type": "application/json", "X-Access-Code": accessCode.get() },
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(body.detail || `Request failed (HTTP ${res.status})`);
  return body;
}

export const api = {
  health: () => call("/health"),
  samples: () => call("/samples"),
  sample: (name) => call(`/samples/${encodeURIComponent(name)}`),
  start: (request, reviewPlan) =>
    call("/runs", { method: "POST", body: JSON.stringify({ request, review_plan: reviewPlan }) }),
  run: (id) => call(`/runs/${id}`),
  resume: (id, value) => call(`/runs/${id}/resume`, { method: "POST", body: JSON.stringify({ value }) }),
  save: (id, name) => call(`/runs/${id}/save?name=${encodeURIComponent(name)}`, { method: "POST" }),
};
