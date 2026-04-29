"""모니터 폴링 엔진 — 단일 사이클 실행 + 결과 저장 + 알림 결정.

호출 패턴:
  - APScheduler가 모니터마다 1분 간격으로 run_one_cycle(monitor_id) 호출
  - 모니터별 마지막 정상 스냅샷은 메모리 캐시(_LAST_SNAPSHOTS) + DB(MonitorBaseline)
    이중으로 보관 → 백엔드 재시작 시에도 baseline 유지.
"""
from __future__ import annotations
import json
import logging
import time
from datetime import datetime
from typing import Optional

from sqlmodel import select, desc

from ..config import settings
from ..crawlers import CgvSession, fetch_schedule
from ..crawlers.schedule import Showtime
from ..db import get_session
from ..models import Alert, Category, Monitor, MonitorBaseline, MonitorRun, Movie, Site
from .diff_engine import LastSnapshot, compute_alert
from .notifier import record_and_send

log = logging.getLogger(__name__)

# 모니터 ID → 마지막 정상 스냅샷 (메모리 캐시; DB 백업과 동기화됨)
_LAST_SNAPSHOTS: dict[int, LastSnapshot] = {}


# ── baseline 영속화 헬퍼 ────────────────────────────────────────────────
def _load_baseline_from_db(monitor_id: int) -> Optional[LastSnapshot]:
    """DB의 MonitorBaseline에서 읽어 LastSnapshot 복원."""
    with get_session() as db:
        row = db.get(MonitorBaseline, monitor_id)
        if not row:
            return None
        try:
            keys = set(json.loads(row.keys_json or "[]"))
        except Exception:
            keys = set()
        return LastSnapshot(
            keys=keys,
            last_date=row.last_date or "",
            n_dates=row.n_dates,
            n_shows=row.n_shows,
        )


def _save_baseline_to_db(monitor_id: int, snap: LastSnapshot) -> None:
    """LastSnapshot을 DB에 upsert."""
    with get_session() as db:
        row = db.get(MonitorBaseline, monitor_id)
        keys_json = json.dumps(sorted(snap.keys), ensure_ascii=False)
        if row:
            row.last_date = snap.last_date
            row.n_dates = snap.n_dates
            row.n_shows = snap.n_shows
            row.keys_json = keys_json
            row.updated_at = datetime.now()
            db.add(row)
        else:
            db.add(MonitorBaseline(
                monitor_id=monitor_id,
                last_date=snap.last_date, n_dates=snap.n_dates, n_shows=snap.n_shows,
                keys_json=keys_json,
            ))


def _get_baseline(monitor_id: int) -> Optional[LastSnapshot]:
    """메모리 우선 조회, 없으면 DB에서 복원해 캐싱."""
    snap = _LAST_SNAPSHOTS.get(monitor_id)
    if snap is not None:
        return snap
    snap = _load_baseline_from_db(monitor_id)
    if snap is not None:
        _LAST_SNAPSHOTS[monitor_id] = snap
        log.info(
            "[mon %s] baseline DB에서 복원 (n_dates=%d, n_shows=%d, last_date=%s)",
            monitor_id, snap.n_dates, snap.n_shows, snap.last_date or "(빈)",
        )
    return snap


def _set_baseline(monitor_id: int, snap: LastSnapshot) -> None:
    _LAST_SNAPSHOTS[monitor_id] = snap
    try:
        _save_baseline_to_db(monitor_id, snap)
    except Exception:
        log.exception("[mon %s] baseline DB 저장 실패 (메모리만 갱신됨)", monitor_id)


def _filter_by_category(shows: list[Showtime], category: Optional[Category]) -> list[Showtime]:
    if category is None:
        return shows
    keywords = category.keywords or [category.name]
    if not keywords:
        return shows
    out: list[Showtime] = []
    seen: set[str] = set()
    kws = [k.upper() for k in keywords if k]
    for s in shows:
        blob = f"{s.hall} {s.movknd_label}".upper()
        if any(k in blob for k in kws):
            if s.key() in seen:
                continue
            seen.add(s.key())
            out.append(s)
    return out


def run_one_cycle(monitor_id: int) -> dict:
    """단일 폴링 실행. 결과를 DB에 저장하고 알림 발사."""
    started = time.monotonic()

    with get_session() as db:
        m = db.get(Monitor, monitor_id)
        if not m or not m.active:
            log.info("Monitor %s 비활성/없음 — 사이클 skip", monitor_id)
            return MonitorRun(monitor_id=monitor_id, status="fail",
                              error_message="monitor inactive or missing")
        site = db.get(Site, m.site_no)
        movie = db.get(Movie, m.mov_no)
        category = db.get(Category, m.category_code) if m.category_code else None
        if not site or not movie:
            err = f"site={bool(site)} movie={bool(movie)} — catalog 누락"
            log.error("Monitor %s: %s", monitor_id, err)
            return _save_run(db, monitor_id, "fail", 0, None, None, err, time.monotonic() - started)

        log.info("[mon %s] 폴링 시작: %s × %s (cat=%s)",
                 monitor_id, site.name, movie.name,
                 category.name if category else "전체")

        # 크롤 (mock 모드면 외부 호출 없이 시드 데이터)
        try:
            from ..crawlers.mock import fetch_schedule_mock, is_mock_enabled

            if is_mock_enabled():
                snap = fetch_schedule_mock(
                    site_no=site.site_no, site_name=site.name, mov_no=movie.mov_no
                )
            else:
                with CgvSession(headless=settings.headless) as sess:
                    snap = fetch_schedule(
                        sess, site_no=site.site_no, site_name=site.name, mov_no=movie.mov_no
                    )
        except Exception as e:
            log.exception("[mon %s] 크롤 실패", monitor_id)
            err_msg = f"{type(e).__name__}: {e}"[:300]
            return _save_run(db, monitor_id, "fail", 0, None, None,
                             err_msg, time.monotonic() - started)

        all_shows = snap.all_shows
        n_dates_all = len({s.date for s in all_shows})
        category_shows = _filter_by_category(all_shows, category)

        # 가드 1: 0회차 또는 부분 캡처 (마지막 정상의 절반 미만 일자)
        prev_snap = _get_baseline(monitor_id)
        if not all_shows:
            log.warning("[mon %s] 0회차 수집 — partial_skip", monitor_id)
            return _save_run(db, monitor_id, "partial_skip", 0, None, None,
                             "0 shows captured", time.monotonic() - started)
        # B5: 모니터별 임계값 사용
        thr_min = m.partial_min_dates_to_check or 3
        thr_div = m.partial_skip_divisor or 2
        if prev_snap and prev_snap.n_dates >= thr_min and n_dates_all < prev_snap.n_dates // thr_div:
            log.warning(
                "[mon %s] 부분 캡처 의심 (%d일치 vs prev %d일치, 임계 min=%d div=%d) — skip",
                monitor_id, n_dates_all, prev_snap.n_dates, thr_min, thr_div,
            )
            return _save_run(db, monitor_id, "partial_skip", len(category_shows),
                             *snap.date_range, "partial capture suspect",
                             time.monotonic() - started)

        # diff & alert
        if prev_snap is None:
            log.info("[mon %s] 첫 정상 스냅샷 저장 (cat shows=%d, dates=%d)",
                     monitor_id, len(category_shows), n_dates_all)
        else:
            spec = compute_alert(prev_snap, category_shows)
            if spec is not None:
                click_url = (
                    f"https://cgv.co.kr/cnm/movieBook/movie?movNo={movie.mov_no}"
                )
                record_and_send(
                    db, monitor_id=monitor_id, kind=spec.kind,
                    title=spec.title, body=spec.body,
                    priority=spec.priority, tags=spec.tags, click_url=click_url,
                )

        # baseline 갱신 (메모리 + DB)
        new_last = max((s.date for s in category_shows), default="")
        new_baseline = LastSnapshot(
            keys={s.key() for s in category_shows},
            last_date=new_last,
            n_dates=len({s.date for s in category_shows}),
            n_shows=len(category_shows),
        )
        _set_baseline(monitor_id, new_baseline)

        d0, d1 = snap.date_range
        cycle_dur = time.monotonic() - started
        # 회차별 잔여석 스냅샷 — Dashboard / 추세 그래프용
        shows_payload = [
            {
                "date": s.date, "time": s.time, "hall": s.hall,
                "prod_name": s.prod_name,
                "free": s.free_seats, "total": s.total_seats,
            }
            for s in category_shows
        ]
        run = _save_run(db, monitor_id, "success", len(category_shows), d0, d1, None, cycle_dur,
                        shows_payload=shows_payload)
        return run


def _save_run(db, monitor_id, status, count, d0, d1, err, dur,
              shows_payload: Optional[list] = None) -> dict:
    """MonitorRun 저장 + retention 자동 적용. 모든 경로에서 호출."""
    r = MonitorRun(
        monitor_id=monitor_id, status=status,
        shows_count=count or 0,
        date_range_start=d0, date_range_end=d1,
        error_message=err, cycle_dur_sec=dur,
        shows_json=json.dumps(shows_payload, ensure_ascii=False) if shows_payload else None,
    )
    db.add(r)
    db.flush()
    # retention: 모든 경로에서 적용 (실패 누적으로 무한 증가 방지)
    _enforce_retention(db, monitor_id)
    return {
        "id": r.id, "monitor_id": monitor_id,
        "ts": r.ts.isoformat() if r.ts else None,
        "status": status, "shows_count": count or 0,
        "date_range_start": d0, "date_range_end": d1,
        "error_message": err, "cycle_dur_sec": round(dur, 2),
    }


def _enforce_retention(db, monitor_id: int):
    runs = db.exec(
        select(MonitorRun)
        .where(MonitorRun.monitor_id == monitor_id)
        .order_by(desc(MonitorRun.ts))
    ).all()
    keep = settings.retention_runs_per_monitor
    for old in runs[keep:]:
        db.delete(old)


def reset_baseline(monitor_id: int) -> None:
    """모니터 설정 변경 / 재시작 시 호출 — 메모리 + DB baseline 모두 초기화."""
    _LAST_SNAPSHOTS.pop(monitor_id, None)
    try:
        with get_session() as db:
            row = db.get(MonitorBaseline, monitor_id)
            if row:
                db.delete(row)
    except Exception:
        log.exception("[mon %s] DB baseline 삭제 실패", monitor_id)


def get_runtime_stats(monitor_id: int) -> dict:
    """지난 1시간 폴링 통계를 DB에서 계산. heartbeat용."""
    from datetime import timedelta
    with get_session() as db:
        cutoff = datetime.now() - timedelta(hours=1)
        rows = db.exec(
            select(MonitorRun).where(
                (MonitorRun.monitor_id == monitor_id) & (MonitorRun.ts >= cutoff)
            ).order_by(desc(MonitorRun.ts))
        ).all()
        succ = sum(1 for r in rows if r.status == "success")
        fail = sum(1 for r in rows if r.status == "fail")
        partial = sum(1 for r in rows if r.status == "partial_skip")
        last_succ = next(
            (r.ts for r in rows if r.status == "success"), None
        )
        last_err = next(
            (r.error_message for r in rows if r.status == "fail" and r.error_message),
            "",
        )
        last_dur = rows[0].cycle_dur_sec if rows else 0.0
        return {
            "succ_count": succ,
            "fail_count": fail,
            "partial_skip_count": partial,
            "last_success_at": last_succ,
            "last_error_msg": last_err,
            "last_cycle_dur_sec": last_dur,
            "window_runs": len(rows),
        }


def get_last_snapshot(monitor_id: int) -> Optional[LastSnapshot]:
    """API 노출용 — 메모리 캐시 우선, 없으면 DB에서."""
    return _get_baseline(monitor_id)


# ─────────────────────────────────────────────────────────────────────────────
# Startup notification + Heartbeat (B1, B2)
# ─────────────────────────────────────────────────────────────────────────────
# heartbeat 정상 판정 임계값
FAIL_RATE_THRESHOLD = 0.5
RECENT_SUCCESS_WINDOW_SEC = 600   # 마지막 성공이 10분 이내면 정상


def send_startup_notification() -> None:
    """서버 부팅 시 1회 호출. ntfy 설정돼있으면 사용자에게 시작 알림."""
    if not settings.ntfy_topic:
        log.info("startup notification skipped (NTFY_TOPIC 미설정)")
        return
    with get_session() as db:
        active = db.exec(
            select(Monitor).where(Monitor.active == True)
        ).all()
        n_active = len(active)
        names = [m.name for m in active][:5]
    body = (
        f"📋 활성 모니터: {n_active}개\n"
        + ("  " + "\n  ".join(f"• {n}" for n in names) if names else "  (없음)")
        + f"\n⏱ 폴링 주기: {settings.monitor_poll_interval_sec}초"
        f"\n💚 1시간마다 동작 상태 알림 발송"
    )
    from .notifier import send_ntfy
    send_ntfy(
        "🟢 CGV 모니터 시작됨", body,
        priority=3,                     # default
        tags=["green_circle"],
    )
    log.info("startup notification sent")


def send_heartbeat_for_all() -> None:
    """1시간마다 호출. 활성 모니터 각각에 대해 정상/이상 판정 + 알림."""
    if not settings.ntfy_topic:
        log.info("heartbeat skipped (NTFY_TOPIC 미설정)")
        return
    with get_session() as db:
        monitors = db.exec(
            select(Monitor).where(Monitor.active == True)
        ).all()
        # 세션 안에서 primitive 추출 (DetachedInstanceError 방지)
        targets = [(m.id, m.name) for m in monitors]
    for mid, name in targets:
        try:
            _send_heartbeat_one(mid, name)
        except Exception:
            log.exception("[mon %s] heartbeat 실패", mid)


def _send_heartbeat_one(monitor_id: int, name: str) -> None:
    stats = get_runtime_stats(monitor_id)        # DB에서 최근 1시간
    succ = stats["succ_count"]
    fail = stats["fail_count"]
    last_succ = stats["last_success_at"]
    last_err = stats["last_error_msg"] or ""
    snap = _get_baseline(monitor_id)
    n_shows = snap.n_shows if snap else 0
    last_date = snap.last_date if snap else ""
    last_pretty = (
        f"{last_date[:4]}-{last_date[4:6]}-{last_date[6:]}" if last_date else "?"
    )
    last_succ_str = last_succ.strftime("%H:%M:%S") if last_succ else "없음"

    has_data = n_shows > 0
    recent_success = bool(
        last_succ
        and (datetime.now() - last_succ).total_seconds() < RECENT_SUCCESS_WINDOW_SEC
    )
    fail_rate = fail / max(1, succ + fail)
    healthy = has_data and recent_success and fail_rate < FAIL_RATE_THRESHOLD

    from .notifier import record_and_send
    with get_session() as db:
        if healthy:
            recovery = ""
            if fail > 0:
                recovery = f" (일시적 실패 {fail}회 있었으나 회복)"
            body = (
                f"✓ 지난 1시간: {succ}회 성공 / {fail}회 실패{recovery}\n"
                f"📊 IMAX/대상 회차: {n_shows}개 (~{last_pretty})\n"
                f"🕒 마지막 성공: {last_succ_str}"
            )
            record_and_send(
                db, monitor_id=monitor_id, kind="heartbeat_ok",
                title=f"💚 {name} 정상", body=body,
                priority=2, tags=["green_heart"],
            )
        else:
            reason = []
            if not has_data:
                reason.append("회차 0개")
            if not recent_success:
                if last_succ:
                    mins = int((datetime.now() - last_succ).total_seconds() / 60)
                    reason.append(f"마지막 성공 {mins}분 전")
                else:
                    reason.append("최근 성공 없음")
            if fail_rate >= FAIL_RATE_THRESHOLD:
                reason.append(f"실패율 {int(fail_rate * 100)}%")
            short_err = (last_err.split("\n")[0][:120]) if last_err else "(없음)"
            body = (
                f"⚠️ 사유: {', '.join(reason) or '비정상 패턴'}\n"
                f"지난 1시간: {succ}회 성공 / {fail}회 실패\n"
                f"마지막 성공: {last_succ_str}\n"
                f"마지막 오류: {short_err}"
            )
            record_and_send(
                db, monitor_id=monitor_id, kind="heartbeat_warn",
                title=f"⚠️ {name} 이상 감지", body=body,
                priority=4, tags=["warning"],
            )
