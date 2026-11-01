import type { ReactNode } from "react";
import { NavLink, useNavigate } from "react-router-dom";
import {
  BarChart3,
  BookOpen,
  ClipboardList,
  Database,
  FileSpreadsheet,
  Landmark,
  LogOut,
  Scale,
  Settings,
  Shield,
  Upload,
  Workflow,
} from "lucide-react";
import { clearToken } from "../api";

const links = [
  { to: "/", label: "Overview", icon: BarChart3 },
  { to: "/reconciliation", label: "Reconciliation", icon: Scale },
  { to: "/revenue", label: "Revenue assurance", icon: Shield },
  { to: "/ingestion", label: "Ingestion", icon: Upload },
  { to: "/warehouse", label: "Warehouse", icon: Database },
  { to: "/migration", label: "Migration", icon: Workflow },
  { to: "/reports", label: "Reporting", icon: FileSpreadsheet },
  { to: "/trades", label: "Trade analytics", icon: Landmark },
  { to: "/audit", label: "Audit trail", icon: ClipboardList },
  { to: "/settings", label: "Settings", icon: Settings },
];

export function Shell({ children, name }: { children: ReactNode; name: string }) {
  const navigate = useNavigate();
  return (
    <div className="min-h-screen bg-canvas text-ink md:grid md:grid-cols-[240px_1fr]">
      <aside className="bg-ink text-stone-100 md:min-h-screen">
        <div className="flex items-center gap-2 px-5 py-5">
          <BookOpen size={18} />
          <div>
            <div className="text-sm font-semibold tracking-wide">RegLedger</div>
            <div className="text-[11px] text-stone-400">Synthetic demonstration</div>
          </div>
        </div>
        <nav className="flex gap-1 overflow-x-auto px-3 pb-3 md:block md:space-y-1 md:px-3">
          {links.map((link) => (
            <NavLink
              key={link.to}
              to={link.to}
              end={link.to === "/"}
              className={({ isActive }) =>
                `flex items-center gap-2 whitespace-nowrap rounded-md px-3 py-2 text-sm ${isActive ? "bg-white/10 text-white" : "text-stone-300 hover:bg-white/5"}`
              }
            >
              <link.icon size={16} />
              {link.label}
            </NavLink>
          ))}
        </nav>
      </aside>
      <div>
        <header className="flex flex-col gap-2 border-b border-line bg-card px-4 py-3 sm:flex-row sm:items-center sm:justify-between md:px-6">
          <p className="text-sm leading-5 text-stone-600">Business date 15 April 2026 · figures are currency-specific and calculated by the ledger</p>
          <button
            className="inline-flex items-center gap-2 text-sm text-stone-700"
            onClick={() => {
              clearToken();
              navigate("/login");
            }}
          >
            <LogOut size={15} />
            {name}
          </button>
        </header>
        <main className="px-4 py-6 md:px-8">{children}</main>
      </div>
    </div>
  );
}

export function PageTitle({ title, detail }: { title: string; detail: string }) {
  return (
    <div className="mb-6">
      <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
      <p className="mt-1 max-w-3xl text-sm text-stone-600">{detail}</p>
    </div>
  );
}

export function Panel({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <section className={`rounded-xl border border-line bg-card shadow-sm ${className}`}>{children}</section>;
}

export function Stat({ label, value, note }: { label: string; value: string; note?: string }) {
  return (
    <Panel className="p-4">
      <div className="text-xs uppercase tracking-wide text-stone-500">{label}</div>
      <div className="num mt-2 text-xl font-medium">{value}</div>
      {note ? <p className="mt-2 text-xs leading-5 text-stone-500">{note}</p> : null}
    </Panel>
  );
}

export function Pill({ children, tone = "neutral" }: { children: ReactNode; tone?: "neutral" | "good" | "warn" | "bad" }) {
  const tones = {
    neutral: "bg-stone-100 text-stone-700",
    good: "bg-emerald-50 text-moss",
    warn: "bg-amber-50 text-amber",
    bad: "bg-red-50 text-clay",
  };
  return <span className={`inline-flex rounded-full px-2 py-0.5 text-xs font-medium ${tones[tone]}`}>{children}</span>;
}

export function toneFor(value: string): "neutral" | "good" | "warn" | "bad" {
  if (["matched", "succeeded", "approved", "resolved"].includes(value)) return "good";
  if (["timing_difference", "legitimate_adjustment", "pending_settlement", "dry_run", "partially_matched"].includes(value)) return "warn";
  if (["potential_exposure", "confirmed_loss", "failed", "outside_tolerance", "unmatched"].includes(value)) return "bad";
  return "neutral";
}

export function ErrorNote({ message }: { message: string }) {
  return <Panel className="p-4 text-sm text-clay">{message}</Panel>;
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="p-6 text-sm text-stone-500">{children}</p>;
}
