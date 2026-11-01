import { FormEvent, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api";
import { Empty, ErrorNote, PageTitle, Panel, Pill, toneFor } from "../components/Shell";

type Source = { id: string; code: string; name: string; source_type: string };
type Profile = { id: string; name: string; data_source_id: string; field_map: Record<string, string> };
type Batch = { id: string; file_name: string; status: string; accepted_count: number; rejected_count: number; duplicate_count: number; is_dry_run: boolean };

export function IngestionPage() {
  const queryClient = useQueryClient();
  const sources = useQuery({ queryKey: ["sources"], queryFn: () => api<{ items: Source[] }>("/api/v1/sources") });
  const profiles = useQuery({ queryKey: ["profiles"], queryFn: () => api<{ items: Profile[] }>("/api/v1/mappings") });
  const batches = useQuery({ queryKey: ["batches"], queryFn: () => api<{ items: Batch[] }>("/api/v1/ingestion-batches") });
  const [source, setSource] = useState("payments");
  const [profileId, setProfileId] = useState("");
  const [dryRun, setDryRun] = useState(true);
  const [file, setFile] = useState<File | null>(null);
  const [batchId, setBatchId] = useState<string | null>(null);
  const rejected = useQuery({
    queryKey: ["rejected", batchId],
    enabled: Boolean(batchId),
    queryFn: () => api<{ items: { row_number: number; reasons: string[]; source_payload: Record<string, string> }[] }>(`/api/v1/ingestion-batches/${batchId}/rejected`),
  });
  const upload = useMutation({
    mutationFn: async (event: FormEvent) => {
      event.preventDefault();
      if (!file) throw new Error("Choose a file");
      const body = new FormData();
      body.set("file", file);
      body.set("source_code", source);
      body.set("dry_run", dryRun ? "true" : "false");
      if (profileId) body.set("mapping_profile_id", profileId);
      return api<Batch>("/api/v1/uploads", { method: "POST", body });
    },
    onSuccess: (batch) => {
      setBatchId(batch.id);
      queryClient.invalidateQueries({ queryKey: ["batches"] });
    },
  });
  if (sources.isLoading) return <p>Loading sources…</p>;
  if (sources.error) return <ErrorNote message={(sources.error as Error).message} />;
  const profile = profiles.data?.items.find((item) => item.id === profileId);
  return (
    <div>
      <PageTitle title="Data ingestion centre" detail="Preview a file before confirming it. Rejected rows stay downloadable, and uploading the same file again does not create a second payment." />
      <form className="grid gap-4 lg:grid-cols-[1fr_1fr]" onSubmit={upload.mutate}>
        <Panel className="space-y-3 p-4">
          <label className="block text-sm">Source
            <select className="mt-1 w-full rounded-md border border-line px-3 py-2" value={source} onChange={(event) => setSource(event.target.value)}>
              {sources.data?.items.map((item) => <option key={item.id} value={item.code}>{item.name}</option>)}
            </select>
          </label>
          <label className="block text-sm">Mapping profile
            <select className="mt-1 w-full rounded-md border border-line px-3 py-2" value={profileId} onChange={(event) => setProfileId(event.target.value)}>
              <option value="">Use column names as canonical fields</option>
              {profiles.data?.items.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
            </select>
          </label>
          <label className="block text-sm">File
            <input className="mt-1 block w-full text-sm" type="file" accept=".csv,.json,.xlsx" onChange={(event) => setFile(event.target.files?.[0] || null)} />
          </label>
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={dryRun} onChange={(event) => setDryRun(event.target.checked)} /> Dry run only</label>
          <button className="rounded-md bg-teal px-4 py-2 text-sm text-white" type="submit">{upload.isPending ? "Importing…" : dryRun ? "Validate" : "Validate and import"}</button>
          {upload.error ? <p className="text-sm text-clay">{(upload.error as Error).message}</p> : null}
          {upload.data ? <p className="text-sm">Accepted {upload.data.accepted_count}, rejected {upload.data.rejected_count}, duplicates {upload.data.duplicate_count}. Status {upload.data.status}.</p> : null}
        </Panel>
        <Panel className="p-4">
          <h2 className="text-sm font-semibold">Field map</h2>
          {profile ? <ul className="mt-3 space-y-1 text-sm">{Object.entries(profile.field_map).map(([from, to]) => <li key={from} className="num">{from} → {to}</li>)}</ul> : <p className="mt-3 text-sm text-stone-500">Canonical headers are used when no profile is selected. The sample file in data/samples/payments.csv is ready to try.</p>}
        </Panel>
      </form>
      <Panel className="mt-4">
        <table>
          <thead><tr><th>File</th><th>Status</th><th>Accepted</th><th>Rejected</th><th>Duplicates</th><th></th></tr></thead>
          <tbody>
            {batches.data?.items.map((item) => (
              <tr key={item.id}>
                <td>{item.file_name}{item.is_dry_run ? " (dry run)" : ""}</td>
                <td><Pill tone={toneFor(item.status)}>{item.status}</Pill></td>
                <td className="num">{item.accepted_count}</td>
                <td className="num">{item.rejected_count}</td>
                <td className="num">{item.duplicate_count}</td>
                <td><button className="text-sm text-teal" onClick={() => setBatchId(item.id)}>Rejected rows</button></td>
              </tr>
            ))}
          </tbody>
        </table>
        {!batches.data?.items.length ? <Empty>No batches yet.</Empty> : null}
      </Panel>
      {rejected.data ? (
        <Panel className="mt-4 p-4">
          <h2 className="text-sm font-semibold">Rejected rows</h2>
          {!rejected.data.items.length ? <Empty>This batch has no quarantined rows.</Empty> : rejected.data.items.map((row) => (
            <div key={row.row_number} className="mt-3 border-t border-line pt-3 text-sm">
              <p>Row {row.row_number}: {row.reasons.join("; ")}</p>
              <p className="num text-stone-500">{JSON.stringify(row.source_payload)}</p>
            </div>
          ))}
        </Panel>
      ) : null}
    </div>
  );
}
