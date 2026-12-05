import { useState } from "react";
import { connectAndVerifyWithWalletProvider } from "@dynamic-labs-sdk/client";
import { createWaasWalletAccounts, getChainsMissingWaasWalletAccounts } from "@dynamic-labs-sdk/client/waas";
import {
  useGetAvailableWalletProvidersData,
  useGetWalletAccounts,
  useLogout,
  useOnEvent,
  useSendEmailOTP,
  useUser,
  useVerifyOTP,
} from "@dynamic-labs-sdk/react-hooks";

/** After verifyOTP the embedded wallet does not exist yet: create missing WaaS accounts on userChanged. */
export function WaasBootstrap() {
  useOnEvent({
    event: "userChanged",
    listener: async ({ user }) => {
      if (!user) return;
      const missingChains = getChainsMissingWaasWalletAccounts();
      if (missingChains.length === 0) return;
      await createWaasWalletAccounts({ chains: missingChains });
    },
  });
  return null;
}

export function Login() {
  const [email, setEmail] = useState("");
  const [code, setCode] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const { mutate: sendEmailOTP, data: otpVerification, isPending: sending, error: sendErr } = useSendEmailOTP();
  const { mutate: verifyOTP, isPending: verifying, error: verifyErr } = useVerifyOTP();
  const { data: providers = [] } = useGetAvailableWalletProvidersData();
  const fail = err || (sendErr ? String((sendErr as Error).message ?? sendErr) : null)
    || (verifyErr ? String((verifyErr as Error).message ?? verifyErr) : null);

  return (
    <div className="card">
      <h2>Sign in</h2>
      <p className="muted">Email one-time code (embedded wallet) or an external EVM / Solana / Bitcoin wallet.</p>
      {!otpVerification ? (
        <div className="row">
          <input value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@example.com" type="email" />
          <button disabled={!email || sending} onClick={() => { setErr(null); sendEmailOTP({ email }); }}>
            {sending ? "Sending…" : "Send code"}
          </button>
        </div>
      ) : (
        <div className="row">
          <input value={code} onChange={(e) => setCode(e.target.value)} placeholder="123456" inputMode="numeric" />
          <button disabled={!code || verifying}
            onClick={() => { setErr(null); verifyOTP({ otpVerification, verificationToken: code }); }}>
            {verifying ? "Verifying…" : "Verify"}
          </button>
        </div>
      )}
      <div className="row wrap">
        {providers.length === 0 && <span className="muted">No injected wallets detected.</span>}
        {providers.map((p) => (
          <button key={p.key} onClick={() => {
            setErr(null);
            void connectAndVerifyWithWalletProvider({ walletProviderKey: p.key }).catch((e) => setErr(String(e?.message ?? e)));
          }}>{p.metadata?.displayName ?? p.key}</button>
        ))}
      </div>
      {fail && <div className="err">{fail}</div>}
    </div>
  );
}

export function SessionBar() {
  const { data: user } = useUser();
  const { data: accounts = [] } = useGetWalletAccounts();
  const { mutate: logout } = useLogout();
  return (
    <div className="session">
      <span className="muted">{user?.email ?? "signed in"}</span>
      {accounts.map((a) => (
        <span key={a.id} className="mono" title={a.address}>{a.chain}: {a.address.slice(0, 6)}…{a.address.slice(-4)}</span>
      ))}
      <button onClick={() => logout()}>Log out</button>
    </div>
  );
}
