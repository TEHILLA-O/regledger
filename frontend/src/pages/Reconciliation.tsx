import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, money } from "../api";
import { Empty, ErrorNote, PageTitle, Panel, Pill, toneFor } from "../components/Shell";

type Run = {
  id: string;
  status: string;
  matched_count: number;
  partial_count: number;
  unmatched_count: number;
  ambiguous_count: number;
  exception_count: number;
  duration_ms: number;
  finished_at: string | null;
};

type Match = {
  id: string;
  stage: string;
  outcome: string;
  rule_code: string;
  explanation: string;
  currency: string;
  expected_amount: string;
  actual_amount: string;
  difference: string;
  evidence: Record<string, unknown>;
  auto_finalised: boolean;
};

export function ReconciliationPage() {
  const queryClient = useQueryClient();
  const [runId, setRunId] = useState<string | null>(null);
  const [outcome, setOutcome] = useState("");
  const [selected, setSelected] = useState<Match | null>(null);
  const runs = useQuery({ queryKey: ["runs"], queryFn: () => api<{ items: Run[] }>("/api/v1/reconciliations?page_size=10") });
  const activeId = runId || runs.data?.items[0]?.id;
  const matches = useQuery({
    queryKey: ["matches", activeId, outcome],
    enabled: Boolean(activeId),
    queryFn: () => api<{ items: Match[] }>(`/api/v1/reconciliations/${activeId}/matches?page_size=25${outcome ? `&outcome=${outcome}` : ""}`),
  });
  const run = useMutation({
    mutationFn: () => api("/api/v1/reconciliations", { method: "POST", body: JSON.stringify({ period_start: "2026-01-01", period_end: "2026-04-30", force: false }) }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["runs"] }),
  });
  if (runs.isLoading) return <p>Loading runs…</p>;
  if (runs.error) return <ErrorNote message={(runs.error as Error).message} />;
  const current = runs.data?.items.find((item) => item.id === activeId);
  return (
    <div>
      <PageTitle title="Reconciliation workspace" detail="The same snapshot and rules return the stored run. Ambiguous amount matches are kept for review and are not finalised." />
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <button className="rounded-md bg-teal px-4 py-2 text-sm text-white disabled:opacity-60" disabled={run.isPending} onClick={() => run.mutate()}>
          {run.isPending ? "Running…" : "Run reconciliation"}
        </button>
        {run.isError ? <span className="text-sm text-clay">{(run.error as Error).message}</span> : null}
      </div>
      <div className="grid gap-4 lg:grid-cols-[280px_1fr]">
        <Panel>
          {runs.data?.items.length ? runs.data.items.map((item) => (
            <button key={item.id} className={`block w-full border-b border-line px-4 py-3 text-left text-sm ${item.id === activeId ? "bg-stone-50" : ""}`} onClick={() => { setRunId(item.id); setSelected(null); }}>
              <div className="flex items-center justify-between"><span className="num text-xs">{item.id.slice(0, 8)}</span><Pill tone={toneFor(item.status)}>{item.status}</Pill></div>
              <p className="mt-1 text-stone-600">{item.matched_count} matched · {item.exception_count} cases · {item.duration_ms} ms</p>
            </button>
          )) : <Empty>No runs yet.</Empty>}
        </Panel>
        <div>
          {current ? (
            <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-4">
              <Mini label="Matched" value={current.matched_count} />
              <Mini label="Partial" value={current.partial_count} />
              <Mini label="Unmatched" value={current.unmatched_count} />
              <Mini label="Ambiguous" value={current.ambiguous_count} />
            </div>
          ) : null}
          <Panel>
            <div className="flex items-center justify-between px-4 py-3">
              <h2 className="text-sm font-semibold">Match results</h2>
              <select className="rounded-md border border-line px-2 py-1 text-sm" value={outcome} onChange={(event) => setOutcome(event.target.value)}>
                <option value="">All outcomes</option>
                {["matched", "partially_matched", "unmatched", "ambiguous", "pending_settlement", "outside_tolerance"].map((value) => <option key={value}>{value}</option>)}
              </select>
            </div>
            <table>
              <thead><tr><th>Stage</th><th>Outcome</th><th>Rule</th><th>Expected</th><th>Actual</th><th>Difference</th></tr></thead>
              <tbody>
                {matches.data?.items.map((item) => (
                  <tr key={item.id} className="cursor-pointer" onClick={() => setSelected(item)}>
                    <td>{item.stage}</td>
                    <td><Pill tone={toneFor(item.outcome)}>{item.outcome}</Pill></td>
                    <td>{item.rule_code}</td>
                    <td className="num">{money(item.expected_amount, item.currency)}</td>
                    <td className="num">{money(item.actual_amount, item.currency)}</td>
                    <td className="num">{money(item.difference, item.currency)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {!matches.data?.items.length ? <Empty>No rows for this filter.</Empty> : null}
          </Panel>
          {selected ? (
            <Panel className="mt-4 p-4">
              <h3 className="font-semibold">Why this result</h3>
              <p className="mt-2 text-sm leading-6">{selected.explanation}</p>
              <p className="mt-2 text-xs text-stone-500">{selected.auto_finalised ? "Auto-finalised" : "Suggested only — not finalised"}</p>
              <pre className="num mt-3 overflow-auto rounded-md bg-stone-50 p-3 text-xs">{JSON.stringify(selected.evidence, null, 2)}</pre>
            </Panel>
          ) : null}
        </div>
      </div>
    </div>
  );
}

function Mini({ label, value }: { label: string; value: number }) {
  return <Panel className="p-3"><div className="text-xs text-stone-500">{label}</div><div className="num text-lg">{value}</div></Panel>;
}
