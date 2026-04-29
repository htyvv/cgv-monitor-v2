import { useEffect, useState } from "react";
import { NavLink, Navigate, Route, Routes } from "react-router-dom";
import { Toaster } from "@/components/ui/sonner";
import { cn } from "@/lib/utils";
import AlarmCreate from "./pages/AlarmCreate";
import AlertHistory from "./pages/AlertHistory";
import Dashboard from "./pages/Dashboard";
import Settings from "./pages/Settings";
import { api, HealthInfo } from "./api";

const navItems = [
  { to: "/dashboard", label: "대시보드" },
  { to: "/alarm/new", label: "알람 만들기" },
  { to: "/alerts", label: "알림 이력" },
  { to: "/settings", label: "환경설정" },
];

export default function App() {
  // 헤더 우상단 backend 연결 표시 — 5초마다 갱신
  const [health, setHealth] = useState<HealthInfo | null>(null);
  const [healthErr, setHealthErr] = useState(false);
  useEffect(() => {
    const tick = async () => {
      try {
        const h = await api.health();
        setHealth(h);
        setHealthErr(false);
      } catch {
        setHealthErr(true);
      }
    };
    tick();
    const id = setInterval(tick, 5000);
    return () => clearInterval(id);
  }, []);

  const ok = !healthErr && !!health?.scheduler_running;

  return (
    <>
      <header
        data-testid="app-header"
        className="sticky top-0 z-20 border-b border-border/60 bg-background/85 backdrop-blur supports-[backdrop-filter]:bg-background/60"
      >
        <div className="mx-auto flex max-w-[1240px] items-center justify-between gap-6 px-7 py-3.5">
          <div className="flex shrink-0 items-center gap-3.5">
            <span className="grid h-7 w-7 place-items-center rounded-lg border border-[var(--border-strong)] bg-[var(--panel)]">
              <span className="h-1.5 w-1.5 rounded-full bg-primary" />
            </span>
            <span className="font-display text-[22px] tracking-tight whitespace-nowrap">
              cgv monitor
            </span>
            <span className="rounded border border-border px-1.5 py-0.5 font-mono text-[10px] uppercase tracking-[0.1em] text-[var(--text-3)]">
              v2
            </span>
          </div>
          <nav className="flex shrink-0 gap-1" data-testid="primary-nav">
            {navItems.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                className={({ isActive }) =>
                  cn(
                    "whitespace-nowrap rounded-lg border px-3 py-1.5 text-sm transition-colors",
                    isActive
                      ? "border-border bg-[var(--panel)] text-foreground"
                      : "border-transparent text-[var(--text-2)] hover:text-foreground"
                  )
                }
              >
                {item.label}
              </NavLink>
            ))}
          </nav>
          <div
            className="flex shrink-0 items-center gap-2 font-mono text-[11px] text-[var(--text-3)] whitespace-nowrap"
            data-testid="backend-status"
            data-state={ok ? "ok" : "down"}
          >
            <span
              className="h-1.5 w-1.5 rounded-full"
              style={{ background: ok ? "var(--ok)" : "var(--danger)" }}
            />
            backend · 9876
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-[1240px] px-7 py-7">
        <Routes>
          <Route path="/" element={<Navigate to="/dashboard" replace />} />
          <Route path="/dashboard" element={<Dashboard />} />
          <Route path="/alarm/new" element={<AlarmCreate />} />
          <Route path="/monitor/edit" element={<Navigate to="/alarm/new" replace />} />
          <Route path="/alerts" element={<AlertHistory />} />
          <Route path="/settings" element={<Settings />} />
        </Routes>
        <footer
          className="mt-10 flex items-center justify-between px-1 py-6 font-mono text-[11px] text-[var(--text-3)]"
        >
          <span>cgv-monitor v2 · localhost</span>
          <span data-testid="footer-clock">{health ? "scheduler 운영 중" : "—"}</span>
        </footer>
      </main>
      {/* bottom-right: 헤더 우측 액션(시작/정지/지금 폴링) 클릭을 toast 가 가로채지 않게 */}
      <Toaster richColors position="bottom-right" theme="dark" />
    </>
  );
}
