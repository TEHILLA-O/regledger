import { useState, type MouseEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, getToken } from "../api";
import { ErrorNote, PageTitle, Panel, Pill, toneFor } from "../components/Shell";

const types = ["transaction_volume", "settlement_reconciliation", "outstanding_balances", "financial_exceptions", "payment_activity", "revenue_assurance", "trade_settlement_exposure", "uk_payment_services_activity"];

type Report = { id: string; report_type: string; status: string; template_version: string; disclaimer: string; control_totals: Record<string, unknown>; period_start: string; period_end: string };

export function ReportsPage() {
  const queryClient = useQueryClient();
  const [reportType, setReportType] = useState("revenue_assurance");
  const reports = useQuery({ queryKey: ["reports"], queryFn: () => api<{ items: Report[] }>("/api/v1/reports") });
  const create = useMutation({
    mutationFn: () => api<Report>("/api/v1/reports", { method: "POST", body: JSON.stringify({ report_type: reportType, period_start: "2026-01-01", period_end: "2026-04-30" }) }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["reports"] }),
  });
  const approve = useMutation({
    mutationFn: (id: string) => api(`/api/v1/reports/${id}/approve`, { method: "POST" }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["reports"] }),
  });
  return (
    <div>
      <PageTitle title="Regulatory reporting" detail="These are internal preparation templates. They are not certified submissions. Each run stores the period, template version, cutoff, and control totals." />
      <Panel className="flex flex-wrap items-end gap-3 p-4">
        <label className="text-sm">Template
          <select className="mt-1 block rounded-md border border-line px-3 py-2" value={reportType} onChange={(event) => setReportType(event.target.value)}>
            {types.map((type) => <option key={type}>{type}</option>)}
          </select>
        </label>
        <button className="rounded-md bg-teal px-4 py-2 text-sm text-white" onClick={() => create.mutate()}>Generate</button>
        {create.error ? <span className="text-sm text-clay">{(create.error as Error).message}</span> : null}
      </Panel>
      <div className="mt-4 space-y-3">
        {reports.isLoading ? <p>Loading reports…</p> : null}
        {reports.error ? <ErrorNote message={(reports.error as Error).message} /> : null}
        {reports.data?.items.map((report) => (
          <Panel key={report.id} className="p-4">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="font-semibold">{report.report_type.replaceAll("_", " ")}</h2>
              <Pill tone={toneFor(report.status)}>{report.status}</Pill>
              <span className="text-xs text-stone-500">template {report.template_version}</span>
            </div>
            <p className="mt-2 text-sm text-stone-600">{report.disclaimer}</p>
            <p className="mt-1 text-sm">{report.period_start} to {report.period_end}</p>
            <pre className="num mt-3 overflow-auto rounded-md bg-stone-50 p-3 text-xs">{JSON.stringify(report.control_totals, null, 2)}</pre>
            <div className="mt-3 flex gap-3 text-sm">
              {["csv", "xlsx", "pdf"].map((format) => (
                <a key={format} className="text-teal" href={`/api/v1/reports/${report.id}/download?format=${format}`} onClick={(event) => download(event, report.id, format)}>{format.toUpperCase()}</a>
              ))}
              {report.status === "succeeded" ? <button className="text-sm" onClick={() => approve.mutate(report.id)}>Approve</button> : null}
            </div>
            {approve.error && approve.variables === report.id ? <p className="mt-2 text-sm text-clay">{(approve.error as Error).message}</p> : null}
          </Panel>
        ))}
      </div>
    </div>
  );
}

async function download(event: MouseEvent, id: string, format: string) {
  event.preventDefault();
  const response = await fetch(`/api/v1/reports/${id}/download?format=${format}`, { headers: { Authorization: `Bearer ${getToken()}` } });
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = `${id}.${format}`;
  anchor.click();
  URL.revokeObjectURL(url);
}
