"""사용자 환경설정 — 단일 행 JSON 컬럼.

UI의 7개 섹션(확인 주기 / 방해 금지 / 채널 / 알림 종류 / 메시지 형식 /
데이터 보관 / 외형)은 모두 이 한 행 안의 JSON 으로 저장된다.
스키마 변경 시 alembic 없이도 default 값으로 안전하게 fallback 한다.
"""
from __future__ import annotations
from datetime import datetime
from typing import Optional

from sqlmodel import Field, SQLModel


class AppSettings(SQLModel, table=True):
    """싱글톤 — id=1 행만 존재."""

    id: Optional[int] = Field(default=1, primary_key=True)
    data_json: str = "{}"  # JSON-encoded settings dict
    updated_at: datetime = Field(default_factory=datetime.now)
