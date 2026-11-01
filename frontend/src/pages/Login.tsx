import { FormEvent, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, setToken } from "../api";

const demos = [
  ["analyst@regledger.demo", "DemoAnalyst#2026", "Finance analyst"],
  ["reviewer@regledger.demo", "DemoReviewer#2026", "Reviewer"],
  ["auditor@regledger.demo", "DemoAuditor#2026", "Auditor"],
  ["admin@regledger.demo", "DemoAdmin#2026", "Administrator"],
];

export function LoginPage() {
  const navigate = useNavigate();
  const [email, setEmail] = useState("analyst@regledger.demo");
  const [password, setPassword] = useState("DemoAnalyst#2026");
  const [error, setError] = useState("");

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError("");
    try {
      const result = await api<{ access_token: string }>("/api/v1/auth/login", {
        method: "POST",
        body: JSON.stringify({ email, password }),
      });
      setToken(result.access_token);
      navigate("/");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Sign-in failed");
    }
  }

  return (
    <div className="grid min-h-screen bg-canvas md:grid-cols-2">
      <section className="hidden bg-ink px-12 py-16 text-stone-100 md:block">
        <p className="text-sm uppercase tracking-[0.2em] text-stone-400">RegLedger</p>
        <h1 className="mt-6 max-w-md text-4xl font-semibold leading-tight">See where the money should be, and what explains the difference.</h1>
        <p className="mt-6 max-w-md text-sm leading-6 text-stone-300">
          Invoice, payment, settlement, and bank records stay attached to the calculation that produced each exception. Fees and refunds are not treated as leakage.
        </p>
      </section>
      <section className="flex items-center justify-center px-6 py-16">
        <form onSubmit={submit} className="w-full max-w-md rounded-2xl border border-line bg-card p-8 shadow-sm">
          <h2 className="text-xl font-semibold">Sign in</h2>
          <p className="mt-2 text-sm text-stone-600">This environment contains synthetic demonstration data only.</p>
          <label className="mt-6 block text-sm">
            Email
            <input className="mt-1 w-full rounded-md border border-line px-3 py-2" value={email} onChange={(event) => setEmail(event.target.value)} />
          </label>
          <label className="mt-4 block text-sm">
            Password
            <input type="password" className="mt-1 w-full rounded-md border border-line px-3 py-2" value={password} onChange={(event) => setPassword(event.target.value)} />
          </label>
          {error ? <p className="mt-3 text-sm text-clay">{error}</p> : null}
          <button className="mt-6 w-full rounded-md bg-teal px-4 py-2 text-white" type="submit">Continue</button>
          <div className="mt-6 grid grid-cols-2 gap-2">
            {demos.map(([demoEmail, demoPassword, label]) => (
              <button
                key={demoEmail}
                type="button"
                className="rounded-md border border-line px-2 py-2 text-left text-xs"
                onClick={() => {
                  setEmail(demoEmail);
                  setPassword(demoPassword);
                }}
              >
                {label}
              </button>
            ))}
          </div>
        </form>
      </section>
    </div>
  );
}
