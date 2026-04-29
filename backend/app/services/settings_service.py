"""환경설정 (AppSettings) 로드/저장 + 기본값 + 검증.

설계 노트:
  - 단일 행 JSON. 스키마는 코드의 DEFAULTS 가 진실의 원본.
  - 실제 사용자 정의 값은 user 데이터(JSON)로 머지된다 — 누락된 키는 기본값.
  - settings.py(Pydantic env)와는 다른 layer:
      * Pydantic settings  : 부팅용(포트, DB 경로) — 환경변수 우선
      * AppSettings (이 파일): 런타임 사용자 환경설정 — UI 에서 변경
"""
from __future__ import annotations

import json
import logging
from datetime import datetime
from typing import Any

from sqlmodel import Session, select

from ..models import AppSettings

log = logging.getLogger(__name__)


# ---- Defaults (UI의 mockup 과 1:1 매핑) ----------------------------------

DEFAULTS: dict[str, Any] = {
    # 01 확인 주기
    "poll_mode": "balanced",          # relaxed | balanced | sharp | custom
    "poll_interval_sec": 60,          # 사용자 직접 설정 시 사용
    # 02 방해 금지
    "quiet_hours_enabled": False,
    "quiet_hours_start": "00:00",
    "quiet_hours_end": "07:00",
    # 03 알림 채널
    "channel": "ntfy",                # ntfy | discord | slack
    "ntfy_topic": "",
    "discord_webhook": "",
    "slack_webhook": "",
    # 04 알림 종류
    "alert_kinds": {
        "new_show": True,
        "date_extension": True,
        "sold_out": False,
        "heartbeat_ok": True,
        "partial_warn": True,
    },
    # 05 메시지 형식
    "message_tone": "concise",        # concise | detailed | casual
    "message_emoji": True,
    # 06 데이터 보관
    "retention_runs_per_monitor": 100,
    # 07 외형
    "theme": "dark",                  # dark | light | auto
}

POLL_PRESETS = {
    "relaxed": 300,
    "balanced": 60,
    "sharp": 30,
}

VALID_CHANNELS = {"ntfy", "discord", "slack"}
VALID_TONES = {"concise", "detailed", "casual"}
VALID_THEMES = {"dark", "light", "auto"}
VALID_KINDS = set(DEFAULTS["alert_kinds"].keys())


def _load_row(db: Session) -> AppSettings:
    row = db.exec(select(AppSettings).where(AppSettings.id == 1)).first()
    if row is None:
        row = AppSettings(id=1, data_json=json.dumps(DEFAULTS))
        db.add(row)
        db.flush()
    return row


def get_settings(db: Session) -> dict[str, Any]:
    """현재 설정값 (defaults + 사용자 override 머지)."""
    row = _load_row(db)
    try:
        user = json.loads(row.data_json or "{}")
    except Exception:
        log.warning("AppSettings.data_json 손상 — defaults 로 reset")
        user = {}

    out: dict[str, Any] = {**DEFAULTS, **user}
    # nested dict (alert_kinds) 도 머지
    out["alert_kinds"] = {**DEFAULTS["alert_kinds"], **(user.get("alert_kinds") or {})}
    return out


def update_settings(db: Session, patch: dict[str, Any]) -> dict[str, Any]:
    """일부 키만 업데이트 (PATCH 의미). 검증 후 저장하고 머지된 결과 반환."""
    row = _load_row(db)
    try:
        cur = json.loads(row.data_json or "{}")
    except Exception:
        cur = {}

    cleaned = _validate_patch(patch)
    # alert_kinds 는 깊게 머지
    if "alert_kinds" in cleaned:
        cur_kinds = {**(cur.get("alert_kinds") or {}), **cleaned["alert_kinds"]}
        cleaned["alert_kinds"] = cur_kinds

    cur.update(cleaned)
    row.data_json = json.dumps(cur)
    row.updated_at = datetime.now()
    db.add(row)
    db.flush()
    return get_settings(db)


def _validate_patch(patch: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in patch.items():
        if k == "poll_mode":
            if v not in ("relaxed", "balanced", "sharp", "custom"):
                raise ValueError(f"invalid poll_mode: {v}")
            out[k] = v
        elif k == "poll_interval_sec":
            iv = int(v)
            if not (15 <= iv <= 600):
                raise ValueError(f"poll_interval_sec must be 15..600, got {iv}")
            out[k] = iv
        elif k == "quiet_hours_enabled":
            out[k] = bool(v)
        elif k in ("quiet_hours_start", "quiet_hours_end"):
            sv = str(v)
            if len(sv) != 5 or sv[2] != ":":
                raise ValueError(f"{k} must be HH:MM, got {sv!r}")
            out[k] = sv
        elif k == "channel":
            if v not in VALID_CHANNELS:
                raise ValueError(f"invalid channel: {v}")
            out[k] = v
        elif k in ("ntfy_topic", "discord_webhook", "slack_webhook"):
            out[k] = str(v or "")
        elif k == "alert_kinds":
            if not isinstance(v, dict):
                raise ValueError("alert_kinds must be object")
            kinds = {}
            for kk, vv in v.items():
                if kk not in VALID_KINDS:
                    raise ValueError(f"unknown alert kind: {kk}")
                kinds[kk] = bool(vv)
            out[k] = kinds
        elif k == "message_tone":
            if v not in VALID_TONES:
                raise ValueError(f"invalid message_tone: {v}")
            out[k] = v
        elif k == "message_emoji":
            out[k] = bool(v)
        elif k == "retention_runs_per_monitor":
            iv = int(v)
            if not (20 <= iv <= 500):
                raise ValueError(f"retention must be 20..500, got {iv}")
            out[k] = iv
        elif k == "theme":
            if v not in VALID_THEMES:
                raise ValueError(f"invalid theme: {v}")
            out[k] = v
        # 알 수 없는 키는 무시 (forward compat)
    return out


def reset_settings(db: Session) -> dict[str, Any]:
    row = _load_row(db)
    row.data_json = json.dumps(DEFAULTS)
    row.updated_at = datetime.now()
    db.add(row)
    db.flush()
    return get_settings(db)


# ---- Helpers used by other backend code ----------------------------------

def effective_poll_interval_sec(s: dict[str, Any]) -> int:
    """모니터 폴링 주기 — 프리셋 또는 custom 값."""
    mode = s.get("poll_mode", "balanced")
    if mode == "custom":
        return int(s.get("poll_interval_sec", 60))
    return POLL_PRESETS.get(mode, 60)


def is_alert_kind_enabled(s: dict[str, Any], kind: str) -> bool:
    kinds = s.get("alert_kinds") or {}
    # 알 수 없는 종류는 default True (서버 측 새 종류 차단 방지)
    return bool(kinds.get(kind, True))


def is_in_quiet_hours(s: dict[str, Any], now: datetime | None = None) -> bool:
    if not s.get("quiet_hours_enabled"):
        return False
    now = now or datetime.now()
    cur = now.hour * 60 + now.minute
    start = _hm_to_min(s.get("quiet_hours_start", "00:00"))
    end = _hm_to_min(s.get("quiet_hours_end", "07:00"))
    if start == end:
        return False
    if start < end:
        return start <= cur < end
    # wrap 자정 (예: 22:00 ~ 07:00)
    return cur >= start or cur < end


def _hm_to_min(s: str) -> int:
    try:
        h, m = s.split(":")
        return int(h) * 60 + int(m)
    except Exception:
        return 0
