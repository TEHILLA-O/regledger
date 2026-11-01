import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { api, money } from "../api";
import { DataTable } from "../components/DataTable";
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
  members?: { entity_type: string; entity_id: string; side: string; amount: string; currency: string }[];
};

type PaymentRow = {
  id: string;
  external_id: string;
  currency: string;
  amount: string;
  transaction_date: string;
  status: string;
};

export function ReconciliationPage() {
  const queryClient = useQueryClient();
  const [runId, setRunId] = useState<string | null>(null);
  const [outcome, setOutcome] = useState("");
  const [selected, setSelected] = useState<Match | null>(null);
  const [matchPage, setMatchPage] = useState(1);
  const [paymentPage, setPaymentPage] = useState(1);
  const runs = useQuery({ queryKey: ["runs"], queryFn: () => api<{ items: Run[] }>("/api/v1/reconciliations?page_size=10") });
  const activeId = runId || runs.data?.items[0]?.id;
  const matches = useQuery({
    queryKey: ["matches", activeId, outcome, matchPage],
    enabled: Boolean(activeId),
    queryFn: () => api<{ items: Match[]; total: number; page_size: number }>(`/api/v1/reconciliations/${activeId}/matches?page=${matchPage}&page_size=25${outcome ? `&outcome=${outcome}` : ""}`),
  });
  const payments = useQuery({
    queryKey: ["payments", paymentPage],
    queryFn: () => api<{ items: PaymentRow[]; total: number; page_size: number }>(`/api/v1/payments?page=${paymentPage}&page_size=15`),
  });
  const matchColumns = useMemo<ColumnDef<Match, unknown>[]>(() => [
    { accessorKey: "stage", header: "Stage" },
    { accessorKey: "outcome", header: "Outcome", cell: ({ row }) => <Pill tone={toneFor(row.original.outcome)}>{row.original.outcome}</Pill> },
    { accessorKey: "rule_code", header: "Rule" },
    { id: "expected", header: "Expected", cell: ({ row }) => <span className="num">{money(row.original.expected_amount, row.original.currency)}</span> },
    { id: "actual", header: "Actual", cell: ({ row }) => <span className="num">{money(row.original.actual_amount, row.original.currency)}</span> },
    { id: "difference", header: "Difference", cell: ({ row }) => <span className="num">{money(row.original.difference, row.original.currency)}</span> },
  ], []);
  const paymentColumns = useMemo<ColumnDef<PaymentRow, unknown>[]>(() => [
    { accessorKey: "external_id", header: "Payment" },
    { accessorKey: "status", header: "Status" },
    { accessorKey: "transaction_date", header: "Date" },
    { id: "amount", header: "Amount", cell: ({ row }) => <span className="num">{money(row.original.amount, row.original.currency)}</span> },
  ], []);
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
              <select className="rounded-md border border-line px-2 py-1 text-sm" value={outcome} onChange={(event) => { setOutcome(event.target.value); setMatchPage(1); }}>
                <option value="">All outcomes</option>
                {["matched", "partially_matched", "unmatched", "ambiguous", "pending_settlement", "outside_tolerance"].map((value) => <option key={value}>{value}</option>)}
              </select>
            </div>
            <DataTable columns={matchColumns} data={matches.data?.items ?? []} onRow={setSelected} page={matchPage} pageCount={Math.max(1, Math.ceil((matches.data?.total ?? 0) / (matches.data?.page_size ?? 25)))} onPage={setMatchPage} />
            {!matches.data?.items.length ? <Empty>No rows for this filter.</Empty> : null}
          </Panel>
          {selected ? (
            <Panel className="mt-4 p-4">
              <h3 className="font-semibold">Why this result</h3>
              <p className="mt-2 text-sm leading-6">{selected.explanation}</p>
              <p className="mt-2 text-xs text-stone-500">{selected.auto_finalised ? "Auto-finalised" : "Suggested only — not finalised"}</p>
              {selected.members?.length ? (
                <ul className="mt-3 space-y-1 text-sm">
                  {selected.members.map((member) => (
                    <li key={`${member.entity_type}-${member.entity_id}`} className="num">{member.side} · {member.entity_type} · {money(member.amount, member.currency)}</li>
                  ))}
                </ul>
              ) : null}
              <pre className="num mt-3 overflow-auto rounded-md bg-stone-50 p-3 text-xs">{JSON.stringify(selected.evidence, null, 2)}</pre>
            </Panel>
          ) : null}
          <Panel className="mt-4">
            <h2 className="px-4 py-3 text-sm font-semibold">Payments</h2>
            <DataTable columns={paymentColumns} data={payments.data?.items ?? []} page={paymentPage} pageCount={Math.max(1, Math.ceil((payments.data?.total ?? 0) / (payments.data?.page_size ?? 15)))} onPage={setPaymentPage} />
          </Panel>
        </div>
      </div>
    </div>
  );
}

function Mini({ label, value }: { label: string; value: number }) {
  return <Panel className="p-3"><div className="text-xs text-stone-500">{label}</div><div className="num text-lg">{value}</div></Panel>;
}
