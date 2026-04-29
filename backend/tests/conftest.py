"""pytest 픽스처 — in-memory SQLite + 깨끗한 상태로 격리된 테스트 환경.

핵심 픽스처:
  engine        : in-memory SQLite (StaticPool로 동일 connection 공유)
  patch_engine  : app.db.engine 을 테스트 엔진으로 monkeypatch
  session       : 직접 DB access용 SQLModel Session
  seeded_catalog: 사이트/영화/카테고리 사전 시드
  monitor       : 활성 모니터 1개 (헤일메리/용산/IMAX)
  reset_caches  : monitor_engine 의 in-memory baseline 캐시 클리어
  client        : FastAPI TestClient (스케줄러/sync/알림은 no-op 패치)
"""
from __future__ import annotations

from typing import Iterator

import pytest
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

# 모델 metadata 등록 트리거
from app.models import catalog as _c  # noqa: F401
from app.models import monitor as _m  # noqa: F401


@pytest.fixture
def engine():
    """테스트 격리용 in-memory SQLite. 매 테스트마다 새 엔진."""
    eng = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(eng)
    return eng


@pytest.fixture
def patch_engine(monkeypatch, engine):
    """app.db.engine 을 테스트 engine 으로 교체.
    이후 services 에서 호출되는 get_session() 도 자동으로 테스트 engine 사용."""
    from app import db as app_db

    monkeypatch.setattr(app_db, "engine", engine)
    return engine


@pytest.fixture
def session(patch_engine) -> Iterator[Session]:
    """직접 DB 조작용 세션. expire_on_commit=False 라 commit 후에도 객체 유효."""
    with Session(patch_engine, expire_on_commit=False) as s:
        yield s


@pytest.fixture
def reset_caches():
    """monitor_engine 의 메모리 baseline 캐시 초기화."""
    from app.services.monitor_engine import _LAST_SNAPSHOTS

    _LAST_SNAPSHOTS.clear()
    yield
    _LAST_SNAPSHOTS.clear()


@pytest.fixture
def seeded_catalog(session):
    """기본 카탈로그 시드: 1 site / 1 movie / 3 categories."""
    from app.models import Category, Movie, Site

    site = Site(
        site_no="0013",
        name="CGV 용산아이파크몰",
        area_code="01",
        area_name="서울",
    )
    site2 = Site(
        site_no="0001",
        name="CGV 강남",
        area_code="01",
        area_name="서울",
    )
    movie = Movie(
        mov_no="30000994",
        name="프로젝트 헤일메리",
        eng_name="PROJECT HAIL MARY",
        duration_min=125,
    )
    movie2 = Movie(mov_no="30001234", name="다른 영화", duration_min=110)
    cat_imax = Category(code="04", name="IMAX", keywords_csv="IMAX,아이맥스")
    cat_4dx = Category(code="09", name="4DX", keywords_csv="4DX")
    cat_screenx = Category(
        code="02", name="SCREENX", keywords_csv="SCREENX,스크린X"
    )
    session.add_all([site, site2, movie, movie2, cat_imax, cat_4dx, cat_screenx])
    session.commit()
    return {
        "site": site,
        "site2": site2,
        "movie": movie,
        "movie2": movie2,
        "cat_imax": cat_imax,
        "cat_4dx": cat_4dx,
        "cat_screenx": cat_screenx,
    }


@pytest.fixture
def monitor(session, seeded_catalog, reset_caches):
    """기본 활성 모니터 (헤일메리 × 용산 × IMAX, 60s 폴링)."""
    from app.models import Monitor

    m = Monitor(
        name="헤일메리 — 용산 IMAX",
        site_no="0013",
        mov_no="30000994",
        category_code="04",
        active=True,
        poll_interval_sec=60,
    )
    session.add(m)
    session.commit()
    session.refresh(m)
    return m


@pytest.fixture
def client(patch_engine, seeded_catalog, monkeypatch):
    """FastAPI TestClient — 스케줄러/외부 sync/알림은 no-op 으로 패치."""
    # main 모듈 import 후 그쪽 참조를 패치 (lifespan 에서 호출되는 이름들)
    import app.main as main_mod
    import app.services.catalog_sync as cs

    monkeypatch.setattr(main_mod, "init_db", lambda: None)
    monkeypatch.setattr(main_mod, "sync_catalog", lambda: None)
    monkeypatch.setattr(main_mod, "send_startup_notification", lambda: None)
    monkeypatch.setattr(main_mod, "start_scheduler", lambda: None)
    monkeypatch.setattr(main_mod, "stop_scheduler", lambda: None)
    monkeypatch.setattr(cs, "sync_catalog", lambda: None)

    from fastapi.testclient import TestClient

    app = main_mod.create_app()
    with TestClient(app) as c:
        yield c


# ─── 도메인 헬퍼 ─────────────────────────────────────────────────────────────
def make_show(
    *,
    date: str,
    time: str = "1330",
    hall: str = "IMAX관",
    seq: str = "1",
    free: int = 300,
    total: int = 624,
    site_no: str = "0013",
    site_name: str = "CGV 용산아이파크몰",
    mov_no: str = "30000994",
    mov_name: str = "프로젝트 헤일메리",
    movknd_label: str = "IMAX LASER 2D",
):
    """테스트용 Showtime DTO 빌더. 의미 있는 기본값."""
    from app.crawlers.schedule import Showtime

    return Showtime(
        site_no=site_no,
        site_name=site_name,
        mov_no=mov_no,
        mov_name=mov_name,
        prod_name=f"{mov_name}({movknd_label})",
        hall=hall,
        movknd_label=movknd_label,
        date=date,
        time=time,
        seq=seq,
        free_seats=free,
        total_seats=total,
    )
