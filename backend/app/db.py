"""SQLite + SQLModel 엔진 + Alembic 마이그레이션 헬퍼.

Alembic 워크플로우:
  - 새 설치: alembic upgrade head → 모든 테이블 생성
  - 기존 사용자(alembic 도입 이전): 자동 stamp head (DB는 그대로, 버전 표시만)
  - 모델 변경 후: `alembic revision --autogenerate -m "..."` → 다음 부팅 시 자동 적용
"""
from __future__ import annotations

import logging
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from sqlalchemy import inspect
from sqlmodel import Session, SQLModel, create_engine

from .config import settings

log = logging.getLogger(__name__)

settings.db_path.parent.mkdir(parents=True, exist_ok=True)
DB_URL = f"sqlite:///{settings.db_path.as_posix()}"

engine = create_engine(
    DB_URL,
    echo=False,
    connect_args={"check_same_thread": False},
)


def _alembic_config():
    """alembic.ini의 절대 경로를 박은 Config 객체."""
    from alembic.config import Config

    # backend/alembic.ini  (이 파일은 backend/app/db.py 기준 ..)
    ini = Path(__file__).resolve().parent.parent / "alembic.ini"
    cfg = Config(str(ini))
    cfg.set_main_option("script_location", str(ini.parent / "alembic"))
    cfg.set_main_option("sqlalchemy.url", DB_URL)
    return cfg


def init_db() -> None:
    """DB 스키마 동기화. 새 DB든 기존 DB든 호출 가능 (idempotent).

    1) 모델 metadata로 누락된 테이블 생성 (create_all — idempotent)
    2) Alembic 미설치 DB(기존 사용자) → stamp head로 마킹
    3) Alembic 설치 DB → upgrade head로 펜딩 마이그레이션 적용
    """
    from alembic import command

    # 모델 import (등록 트리거)
    from .models import catalog as _c  # noqa: F401
    from .models import monitor as _m  # noqa: F401

    cfg = _alembic_config()

    from sqlalchemy import text

    inspector = inspect(engine)
    table_names = set(inspector.get_table_names())
    has_app_tables = "monitor" in table_names

    # alembic_version 테이블 + 행까지 모두 있어야 "tracked" 상태
    has_alembic_row = False
    if "alembic_version" in table_names:
        with engine.connect() as conn:
            r = conn.execute(text("SELECT version_num FROM alembic_version")).fetchone()
            has_alembic_row = r is not None

    if has_app_tables and not has_alembic_row:
        # 기존 사용자 — alembic 도입 전 또는 stamp 안된 상태. 현재 head로 마킹만.
        log.info("기존 DB 감지 — alembic stamp head (마이그레이션 추적 시작)")
        SQLModel.metadata.create_all(engine)  # 누락된 새 테이블/컬럼 보충 (idempotent)
        command.stamp(cfg, "head")
        return

    # 새 DB 또는 alembic-tracked DB → 정상 upgrade
    log.info("alembic upgrade head")
    command.upgrade(cfg, "head")
    # 안전망: SQLModel이 추가/수정한 테이블 중 마이그레이션에 빠진 게 있을 경우 보충
    SQLModel.metadata.create_all(engine)


@contextmanager
def get_session() -> Iterator[Session]:
    # expire_on_commit=False : 같은 객체를 with 블록 밖에서 (제한된 범위로) 읽어도
    # DetachedInstanceError가 나지 않게 한다.
    s = Session(engine, expire_on_commit=False)
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()
