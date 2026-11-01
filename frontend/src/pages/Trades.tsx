import { useQuery } from "@tanstack/react-query";
import { api, money, percent } from "../api";
import { ErrorNote, PageTitle, Panel, Stat } from "../components/Shell";

type Summary = {
  trade_count: number;
  by_status: Record<string, number>;
  notional_by_asset_class: { asset_class: string; currency: string; notional: string }[];
  failed_settlements: number;
  delayed_trades: number;
  settlement_completion_rate: string | null;
  settlement_completion_rate_basis: string;
};
type Trade = { external_id: string; currency: string; notional: string; status: string; trade_date: string; settlement_date: string };

export function TradesPage() {
  const summary = useQuery({ queryKey: ["trade-summary"], queryFn: () => api<Summary>("/api/v1/trades/summary") });
  const trades = useQuery({ queryKey: ["trades"], queryFn: () => api<{ items: Trade[] }>("/api/v1/trades?page_size=20") });
  if (summary.isLoading) return <p>Loading trades…</p>;
  if (summary.error) return <ErrorNote message={(summary.error as Error).message} />;
  const data = summary.data!;
  return (
    <div>
      <PageTitle title="Trade analytics" detail="A small synthetic trade book for settlement completion, delays, and counterparty exposure. This is not an exchange connection or a regulatory trade report." />
      <div className="grid gap-4 md:grid-cols-4">
        <Stat label="Trades" value={String(data.trade_count)} />
        <Stat label="Settlement completion" value={percent(data.settlement_completion_rate)} note={data.settlement_completion_rate_basis} />
        <Stat label="Failed settlements" value={String(data.failed_settlements)} />
        <Stat label="Delayed trades" value={String(data.delayed_trades)} />
      </div>
      <Panel className="mt-4 p-4">
        <h2 className="text-sm font-semibold">Notional by asset class</h2>
        <ul className="mt-3 space-y-2 text-sm">
          {data.notional_by_asset_class.map((row) => (
            <li key={`${row.asset_class}-${row.currency}`} className="flex justify-between"><span>{row.asset_class} · {row.currency}</span><span className="num">{money(row.notional, row.currency)}</span></li>
          ))}
        </ul>
      </Panel>
      <Panel className="mt-4">
        <table>
          <thead><tr><th>Trade</th><th>Status</th><th>Trade date</th><th>Settlement date</th><th>Notional</th></tr></thead>
          <tbody>
            {trades.data?.items.map((row) => (
              <tr key={row.external_id}><td className="num">{row.external_id}</td><td>{row.status}</td><td>{row.trade_date}</td><td>{row.settlement_date}</td><td className="num">{money(row.notional, row.currency)}</td></tr>
            ))}
          </tbody>
        </table>
      </Panel>
    </div>
  );
}
