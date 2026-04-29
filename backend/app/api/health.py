"""헬스/대시보드용 API."""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter
from sqlmodel import select

from ..config import settings
from ..db import get_session
from ..models import Monitor, MonitorRun
from ..services.notifier import effective_ntfy_topic
from ..tasks import scheduler as scheduler_module  # module 참조: 매 호출마다 최신 값 lookup

router = APIRouter(prefix="/api/health", tags=["health"])


@router.get("")
def health():
    # `from .scheduler import scheduler` 로 가져오면 import 시점의 None 이 박혀서
    # start_scheduler() 후에도 갱신을 못 본다. module 을 import 해 매번 attribute 접근.
    s = scheduler_module.scheduler
    sched_running = bool(s and s.running)
    jobs = []
    if s:
        for j in s.get_jobs():
            jobs.append({
                "id": j.id,
                "next_run_time": j.next_run_time.isoformat() if j.next_run_time else None,
            })
    with get_session() as db:
        active_count = len(
            db.exec(select(Monitor).where(Monitor.active == True)).all()
        )
        last_run_row = db.exec(
            select(MonitorRun).order_by(MonitorRun.ts.desc())
        ).first()
        # ORM 객체는 세션 밖에서 access하면 DetachedInstanceError가 나므로
        # 세션 안에서 primitive로 추출.
        last_run = (
            {"ts": last_run_row.ts.isoformat(), "status": last_run_row.status}
            if last_run_row else None
        )
    # 실제 발송에 쓰일 최종 토픽 (UI AppSettings 우선, env fallback)
    topic = effective_ntfy_topic()
    return {
        "now": datetime.now().isoformat(timespec="seconds"),
        "scheduler_running": sched_running,
        "scheduler_jobs": jobs,
        "active_monitors": active_count,
        "last_run": last_run,
        "settings": {
            "monitor_poll_interval_sec": settings.monitor_poll_interval_sec,
            "catalog_refresh_cron": settings.catalog_refresh_cron,
            # UI 호환을 위해 기존 키 유지 + effective topic 도 함께 노출
            "ntfy_topic_set": bool(topic),
            "ntfy_topic": topic,
            # env 만 본 결과 (debug 용)
            "ntfy_topic_env_set": bool(settings.ntfy_topic),
        },
    }
