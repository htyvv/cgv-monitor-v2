/* v3 Dashboard.
 * 우선순위:
 *   1) Status Hero  — 무엇을 감시 중인지 한 눈에 + 액션
 *   2) Heartbeat    — 최근 30회 도트 그리드
 *   3) Showtimes by date — 날짜 그룹 + 회차 카드
 *   4) Recent alerts (top3) + System panel
 */
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import {
  AlertTriangle,
  ArrowRight,
  BellOff,
  BellRing,
  Pause,
  Play,
  RefreshCw,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Alert as AlertBox,
  AlertDescription,
  AlertTitle,
} from "@/components/ui/alert";
import { Kicker, StatCell, fmt } from "@/components/v3";
import { cn } from "@/lib/utils";
import { api, Alert as AlertRow, HealthInfo, Monitor, MonitorRun } from "../api";
import { useHealth } from "../contexts/HealthContext";

type Show = {
  date: string;
  time: string;
  hall: string;
  prod_name: string;
  free: number;
  total: number;
};

export default function Dashboard() {
  const { health } = useHealth();
  const [active, setActive] = useState<Monitor | null>(null);
  const [runs, setRuns] = useState<MonitorRun[]>([]);
  const [shows, setShows] = useState<Show[]>([]);
  const [showsTs, setShowsTs] = useState<string | null>(null);
  const [alerts, setAlerts] = useState<AlertRow[]>([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  // "다음 확인까지" 카운트다운 (poll_interval_sec 기반, 마지막 성공 from now)
  const [now, setNow] = useState(Date.now());
  // Cached monitor ID to enable parallel fetching
  const cachedIdRef = useRef<number | null>(null);

  const refresh = async () => {
    try {
      setErr(null);

      // If we have a cached ID, fetch everything in parallel
      if (cachedIdRef.current !== null) {
        const id = cachedIdRef.current;
        const [ms, detailed, rs, ls, alertList] = await Promise.all([
          api.listMonitors(),
          api.getMonitor(id),
          api.monitorRuns(id, 30),
          api.latestShows(id),
          api.monitorAlerts(id, 10),
        ]);

        // Verify the monitor still exists
        if (ms.length > 0 && ms[0].id === id) {
          setActive(detailed);
          setRuns(rs);
          setShows(ls.shows);
          setShowsTs(ls.ts);
          setAlerts(alertList);
        } else {
          // Monitor was deleted or changed, reset cache and retry
          cachedIdRef.current = null;
          await refresh();
          return;
        }
      } else {
        // No cached ID, fetch monitors first
        const ms = await api.listMonitors();
        if (ms.length > 0) {
          const id = ms[0].id;
          cachedIdRef.current = id;
          const [detailed, rs, ls, alertList] = await Promise.all([
            api.getMonitor(id),
            api.monitorRuns(id, 30),
            api.latestShows(id),
            api.monitorAlerts(id, 10),
          ]);
          setActive(detailed);
          setRuns(rs);
          setShows(ls.shows);
          setShowsTs(ls.ts);
          setAlerts(alertList);
        } else {
          setActive(null);
          setRuns([]);
          setShows([]);
          setShowsTs(null);
          setAlerts([]);
        }
      }
    } catch (e: any) {
      setErr(String(e.message || e));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    refresh();
    const t = setInterval(refresh, 5000);
    const c = setInterval(() => setNow(Date.now()), 1000);
    return () => {
      clearInterval(t);
      clearInterval(c);
    };
  }, []);

  const toggle = async () => {
    if (!active || busy) return;
    setBusy(true);
    try {
      if (active.active) await api.stopMonitor(active.id);
      else await api.startMonitor(active.id);
      await refresh();
    } finally {
      setBusy(false);
    }
  };

  const pollTimerRef = useRef<number | null>(null);
  useEffect(() => {
    return () => {
      if (pollTimerRef.current !== null) window.clearTimeout(pollTimerRef.current);
    };
  }, []);

  const pollNow = async () => {
    if (!active || busy) return;
    setBusy(true);
    try {
      await api.pollNow(active.id);
    } catch (e: any) {
      const msg = String(e.message || e);
      if (msg.includes("409")) {
        toast.error("일시정지 상태에서는 확인할 수 없어요. 먼저 '감시 시작'을 누르세요.");
      } else {
        toast.error(`확인 요청 실패: ${msg}`);
      }
      setBusy(false);
      return;
    }
    toast.info("확인 시작 — 약 16초 후 결과가 반영됩니다");
    if (pollTimerRef.current !== null) window.clearTimeout(pollTimerRef.current);
    pollTimerRef.current = window.setTimeout(async () => {
      pollTimerRef.current = null;
      try {
        await refresh();
      } finally {
        setBusy(false);
      }
    }, 17_000);
  };

  if (err)
    return (
      <div data-testid="dashboard-root" data-state="error">
        <AlertBox variant="destructive" data-testid="backend-err">
          <AlertTriangle className="h-4 w-4" />
          <AlertTitle>백엔드 연결 실패</AlertTitle>
          <AlertDescription className="space-y-1">
            <div>{err}</div>
            <div className="text-xs opacity-80">
              backend가 9876 포트에서 실행 중인지 확인하세요. (<code>python -m app.main</code>)
            </div>
          </AlertDescription>
        </AlertBox>
      </div>
    );

  if (loading)
    return (
      <div className="space-y-4" data-testid="dashboard-root" data-state="loading">
        <Skeleton className="h-48 w-full" />
        <Skeleton className="h-32 w-full" />
        <Skeleton className="h-64 w-full" />
      </div>
    );

  if (!active)
    return (
      <div data-testid="dashboard-root" data-state="empty">
        <Card data-testid="dashboard-empty">
          <CardHeader>
            <CardTitle className="font-display text-2xl">아직 알람이 없어요</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3 text-sm text-[var(--text-2)]">
            <p>상단 메뉴의 <strong>알람 만들기</strong>에서 첫 알람을 등록하세요.</p>
          </CardContent>
        </Card>
      </div>
    );

  const armed = active.active;
  const successRuns = runs.filter((r) => r.status === "success").length;
  const lastRun = runs[0];

  // "다음 확인까지" — last success ts + poll_interval_sec 기반
  const lastSuccessTs = runs.find((r) => r.status === "success")?.ts;
  let countdown: number | null = null;
  if (armed && lastSuccessTs) {
    const target = new Date(lastSuccessTs).getTime() + active.poll_interval_sec * 1000;
    const remain = Math.max(0, Math.floor((target - now) / 1000));
    countdown = remain;
  }

  // 회차 by date
  const byDate: Record<string, Show[]> = {};
  for (const s of shows) {
    if (!s.date) continue;
    (byDate[s.date] ??= []).push(s);
  }
  const dates = Object.keys(byDate).sort();

  // Last alert
  const lastAlert = alerts[0];

  const ntfyTopic = (health?.settings.ntfy_topic || "").trim();

  return (
    <div className="flex flex-col gap-5" data-testid="dashboard-root" data-state="ready">
      {/* ─── ntfy 미설정 경고 배너 ─────────────────────
       * 알림 채널이 비어있으면 사용자가 화면만 보고 있어야 함 — 폰 푸시가 안 옴.
       * 가장 눈에 띄는 위치(Hero 위)에 빨간 배너로 노출하고
       * '환경설정' 으로 1-click 이동.
       */}
      <NtfyStatusBanner topic={ntfyTopic} />

      {/* ─── Status Hero ─────────────────────────────── */}
      <div
        className="card stripe-bg relative overflow-hidden rounded-[14px] border border-border bg-[var(--panel)] px-8 py-7"
        data-testid="status-hero"
        data-armed={armed ? "true" : "false"}
      >
        <div className="grid grid-cols-[1fr_auto] items-start gap-8">
          <div>
            <Kicker>현재 알람</Kicker>
            <div
              className="mt-1.5 text-[38px] font-semibold leading-none tracking-tight"
              data-testid="hero-movie"
            >
              {active.movie_name || active.name}
            </div>
            <div className="mt-2.5 flex flex-wrap items-center gap-x-4 gap-y-1 text-[14px] text-[var(--text-2)]">
              <span>{active.site_name}</span>
              <span className="opacity-40">·</span>
              <span className="inline-flex items-center gap-1.5 rounded-full border border-[var(--border-strong)] px-2 py-0.5 text-[11px] text-foreground">
                <span className="h-1 w-1 rounded-full bg-primary" />
                {active.category_name || "전체 관"}
              </span>
              {active.last_snapshot && (
                <>
                  <span className="opacity-40">·</span>
                  <span className="font-mono text-[12px]">
                    {active.last_snapshot.n_dates}일치 / {active.last_snapshot.n_shows}회차 추적 중
                  </span>
                </>
              )}
              <span className="opacity-40">·</span>
              <NtfyChip topic={ntfyTopic} />
            </div>
          </div>
          <div className="flex flex-col items-end gap-3.5">
            <div className="flex items-center gap-2.5" data-testid="hero-state">
              {armed ? (
                <>
                  <span className="pulse-dot" />
                  <span className="text-[14px] font-semibold tracking-wide">감시 중</span>
                </>
              ) : (
                <>
                  <span className="h-2.5 w-2.5 rounded-sm bg-[var(--text-3)]" />
                  <span className="text-[14px] font-semibold tracking-wide text-[var(--text-3)]">
                    일시정지
                  </span>
                </>
              )}
            </div>
            <div className="flex gap-2">
              <Button
                variant="outline"
                size="sm"
                onClick={pollNow}
                disabled={busy || !armed}
                title={
                  !armed
                    ? "일시정지 상태입니다. 먼저 '감시 시작'을 누르세요."
                    : busy
                      ? "확인 진행 중 (약 16초)"
                      : "지금 1회 확인"
                }
                data-testid="btn-poll-now"
              >
                <RefreshCw className={cn("mr-1 h-3 w-3", busy && "animate-spin")} />
                {busy ? "확인 중..." : "지금 확인"}
              </Button>
              <Button
                variant={armed ? "outline" : "default"}
                size="sm"
                onClick={toggle}
                disabled={busy}
                data-testid="btn-toggle"
              >
                {armed ? (
                  <>
                    <Pause className="mr-1 h-3 w-3" /> 일시정지
                  </>
                ) : (
                  <>
                    <Play className="mr-1 h-3 w-3" /> 감시 시작
                  </>
                )}
              </Button>
            </div>
          </div>
        </div>

        <div className="mt-7 grid grid-cols-2 gap-6 border-t border-border pt-5 sm:grid-cols-4">
          <StatCell
            label="다음 확인까지"
            mono
            accent={armed && countdown !== null && countdown < 5}
            value={
              !armed
                ? "—"
                : countdown === null
                  ? "—"
                  : `${countdown}초`
            }
          />
          <StatCell
            label="마지막 가능일"
            mono
            value={
              active.last_snapshot?.last_date
                ? fmt.date(active.last_snapshot.last_date)
                : "—"
            }
            sub={
              active.last_snapshot
                ? `${active.last_snapshot.n_dates}일치 추적`
                : undefined
            }
          />
          <StatCell
            label="최근 30회 성공률"
            mono
            value={runs.length ? `${Math.round((successRuns / runs.length) * 100)}%` : "—"}
            sub={runs.length ? `${successRuns}건 성공 / ${runs.length}건` : undefined}
          />
          <StatCell
            label="마지막 알림"
            value={lastAlert ? fmt.ago(lastAlert.ts) : "없음"}
            sub={lastAlert?.title}
          />
        </div>
      </div>

      {/* ─── Activity strip (heartbeat) ─────────────── */}
      {runs.length > 0 && (
        <Card data-testid="activity-strip">
          <CardHeader className="flex flex-row items-baseline justify-between space-y-0 pb-3">
            <div>
              <CardTitle className="text-[14px] font-semibold">최근 작동 기록</CardTitle>
              <div className="mt-0.5 text-[12px] text-[var(--text-2)]">
                최근 {runs.length}회 확인 · 좌→우 시간순
              </div>
            </div>
            <div className="flex gap-3.5 font-mono text-[11px] text-[var(--text-3)]">
              <span>
                <span
                  className="mr-1.5 inline-block h-2 w-2 rounded-sm align-middle"
                  style={{ background: "var(--ok)" }}
                />
                성공 {runs.filter((r) => r.status === "success").length}
              </span>
              <span>
                <span
                  className="mr-1.5 inline-block h-2 w-2 rounded-sm align-middle"
                  style={{ background: "var(--warn)" }}
                />
                건너뜀 {runs.filter((r) => r.status === "partial_skip").length}
              </span>
              <span>
                <span
                  className="mr-1.5 inline-block h-2 w-2 rounded-sm align-middle"
                  style={{ background: "var(--danger)" }}
                />
                실패 {runs.filter((r) => r.status === "fail").length}
              </span>
            </div>
          </CardHeader>
          <CardContent>
            <div
              className="grid gap-1.5"
              style={{ gridTemplateColumns: "repeat(30, 1fr)" }}
              data-testid="heartbeat-grid"
            >
              {[...runs].reverse().map((r, i) => {
                const tone =
                  r.status === "success"
                    ? "var(--ok)"
                    : r.status === "partial_skip"
                      ? "var(--warn)"
                      : "var(--danger)";
                return (
                  <div
                    key={r.id}
                    title={`#${i + 1} ${r.status} · ${r.shows_count}회차 · ${r.cycle_dur_sec}s`}
                    className="h-7 rounded-sm"
                    style={{
                      background: tone,
                      opacity: 0.35 + (i / runs.length) * 0.65,
                    }}
                    data-status={r.status}
                  />
                );
              })}
            </div>
          </CardContent>
        </Card>
      )}

      {/* ─── Showtimes by date + side panels ─────────── */}
      <div className="grid gap-5 lg:grid-cols-[1.4fr_1fr]">
        <ShowsTimeline shows={shows} byDate={byDate} dates={dates} ts={showsTs} />
        <div className="flex flex-col gap-5">
          <RecentAlerts alerts={alerts.slice(0, 3)} health={health} />
          <SystemPanel health={health} active={active} />
        </div>
      </div>
    </div>
  );
}

function ShowsTimeline({
  shows,
  byDate,
  dates,
  ts,
}: {
  shows: Show[];
  byDate: Record<string, Show[]>;
  dates: string[];
  ts: string | null;
}) {
  if (shows.length === 0) {
    return (
      <Card data-testid="shows-empty">
        <CardHeader>
          <CardTitle className="text-[14px] font-semibold">회차별 잔여석</CardTitle>
        </CardHeader>
        <CardContent className="text-[13px] text-[var(--text-2)]">
          아직 회차 정보가 없습니다. 첫 확인이 끝나면 표시됩니다.
        </CardContent>
      </Card>
    );
  }

  return (
    <Card data-testid="shows-timeline">
      <CardHeader className="flex flex-row items-baseline justify-between space-y-0 pb-4">
        <div>
          <CardTitle className="text-[14px] font-semibold">회차별 잔여석</CardTitle>
          <div className="mt-0.5 text-[12px] text-[var(--text-2)]">
            {shows.length}회차 · {dates.length}일치
            {ts && ` · ${fmt.fullTime(ts)} 기준`}
          </div>
        </div>
        <div className="font-mono text-[11px] text-[var(--text-3)]">매진 임박 ← → 여유</div>
      </CardHeader>
      <CardContent className="flex flex-col gap-3.5">
        {dates.map((d) => (
          <div
            key={d}
            className="grid items-center gap-5"
            style={{ gridTemplateColumns: "80px 1fr" }}
            data-testid={`shows-row-${d}`}
          >
            <div className="font-mono text-[13px] text-[var(--text-2)]">{fmt.date(d)}</div>
            <div className="flex flex-wrap gap-2">
              {byDate[d].map((s, i) => {
                const pct = s.total > 0 ? (s.free / s.total) * 100 : 0;
                const tone =
                  pct < 20
                    ? "var(--danger)"
                    : pct < 50
                      ? "var(--warn)"
                      : "var(--ok)";
                return (
                  <div
                    key={i}
                    className="flex min-w-[92px] flex-col items-start rounded-lg border border-border bg-[var(--panel-2)] px-3 py-2"
                  >
                    <div className="font-mono text-[12px] text-[var(--text-2)]">
                      {fmt.time(s.time)}
                    </div>
                    <div className="mt-0.5 flex items-baseline gap-1">
                      <span
                        className="font-mono text-[14px] font-semibold"
                        style={{ color: tone }}
                      >
                        {s.free}
                      </span>
                      <span className="font-mono text-[10px] text-[var(--text-3)]">
                        /{s.total}
                      </span>
                    </div>
                    <div className="mt-1.5 h-[3px] w-full overflow-hidden rounded-full bg-[oklch(0_0_0/0.3)]">
                      <div
                        className="h-full"
                        style={{
                          width: `${100 - pct}%`,
                          background: tone,
                          opacity: 0.85,
                        }}
                      />
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        ))}
      </CardContent>
    </Card>
  );
}

function NtfyStatusBanner({ topic }: { topic: string }) {
  if (topic) return null;
  return (
    <Link
      to="/settings#section-channel"
      data-testid="ntfy-banner-unset"
      className="group flex items-center justify-between gap-4 rounded-[14px] border border-[oklch(0.66_0.22_25/0.4)] bg-[oklch(0.66_0.22_25/0.10)] px-5 py-4 transition-colors hover:bg-[oklch(0.66_0.22_25/0.16)]"
    >
      <div className="flex items-center gap-3">
        <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-[oklch(0.66_0.22_25/0.18)]">
          <BellOff className="h-4 w-4 text-[var(--danger)]" />
        </span>
        <div>
          <div className="text-[14px] font-semibold text-[var(--danger)]">
            폰 알림 채널이 설정되지 않았습니다
          </div>
          <div className="mt-0.5 text-[12px] text-[var(--text-2)]">
            새 회차가 떠도 폰으로 알림이 가지 않습니다 — ntfy 토픽을 설정해주세요.
          </div>
        </div>
      </div>
      <span className="flex shrink-0 items-center gap-1.5 rounded-md border border-[oklch(0.66_0.22_25/0.4)] bg-background/60 px-3 py-1.5 text-[12px] font-medium text-[var(--danger)] transition-transform group-hover:translate-x-0.5">
        환경설정에서 등록하기
        <ArrowRight className="h-3 w-3" />
      </span>
    </Link>
  );
}

function NtfyChip({ topic }: { topic: string }) {
  if (topic) {
    return (
      <span
        className="inline-flex items-center gap-1.5 rounded-full border border-[oklch(0.78_0.16_165/0.4)] bg-[oklch(0.78_0.16_165/0.12)] px-2 py-0.5 font-mono text-[11px] text-[var(--ok)]"
        title={`ntfy.sh/${topic}`}
        data-testid="ntfy-chip"
        data-state="set"
      >
        <BellRing className="h-3 w-3" />
        ntfy/{topic.length > 16 ? topic.slice(0, 14) + "…" : topic}
      </span>
    );
  }
  return (
    <Link
      to="/settings#section-channel"
      className="inline-flex items-center gap-1.5 rounded-full border border-[oklch(0.66_0.22_25/0.4)] bg-[oklch(0.66_0.22_25/0.10)] px-2 py-0.5 font-mono text-[11px] text-[var(--danger)] hover:bg-[oklch(0.66_0.22_25/0.18)]"
      data-testid="ntfy-chip"
      data-state="unset"
    >
      <BellOff className="h-3 w-3" />
      ntfy 미설정
    </Link>
  );
}

function RecentAlerts({
  alerts,
  health,
}: {
  alerts: AlertRow[];
  health: HealthInfo | null;
}) {
  const colorFor = (k: string) =>
    k === "date_extension" || k === "new_show"
      ? "var(--ok)"
      : k.includes("warn")
        ? "var(--warn)"
        : k === "heartbeat_ok"
          ? "var(--text-3)"
          : "var(--text-2)";

  return (
    <Card data-testid="recent-alerts">
      <CardHeader className="flex flex-row items-baseline justify-between space-y-0 pb-4">
        <CardTitle className="text-[14px] font-semibold">최근 알림</CardTitle>
        <div className="font-mono text-[11px] text-[var(--text-3)]">
          {health?.settings.ntfy_topic
            ? `ntfy.sh/${health.settings.ntfy_topic}`
            : "ntfy 미설정"}
        </div>
      </CardHeader>
      <CardContent>
        {alerts.length === 0 ? (
          <div className="text-[13px] text-[var(--text-2)]">아직 발사된 알림이 없어요.</div>
        ) : (
          <div className="flex flex-col gap-3.5">
            {alerts.map((a) => (
              <div
                key={a.id}
                className="grid items-start gap-3"
                style={{ gridTemplateColumns: "auto 1fr auto" }}
              >
                <div
                  className="mt-1.5 h-2 w-2 rounded-full"
                  style={{ background: colorFor(a.kind) }}
                />
                <div>
                  <div className="text-[13px] font-medium">{a.title}</div>
                  <div className="mt-0.5 text-[12px] text-[var(--text-2)]">{a.body}</div>
                </div>
                <div className="font-mono text-[11px] text-[var(--text-3)] whitespace-nowrap">
                  {fmt.ago(a.ts)}
                </div>
              </div>
            ))}
          </div>
        )}
      </CardContent>
    </Card>
  );
}

function SystemPanel({
  health,
  active,
}: {
  health: HealthInfo | null;
  active: Monitor | null;
}) {
  return (
    <div
      className="rounded-[14px] border border-border p-6"
      data-testid="system-panel"
    >
      <div className="mb-4 text-[14px] font-semibold">시스템</div>
      <div className="flex flex-col gap-2.5">
        <Kv k="스케줄러" v={
          <span style={{ color: health?.scheduler_running ? "var(--ok)" : "var(--danger)" }}>
            ● {health?.scheduler_running ? "작동 중" : "중지됨"}
          </span>
        } />
        <Kv k="활성 알람" v={`${health?.active_monitors ?? 0}개`} />
        <Kv
          k={`알림 채널 (${health?.settings.ntfy_topic_set ? "ntfy" : "없음"})`}
          v={
            health?.settings.ntfy_topic ? (
              <span
                className="font-mono"
                style={{ color: "var(--ok)" }}
                title={`ntfy.sh/${health.settings.ntfy_topic}`}
              >
                ● {health.settings.ntfy_topic.length > 14
                  ? health.settings.ntfy_topic.slice(0, 12) + "…"
                  : health.settings.ntfy_topic}
              </span>
            ) : (
              <Link
                to="/settings#section-channel"
                style={{ color: "var(--danger)" }}
                className="hover:underline"
              >
                ● 미설정 — 등록
              </Link>
            )
          }
        />
        <Kv
          k="확인 주기"
          mono
          v={`${active?.poll_interval_sec ?? "—"}s (벽시계)`}
        />
        <Kv k="카탈로그 갱신" mono v={health?.settings.catalog_refresh_cron ?? "—"} />
      </div>
    </div>
  );
}

function Kv({
  k,
  v,
  mono,
}: {
  k: string;
  v: React.ReactNode;
  mono?: boolean;
}) {
  return (
    <div className="flex justify-between text-[12px]">
      <span className="text-[var(--text-3)]">{k}</span>
      <span className={cn(mono && "font-mono", "text-foreground")}>{v}</span>
    </div>
  );
}
