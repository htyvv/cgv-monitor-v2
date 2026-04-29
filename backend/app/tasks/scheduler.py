"""APScheduler — 카탈로그 sync(매일) + 모니터 폴링(분당).

크롤러는 Chromium을 띄우므로 동시에 여러 개 발사되면 리소스 충돌 가능.
이 모듈에서 'crawl_lock' 하나로 catalog sync와 monitor poll의 상호배제를 보장.
"""
from __future__ import annotations
import logging
import threading
from contextlib import suppress

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from sqlmodel import select

from ..config import settings
from ..db import get_session
from ..models import Monitor
from ..services.catalog_sync import sync_catalog
from ..services.monitor_engine import run_one_cycle, send_heartbeat_for_all

log = logging.getLogger(__name__)

scheduler: BackgroundScheduler | None = None

# Chromium 동시 실행 방지용 (catalog sync ↔ monitor poll 사이의 상호배제).
# Lock이 잡혀있는 동안 다른 작업은 짧은 timeout으로 시도하다 skip.
_crawl_lock = threading.Lock()


def _try_lock(holder: str, timeout_sec: float = 5.0) -> bool:
    got = _crawl_lock.acquire(timeout=timeout_sec)
    if not got:
        log.warning("crawl_lock 획득 실패 — 다른 작업 진행 중. %s 이번 tick skip", holder)
    return got


def _job_catalog_sync():
    if not _try_lock("catalog_sync", timeout_sec=10):
        return
    try:
        sync_catalog()
    except Exception:
        log.exception("catalog sync 작업 실패")
    finally:
        _crawl_lock.release()


def _job_heartbeat():
    """1시간마다 활성 모니터 각각에 대해 정상/이상 판정 알림.
    크롤은 안 하고 DB 통계만 읽으므로 crawl_lock 없음."""
    try:
        send_heartbeat_for_all()
    except Exception:
        log.exception("heartbeat 작업 실패")


def _job_monitor_tick():
    """모든 활성 모니터에 대해 단일 사이클 실행."""
    if not _try_lock("monitor_tick", timeout_sec=5):
        return
    try:
        with get_session() as db:
            mids = [m.id for m in db.exec(select(Monitor).where(Monitor.active == True)).all() if m.id]
        for mid in mids:
            try:
                run_one_cycle(mid)
            except Exception:
                log.exception("monitor %s 폴링 실패", mid)
    except Exception:
        log.exception("monitor tick 실패")
    finally:
        _crawl_lock.release()


def start_scheduler() -> BackgroundScheduler:
    global scheduler
    if scheduler is not None:
        return scheduler
    scheduler = BackgroundScheduler(timezone="Asia/Seoul")

    # 카탈로그 sync — 매일 정해진 시간 + 서버 시작 직후 1회
    minute, hour, dom, month, dow = settings.catalog_refresh_cron.split()
    scheduler.add_job(
        _job_catalog_sync,
        trigger=CronTrigger(
            minute=minute, hour=hour, day=dom, month=month, day_of_week=dow,
            timezone="Asia/Seoul",
        ),
        id="catalog_sync",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )

    # 모니터 폴링 — 매 N초 (벽시계 기준 보정은 단일 모니터 가정에서 단순화)
    scheduler.add_job(
        _job_monitor_tick,
        trigger=IntervalTrigger(seconds=settings.monitor_poll_interval_sec),
        id="monitor_tick",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )

    # Heartbeat — 매 HEARTBEAT_INTERVAL_SEC초마다 (default 3600s)
    scheduler.add_job(
        _job_heartbeat,
        trigger=IntervalTrigger(seconds=settings.heartbeat_interval_sec),
        id="heartbeat",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )
    scheduler.start()
    log.info(
        "Scheduler started — catalog cron=%s, monitor every %ss",
        settings.catalog_refresh_cron, settings.monitor_poll_interval_sec,
    )
    return scheduler


def stop_scheduler():
    global scheduler
    if scheduler:
        with suppress(Exception):
            scheduler.shutdown(wait=False)
        scheduler = None
