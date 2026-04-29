/* v3 알림 이력 페이지 — 탭 2개 (발사된 알림 / 카탈로그 변경) */
import { useEffect, useState } from "react";
import { AlertTriangle } from "lucide-react";
import {
  Alert as AlertBox,
  AlertDescription,
  AlertTitle,
} from "@/components/ui/alert";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";
import { SectionTitle, fmt } from "@/components/v3";
import { api, Alert as AlertT, CatalogChange, Monitor } from "../api";

type Tab = "alerts" | "changes";

const ALERT_LABEL: Record<string, string> = {
  date_extension: "날짜 확장",
  new_show: "새 회차",
  warn_partial: "부분 캡처 경고",
  partial_warn: "부분 캡처 경고",
  heartbeat_ok: "정상 점검",
  heartbeat_warn: "이상 감지",
  startup: "시작",
  alarm_fail: "알림 실패",
  sold_out: "매진 임박",
};

const CHANGE_LABEL: Record<string, string> = {
  added: "추가됨",
  removed: "제거됨",
  renamed: "이름변경",
};

const ENTITY_LABEL: Record<string, string> = {
  site: "극장",
  movie: "영화",
  category: "카테고리",
};

function colorForAlert(k: string) {
  if (k === "date_extension" || k === "new_show" || k === "heartbeat_ok") return "var(--ok)";
  if (k.includes("warn") || k === "sold_out") return "var(--warn)";
  if (k === "startup") return "oklch(0.7 0.16 240)";
  if (k === "alarm_fail" || k === "heartbeat_warn") return "var(--danger)";
  return "var(--text-2)";
}

function colorForChange(t: string) {
  if (t === "added") return "var(--ok)";
  if (t === "removed") return "var(--danger)";
  return "var(--warn)";
}

export default function AlertHistory() {
  const [tab, setTab] = useState<Tab>("alerts");
  const [monitors, setMonitors] = useState<Monitor[]>([]);
  const [alerts, setAlerts] = useState<AlertT[]>([]);
  const [changes, setChanges] = useState<CatalogChange[]>([]);
  const [err, setErr] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    (async () => {
      try {
        const ms = await api.listMonitors();
        setMonitors(ms);
        const [als, chs] = await Promise.all([
          ms.length ? api.monitorAlerts(ms[0].id, 50) : Promise.resolve([] as AlertT[]),
          api.changes(30),
        ]);
        setAlerts(als);
        setChanges(chs);
      } catch (e: any) {
        setErr(String(e.message || e));
      } finally {
        setLoading(false);
      }
    })();
  }, []);

  if (err)
    return (
      <AlertBox variant="destructive">
        <AlertTriangle className="h-4 w-4" />
        <AlertTitle>오류</AlertTitle>
        <AlertDescription>{err}</AlertDescription>
      </AlertBox>
    );

  if (loading)
    return (
      <div className="space-y-4">
        <Skeleton className="h-10 w-full" />
        <Skeleton className="h-64 w-full" />
      </div>
    );

  return (
    <div className="flex flex-col gap-6" data-testid="alert-history-root">
      <SectionTitle
        kicker="HISTORY"
        title="알림 이력"
        sub="발사된 알림과 CGV 카탈로그 변경 기록을 확인할 수 있어요."
      />

      {/* Tabs */}
      <div
        className="flex gap-1 border-b border-border"
        role="tablist"
        data-testid="history-tabs"
      >
        {([
          { id: "alerts", label: "발사된 알림", count: alerts.length },
          { id: "changes", label: "카탈로그 변경", count: changes.length },
        ] as const).map((t) => (
          <button
            key={t.id}
            role="tab"
            aria-selected={tab === t.id}
            onClick={() => setTab(t.id)}
            data-testid={`history-tab-${t.id}`}
            className={cn(
              "-mb-px border-b-2 px-5 py-3 text-[13px] font-medium transition-colors",
              tab === t.id
                ? "border-primary text-foreground"
                : "border-transparent text-[var(--text-2)] hover:text-foreground"
            )}
          >
            {t.label}{" "}
            <span className="ml-1.5 font-mono text-[11px] text-[var(--text-3)]">
              {t.count}
            </span>
          </button>
        ))}
      </div>

      {tab === "alerts" && (
        <div
          className="overflow-hidden rounded-[14px] border border-border bg-[var(--panel)]"
          data-testid="history-alerts"
        >
          {alerts.length === 0 ? (
            <div className="px-6 py-12 text-center text-[13px] text-[var(--text-2)]">
              {monitors.length === 0
                ? "등록된 알람이 없습니다. 먼저 알람을 만들어 주세요."
                : "아직 발사된 알림이 없습니다. 첫 변화가 감지되면 여기에 기록됩니다."}
            </div>
          ) : (
            alerts.map((a, i) => (
              <div
                key={a.id}
                className={cn(
                  "grid items-center gap-5 px-6 py-4",
                  i < alerts.length - 1 && "border-b border-border"
                )}
                style={{ gridTemplateColumns: "120px 110px 1fr auto" }}
                data-testid="alert-row"
              >
                <div className="font-mono text-[11px] text-[var(--text-3)]">
                  <div>{fmt.fullTime(a.ts)}</div>
                  <div className="mt-0.5">{fmt.ago(a.ts)}</div>
                </div>
                <KindChip kind={a.kind} />
                <div className="min-w-0">
                  <div className="text-[14px] font-medium">{a.title}</div>
                  <div className="mt-0.5 truncate text-[12px] text-[var(--text-2)]">
                    {a.body}
                  </div>
                </div>
                <div
                  className="flex items-center gap-1.5 text-[11px] whitespace-nowrap"
                  style={{ color: a.sent ? "var(--ok)" : "var(--danger)" }}
                >
                  <span>{a.sent ? "✓" : "✗"}</span>
                  <span>{a.sent ? "전송됨" : "실패"}</span>
                </div>
              </div>
            ))
          )}
        </div>
      )}

      {tab === "changes" && (
        <div
          className="overflow-hidden rounded-[14px] border border-border bg-[var(--panel)]"
          data-testid="history-changes"
        >
          {changes.length === 0 ? (
            <div className="px-6 py-12 text-center text-[13px] text-[var(--text-2)]">
              아직 기록된 카탈로그 변경이 없습니다. 매일 04:00 갱신 시 변경이 발견되면 표시됩니다.
            </div>
          ) : (
            changes.map((c, i) => (
              <div
                key={c.id}
                className={cn(
                  "grid items-center gap-5 px-6 py-4",
                  i < changes.length - 1 && "border-b border-border"
                )}
                style={{ gridTemplateColumns: "140px 80px 100px 1fr" }}
                data-testid="change-row"
              >
                <div className="font-mono text-[11px] text-[var(--text-3)]">
                  {fmt.fullTime(c.ts)}
                </div>
                <div className="text-[12px] text-[var(--text-2)]">
                  {ENTITY_LABEL[c.entity_type] || c.entity_type}
                </div>
                <ChangeChip type={c.change_type} />
                <div className="text-[13px]">
                  {c.change_type === "renamed" ? (
                    <>
                      <span className="text-[var(--text-3)] line-through">
                        {c.old_value}
                      </span>{" "}
                      → <strong>{c.new_value}</strong>
                    </>
                  ) : (
                    c.new_value || c.old_value
                  )}
                  <span className="ml-2.5 font-mono text-[11px] text-[var(--text-3)]">
                    #{c.entity_id}
                  </span>
                </div>
              </div>
            ))
          )}
        </div>
      )}
    </div>
  );
}

function KindChip({ kind }: { kind: string }) {
  const tone = colorForAlert(kind);
  return (
    <span
      className="inline-flex items-center justify-center gap-1.5 rounded-full px-2.5 py-1 text-[11px] font-medium"
      style={{
        background: `color-mix(in oklch, ${tone} 15%, transparent)`,
        border: `1px solid color-mix(in oklch, ${tone} 30%, transparent)`,
        color: tone,
      }}
      data-testid="kind-chip"
      data-kind={kind}
    >
      <span className="h-1.5 w-1.5 rounded-full" style={{ background: tone }} />
      {ALERT_LABEL[kind] || kind}
    </span>
  );
}

function ChangeChip({ type }: { type: string }) {
  const tone = colorForChange(type);
  return (
    <span
      className="inline-flex items-center justify-center rounded-full px-2.5 py-0.5 text-[11px] font-medium"
      style={{
        background: `color-mix(in oklch, ${tone} 15%, transparent)`,
        color: tone,
      }}
      data-testid="change-chip"
    >
      {CHANGE_LABEL[type] || type}
    </span>
  );
}
