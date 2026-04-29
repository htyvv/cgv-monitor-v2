/* v3 알람 만들기 위저드 — 4단계 카드형 step indicator + SelectCard.
 * 데이터 흐름은 기존 MonitorWizard와 동일: api.sites/movies/categories,
 * api.validateCombo, api.createMonitor / api.updateMonitor.
 */
import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { AlertTriangle, Loader2 } from "lucide-react";

import {
  Alert as AlertBox,
  AlertDescription,
  AlertTitle,
} from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";
import {
  Kicker,
  MonoLabel,
  SectionTitle,
  SelectCard,
} from "@/components/v3";
import {
  api,
  Category,
  Monitor,
  Movie,
  Site,
  ValidateResult,
} from "../api";

type Step = 1 | 2 | 3 | 4;

const STEPS: { n: Step; label: string; desc: string }[] = [
  { n: 1, label: "극장 선택", desc: "어느 영화관?" },
  { n: 2, label: "영화 선택", desc: "어떤 영화?" },
  { n: 3, label: "관 종류", desc: "특별관 필터" },
  { n: 4, label: "확인 및 저장", desc: "마지막 확인" },
];

export default function AlarmCreate() {
  const nav = useNavigate();
  const [sites, setSites] = useState<Site[]>([]);
  const [movies, setMovies] = useState<Movie[]>([]);
  const [categories, setCategories] = useState<Category[]>([]);
  const [existing, setExisting] = useState<Monitor | null>(null);
  const [loading, setLoading] = useState(true);
  const [bootErr, setBootErr] = useState<string | null>(null);

  const [step, setStep] = useState<Step>(1);
  const [siteNo, setSiteNo] = useState<string>("");
  const [movNo, setMovNo] = useState<string>("");
  const [catCode, setCatCode] = useState<string>("");
  const [name, setName] = useState<string>("");

  const [siteFilter, setSiteFilter] = useState("");
  const [movFilter, setMovFilter] = useState("");
  const [busy, setBusy] = useState(false);
  const [validating, setValidating] = useState(false);
  const [validation, setValidation] = useState<ValidateResult | null>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    (async () => {
      try {
        const [s, m, c, ms] = await Promise.all([
          api.sites(),
          api.movies(),
          api.categories(),
          api.listMonitors(),
        ]);
        setSites(s);
        setMovies(m);
        setCategories(c);
        if (ms.length > 0) {
          const monitor = ms[0];
          setExisting(monitor);
          setSiteNo(monitor.site_no);
          setMovNo(monitor.mov_no);
          setCatCode(monitor.category_code || "");
          setName(monitor.name);
        }
      } catch (e: any) {
        setBootErr(String(e.message || e));
      } finally {
        setLoading(false);
      }
    })();
  }, []);

  const filteredSites = useMemo(() => {
    const q = siteFilter.toLowerCase();
    return sites.filter(
      (s) =>
        !q ||
        s.name.toLowerCase().includes(q) ||
        (s.area_name || "").toLowerCase().includes(q)
    );
  }, [sites, siteFilter]);

  const sitesByArea = useMemo(() => {
    const map: Record<string, Site[]> = {};
    for (const s of filteredSites) {
      const k = s.area_name || "기타";
      (map[k] ??= []).push(s);
    }
    return map;
  }, [filteredSites]);

  const filteredMovies = useMemo(() => {
    const q = movFilter.toLowerCase();
    return movies.filter(
      (m) =>
        !q ||
        m.name.toLowerCase().includes(q) ||
        (m.eng_name || "").toLowerCase().includes(q)
    );
  }, [movies, movFilter]);

  const selectedSite = sites.find((s) => s.site_no === siteNo);
  const selectedMovie = movies.find((m) => m.mov_no === movNo);
  const selectedCat = categories.find((c) => c.code === catCode);

  // 자동 알람 이름 추천 (사용자가 비워둔 경우만)
  useEffect(() => {
    if (!name && selectedMovie && selectedSite) {
      setName(
        `${selectedMovie.name} — ${selectedSite.name}${
          selectedCat ? " " + selectedCat.name : ""
        }`
      );
    }
  }, [selectedSite, selectedMovie, selectedCat]);

  const validate = async () => {
    if (!siteNo || !movNo) return;
    setValidating(true);
    setValidation(null);
    setErr(null);
    try {
      const r = await api.validateCombo({
        site_no: siteNo,
        mov_no: movNo,
        category_code: catCode || null,
      });
      setValidation(r);
      if (r.ok) {
        toast.success(`${r.matched_shows}회차 매칭됨 (${r.n_dates}일치)`);
      } else if (r.warning) {
        toast.warning(r.warning, { duration: 7000 });
      }
    } catch (e: any) {
      setErr(String(e.message || e));
      toast.error(String(e.message || e));
    } finally {
      setValidating(false);
    }
  };

  const submit = async () => {
    if (!name || !siteNo || !movNo) return;
    setBusy(true);
    setErr(null);
    try {
      const payload = {
        name,
        site_no: siteNo,
        mov_no: movNo,
        category_code: catCode || null,
        poll_interval_sec: 60,
      };
      if (existing) {
        await api.updateMonitor(existing.id, payload);
        toast.success("알람이 업데이트되었습니다");
      } else {
        await api.createMonitor(payload);
        toast.success("알람이 만들어졌습니다");
      }
      nav("/dashboard");
    } catch (e: any) {
      setErr(String(e.message || e));
      toast.error(String(e.message || e));
    } finally {
      setBusy(false);
    }
  };

  if (bootErr)
    return (
      <AlertBox variant="destructive">
        <AlertTriangle className="h-4 w-4" />
        <AlertTitle>백엔드 연결 실패</AlertTitle>
        <AlertDescription>{bootErr}</AlertDescription>
      </AlertBox>
    );

  if (loading)
    return (
      <div className="space-y-4">
        <Skeleton className="h-12 w-full" />
        <Skeleton className="h-96 w-full" />
      </div>
    );

  const canGoNext: Record<Step, boolean> = {
    1: !!siteNo,
    2: !!movNo,
    3: true,
    4: !!name,
  };

  return (
    <div className="flex flex-col gap-6" data-testid="alarm-create-root">
      <SectionTitle
        kicker="ALARM SETUP"
        title={existing ? "알람 수정" : "알람 만들기"}
        sub="극장 × 영화 × 관 종류 조합으로 예매 오픈을 자동 감시합니다."
      />

      {/* Step indicator (카드형) */}
      <div className="rounded-[14px] border border-border bg-[var(--panel)] p-1.5">
        <div className="grid grid-cols-2 gap-1 sm:grid-cols-4">
          {STEPS.map((s) => {
            const isCurrent = step === s.n;
            const isDone = step > s.n;
            return (
              <button
                key={s.n}
                onClick={() => setStep(s.n)}
                data-testid={`wizard-step-${s.n}`}
                data-current={isCurrent ? "true" : "false"}
                className={cn(
                  "flex min-w-0 items-center gap-2.5 rounded-[10px] border px-3 py-3 text-left transition-colors",
                  isCurrent
                    ? "border-[var(--border-strong)] bg-[var(--panel-2)] text-foreground"
                    : "border-transparent text-[var(--text-2)] hover:text-foreground"
                )}
              >
                <span
                  className={cn(
                    "grid h-7 w-7 shrink-0 place-items-center rounded-lg border font-mono text-[12px] font-semibold",
                    isCurrent &&
                      "border-primary bg-primary text-primary-foreground",
                    isDone &&
                      !isCurrent &&
                      "border-[oklch(0.78_0.16_165/0.4)] bg-[oklch(0.78_0.16_165/0.2)] text-[var(--ok)]",
                    !isCurrent &&
                      !isDone &&
                      "border-border bg-[var(--panel)] text-[var(--text-3)]"
                  )}
                >
                  {isDone ? "✓" : `0${s.n}`}
                </span>
                <span className="min-w-0">
                  <span className="block whitespace-nowrap text-[13px] font-medium">
                    {s.label}
                  </span>
                  <span className="mt-0.5 block truncate font-mono text-[10px] text-[var(--text-3)]">
                    {s.desc}
                  </span>
                </span>
              </button>
            );
          })}
        </div>
      </div>

      {/* Step body */}
      <div
        className="rounded-[14px] border border-border bg-[var(--panel)] p-7"
        data-testid={`wizard-body-step-${step}`}
      >
        {step === 1 && (
          <>
            <div className="mb-4">
              <div className="text-[18px] font-semibold">
                어느 극장을 감시하시겠어요?
              </div>
              <div className="mt-1 text-[13px] text-[var(--text-2)]">
                지역 또는 극장명으로 검색할 수 있어요.
              </div>
            </div>
            <Input
              placeholder="🔍 예: 용산, 강남, 부산..."
              value={siteFilter}
              onChange={(e) => setSiteFilter(e.target.value)}
              className="mb-4"
              data-testid="site-filter"
            />
            <div className="flex max-h-[420px] flex-col gap-4 overflow-y-auto pr-2">
              {Object.entries(sitesByArea).map(([area, list]) => (
                <div key={area}>
                  <Kicker className="mb-2.5">
                    {area} · {list.length}개
                  </Kicker>
                  <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                    {list.map((s) => (
                      <SelectCard
                        key={s.site_no}
                        selected={siteNo === s.site_no}
                        onClick={() => setSiteNo(s.site_no)}
                        title={s.name}
                        subtitle={`#${s.site_no}`}
                        data-testid={`site-card-${s.site_no}`}
                      />
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </>
        )}

        {step === 2 && (
          <>
            <div className="mb-4">
              <div className="text-[18px] font-semibold">
                어떤 영화의 예매를 기다리시나요?
              </div>
              <div className="mt-1 text-[13px] text-[var(--text-2)]">
                현재 CGV에 등록된 영화 목록입니다.
              </div>
            </div>
            <Input
              placeholder="🔍 영화 이름"
              value={movFilter}
              onChange={(e) => setMovFilter(e.target.value)}
              className="mb-4"
              data-testid="movie-filter"
            />
            <div className="grid max-h-[420px] gap-2 overflow-y-auto pr-2 sm:grid-cols-2">
              {filteredMovies.map((m) => (
                <SelectCard
                  key={m.mov_no}
                  selected={movNo === m.mov_no}
                  onClick={() => setMovNo(m.mov_no)}
                  title={m.name}
                  subtitle={
                    [m.eng_name, m.duration_min ? `${m.duration_min}분` : ""]
                      .filter(Boolean)
                      .join(" · ") || ""
                  }
                  data-testid={`movie-card-${m.mov_no}`}
                />
              ))}
            </div>
          </>
        )}

        {step === 3 && (
          <>
            <div className="mb-4">
              <div className="text-[18px] font-semibold">
                어떤 종류의 상영관?
              </div>
              <div className="mt-1 text-[13px] text-[var(--text-2)]">
                특정 특별관(IMAX, 4DX 등)으로 좁히거나 모든 관을 추적할 수 있어요.
              </div>
            </div>
            <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
              <SelectCard
                selected={catCode === ""}
                onClick={() => setCatCode("")}
                title="전체 관"
                subtitle="구분 없이 모든 회차"
                data-testid="cat-card-all"
              />
              {categories.map((c) => (
                <SelectCard
                  key={c.code}
                  selected={catCode === c.code}
                  onClick={() => setCatCode(c.code)}
                  title={c.name}
                  subtitle={`키워드: ${c.keywords.join(", ") || c.name}`}
                  data-testid={`cat-card-${c.code}`}
                />
              ))}
            </div>
          </>
        )}

        {step === 4 && (
          <>
            <div className="mb-4">
              <div className="text-[18px] font-semibold">설정 확인</div>
              <div className="mt-1 text-[13px] text-[var(--text-2)]">
                아래 내용으로 알람을 만듭니다.
              </div>
            </div>

            <div className="rounded-[14px] border border-border p-5">
              <dl
                className="grid gap-y-3 text-[13px]"
                style={{ gridTemplateColumns: "120px 1fr" }}
                data-testid="confirm-summary"
              >
                <dt className="text-[var(--text-3)]">극장</dt>
                <dd>{selectedSite?.name || "—"}</dd>
                <dt className="text-[var(--text-3)]">영화</dt>
                <dd>
                  {selectedMovie?.name || "—"}
                  {selectedMovie?.eng_name && (
                    <span className="ml-2 font-mono text-[11px] text-[var(--text-3)]">
                      {selectedMovie.eng_name}
                    </span>
                  )}
                </dd>
                <dt className="text-[var(--text-3)]">관 종류</dt>
                <dd>
                  <span className="rounded-full bg-primary/15 px-2.5 py-0.5 text-[12px] font-medium text-primary">
                    {selectedCat?.name || "전체 관"}
                  </span>
                </dd>
              </dl>
              <div className="my-4 h-px bg-border" />
              <div>
                <MonoLabel>알람 이름</MonoLabel>
                <Input
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  className="mt-2"
                  data-testid="alarm-name"
                />
              </div>
            </div>

            <div className="mt-4 rounded-[14px] border border-border p-5">
              <div className="flex items-center justify-between gap-4">
                <div>
                  <div className="text-[13px] font-medium">
                    실제 매칭 미리보기
                  </div>
                  <div className="mt-0.5 text-[12px] text-[var(--text-2)]">
                    지금 한 번 CGV에 확인하여 회차가 잡히는지 점검합니다 (~16초)
                  </div>
                </div>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={validate}
                  disabled={validating || !siteNo || !movNo}
                  data-testid="btn-validate"
                >
                  {validating ? (
                    <>
                      <Loader2 className="mr-1 h-3 w-3 animate-spin" />
                      확인 중...
                    </>
                  ) : (
                    "미리 확인"
                  )}
                </Button>
              </div>
              {validation && (
                <ValidationResultCard result={validation} className="mt-4" />
              )}
            </div>

            {err && (
              <AlertBox variant="destructive" className="mt-4">
                <AlertTriangle className="h-4 w-4" />
                <AlertDescription>{err}</AlertDescription>
              </AlertBox>
            )}
          </>
        )}

        {/* Footer nav */}
        <div className="mt-7 flex items-center justify-between border-t border-border pt-5">
          {step > 1 ? (
            <Button
              variant="outline"
              size="sm"
              onClick={() => setStep((step - 1) as Step)}
              data-testid="btn-prev"
            >
              ← 이전
            </Button>
          ) : (
            <span />
          )}
          {step < 4 ? (
            <Button
              size="sm"
              onClick={() => setStep((step + 1) as Step)}
              disabled={!canGoNext[step]}
              data-testid="btn-next"
            >
              다음 →
            </Button>
          ) : (
            <Button
              size="sm"
              onClick={submit}
              disabled={busy || !name}
              data-testid="btn-submit"
            >
              {existing ? "수정 저장" : "알람 저장하기"}
            </Button>
          )}
        </div>
      </div>
    </div>
  );
}

function ValidationResultCard({
  result,
  className,
}: {
  result: ValidateResult;
  className?: string;
}) {
  const ok = result.ok;
  return (
    <div
      className={cn(
        "rounded-[10px] border p-3.5",
        ok
          ? "border-[oklch(0.78_0.16_165/0.25)] bg-[oklch(0.78_0.16_165/0.08)]"
          : "border-[oklch(0.66_0.22_25/0.25)] bg-[oklch(0.66_0.22_25/0.08)]",
        className
      )}
      data-testid="validation-result"
      data-ok={ok ? "true" : "false"}
    >
      <dl
        className="grid gap-y-2 text-[13px]"
        style={{ gridTemplateColumns: "120px 1fr" }}
      >
        <dt className="text-[var(--text-3)]">매칭 회차</dt>
        <dd>
          <span
            className="font-mono font-semibold"
            style={{ color: ok ? "var(--ok)" : "var(--danger)" }}
          >
            {result.matched_shows}회차
          </span>
          {result.n_dates > 0 && ` · ${result.n_dates}일치`}
        </dd>
        {result.date_range && (
          <>
            <dt className="text-[var(--text-3)]">날짜 범위</dt>
            <dd className="font-mono text-[12px]">{result.date_range}</dd>
          </>
        )}
        {result.sample_halls.length > 0 && (
          <>
            <dt className="text-[var(--text-3)]">매칭된 관</dt>
            <dd className="flex flex-wrap gap-1">
              {result.sample_halls.map((h) => (
                <span
                  key={h}
                  className="rounded-md bg-[var(--panel-2)] px-2 py-0.5 font-mono text-[11px]"
                >
                  {h}
                </span>
              ))}
            </dd>
          </>
        )}
      </dl>
      {result.warning && (
        <div className="mt-3 text-[12px] text-[var(--warn)]">⚠ {result.warning}</div>
      )}
    </div>
  );
}
