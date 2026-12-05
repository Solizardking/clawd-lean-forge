export type Stage = { verdict: string; detail?: string };
export type Report = { name?: string; overall: string; target?: string; stages?: Record<string, Stage> };

async function j<T>(r: Response): Promise<T> {
  if (!r.ok) throw new Error(`${r.status} ${await r.text()}`);
  return r.json() as Promise<T>;
}

export const api = {
  health: () => fetch("/api/health").then((r) => j<{ openrouter_key_present: boolean; openrouter_model: string }>(r)),
  runs: () => fetch("/api/runs").then((r) => j<{ runs: { name: string; overall: string; target: string }[] }>(r)),
  report: (name: string) => fetch(`/api/runs/${name}`).then((r) => j<Report>(r)),
  flagship: () => fetch("/api/flagship").then((r) => (r.ok ? r.text() : Promise.reject(new Error(String(r.status))))),
  generate: (body: Record<string, unknown>) =>
    fetch("/api/generate", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) })
      .then((r) => j<{ name: string }>(r)),
  run: (name: string) =>
    fetch("/api/run", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ name }) })
      .then((r) => j<{ job: string }>(r)),
  job: (id: string) => fetch(`/api/jobs/${id}`).then((r) => j<{ status: string; overall?: string; log: string[]; error?: string }>(r)),
};
