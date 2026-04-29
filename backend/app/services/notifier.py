"""ntfy.sh 푸시 알림 전송 + 알림 이력 DB 저장.

알림 종류 (kind):
  - date_extension : 예매 가능 일자 확장        (priority 4, 진동)
  - new_show       : 같은 기간 내 신규 회차      (priority 4)
  - startup        : 서버 시작 알림              (priority 3, 조용)
  - heartbeat_ok   : 1시간 정상 동작 확인        (priority 2, 무음)
  - heartbeat_warn : 1시간 내 이상 감지          (priority 4, 진동)
"""
from __future__ import annotations
import json
import logging
import urllib.request
from typing import Iterable

from sqlmodel import Session

from ..config import settings
from ..db import get_session
from ..models import Alert

log = logging.getLogger(__name__)


def effective_ntfy_topic() -> str:
    """우선순위: AppSettings(UI 환경설정) > 환경변수(NTFY_TOPIC).
    UI 에서 사용자가 토픽을 바꾸면 즉시 반영되도록.
    호출자가 별도 db session 을 갖고 있지 않을 때 안전하게 쓰는 entry point.
    """
    try:
        from .settings_service import get_settings  # 순환 import 방지

        with get_session() as db:
            s = get_settings(db)
        topic = (s.get("ntfy_topic") or "").strip()
        if topic:
            return topic
    except Exception as e:
        log.warning("AppSettings.ntfy_topic 로드 실패 — env fallback: %s", e)
    return settings.ntfy_topic or ""


def send_ntfy(
    title: str, body: str, *,
    topic: str | None = None,
    priority: int | None = None,
    tags: Iterable[str] | None = None,
    click_url: str | None = None,
) -> bool:
    topic = topic or effective_ntfy_topic()
    if not topic:
        return False
    payload: dict = {
        "topic": topic,
        "title": title,
        "message": body,
        "priority": priority if priority is not None else settings.ntfy_priority,
        "tags": list(tags) if tags else ["clapper"],
        "markdown": True,
    }
    if click_url:
        payload["click"] = click_url
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        settings.ntfy_server.rstrip("/"),
        data=data,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return 200 <= r.status < 300
    except Exception as e:
        log.warning("ntfy 전송 실패: %s", e)
        return False


def record_and_send(
    db: Session, *,
    monitor_id: int,
    kind: str, title: str, body: str,
    priority: int | None = None,
    tags: Iterable[str] | None = None,
    click_url: str | None = None,
) -> Alert:
    """알림을 DB에 기록하고 ntfy로 발송."""
    topic = effective_ntfy_topic()
    alert = Alert(
        monitor_id=monitor_id, kind=kind, title=title, body=body,
        channel=f"ntfy:{topic}" if topic else None,
    )
    db.add(alert)
    db.flush()  # id 확보
    sent = send_ntfy(
        title, body, topic=topic or None,
        priority=priority, tags=tags, click_url=click_url,
    )
    alert.sent = sent
    db.add(alert)
    log.info("ALERT [%s] %s | sent=%s", kind, title, sent)
    return alert
