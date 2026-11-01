import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api";
import { ErrorNote, PageTitle, Panel } from "../components/Shell";

type Event = { id: string; action: string; entity_type: string; entity_id: string | null; created_at: string; reason: string | null; change_summary: Record<string, unknown> };

export function AuditPage() {
  const [action, setAction] = useState("");
  const events = useQuery({ queryKey: ["audit", action], queryFn: () => api<{ items: Event[] }>(`/api/v1/audit-events?page_size=50${action ? `&action=${action}` : ""}`) });
  return (
    <div>
      <PageTitle title="Audit trail" detail="Consequential actions are appended. The database refuses updates and deletes of audit events and status history. Passwords are not stored here." />
      <input className="mb-4 rounded-md border border-line px-3 py-2 text-sm" placeholder="Filter by action, for example reconciliation.completed" value={action} onChange={(event) => setAction(event.target.value)} />
      {events.isLoading ? <p>Loading audit events…</p> : null}
      {events.error ? <ErrorNote message={(events.error as Error).message} /> : null}
      <Panel>
        <table>
          <thead><tr><th>When</th><th>Action</th><th>Entity</th><th>Summary</th></tr></thead>
          <tbody>
            {events.data?.items.map((item) => (
              <tr key={item.id}>
                <td className="num text-xs">{item.created_at}</td>
                <td>{item.action}</td>
                <td className="text-xs">{item.entity_type}</td>
                <td className="num text-xs">{JSON.stringify(item.change_summary)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Panel>
    </div>
  );
}
