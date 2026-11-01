import { useQuery } from "@tanstack/react-query";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, money, percent } from "../api";
import { ErrorNote, PageTitle, Stat } from "../components/Shell";

type CurrencyRow = {
  currency: string;
  payment_volume: string;
  reconciled_value: string;
  unreconciled_value: string;
  potential_exposure: string;
  confirmed_loss: string;
  match_rate: string | null;
  match_rate_numerator: string;
  match_rate_denominator: string;
  match_rate_basis: string;
};

type Dashboard = {
  currencies: CurrencyRow[];
  open_exceptions: number;
  trend: { week: string; currency: string; payment_volume: string }[];
  note: string;
  reconciliation_run_id: string | null;
};

export function OverviewPage() {
  const query = useQuery({ queryKey: ["dashboard"], queryFn: () => api<Dashboard>("/api/v1/dashboard?period_start=2026-01-01&period_end=2026-04-30") });
  if (query.isLoading) return <p>Loading the ledger…</p>;
  if (query.error) return <ErrorNote message={(query.error as Error).message} />;
  const data = query.data!;
  const gbp = data.currencies.find((row) => row.currency === "GBP");
  const trend = data.trend.filter((row) => row.currency === "GBP").map((row) => ({ week: row.week, volume: Number(row.payment_volume) }));
  return (
    <div>
      <PageTitle title="Executive overview" detail="1 January 2026 to 30 April 2026. Percentages use the denominator printed on each card. Confirmed loss stays at zero until someone writes a case off." />
      {!data.reconciliation_run_id ? <ErrorNote message="No successful reconciliation has been stored yet." /> : null}
      <div className="grid gap-4 md:grid-cols-4">
        <Stat label="GBP payment volume" value={money(gbp?.payment_volume, "GBP")} note="Captured payments in the period." />
        <Stat label="Reconciled invoice value" value={money(gbp?.reconciled_value, "GBP")} note="Allocated amount on matched and partial invoice results." />
        <Stat label="Unreconciled invoice value" value={money(gbp?.unreconciled_value, "GBP")} note="Open invoice difference, including items that are not yet losses." />
        <Stat label="Match rate" value={percent(gbp?.match_rate)} note={gbp ? `${money(gbp.match_rate_numerator, "GBP")} of ${money(gbp.match_rate_denominator, "GBP")}. ${gbp.match_rate_basis}` : ""} />
        <Stat label="Potential exposure" value={money(gbp?.potential_exposure, "GBP")} note="Missing collections, short settlements, excess fees, and missing bank credits." />
        <Stat label="Confirmed loss" value={money(gbp?.confirmed_loss, "GBP")} note="Only written-off revenue exposure." />
        <Stat label="Open exceptions" value={String(data.open_exceptions)} note="Open and under investigation, all currencies." />
      </div>
      <div className="mt-6 grid gap-4 lg:grid-cols-[2fr_1fr]">
        <section className="rounded-xl border border-line bg-card p-4">
          <h2 className="mb-4 text-sm font-semibold">GBP captured volume by week</h2>
          <div className="h-72">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={trend}>
                <CartesianGrid stroke="#e3dcd2" vertical={false} />
                <XAxis dataKey="week" tick={{ fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip formatter={(value) => money(Number(value), "GBP")} />
                <Bar dataKey="volume" fill="#0f6e68" radius={[3, 3, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </section>
        <section className="rounded-xl border border-line bg-card p-4">
          <h2 className="text-sm font-semibold">Other currencies</h2>
          <p className="mt-2 text-sm text-stone-600">{data.note}</p>
          <ul className="mt-4 space-y-3 text-sm">
            {data.currencies.filter((row) => row.currency !== "GBP").map((row) => (
              <li key={row.currency} className="flex justify-between border-b border-line pb-2">
                <span>{row.currency} volume</span>
                <span className="num">{money(row.payment_volume, row.currency)}</span>
              </li>
            ))}
          </ul>
        </section>
      </div>
    </div>
  );
}
