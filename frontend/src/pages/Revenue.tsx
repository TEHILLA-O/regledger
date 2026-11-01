import { FormEvent, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { Bar, BarChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, money } from "../api";
import { DataTable } from "../components/DataTable";
import { ErrorNote, PageTitle, Panel, Pill, toneFor } from "../components/Shell";

type AmountRow = { key: string; currency: string; amount: string };
type Summary = {
  by_root_cause: AmountRow[];
  ageing: AmountRow[];
  explanation: string;
  open_cases: number;
  confirmed_loss: AmountRow[];
  closed_exposure: AmountRow[];
};
type CaseRow = {
  id: string;
  case_key: string;
  classification: string;
  root_cause: string;
  workflow_status: string;
  currency: string;
  expected_amount: string;
  actual_amount: string;
  difference: string;
  amount_at_risk: string;
  explanation: string;
  evidence: Record<string, unknown>;
  priority_score: string;
  scenario_id: string | null;
};
type Detail = CaseRow & { comments: { body: string; created_at: string }[]; history: { from_status: string | null; to_status: string; reason: string }[] };

export function RevenuePage() {
  const queryClient = useQueryClient();
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const summary = useQuery({ queryKey: ["revenue"], queryFn: () => api<Summary>("/api/v1/revenue-assurance") });
  const cases = useQuery({ queryKey: ["revenue-cases"], queryFn: () => api<{ items: CaseRow[]; total: number }>("/api/v1/exceptions?revenue_only=true&page_size=50") });
  const caseColumns = useMemo<ColumnDef<CaseRow, unknown>[]>(() => [
    { accessorKey: "root_cause", header: "Cause" },
    { id: "status", header: "Status", cell: ({ row }) => <Pill tone={toneFor(row.original.classification)}>{row.original.classification.replaceAll("_", " ")}</Pill> },
    { id: "expected", header: "Expected", cell: ({ row }) => <span className="num">{money(row.original.expected_amount, row.original.currency)}</span> },
    { id: "actual", header: "Actual", cell: ({ row }) => <span className="num">{money(row.original.actual_amount, row.original.currency)}</span> },
    { id: "risk", header: "At risk", cell: ({ row }) => <span className="num">{money(row.original.amount_at_risk, row.original.currency)}</span> },
    { id: "priority", header: "Priority", cell: ({ row }) => <span className="num">{Number(row.original.priority_score).toFixed(0)}</span> },
  ], []);
  const detail = useQuery({ queryKey: ["case", selectedId], enabled: Boolean(selectedId), queryFn: () => api<Detail>(`/api/v1/exceptions/${selectedId}`) });
  const act = useMutation({
    mutationFn: async (payload: { id: string; status: string; reason: string }) => api(`/api/v1/exceptions/${payload.id}/transition`, { method: "POST", body: JSON.stringify({ status: payload.status, reason: payload.reason }) }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["revenue"] });
      queryClient.invalidateQueries({ queryKey: ["revenue-cases"] });
      queryClient.invalidateQueries({ queryKey: ["case", selectedId] });
    },
  });
  if (summary.isLoading || cases.isLoading) return <p>Loading exposure…</p>;
  if (summary.error) return <ErrorNote message={(summary.error as Error).message} />;
  const gbpCauses = summary.data!.by_root_cause.filter((row) => row.currency === "GBP");
  return (
    <div>
      <PageTitle title="Revenue assurance" detail={summary.data!.explanation} />
      <div className="grid gap-4 lg:grid-cols-[1.2fr_1fr]">
        <Panel className="p-4">
          <h2 className="mb-3 text-sm font-semibold">Open GBP exposure by cause</h2>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={gbpCauses.map((row) => ({ name: row.key, amount: Number(row.amount) }))} layout="vertical" margin={{ left: 24 }}>
                <XAxis type="number" tick={{ fontSize: 11 }} />
                <YAxis type="category" dataKey="name" width={140} tick={{ fontSize: 11 }} />
                <Tooltip formatter={(value) => money(Number(value), "GBP")} />
                <Bar dataKey="amount" fill="#9f2d2d" />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Panel>
        <Panel className="p-4 text-sm">
          <h2 className="font-semibold">Ageing of open exposure</h2>
          <ul className="mt-3 space-y-2">
            {summary.data!.ageing.filter((row) => row.currency === "GBP").map((row) => (
              <li key={row.key} className="flex justify-between"><span>{row.key}</span><span className="num">{money(row.amount, "GBP")}</span></li>
            ))}
          </ul>
          <p className="mt-4 text-stone-600">{summary.data!.open_cases} open cases. Confirmed loss is recorded only after write-off.</p>
        </Panel>
      </div>
      <Panel className="mt-4">
        <DataTable columns={caseColumns} data={cases.data?.items ?? []} onRow={(row) => setSelectedId(row.id)} />
        {!cases.data?.items.length ? <p className="p-4 text-sm text-stone-500">No open revenue-exposure cases.</p> : null}
      </Panel>
      {detail.data ? <CaseCard detail={detail.data} pending={act.isPending} error={act.error as Error | null} onAct={(status, reason) => act.mutate({ id: detail.data!.id, status, reason })} /> : null}
    </div>
  );
}

function CaseCard({ detail, onAct, pending, error }: { detail: Detail; onAct: (status: string, reason: string) => void; pending: boolean; error: Error | null }) {
  const queryClient = useQueryClient();
  const [reason, setReason] = useState("Investigating with the acquirer statement.");
  const [note, setNote] = useState("");
  async function comment(event: FormEvent) {
    event.preventDefault();
    await api(`/api/v1/exceptions/${detail.id}/comments`, { method: "POST", body: JSON.stringify({ body: note }) });
    setNote("");
    queryClient.invalidateQueries({ queryKey: ["case", detail.id] });
  }
  return (
    <Panel className="mt-4 p-4">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="font-semibold">{detail.root_cause.replaceAll("_", " ")}</h3>
        <Pill tone={toneFor(detail.workflow_status)}>{detail.workflow_status.replaceAll("_", " ")}</Pill>
      </div>
      <p className="mt-2 text-sm leading-6">{detail.explanation}</p>
      <p className="num mt-2 text-sm">Expected {money(detail.expected_amount, detail.currency)} · Actual {money(detail.actual_amount, detail.currency)} · Difference {money(detail.difference, detail.currency)}</p>
      <pre className="num mt-3 overflow-auto rounded-md bg-stone-50 p-3 text-xs">{JSON.stringify(detail.evidence, null, 2)}</pre>
      <div className="mt-4 flex flex-wrap gap-2">
        <button className="rounded-md border border-line px-3 py-2 text-sm" disabled={pending} onClick={() => onAct("under_investigation", reason)}>Mark under investigation</button>
        <button className="rounded-md border border-line px-3 py-2 text-sm" disabled={pending} onClick={() => onAct("resolved", reason)}>Resolve</button>
        <button className="rounded-md bg-ink px-3 py-2 text-sm text-white" disabled={pending} onClick={() => onAct("written_off", reason)}>Write off as confirmed loss</button>
      </div>
      <label className="mt-3 block text-sm">Reason
        <input className="mt-1 w-full rounded-md border border-line px-3 py-2" value={reason} onChange={(event) => setReason(event.target.value)} />
      </label>
      {error ? <p className="mt-2 text-sm text-clay">{error.message}</p> : null}
      <form onSubmit={comment} className="mt-4 flex gap-2">
        <input className="flex-1 rounded-md border border-line px-3 py-2 text-sm" placeholder="Investigation note" value={note} onChange={(event) => setNote(event.target.value)} />
        <button className="rounded-md bg-teal px-3 py-2 text-sm text-white" type="submit">Add note</button>
      </form>
      <ul className="mt-3 space-y-2 text-sm">
        {detail.comments.map((commentRow, index) => <li key={index}>{commentRow.body}</li>)}
        {detail.history.map((row, index) => <li key={`h${index}`} className="text-stone-500">{row.from_status || "new"} → {row.to_status}: {row.reason}</li>)}
      </ul>
    </Panel>
  );
}
