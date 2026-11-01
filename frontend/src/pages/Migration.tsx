import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api";
import { ErrorNote, PageTitle, Panel, Pill, toneFor } from "../components/Shell";

const sample = [
  { legacy_ref: "LEG-100", customer: "North Pier Ltd", amt: "25.40", ccy: "GBP", paid_on: "2026-02-02", merchant_code: "gbp-harbour" },
  { legacy_ref: "LEG-100", customer: "North Pier Ltd", amt: "25.40", ccy: "GBP", paid_on: "2026-02-02", merchant_code: "gbp-harbour" },
  { legacy_ref: "LEG-101", customer: "Broken Row", amt: "12.00", ccy: "POUND", paid_on: "02/02/2026", merchant_code: "gbp-harbour" },
  { legacy_ref: "LEG-102", customer: "Missing Amount", amt: "", ccy: "GBP", paid_on: "2026-02-03", merchant_code: "gbp-harbour" },
  { legacy_ref: "LEG-103", customer: "Good Second", amt: "8.75", ccy: "GBP", paid_on: "2026-02-04", merchant_code: "gbp-moor" },
];

const fieldMap = { legacy_ref: "external_id", customer: "counterparty_name", amt: "amount", ccy: "currency", paid_on: "transaction_date", merchant_code: "account_code" };

type Migration = {
  id: string;
  name: string;
  status: string;
  source_row_count: number;
  target_row_count: number;
  rejected_count: number;
  duplicate_count: number;
  control_totals: Record<string, string>;
  readiness: { ready: boolean };
  rejected_rows: { row_number: number; reasons: string[] }[];
  duplicate_keys: { external_id: string; where: string }[];
};

export function MigrationPage() {
  const queryClient = useQueryClient();
  const [dryRun, setDryRun] = useState(true);
  const history = useQuery({ queryKey: ["migrations"], queryFn: () => api<{ items: Migration[] }>("/api/v1/migrations") });
  const [current, setCurrent] = useState<Migration | null>(null);
  const run = useMutation({
    mutationFn: () => api<Migration>("/api/v1/migrations", {
      method: "POST",
      body: JSON.stringify({ name: "Legacy payments sample", dry_run: dryRun, field_map: fieldMap, rows: sample }),
    }),
    onSuccess: (result) => {
      setCurrent(result);
      queryClient.invalidateQueries({ queryKey: ["migrations"] });
    },
  });
  return (
    <div>
      <PageTitle title="Data migration workbench" detail="Dry-run first. Execution inserts only accepted rows and can roll those rows back. Existing payments are never deleted as part of a retry." />
      <Panel className="p-4">
        <p className="text-sm">The sample has one clean row, one in-file duplicate, one invalid currency and date, one missing amount, and one second clean row.</p>
        <label className="mt-3 flex items-center gap-2 text-sm"><input type="checkbox" checked={dryRun} onChange={(event) => setDryRun(event.target.checked)} /> Dry run</label>
        <button className="mt-4 rounded-md bg-teal px-4 py-2 text-sm text-white" onClick={() => run.mutate()}>{run.isPending ? "Running…" : "Run migration"}</button>
        {run.error ? <ErrorNote message={(run.error as Error).message} /> : null}
      </Panel>
      {current ? (
        <Panel className="mt-4 p-4 text-sm">
          <div className="flex items-center gap-2"><h2 className="font-semibold">Readiness</h2><Pill tone={toneFor(current.status)}>{current.status}</Pill></div>
          <p className="mt-2">Source rows {current.source_row_count}. Target rows {current.target_row_count}. Rejected {current.rejected_count}. Duplicates {current.duplicate_count}. Ready: {current.readiness.ready ? "yes" : "no"}.</p>
          <p className="num mt-2">Control totals {JSON.stringify(current.control_totals)}</p>
          <h3 className="mt-4 font-semibold">Rejected</h3>
          <ul>{current.rejected_rows.map((row) => <li key={row.row_number}>Row {row.row_number}: {row.reasons.join("; ")}</li>)}</ul>
          <h3 className="mt-4 font-semibold">Duplicate keys</h3>
          <ul>{current.duplicate_keys.map((row, index) => <li key={index}>{row.external_id} in {row.where}</li>)}</ul>
        </Panel>
      ) : null}
      <Panel className="mt-4">
        <table>
          <thead><tr><th>Name</th><th>Status</th><th>Source</th><th>Target</th></tr></thead>
          <tbody>
            {history.data?.items.map((item) => (
              <tr key={item.id} className="cursor-pointer" onClick={() => setCurrent(item)}><td>{item.name}</td><td>{item.status}</td><td className="num">{item.source_row_count}</td><td className="num">{item.target_row_count}</td></tr>
            ))}
          </tbody>
        </table>
      </Panel>
    </div>
  );
}
