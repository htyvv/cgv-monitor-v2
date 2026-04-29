"""FastAPI 앱 — lifespan에서 DB 초기화 + 스케줄러 + 카탈로그 부트스트랩."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlmodel import select

from .api import catalog as api_catalog
from .api import health as api_health
from .api import monitors as api_monitors
from .api import settings as api_settings
from .config import settings
from .db import get_session, init_db
from .models import Site
from .services.catalog_sync import sync_catalog
from .services.monitor_engine import send_startup_notification
from .tasks.scheduler import start_scheduler, stop_scheduler

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("cgv.main")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    log.info("DB 초기화 완료 (%s)", settings.db_path)

    # 카탈로그가 비어있으면 즉시 동기화
    with get_session() as db:
        n_sites = len(db.exec(select(Site)).all())
    if n_sites == 0:
        log.info("DB 카탈로그 비어있음 — 부트 시 sync 실행")
        try:
            sync_catalog()
        except Exception:
            log.exception("부트 sync 실패 (계속 진행, 스케줄러가 재시도)")

    start_scheduler()
    # 시작 알림 (B1)
    try:
        send_startup_notification()
    except Exception:
        log.exception("startup notification 실패 (서버는 계속 실행)")
    yield
    stop_scheduler()


def create_app() -> FastAPI:
    app = FastAPI(title="CGV Monitor v2", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(api_catalog.router)
    app.include_router(api_monitors.router)
    app.include_router(api_health.router)
    app.include_router(api_settings.router)
    return app


app = create_app()


def main():
    uvicorn.run(
        "app.main:app",
        host=settings.host, port=settings.port,
        reload=False, log_level="info",
    )


if __name__ == "__main__":
    main()
