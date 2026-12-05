import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { getActiveNetworkData, signMessage } from "@dynamic-labs-sdk/client";
import { isSolanaWalletAccount, signAndSendTransaction } from "@dynamic-labs-sdk/solana";
import { useGetWalletAccounts, useUser } from "@dynamic-labs-sdk/react-hooks";

import { api, type Report } from "./api";
import { Login, SessionBar } from "./auth";
import { assertNotMainnet, buildReceiptTx, sha256Hex } from "./devnet";

const VERDICT_CLASS: Record<string, string> = { PROVED: "ok", PASSED: "ok", SORRY: "warn", NOT_PROVEN: "warn", FAILED: "bad", SKIPPED: "muted" };

function Verdict({ v }: { v: string }) {
  return <span className={`pill ${VERDICT_CLASS[v] ?? "warn"}`}>{v}</span>;
}

function ReportView({ name }: { name: string }) {
  const { data, error } = useQuery({ queryKey: ["report", name], queryFn: () => api.report(name) });
  if (error) return <div className="err">{String(error)}</div>;
  if (!data) return <p className="muted">loading…</p>;
  return (
    <div>
      <h3>{name}: <span className="overall">{data.overall}</span></h3>
      <table>
        <thead><tr><th>stage</th><th>verdict</th><th>detail</th></tr></thead>
        <tbody>
          {Object.entries(data.stages ?? {}).map(([k, s]) => (
            <tr key={k}><td>{k}</td><td><Verdict v={s.verdict} /></td><td className="small">{s.detail}</td></tr>
          ))}
        </tbody>
      </table>
      <p className="muted small">Tests are evidence, not proof. PROVED = Lean kernel checked, axioms only propext / Classical.choice / Quot.sound.</p>
      <Receipt name={name} report={data} />
    </div>
  );
}

/** Sign a proof receipt in the user's own wallet. The server never holds keys. Devnet only. */
function Receipt({ name, report }: { name: string; report: Report }) {
  const { data: user } = useUser();
  const { data: accounts = [] } = useGetWalletAccounts();
  const [out, setOut] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  if (!user && accounts.length === 0) return <p className="muted">Sign in to sign a proof receipt.</p>;
  const memoFor = async () => `clawd-lean-forge:${name}:${report.overall}:${(await sha256Hex(JSON.stringify(report))).slice(0, 32)}`;

  const signOffchain = async () => {
    setErr(null);
    try {
      const walletAccount = accounts[0];
      const { signature } = await signMessage({ walletAccount, message: await memoFor() });
      setOut(`signed (off-chain, no fee): ${signature.slice(0, 24)}…`);
    } catch (e) { setErr(String((e as Error).message ?? e)); }
  };

  const sendDevnetMemo = async () => {
    setErr(null);
    try {
      const walletAccount = accounts.find(isSolanaWalletAccount);
      if (!walletAccount) throw new Error("connect a Solana wallet");
      const { networkData } = await getActiveNetworkData({ walletAccount });
      assertNotMainnet(networkData?.networkId ?? networkData?.displayName);
      const tx = await buildReceiptTx(walletAccount.address, await memoFor());
      const { signature } = await signAndSendTransaction({ walletAccount, transaction: tx, sponsorshipMode: "off" });
      setOut(`devnet memo: https://explorer.solana.com/tx/${signature}?cluster=devnet`);
    } catch (e) { setErr(String((e as Error).message ?? e)); }
  };

  return (
    <div className="card">
      <h4>Proof receipt (your wallet signs; devnet only)</h4>
      <div className="row">
        <button onClick={signOffchain}>Sign receipt message</button>
        <button onClick={sendDevnetMemo}>Send devnet memo</button>
      </div>
      {out && <p className="mono small">{out}</p>}
      {err && <div className="err">{err}</div>}
    </div>
  );
}

function Forge() {
  const qc = useQueryClient();
  const health = useQuery({ queryKey: ["health"], queryFn: api.health, retry: false });
  const runs = useQuery({ queryKey: ["runs"], queryFn: api.runs, retry: false });
  const [prompt, setPrompt] = useState("A vault: anyone deposits, only the authority withdraws, no overflow.");
  const [target, setTarget] = useState("rust");
  const [selected, setSelected] = useState<string | null>(null);
  const [job, setJob] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);

  const go = async () => {
    setMsg(null);
    try {
      const g = await api.generate({ prompt, target, template: "vault", mock: !health.data?.openrouter_key_present });
      const { job } = await api.run(g.name);
      setJob(job);
      const poll = setInterval(async () => {
        const s = await api.job(job);
        setMsg(`${g.name}: ${s.status}${s.overall ? ` · ${s.overall}` : ""}${s.error ? ` · ${s.error}` : ""}`);
        if (s.status !== "running") { clearInterval(poll); setJob(null); setSelected(g.name); void qc.invalidateQueries({ queryKey: ["runs"] }); }
      }, 2000);
    } catch (e) { setMsg(String((e as Error).message ?? e)); }
  };

  return (
    <>
      <div className="card">
        <h2>Generate → prove → verify</h2>
        {health.error ? <div className="err">Forge API not reachable. Run <code>python -m clawd_forge.cli serve</code>.</div> : (
          <p className="muted small">LLM: {health.data?.openrouter_key_present ? health.data.openrouter_model : "no OPENROUTER_API_KEY, mock generator"}</p>
        )}
        <textarea value={prompt} onChange={(e) => setPrompt(e.target.value)} rows={3} />
        <div className="row">
          <select value={target} onChange={(e) => setTarget(e.target.value)}>
            <option value="rust">Rust (native) + Lean spec</option>
            <option value="lean-svm">Lean program (lean-svm → sBPF)</option>
          </select>
          <button disabled={!!job} onClick={go}>{job ? "running…" : "Forge it"}</button>
        </div>
        {msg && <p className="mono small">{msg}</p>}
      </div>
      <div className="card">
        <h2>Runs</h2>
        <ul>
          {(runs.data?.runs ?? []).map((r) => (
            <li key={r.name}><button className="link" onClick={() => setSelected(r.name)}>{r.name}</button> <span className="small">{r.target} · {r.overall}</span></li>
          ))}
        </ul>
        {selected && <ReportView name={selected} />}
      </div>
    </>
  );
}

function Flagship() {
  const { data, error } = useQuery({ queryKey: ["flagship"], queryFn: api.flagship, retry: false });
  return (
    <div className="card">
      <h2>Flagship: bunker-mode R1–R8</h2>
      {error ? <p className="muted">unavailable</p> : <pre className="md">{data}</pre>}
    </div>
  );
}

export default function App() {
  const { data: user } = useUser();
  const { data: accounts = [] } = useGetWalletAccounts();
  const signedIn = !!user || accounts.length > 0;
  return (
    <main>
      <header>
        <h1>clawd-lean-forge</h1>
        <span className="pill warn">devnet only</span>
        {signedIn && <SessionBar />}
      </header>
      {!signedIn && <Login />}
      <Forge />
      <Flagship />
      <footer className="muted small">$CLAWD · keys stay in your wallet · nothing is sent to mainnet</footer>
    </main>
  );
}
