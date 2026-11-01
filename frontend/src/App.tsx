import type { ReactNode } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api, getToken } from "./api";
import { Shell } from "./components/Shell";
import { LoginPage } from "./pages/Login";
import { OverviewPage } from "./pages/Overview";
import { ReconciliationPage } from "./pages/Reconciliation";
import { RevenuePage } from "./pages/Revenue";
import { IngestionPage } from "./pages/Ingestion";
import { WarehousePage } from "./pages/Warehouse";
import { MigrationPage } from "./pages/Migration";
import { ReportsPage } from "./pages/Reports";
import { TradesPage } from "./pages/Trades";
import { AuditPage } from "./pages/Audit";
import { SettingsPage } from "./pages/Settings";

type Me = { full_name: string; email: string };

function Guard({ children }: { children: ReactNode }) {
  const token = getToken();
  const me = useQuery({ queryKey: ["me"], enabled: Boolean(token), queryFn: () => api<Me>("/api/v1/auth/me"), retry: false });
  if (!token) return <Navigate to="/login" replace />;
  if (me.isLoading) return <p className="p-8">Checking your session…</p>;
  if (me.error) return <Navigate to="/login" replace />;
  return <Shell name={me.data?.full_name || me.data?.email || "Signed in"}>{children}</Shell>;
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/" element={<Guard><OverviewPage /></Guard>} />
      <Route path="/reconciliation" element={<Guard><ReconciliationPage /></Guard>} />
      <Route path="/revenue" element={<Guard><RevenuePage /></Guard>} />
      <Route path="/ingestion" element={<Guard><IngestionPage /></Guard>} />
      <Route path="/warehouse" element={<Guard><WarehousePage /></Guard>} />
      <Route path="/migration" element={<Guard><MigrationPage /></Guard>} />
      <Route path="/reports" element={<Guard><ReportsPage /></Guard>} />
      <Route path="/trades" element={<Guard><TradesPage /></Guard>} />
      <Route path="/audit" element={<Guard><AuditPage /></Guard>} />
      <Route path="/settings" element={<Guard><SettingsPage /></Guard>} />
    </Routes>
  );
}
