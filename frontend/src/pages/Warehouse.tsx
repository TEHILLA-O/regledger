import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api";
import { Empty, ErrorNote, PageTitle, Panel, Pill } from "../components/Shell";

type Model = { name: string; layer: string; description: string; exists: boolean; row_count: number | null; quality: string };
type Preview = { columns: string[]; rows: Record<string, unknown>[]; total: number };

export function WarehousePage() {
  const [table, setTable] = useState("invoices");
  const catalogue = useQuery({ queryKey: ["warehouse"], queryFn: () => api<{ items: Model[]; sql_execution: boolean }>("/api/v1/warehouse") });
  const preview = useQuery({ queryKey: ["preview", table], queryFn: () => api<Preview>(`/api/v1/warehouse/${table}?limit=8`) });
  if (catalogue.isLoading) return <p>Loading the catalogue…</p>;
  if (catalogue.error) return <ErrorNote message={(catalogue.error as Error).message} />;
  return (
    <div>
      <PageTitle title="Data warehouse explorer" detail="Read-only previews of operational tables and dbt models. There is no SQL box. Models that have not been built yet are labelled, not invented." />
      <div className="grid gap-4 lg:grid-cols-[320px_1fr]">
        <Panel>
          {catalogue.data?.items.map((item) => (
            <button key={item.name} className={`block w-full border-b border-line px-4 py-3 text-left ${table === item.name ? "bg-stone-50" : ""}`} onClick={() => setTable(item.name)}>
              <div className="flex items-center justify-between text-sm"><span className="font-medium">{item.name}</span><Pill>{item.layer}</Pill></div>
              <p className="mt-1 text-xs text-stone-500">{item.description}</p>
              <p className="mt-1 text-xs">{item.exists ? `${item.row_count} rows` : "Not built"}</p>
            </button>
          ))}
        </Panel>
        <Panel>
          <div className="border-b border-line px-4 py-3 text-sm">{table} · {preview.data?.total ?? 0} rows · SQL execution disabled</div>
          {preview.isLoading ? <p className="p-4 text-sm">Loading preview…</p> : null}
          {preview.data && !preview.data.columns.length ? <Empty>This model has not been built. Run dbt build against the seeded database.</Empty> : null}
          {preview.data?.columns.length ? (
            <div className="overflow-x-auto">
              <table>
                <thead><tr>{preview.data.columns.slice(0, 6).map((column) => <th key={column}>{column}</th>)}</tr></thead>
                <tbody>
                  {preview.data.rows.map((row, index) => (
                    <tr key={index}>{preview.data!.columns.slice(0, 6).map((column) => <td key={column} className="num text-xs">{String(row[column] ?? "")}</td>)}</tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}
        </Panel>
      </div>
    </div>
  );
}
