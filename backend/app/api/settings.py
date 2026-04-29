"""환경설정 API — UI의 /settings 페이지와 1:1."""
from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ..db import get_session
from ..services.settings_service import (
    get_settings,
    reset_settings,
    update_settings,
)
from ..services.notifier import send_ntfy

router = APIRouter(prefix="/api/settings", tags=["settings"])


class SettingsPatch(BaseModel):
    """모든 필드 optional — UI 가 변경된 키만 PATCH."""

    poll_mode: Optional[str] = None
    poll_interval_sec: Optional[int] = None
    quiet_hours_enabled: Optional[bool] = None
    quiet_hours_start: Optional[str] = None
    quiet_hours_end: Optional[str] = None
    channel: Optional[str] = None
    ntfy_topic: Optional[str] = None
    discord_webhook: Optional[str] = None
    slack_webhook: Optional[str] = None
    alert_kinds: Optional[dict[str, bool]] = None
    message_tone: Optional[str] = None
    message_emoji: Optional[bool] = None
    retention_runs_per_monitor: Optional[int] = None
    theme: Optional[str] = None


@router.get("")
def read_settings() -> dict[str, Any]:
    with get_session() as db:
        return get_settings(db)


@router.put("")
def write_settings(payload: SettingsPatch) -> dict[str, Any]:
    patch = payload.model_dump(exclude_none=True)
    if not patch:
        # 빈 PATCH — 그냥 현재값 반환 (UI 가 noop 호출해도 안전)
        with get_session() as db:
            return get_settings(db)
    try:
        with get_session() as db:
            return update_settings(db, patch)
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.post("/reset")
def reset_endpoint() -> dict[str, Any]:
    with get_session() as db:
        return reset_settings(db)


class TestSendIn(BaseModel):
    title: str = Field(default="CGV 모니터 테스트 알림")
    body: str = Field(default="이 메시지가 보이면 채널 설정이 정상입니다.")
    topic_override: Optional[str] = None  # UI 가 저장 전 미리 시험


@router.post("/test-send")
def test_send(payload: TestSendIn) -> dict[str, Any]:
    """현재 설정된 채널로 테스트 알림 발송."""
    with get_session() as db:
        s = get_settings(db)
    channel = s.get("channel", "ntfy")
    if channel != "ntfy":
        return {
            "ok": False,
            "channel": channel,
            "reason": f"{channel} 채널은 아직 미구현입니다 — ntfy 사용 권장",
        }
    topic = payload.topic_override or s.get("ntfy_topic") or ""
    if not topic:
        return {
            "ok": False, "channel": "ntfy",
            "reason": "ntfy_topic 이 비어있습니다 — 환경설정에서 토픽을 설정하세요",
        }
    sent = send_ntfy(payload.title, payload.body, topic=topic)
    return {"ok": bool(sent), "channel": "ntfy", "topic": topic}
