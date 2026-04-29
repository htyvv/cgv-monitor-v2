"""모니터 CRUD + 수동 폴링 엔드포인트."""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, HTTPException
from pydantic import BaseModel
from sqlmodel import desc, select

from ..db import get_session
from ..models import Alert, Category, Monitor, MonitorRun, Movie, Site
from ..services.monitor_engine import (
    get_last_snapshot,
    get_runtime_stats,
    reset_baseline,
    run_one_cycle,
)

router = APIRouter(prefix="/api/monitors", tags=["monitors"])


class MonitorIn(BaseModel):
    name: str
    site_no: str
    mov_no: str
    category_code: Optional[str] = None
    poll_interval_sec: int = 60
    notification_channel: Optional[str] = None
    # B5: 부분 캡처 가드 임계값 (모니터별)
    partial_min_dates_to_check: int = 3
    partial_skip_divisor: int = 2


class ValidateIn(BaseModel):
    site_no: str
    mov_no: str
    category_code: Optional[str] = None


class ValidateResult(BaseModel):
    ok: bool
    site_name: Optional[str] = None
    movie_name: Optional[str] = None
    category_name: Optional[str] = None
    total_shows: int = 0           # 모든 관 합계
    matched_shows: int = 0         # 카테고리 키워드로 매칭된 회차
    n_dates: int = 0               # 매칭된 일자 수
    date_range: Optional[str] = None
    sample_halls: list[str] = []   # 매칭된 관 이름 (중복 제거, 최대 5)
    warning: Optional[str] = None  # 경고 메시지 (0회차 등)


@router.get("")
def list_monitors():
    with get_session() as db:
        rows = db.exec(select(Monitor).order_by(Monitor.id)).all()
        out = []
        for m in rows:
            site = db.get(Site, m.site_no)
            mov = db.get(Movie, m.mov_no)
            cat = db.get(Category, m.category_code) if m.category_code else None
            out.append({
                "id": m.id, "name": m.name, "active": m.active,
                "site_no": m.site_no, "site_name": site.name if site else None,
                "mov_no": m.mov_no, "movie_name": mov.name if mov else None,
                "category_code": m.category_code,
                "category_name": cat.name if cat else None,
                "poll_interval_sec": m.poll_interval_sec,
                "notification_channel": m.notification_channel,
                "partial_min_dates_to_check": m.partial_min_dates_to_check,
                "partial_skip_divisor": m.partial_skip_divisor,
                "created_at": m.created_at.isoformat(),
                "updated_at": m.updated_at.isoformat(),
            })
        return out


@router.post("")
def create_monitor(payload: MonitorIn):
    with get_session() as db:
        if not db.get(Site, payload.site_no):
            raise HTTPException(404, f"site_no {payload.site_no} not in catalog")
        if not db.get(Movie, payload.mov_no):
            raise HTTPException(404, f"mov_no {payload.mov_no} not in catalog")
        if payload.category_code and not db.get(Category, payload.category_code):
            raise HTTPException(404, f"category_code {payload.category_code} not in catalog")
        m = Monitor(
            name=payload.name,
            site_no=payload.site_no, mov_no=payload.mov_no,
            category_code=payload.category_code,
            poll_interval_sec=payload.poll_interval_sec,
            notification_channel=payload.notification_channel,
            partial_min_dates_to_check=payload.partial_min_dates_to_check,
            partial_skip_divisor=payload.partial_skip_divisor,
        )
        db.add(m)
        db.flush()
        return {"id": m.id}


@router.get("/{monitor_id}")
def get_monitor(monitor_id: int):
    with get_session() as db:
        m = db.get(Monitor, monitor_id)
        if not m:
            raise HTTPException(404)
        site = db.get(Site, m.site_no)
        mov = db.get(Movie, m.mov_no)
        cat = db.get(Category, m.category_code) if m.category_code else None
        snap = get_last_snapshot(monitor_id)
        stats = get_runtime_stats(monitor_id)
        return {
            "id": m.id, "name": m.name, "active": m.active,
            "site_no": m.site_no, "site_name": site.name if site else None,
            "mov_no": m.mov_no, "movie_name": mov.name if mov else None,
            "category_code": m.category_code,
            "category_name": cat.name if cat else None,
            "poll_interval_sec": m.poll_interval_sec,
            "notification_channel": m.notification_channel,
            "partial_min_dates_to_check": m.partial_min_dates_to_check,
            "partial_skip_divisor": m.partial_skip_divisor,
            "created_at": m.created_at.isoformat(),
            "updated_at": m.updated_at.isoformat(),
            "last_snapshot": ({
                "n_dates": snap.n_dates, "n_shows": snap.n_shows,
                "last_date": snap.last_date,
            } if snap else None),
            "runtime_stats": {
                "succ_count": stats.get("succ_count", 0),
                "fail_count": stats.get("fail_count", 0),
                "last_success_at": (stats["last_success_at"].isoformat()
                                    if stats.get("last_success_at") else None),
                "last_error_msg": stats.get("last_error_msg", ""),
            },
        }


@router.put("/{monitor_id}")
def update_monitor(monitor_id: int, payload: MonitorIn):
    with get_session() as db:
        m = db.get(Monitor, monitor_id)
        if not m:
            raise HTTPException(404)
        m.name = payload.name
        m.site_no = payload.site_no
        m.mov_no = payload.mov_no
        m.category_code = payload.category_code
        m.poll_interval_sec = payload.poll_interval_sec
        m.notification_channel = payload.notification_channel
        m.partial_min_dates_to_check = payload.partial_min_dates_to_check
        m.partial_skip_divisor = payload.partial_skip_divisor
        m.updated_at = datetime.now()
        db.add(m)
    reset_baseline(monitor_id)  # 설정 바뀌면 baseline 초기화
    return {"ok": True}


@router.delete("/{monitor_id}")
def delete_monitor(monitor_id: int):
    with get_session() as db:
        m = db.get(Monitor, monitor_id)
        if not m:
            raise HTTPException(404)
        db.delete(m)
    reset_baseline(monitor_id)
    return {"ok": True}


@router.post("/{monitor_id}/start")
def start_monitor(monitor_id: int):
    with get_session() as db:
        m = db.get(Monitor, monitor_id)
        if not m:
            raise HTTPException(404)
        m.active = True
        m.updated_at = datetime.now()
        db.add(m)
    reset_baseline(monitor_id)
    return {"ok": True, "active": True}


@router.post("/{monitor_id}/stop")
def stop_monitor(monitor_id: int):
    with get_session() as db:
        m = db.get(Monitor, monitor_id)
        if not m:
            raise HTTPException(404)
        m.active = False
        m.updated_at = datetime.now()
        db.add(m)
    return {"ok": True, "active": False}


@router.post("/{monitor_id}/poll-now")
def poll_now(monitor_id: int, bg: BackgroundTasks):
    """수동 1회 폴링 (다음 스케줄러 tick 안 기다리고).

    비활성 모니터는 409 — silent skip 되면 사용자가 결과 안 옴을 이상하게 느낌.
    """
    with get_session() as db:
        m = db.get(Monitor, monitor_id)
        if not m:
            raise HTTPException(404)
        if not m.active:
            raise HTTPException(
                409,
                "monitor is inactive — start it first (POST /start)",
            )
    bg.add_task(run_one_cycle, monitor_id)
    return {"queued": True}


@router.get("/{monitor_id}/latest-shows")
def latest_shows(monitor_id: int):
    """가장 최근 success run의 회차별 잔여석 데이터.
    Dashboard에서 progress bar로 표시할 때 사용."""
    import json
    with get_session() as db:
        row = db.exec(
            select(MonitorRun)
            .where((MonitorRun.monitor_id == monitor_id) & (MonitorRun.status == "success"))
            .order_by(desc(MonitorRun.ts))
            .limit(1)
        ).first()
        if not row or not row.shows_json:
            return {"ts": None, "shows": []}
        try:
            shows = json.loads(row.shows_json)
        except Exception:
            shows = []
        return {"ts": row.ts.isoformat(), "shows": shows}


@router.get("/{monitor_id}/runs")
def recent_runs(monitor_id: int, limit: int = 50):
    with get_session() as db:
        rows = db.exec(
            select(MonitorRun).where(MonitorRun.monitor_id == monitor_id)
            .order_by(desc(MonitorRun.ts)).limit(limit)
        ).all()
        return [
            {
                "id": r.id, "ts": r.ts.isoformat(),
                "status": r.status, "shows_count": r.shows_count,
                "date_range_start": r.date_range_start, "date_range_end": r.date_range_end,
                "cycle_dur_sec": round(r.cycle_dur_sec, 2),
                "error_message": r.error_message,
            }
            for r in rows
        ]


@router.post("/validate", response_model=ValidateResult)
def validate_combo(payload: ValidateIn):
    """모니터 생성 전 (site, movie, category) 조합으로 1회 폴링해서
    실제로 매칭되는 회차가 있는지 확인. 시간이 걸리므로(약 16초) 동기 호출."""
    from ..crawlers import CgvSession, fetch_schedule
    from ..config import settings as _settings
    from ..models import Category as Cat, Movie as Mov, Site as Sit

    with get_session() as db:
        site = db.get(Sit, payload.site_no)
        movie = db.get(Mov, payload.mov_no)
        category = db.get(Cat, payload.category_code) if payload.category_code else None
        if not site:
            raise HTTPException(404, f"site_no {payload.site_no} 카탈로그에 없음")
        if not movie:
            raise HTTPException(404, f"mov_no {payload.mov_no} 카탈로그에 없음")
        site_name = site.name
        movie_name = movie.name
        cat_name = category.name if category else None
        cat_keywords = list(category.keywords) if category else []

    # 실제 폴링 (mock 모드면 시드 데이터)
    from ..crawlers.mock import fetch_schedule_mock, is_mock_enabled
    try:
        if is_mock_enabled():
            snap = fetch_schedule_mock(
                site_no=payload.site_no, site_name=site_name, mov_no=payload.mov_no
            )
        else:
            with CgvSession(headless=_settings.headless) as sess:
                snap = fetch_schedule(
                    sess, site_no=payload.site_no, site_name=site_name, mov_no=payload.mov_no
                )
    except Exception as e:
        return ValidateResult(
            ok=False, site_name=site_name, movie_name=movie_name, category_name=cat_name,
            warning=f"크롤 실패: {type(e).__name__}: {e}"[:200],
        )

    all_shows = snap.all_shows
    if not all_shows:
        return ValidateResult(
            ok=False, site_name=site_name, movie_name=movie_name, category_name=cat_name,
            total_shows=0, matched_shows=0,
            warning="이 영화·극장 조합으로는 현재 등록된 회차가 0개입니다. "
                    "(영화가 그 극장에 안 걸려있거나, 아직 예매 안 풀림)",
        )

    if cat_keywords:
        kws = [k.upper() for k in cat_keywords if k]
        matched = [s for s in all_shows if any(
            k in (f"{s.hall} {s.movknd_label}").upper() for k in kws
        )]
    else:
        matched = list(all_shows)

    halls = []
    seen = set()
    for s in matched:
        if s.hall not in seen:
            seen.add(s.hall)
            halls.append(s.hall)
        if len(halls) >= 5:
            break

    n_dates = len({s.date for s in matched})
    d0, d1 = (matched[0].date, matched[-1].date) if matched else ("", "")
    date_range = f"{d0[:4]}-{d0[4:6]}-{d0[6:]} ~ {d1[:4]}-{d1[4:6]}-{d1[6:]}" if d0 else None

    warning = None
    if not matched:
        warning = (
            f"이 영화는 '{site_name}'에서 {len(all_shows)}회차 상영 중이지만, "
            f"'{cat_name}' 카테고리(키워드 {cat_keywords})로 매칭되는 관이 없습니다. "
            "다른 카테고리로 바꾸거나 '전체'로 설정하세요."
        )

    return ValidateResult(
        ok=bool(matched),
        site_name=site_name, movie_name=movie_name, category_name=cat_name,
        total_shows=len(all_shows), matched_shows=len(matched),
        n_dates=n_dates, date_range=date_range,
        sample_halls=halls, warning=warning,
    )


@router.get("/{monitor_id}/alerts")
def recent_alerts(monitor_id: int, limit: int = 30):
    with get_session() as db:
        rows = db.exec(
            select(Alert).where(Alert.monitor_id == monitor_id)
            .order_by(desc(Alert.ts)).limit(limit)
        ).all()
        return [
            {
                "id": r.id, "ts": r.ts.isoformat(),
                "kind": r.kind, "title": r.title, "body": r.body,
                "channel": r.channel, "sent": r.sent,
            }
            for r in rows
        ]
