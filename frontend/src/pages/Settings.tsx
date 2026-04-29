/* v3 환경설정 페이지 — 7개 섹션 + side rail + sticky save bar.
 *
 * 저장 정책:
 *   - 모든 변경은 debounce(500ms) 후 PUT /api/settings 로 자동 저장
 *   - 하단 sticky 바의 [저장] 버튼은 즉시 flush, [초기화]는 reset 호출
 *   - 미응답/에러 시 status indicator 가 "저장 실패"로 깜빡임
 */
import { useEffect, useMemo, useRef, useState } from "react";
import { toast } from "sonner";
import { Loader2, Send } from "lucide-react";

import {
  Alert as AlertBox,
  AlertDescription,
  AlertTitle,
} from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Slider } from "@/components/ui/slider";
import { Switch } from "@/components/ui/switch";
import { cn } from "@/lib/utils";
import {
  Kicker,
  MonoLabel,
  SectionTitle,
  SelectCard,
  SettingHead,
} from "@/components/v3";
import { api, AppSettings } from "../api";

const POLL_PRESETS = [
  { id: "relaxed", label: "여유 모드", desc: "5분마다 · 배터리 친화적", sec: 300 },
  { id: "balanced", label: "균형 모드", desc: "1분마다 · 일반 추천", sec: 60 },
  { id: "sharp", label: "민감 모드", desc: "30초마다 · 오픈 임박일", sec: 30 },
  { id: "custom", label: "직접 설정", desc: "사용자 정의", sec: null as number | null },
] as const;

const CHANNELS = [
  { id: "ntfy", label: "ntfy", desc: "폰 푸시 (무료)" },
  { id: "discord", label: "Discord", desc: "웹훅 채널" },
  { id: "slack", label: "Slack", desc: "웹훅 채널" },
] as const;

const TONES = [
  { id: "concise", label: "간결", sample: "5/12 IMAX 신규 +1일" },
  { id: "detailed", label: "상세", sample: "헤일메리 IMAX 5/12 회차 4건 추가, 잔여 412/412" },
  { id: "casual", label: "친근", sample: "🎬 헤일메리 IMAX 새 회차 떴어요!" },
] as const;

const KIND_DEFS = [
  {
    id: "new_show" as const,
    label: "새 회차 추가",
    desc: "아예 없던 회차가 새로 열렸을 때",
    tone: "var(--ok)",
    important: true,
  },
  {
    id: "date_extension" as const,
    label: "예매 가능일 확장",
    desc: "마지막 가능일이 뒤로 밀렸을 때 (보통 +1일)",
    tone: "var(--ok)",
    important: true,
  },
  {
    id: "sold_out" as const,
    label: "매진 임박",
    desc: "잔여석 5% 미만이 된 순간",
    tone: "var(--warn)",
  },
  {
    id: "heartbeat_ok" as const,
    label: "일일 정상 점검",
    desc: "매일 같은 시각, 시스템이 살아 있다는 신호",
    tone: "var(--text-3)",
  },
  {
    id: "partial_warn" as const,
    label: "부분 캡처 경고",
    desc: "CGV 응답이 비정상적으로 작아서 갱신을 건너뛸 때",
    tone: "var(--warn)",
  },
];

const SIDE_RAIL = [
  { id: "poll", label: "확인 주기", kicker: "01" },
  { id: "quiet", label: "방해 금지", kicker: "02" },
  { id: "channel", label: "알림 채널", kicker: "03" },
  { id: "kinds", label: "알림 종류", kicker: "04" },
  { id: "format", label: "메시지 형식", kicker: "05" },
  { id: "data", label: "데이터 보관", kicker: "06" },
  { id: "appearance", label: "외형", kicker: "07" },
];

type SaveStatus = "idle" | "saving" | "saved" | "error";

export default function Settings() {
  const [s, setS] = useState<AppSettings | null>(null);
  const [bootErr, setBootErr] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [status, setStatus] = useState<SaveStatus>("idle");
  const debounceRef = useRef<number | null>(null);
  const dirtyRef = useRef<Partial<AppSettings>>({});
  const [testingChannel, setTestingChannel] = useState(false);

  useEffect(() => {
    (async () => {
      try {
        setS(await api.getSettings());
      } catch (e: any) {
        setBootErr(String(e.message || e));
      } finally {
        setLoading(false);
      }
    })();
  }, []);

  // /settings#section-channel 같이 hash 가 있으면 해당 섹션으로 스크롤.
  // 데이터 로드 완료 후에 실행 — 그 전에 DOM이 없음.
  useEffect(() => {
    if (loading || !s) return;
    const hash = window.location.hash;
    if (!hash) return;
    const el = document.querySelector(hash);
    if (el) {
      // setTimeout 으로 layout settle 후 (debounce 자동저장 indicator 등)
      window.setTimeout(() => {
        el.scrollIntoView({ behavior: "smooth", block: "start" });
      }, 50);
    }
  }, [loading, s]);

  // 현재 effective poll seconds (mode 에 따라)
  const effectivePollSec = useMemo(() => {
    if (!s) return 60;
    if (s.poll_mode === "custom") return s.poll_interval_sec;
    const preset = POLL_PRESETS.find((p) => p.id === s.poll_mode);
    return preset?.sec ?? 60;
  }, [s]);

  const flush = async () => {
    if (!Object.keys(dirtyRef.current).length) return;
    const patch = { ...dirtyRef.current };
    dirtyRef.current = {};
    setStatus("saving");
    try {
      const next = await api.updateSettings(patch);
      setS(next);
      setStatus("saved");
      window.setTimeout(() => setStatus((cur) => (cur === "saved" ? "idle" : cur)), 1500);
    } catch (e: any) {
      setStatus("error");
      toast.error(`저장 실패: ${e.message || e}`);
    }
  };

  // 부분 업데이트: 로컬 state 즉시 반영 + dirty 큐에 누적 → debounce
  const update = <K extends keyof AppSettings>(key: K, value: AppSettings[K]) => {
    if (!s) return;
    setS({ ...s, [key]: value });
    dirtyRef.current = { ...dirtyRef.current, [key]: value };
    if (debounceRef.current !== null) window.clearTimeout(debounceRef.current);
    debounceRef.current = window.setTimeout(flush, 500);
  };

  const updateKind = (kind: keyof AppSettings["alert_kinds"], on: boolean) => {
    if (!s) return;
    const next = { ...s.alert_kinds, [kind]: on };
    setS({ ...s, alert_kinds: next });
    dirtyRef.current = {
      ...dirtyRef.current,
      alert_kinds: { ...(dirtyRef.current.alert_kinds || {}), [kind]: on } as any,
    };
    if (debounceRef.current !== null) window.clearTimeout(debounceRef.current);
    debounceRef.current = window.setTimeout(flush, 500);
  };

  const handlePollModeChange = (id: AppSettings["poll_mode"]) => {
    if (!s) return;
    const preset = POLL_PRESETS.find((p) => p.id === id);
    const nextSec = id === "custom" ? s.poll_interval_sec : preset?.sec ?? s.poll_interval_sec;
    setS({ ...s, poll_mode: id, poll_interval_sec: nextSec ?? 60 });
    dirtyRef.current = {
      ...dirtyRef.current,
      poll_mode: id,
      poll_interval_sec: nextSec ?? 60,
    };
    if (debounceRef.current !== null) window.clearTimeout(debounceRef.current);
    debounceRef.current = window.setTimeout(flush, 500);
  };

  const handleReset = async () => {
    setStatus("saving");
    try {
      const next = await api.resetSettings();
      setS(next);
      setStatus("saved");
      toast.success("기본값으로 초기화했습니다");
      window.setTimeout(() => setStatus((cur) => (cur === "saved" ? "idle" : cur)), 1500);
    } catch (e: any) {
      setStatus("error");
      toast.error(`초기화 실패: ${e.message || e}`);
    }
  };

  const handleTestSend = async () => {
    if (!s) return;
    setTestingChannel(true);
    try {
      // 변경사항을 먼저 flush 해서 백엔드가 최신 토픽으로 전송하게
      if (debounceRef.current !== null) {
        window.clearTimeout(debounceRef.current);
        debounceRef.current = null;
      }
      await flush();
      const r = await api.testSendNotification();
      if (r.ok) toast.success(`테스트 알림 전송됨 (${r.channel})`);
      else toast.error(r.reason || "전송 실패");
    } catch (e: any) {
      toast.error(`테스트 전송 실패: ${e.message || e}`);
    } finally {
      setTestingChannel(false);
    }
  };

  if (bootErr)
    return (
      <AlertBox variant="destructive">
        <AlertTitle>백엔드 연결 실패</AlertTitle>
        <AlertDescription>{bootErr}</AlertDescription>
      </AlertBox>
    );

  if (loading || !s)
    return (
      <div className="space-y-4">
        <Skeleton className="h-12 w-full" />
        <Skeleton className="h-96 w-full" />
      </div>
    );

  const subWarning = effectivePollSec < 30;

  return (
    <div className="flex flex-col gap-6" data-testid="settings-root">
      <SectionTitle
        kicker="SETTINGS"
        title="환경설정"
        sub="CGV 데이터 가져오는 주기, 알림 형식, 채널을 자유롭게 설정하세요."
      />

      <div className="grid gap-7" style={{ gridTemplateColumns: "180px 1fr" }}>
        {/* Side rail */}
        <nav
          className="sticky top-20 flex flex-col gap-0.5 self-start whitespace-nowrap"
          data-testid="settings-side-rail"
        >
          {SIDE_RAIL.map((item) => (
            <a
              key={item.id}
              href={`#section-${item.id}`}
              className="flex items-center justify-between rounded-lg px-3.5 py-2.5 text-[13px] text-[var(--text-2)] hover:bg-[var(--panel-2)] hover:text-foreground"
            >
              <span>{item.label}</span>
              <span className="font-mono text-[10px] text-[var(--text-3)]">
                {item.kicker}
              </span>
            </a>
          ))}
        </nav>

        <div className="flex flex-col gap-5">
          {/* 01 Poll */}
          <section
            id="section-poll"
            className="rounded-[14px] border border-border bg-[var(--panel)] p-7"
            data-testid="section-poll"
          >
            <SettingHead
              n="01"
              title="CGV 확인 주기"
              desc="얼마나 자주 CGV에서 새 회차 정보를 가져올지 결정합니다."
            />
            <div className="mt-4 grid gap-2.5 sm:grid-cols-2">
              {POLL_PRESETS.map((p) => (
                <SelectCard
                  key={p.id}
                  selected={s.poll_mode === p.id}
                  onClick={() => handlePollModeChange(p.id as AppSettings["poll_mode"])}
                  data-testid={`poll-preset-${p.id}`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <div className="text-[13px] font-semibold whitespace-nowrap">
                      {p.label}
                    </div>
                    <div
                      className="font-mono text-[11px] whitespace-nowrap"
                      style={{
                        color:
                          s.poll_mode === p.id
                            ? "var(--primary)"
                            : "var(--text-3)",
                      }}
                    >
                      {p.id === "custom"
                        ? `${s.poll_interval_sec}s`
                        : `${p.sec}s`}
                    </div>
                  </div>
                  <div className="mt-1 text-[11px] text-[var(--text-2)]">
                    {p.desc}
                  </div>
                </SelectCard>
              ))}
            </div>
            {s.poll_mode === "custom" && (
              <div
                className="mt-4 rounded-[10px] border border-border bg-[var(--panel-2)] p-4"
                data-testid="poll-custom-slider"
              >
                <div className="mb-2.5 flex items-center justify-between">
                  <span className="text-[12px] text-[var(--text-2)]">
                    주기 (초)
                  </span>
                  <span className="font-mono text-[14px] font-semibold">
                    {s.poll_interval_sec}초 (
                    {Math.round((s.poll_interval_sec / 60) * 10) / 10}분)
                  </span>
                </div>
                <Slider
                  min={15}
                  max={600}
                  step={5}
                  value={[s.poll_interval_sec]}
                  onValueChange={(v) => update("poll_interval_sec", v[0])}
                />
                <div className="mt-1 flex justify-between font-mono text-[10px] text-[var(--text-3)]">
                  <span>15s</span>
                  <span>10m</span>
                </div>
              </div>
            )}
            {subWarning && (
              <div
                className="mt-3.5 rounded-lg border border-[oklch(0.78_0.16_75/0.2)] bg-[oklch(0.78_0.16_75/0.08)] px-3.5 py-2.5 text-[11px] text-[var(--warn)]"
                data-testid="poll-warning"
              >
                ⚠ 너무 짧은 주기는 CGV 측에서 차단될 수 있어요. 30초 이상 권장.
              </div>
            )}
          </section>

          {/* 02 Quiet hours */}
          <section
            id="section-quiet"
            className="rounded-[14px] border border-border bg-[var(--panel)] p-7"
            data-testid="section-quiet"
          >
            <SettingHead
              n="02"
              title="방해 금지 시간"
              desc="이 시간대에는 알림을 보류했다가 종료 후 한꺼번에 보냅니다."
            />
            <div className="mt-4 flex items-center gap-3">
              <Switch
                checked={s.quiet_hours_enabled}
                onCheckedChange={(on) => update("quiet_hours_enabled", on)}
                data-testid="quiet-toggle"
              />
              <span className="text-[13px]">방해 금지 활성화</span>
            </div>
            {s.quiet_hours_enabled && (
              <div
                className="mt-4 grid items-center gap-3"
                style={{ gridTemplateColumns: "1fr 40px 1fr" }}
              >
                <div>
                  <MonoLabel>시작</MonoLabel>
                  <Input
                    type="time"
                    value={s.quiet_hours_start}
                    onChange={(e) => update("quiet_hours_start", e.target.value)}
                    className="mt-1.5"
                    data-testid="quiet-start"
                  />
                </div>
                <div className="mt-7 text-center text-[var(--text-3)]">→</div>
                <div>
                  <MonoLabel>종료</MonoLabel>
                  <Input
                    type="time"
                    value={s.quiet_hours_end}
                    onChange={(e) => update("quiet_hours_end", e.target.value)}
                    className="mt-1.5"
                    data-testid="quiet-end"
                  />
                </div>
              </div>
            )}
          </section>

          {/* 03 Channel */}
          <section
            id="section-channel"
            className="rounded-[14px] border border-border bg-[var(--panel)] p-7"
            data-testid="section-channel"
          >
            <SettingHead
              n="03"
              title="알림 채널"
              desc="알림을 어떻게 받을지 선택하세요."
            />
            <div className="mt-4 grid gap-2.5 sm:grid-cols-3">
              {CHANNELS.map((c) => (
                <SelectCard
                  key={c.id}
                  selected={s.channel === c.id}
                  onClick={() => update("channel", c.id as AppSettings["channel"])}
                  title={c.label}
                  subtitle={c.desc}
                  data-testid={`channel-${c.id}`}
                />
              ))}
            </div>
            <div className="mt-4">
              <MonoLabel>
                {s.channel === "ntfy" ? "ntfy 토픽" : "웹훅 URL"}
              </MonoLabel>
              <div className="mt-1.5 flex gap-2">
                <Input
                  className="flex-1"
                  value={
                    s.channel === "ntfy"
                      ? s.ntfy_topic
                      : s.channel === "discord"
                        ? s.discord_webhook
                        : s.slack_webhook
                  }
                  onChange={(e) => {
                    const v = e.target.value;
                    if (s.channel === "ntfy") update("ntfy_topic", v);
                    else if (s.channel === "discord") update("discord_webhook", v);
                    else update("slack_webhook", v);
                  }}
                  data-testid="channel-input"
                />
                <Button
                  variant="outline"
                  size="sm"
                  onClick={handleTestSend}
                  disabled={testingChannel}
                  data-testid="btn-test-send"
                >
                  {testingChannel ? (
                    <Loader2 className="mr-1 h-3 w-3 animate-spin" />
                  ) : (
                    <Send className="mr-1 h-3 w-3" />
                  )}
                  테스트 전송
                </Button>
              </div>
              {s.channel === "ntfy" && s.ntfy_topic && (
                <div className="mt-2 font-mono text-[11px] text-[var(--text-3)]">
                  ntfy.sh/{s.ntfy_topic} — 폰 ntfy 앱에서 같은 토픽 구독
                </div>
              )}
            </div>
          </section>

          {/* 04 Alert kinds */}
          <section
            id="section-kinds"
            className="rounded-[14px] border border-border bg-[var(--panel)] p-7"
            data-testid="section-kinds"
          >
            <SettingHead
              n="04"
              title="어떤 알림을 받으시겠어요?"
              desc="종류별로 켜고 끌 수 있어요."
            />
            <div className="mt-3.5 flex flex-col gap-1">
              {KIND_DEFS.map((k) => {
                const checked = s.alert_kinds[k.id] ?? false;
                return (
                  <label
                    key={k.id}
                    className={cn(
                      "flex cursor-pointer items-center gap-3.5 rounded-lg px-3.5 py-3",
                      checked && "bg-[var(--panel-2)]"
                    )}
                    data-testid={`kind-row-${k.id}`}
                  >
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={(e) => updateKind(k.id, e.target.checked)}
                      className="h-4 w-4 accent-[var(--accent)]"
                      data-testid={`kind-check-${k.id}`}
                    />
                    <span
                      className="h-1.5 w-1.5 rounded-full"
                      style={{ background: k.tone }}
                    />
                    <div className="flex-1">
                      <div className="flex items-center gap-2 text-[13px] font-medium">
                        {k.label}
                        {k.important && (
                          <span className="rounded bg-primary/15 px-1.5 py-px text-[10px] font-semibold text-primary">
                            핵심
                          </span>
                        )}
                      </div>
                      <div className="mt-0.5 text-[11px] text-[var(--text-2)]">
                        {k.desc}
                      </div>
                    </div>
                  </label>
                );
              })}
            </div>
          </section>

          {/* 05 Format */}
          <section
            id="section-format"
            className="rounded-[14px] border border-border bg-[var(--panel)] p-7"
            data-testid="section-format"
          >
            <SettingHead
              n="05"
              title="메시지 형식"
              desc="알림 본문의 톤과 길이를 설정합니다."
            />
            <MonoLabel className="mt-4 block">본문 스타일</MonoLabel>
            <div className="mt-2 grid gap-2 sm:grid-cols-3">
              {TONES.map((t) => (
                <SelectCard
                  key={t.id}
                  selected={s.message_tone === t.id}
                  onClick={() => update("message_tone", t.id as AppSettings["message_tone"])}
                  data-testid={`tone-${t.id}`}
                >
                  <div className="text-[13px] font-semibold">{t.label}</div>
                  <div className="mt-1.5 text-[11px] italic text-[var(--text-2)]">
                    "{t.sample}"
                  </div>
                </SelectCard>
              ))}
            </div>
            <div className="mt-4 flex items-center gap-3">
              <Switch
                checked={s.message_emoji}
                onCheckedChange={(on) => update("message_emoji", on)}
                data-testid="emoji-toggle"
              />
              <span className="text-[13px]">이모지 사용 (🎬 ⏰ ✨)</span>
            </div>
            <div
              className="mt-4 rounded-[10px] border border-border bg-[oklch(0_0_0/0.25)] p-4"
              data-testid="format-preview"
            >
              <Kicker className="mb-2.5">미리보기</Kicker>
              <div className="flex items-start gap-3">
                <div className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-primary text-[14px] text-primary-foreground">
                  {s.message_emoji ? "🎬" : "CGV"}
                </div>
                <div>
                  <div className="text-[13px] font-semibold">
                    {s.message_emoji && "✨ "}새 회차 추가됨{s.message_emoji && " ✨"}
                  </div>
                  <div className="mt-0.5 text-[12px] text-[var(--text-2)]">
                    {s.message_tone === "concise" && "5/12 IMAX 신규 +1일"}
                    {s.message_tone === "detailed" &&
                      "헤일메리 IMAX 5/12 회차 4건 추가 · 잔여 412/412 · 마지막 가능일 +1일"}
                    {s.message_tone === "casual" &&
                      `${s.message_emoji ? "🎬 " : ""}헤일메리 IMAX 새 회차 떴어요! 5/12 4건 추가됐고 아직 자리 많아요.`}
                  </div>
                  <div className="mt-1.5 font-mono text-[10px] text-[var(--text-3)]">
                    방금 · ntfy.sh/{s.ntfy_topic || "(미설정)"}
                  </div>
                </div>
              </div>
            </div>
          </section>

          {/* 06 Data retention */}
          <section
            id="section-data"
            className="rounded-[14px] border border-border bg-[var(--panel)] p-7"
            data-testid="section-data"
          >
            <SettingHead
              n="06"
              title="데이터 보관"
              desc="확인 결과 이력을 얼마나 보관할지 설정합니다."
            />
            <div className="mt-3.5">
              <div className="mb-2.5 flex justify-between">
                <span className="text-[13px] text-[var(--text-2)]">
                  모니터당 최근 확인 기록
                </span>
                <span
                  className="font-mono text-[13px] font-semibold"
                  data-testid="retention-value"
                >
                  {s.retention_runs_per_monitor}건
                </span>
              </div>
              <Slider
                min={20}
                max={500}
                step={10}
                value={[s.retention_runs_per_monitor]}
                onValueChange={(v) => update("retention_runs_per_monitor", v[0])}
                data-testid="retention-slider"
              />
              <div className="mt-1 flex justify-between font-mono text-[10px] text-[var(--text-3)]">
                <span>20</span>
                <span>500</span>
              </div>
            </div>
          </section>

          {/* 07 Appearance */}
          <section
            id="section-appearance"
            className="rounded-[14px] border border-border bg-[var(--panel)] p-7"
            data-testid="section-appearance"
          >
            <SettingHead n="07" title="외형" desc="테마를 변경합니다." />
            <MonoLabel className="mt-4 block">테마</MonoLabel>
            <div className="mt-2 grid gap-2.5 sm:grid-cols-3">
              {[
                { id: "dark", label: "어두움" },
                { id: "light", label: "밝음" },
                { id: "auto", label: "시스템 자동" },
              ].map((t) => (
                <SelectCard
                  key={t.id}
                  selected={s.theme === t.id}
                  onClick={() => update("theme", t.id as AppSettings["theme"])}
                  className="text-center"
                  data-testid={`theme-${t.id}`}
                >
                  <div className="text-[13px] font-medium">{t.label}</div>
                </SelectCard>
              ))}
            </div>
          </section>

          {/* Sticky save bar */}
          <div
            className="sticky bottom-0 -mx-1 mt-2 flex items-center justify-between border-t border-border bg-background/95 px-1 py-4 backdrop-blur"
            data-testid="settings-save-bar"
          >
            <div
              className="text-[12px] text-[var(--text-2)]"
              data-testid="save-status"
              data-status={status}
            >
              {status === "saving" && "저장 중..."}
              {status === "saved" && "✓ 저장됨"}
              {status === "error" && "저장 실패 — 재시도하려면 [저장] 클릭"}
              {status === "idle" && "변경 사항이 자동으로 저장됩니다."}
            </div>
            <div className="flex gap-2">
              <Button variant="outline" size="sm" onClick={handleReset} data-testid="btn-reset">
                초기화
              </Button>
              <Button size="sm" onClick={flush} data-testid="btn-save">
                저장
              </Button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
