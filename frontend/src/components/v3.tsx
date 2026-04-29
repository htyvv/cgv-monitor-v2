/* v3 디자인의 공통 atoms.
 *   - SectionTitle  : 페이지 상단 (kicker mono / 큰 serif 제목 / sub)
 *   - Kicker        : uppercase mono 라벨
 *   - SelectCard    : 위저드/설정 페이지의 카드형 선택 버튼
 *   - StatCell      : 4분할 grid 의 한 칸
 *   - SettingHead   : 환경설정 섹션 헤더 (번호 + 제목 + 설명)
 *
 * 모두 토큰 기반(Tailwind 변수)이므로 light/dark 모두 통과.
 */
import { type ReactNode } from "react";
import { cn } from "@/lib/utils";

export function Kicker({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <div
      className={cn(
        "font-mono text-[10px] uppercase tracking-[0.16em] text-[var(--text-3)]",
        className
      )}
    >
      {children}
    </div>
  );
}

export function SectionTitle({
  kicker,
  title,
  sub,
  right,
}: {
  kicker?: string;
  title: ReactNode;
  sub?: ReactNode;
  right?: ReactNode;
}) {
  return (
    <div className="mb-5 flex items-end justify-between gap-4">
      <div>
        {kicker && <Kicker className="mb-2">{kicker}</Kicker>}
        <h1 className="font-display text-[32px] leading-[1.1] tracking-tight">{title}</h1>
        {sub && <div className="mt-1.5 text-[13px] text-[var(--text-2)]">{sub}</div>}
      </div>
      {right}
    </div>
  );
}

export function SelectCard({
  selected,
  onClick,
  title,
  subtitle,
  className,
  children,
  ...props
}: {
  selected: boolean;
  onClick?: () => void;
  title?: ReactNode;
  subtitle?: ReactNode;
  className?: string;
  children?: ReactNode;
} & Omit<
  React.ButtonHTMLAttributes<HTMLButtonElement>,
  "title" | "onClick" | "children"
>) {
  return (
    <button
      type="button"
      onClick={onClick}
      data-selected={selected ? "true" : "false"}
      aria-pressed={selected}
      className={cn(
        "rounded-[10px] border px-4 py-3.5 text-left transition-colors",
        selected
          ? "border-primary bg-primary/[0.12]"
          : "border-border bg-[var(--panel-2)] hover:border-[var(--border-strong)]",
        className
      )}
      {...props}
    >
      {children ?? (
        <>
          {title && <div className="text-[13px] font-medium">{title}</div>}
          {subtitle && (
            <div className="mt-1 font-mono text-[11px] text-[var(--text-3)]">{subtitle}</div>
          )}
        </>
      )}
    </button>
  );
}

export function StatCell({
  label,
  value,
  sub,
  mono,
  accent,
}: {
  label: string;
  value: ReactNode;
  sub?: ReactNode;
  mono?: boolean;
  accent?: boolean;
}) {
  return (
    <div>
      <Kicker className="mb-2">{label}</Kicker>
      <div
        className={cn(
          "text-[24px] font-semibold tracking-tight",
          mono && "font-mono",
          accent ? "text-primary" : "text-foreground"
        )}
      >
        {value}
      </div>
      {sub && <div className="mt-1 text-[12px] text-[var(--text-2)]">{sub}</div>}
    </div>
  );
}

export function SettingHead({
  n,
  title,
  desc,
}: {
  n: string;
  title: ReactNode;
  desc?: ReactNode;
}) {
  return (
    <div className="flex items-start gap-4">
      <div className="mt-1 font-mono text-[11px] text-[var(--text-3)]">{n}</div>
      <div className="min-w-0 flex-1">
        <div className="text-[18px] font-semibold tracking-tight">{title}</div>
        {desc && <div className="mt-1 text-[13px] text-[var(--text-2)]">{desc}</div>}
      </div>
    </div>
  );
}

/** 작은 mono 라벨 (HH:MM, 시작/종료 등 폼 라벨) */
export function MonoLabel({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <span
      className={cn(
        "font-mono text-[11px] uppercase tracking-[0.12em] text-[var(--text-3)]",
        className
      )}
    >
      {children}
    </span>
  );
}

/** 시각 포맷 헬퍼 */
export const fmt = {
  date: (s: string) => (s.length === 8 ? `${s.slice(4, 6)}/${s.slice(6, 8)}` : s),
  time: (s: string) => (s.length >= 4 ? `${s.slice(0, 2)}:${s.slice(2)}` : s),
  ago: (ts: string | number | Date) => {
    const d = typeof ts === "string" || ts instanceof Date ? new Date(ts).getTime() : ts;
    const ms = Date.now() - d;
    const sec = Math.floor(ms / 1000);
    if (sec < 60) return `${sec}초 전`;
    const min = Math.floor(sec / 60);
    if (min < 60) return `${min}분 전`;
    const hr = Math.floor(min / 60);
    if (hr < 24) return `${hr}시간 전`;
    return `${Math.floor(hr / 24)}일 전`;
  },
  fullTime: (ts: string | number | Date) => {
    const d = new Date(ts);
    const pad = (n: number) => String(n).padStart(2, "0");
    return `${pad(d.getMonth() + 1)}/${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
  },
};
