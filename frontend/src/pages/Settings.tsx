import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, money } from "../api";
import { ErrorNote, PageTitle, Panel } from "../components/Shell";

type Settings = {
  settings: { id: string; key: string; value: Record<string, unknown> }[];
  fee_contracts: { id: string; currency: string; rate: string; fee_type: string; account_name: string; account_code: string }[];
  accounts: { code: string; name: string; account_type: string; currency: string }[];
  rules: { code: string; name: string; stage: string; priority: number; is_active: boolean }[];
};

export function SettingsPage() {
  const queryClient = useQueryClient();
  const settings = useQuery({ queryKey: ["settings"], queryFn: () => api<Settings>("/api/v1/settings") });
  const users = useQuery({ queryKey: ["users"], queryFn: () => api<{ items: { email: string; full_name: string; roles: string[] }[] }>("/api/v1/users"), retry: false });
  const tolerance = settings.data?.settings.find((item) => item.key === "tolerance");
  const [draft, setDraft] = useState("");
  const toleranceText = draft || JSON.stringify(tolerance?.value ?? {}, null, 2);
  const save = useMutation({
    mutationFn: () => api("/api/v1/settings/tolerance", { method: "PUT", body: JSON.stringify({ value: JSON.parse(toleranceText), reason: "Updated from settings" }) }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["settings"] }),
  });
  const saveRule = useMutation({
    mutationFn: (rule: { code: string; is_active: boolean; name: string; priority: number }) => api(`/api/v1/reconciliation-rules/${rule.code}`, { method: "PUT", body: JSON.stringify({ is_active: rule.is_active, name: rule.name, priority: rule.priority, reason: "Updated from settings" }) }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["settings"] }),
  });
  const retain = useMutation({
    mutationFn: () => api<{ enforced: boolean; deleted_raw_records: number; deleted_files: number }>("/api/v1/jobs/retention", { method: "POST" }),
  });
  if (settings.isLoading) return <p>Loading settings…</p>;
  if (settings.error) return <ErrorNote message={(settings.error as Error).message} />;
  return (
    <div>
      <PageTitle title="Settings" detail="Tolerance and the rule catalogue change the next reconciliation. Retention deletes expired export files and raw records that no financial row still references." />
      <div className="grid gap-4 lg:grid-cols-2">
        <Panel className="p-4">
          <h2 className="font-semibold">Tolerance</h2>
          <textarea className="num mt-3 h-48 w-full rounded-md border border-line p-3 text-xs" value={toleranceText} onChange={(event) => setDraft(event.target.value)} />
          <button className="mt-3 rounded-md bg-ink px-3 py-2 text-sm text-white" onClick={() => save.mutate()}>Save tolerance</button>
          {save.error ? <p className="mt-2 text-sm text-clay">{(save.error as Error).message}</p> : null}
          <p className="mt-3 text-xs text-stone-500">Analysts can view this. Only an administrator can save it.</p>
        </Panel>
        <Panel className="p-4">
          <h2 className="font-semibold">Fee contracts</h2>
          <ul className="mt-3 space-y-2 text-sm">
            {settings.data?.fee_contracts.map((row) => <li key={row.id} className="num">{row.account_name} ({row.account_code}) · {row.fee_type} {row.currency} {(Number(row.rate) * 100).toFixed(2)}%</li>)}
          </ul>
          <h2 className="mt-6 font-semibold">Accounts</h2>
          <ul className="mt-3 space-y-2 text-sm">
            {settings.data?.accounts.map((row) => <li key={row.code}>{row.name} · {row.account_type} · {row.currency}</li>)}
          </ul>
        </Panel>
      </div>
      <Panel className="mt-4 p-4">
        <h2 className="font-semibold">People</h2>
        {users.error ? <p className="mt-2 text-sm text-stone-500">User administration is limited to administrators. {(users.error as Error).message}</p> : (
          <ul className="mt-3 space-y-2 text-sm">{users.data?.items.map((user) => <li key={user.email}>{user.full_name} · {user.email} · {user.roles.join(", ")}</li>)}</ul>
        )}
        <h2 className="mt-6 font-semibold">Matching rules</h2>
        <p className="mt-2 text-sm text-stone-600">Turning a rule off skips that match method on the next run. Ambiguous suggestions stay unfinalised.</p>
        <ul className="mt-3 space-y-2 text-sm">
          {settings.data?.rules.map((rule) => (
            <li key={rule.code} className="flex items-center justify-between gap-3">
              <span>{rule.name} · {rule.stage} · priority {rule.priority}</span>
              <button className="rounded-md border border-line px-2 py-1 text-xs" onClick={() => saveRule.mutate({ ...rule, is_active: !rule.is_active })}>{rule.is_active ? "Active" : "Off"}</button>
            </li>
          ))}
        </ul>
        {saveRule.error ? <p className="mt-2 text-sm text-clay">{(saveRule.error as Error).message}</p> : null}
        <h2 className="mt-6 font-semibold">Retention</h2>
        <p className="mt-2 text-sm">{JSON.stringify(settings.data?.settings.find((item) => item.key === "retention")?.value)}</p>
        <button className="mt-3 rounded-md bg-ink px-3 py-2 text-sm text-white" onClick={() => retain.mutate()}>Apply retention</button>
        {retain.data ? <p className="mt-2 text-sm">Enforced {String(retain.data.enforced)}. Removed {retain.data.deleted_raw_records} raw records and {retain.data.deleted_files} files.</p> : null}
        {retain.error ? <p className="mt-2 text-sm text-clay">{(retain.error as Error).message}</p> : null}
        <p className="mt-4 text-sm text-stone-600">Primary display currency {String(settings.data?.settings.find((item) => item.key === "reporting")?.value.primary_currency)} · sample balance {money("0", "GBP")}</p>
      </Panel>
    </div>
  );
}
