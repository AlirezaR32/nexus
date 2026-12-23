import { useState } from "react";
import { api } from "../lib/api";
import Icon from "../components/Icon";

export default function Login({ onSuccess }: { onSuccess: (me: { username: string; role: string }) => void }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setErr(null);
    try {
      const r = await api.post<{ username: string; role: string }>("/api/auth/login", {
        username,
        password,
      });
      onSuccess({ username: r.username, role: r.role });
    } catch (e: any) {
      setErr(e.message || "Sign-in failed");
      setBusy(false);
    }
  };

  return (
    <div className="relative flex h-full items-center justify-center p-6">
      <div className="pointer-events-none absolute inset-0 overflow-hidden">
        <div className="absolute left-1/2 top-0 h-[420px] w-[820px] -translate-x-1/2 rounded-full bg-accent/[0.05] blur-3xl" />
      </div>

      <div className="relative w-full max-w-[380px] animate-slideUp">
        <div className="mb-7 flex flex-col items-center gap-3">
          <div className="grid h-11 w-11 place-items-center rounded-xl border border-accent/25 bg-accent/10">
            <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="#3ddbd9" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M6 18V6l12 12V6" />
            </svg>
          </div>
          <div className="text-center">
            <h1 className="text-[15px] font-semibold tracking-[0.28em] text-slate-100">NEXUS</h1>
            <p className="mt-1 text-2xs uppercase tracking-[0.16em] text-slate-600">
              infrastructure control center
            </p>
          </div>
        </div>

        <form onSubmit={submit} className="panel space-y-3 p-5">
          <div>
            <label className="label" htmlFor="u">
              Username
            </label>
            <input
              id="u"
              className="field mt-1.5"
              autoComplete="username"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              autoFocus
              required
            />
          </div>
          <div>
            <label className="label" htmlFor="p">
              Password
            </label>
            <input
              id="p"
              type="password"
              className="field mt-1.5"
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
            />
          </div>
          {err && (
            <div className="flex items-start gap-2 rounded-lg border border-danger/25 bg-danger/[0.06] px-2.5 py-2 text-[12px] text-danger/90">
              <Icon name="x" size={13} className="mt-0.5 shrink-0" />
              <span>{err}</span>
            </div>
          )}
          <button type="submit" disabled={busy} className="btn btn-primary w-full py-2">
            {busy ? "Signing in…" : "Sign in"}
          </button>
          <p className="pt-1 text-center text-2xs leading-relaxed text-slate-600">
            Access is restricted to the local network and Tailscale.
            <br />
            Sessions are HTTP-only cookies; 5 failed attempts lock an IP for 15 minutes.
          </p>
        </form>
      </div>
    </div>
  );
}
