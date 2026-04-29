"""환경설정 (AppSettings) 동작 테스트.

시나리오 단위 (사용자가 보내는 PATCH → 화면에서 보일 결과 = 응답값):
  S-1  GET 미설정 상태 → defaults 그대로 반환
  S-2  PUT poll_mode='relaxed' → 그 값이 영속화
  S-3  PUT alert_kinds 깊은 머지 — 다른 종류는 유지
  S-4  PUT poll_interval_sec=10 → 400 (검증 실패)
  S-5  PUT theme='neon' → 400 (validity)
  S-6  reset → 모든 값이 defaults
  S-7  알 수 없는 키는 무시 (forward compat)
  S-8  effective_poll_interval_sec helper — preset 매핑
  S-9  is_in_quiet_hours — 정상 + 자정 wrap
  S-10 is_alert_kind_enabled — 알 수 없는 종류는 True (fail-open)
"""
from __future__ import annotations

import pytest
from datetime import datetime


def test_S1_get_defaults_when_unset(client):
    r = client.get("/api/settings")
    assert r.status_code == 200
    data = r.json()
    assert data["poll_mode"] == "balanced"
    assert data["channel"] == "ntfy"
    assert data["alert_kinds"]["new_show"] is True
    assert data["alert_kinds"]["sold_out"] is False
    assert data["theme"] == "dark"
    assert data["retention_runs_per_monitor"] == 100


def test_S2_put_poll_mode_persists(client):
    r = client.put("/api/settings", json={"poll_mode": "relaxed"})
    assert r.status_code == 200
    assert r.json()["poll_mode"] == "relaxed"
    # 두 번째 GET 도 동일
    r2 = client.get("/api/settings")
    assert r2.json()["poll_mode"] == "relaxed"


def test_S3_alert_kinds_deep_merge(client):
    # 처음 sold_out 만 켜기
    client.put("/api/settings", json={"alert_kinds": {"sold_out": True}})
    # 그 다음 heartbeat_ok 끄기 — sold_out 유지되어야
    r = client.put("/api/settings", json={"alert_kinds": {"heartbeat_ok": False}})
    kinds = r.json()["alert_kinds"]
    assert kinds["sold_out"] is True, "이전 PATCH 의 sold_out=True 가 유지되어야"
    assert kinds["heartbeat_ok"] is False
    assert kinds["new_show"] is True  # default


def test_S4_invalid_poll_interval_400(client):
    r = client.put("/api/settings", json={"poll_interval_sec": 5})
    assert r.status_code == 400
    assert "15..600" in r.json()["detail"]


def test_S5_invalid_theme_400(client):
    r = client.put("/api/settings", json={"theme": "neon"})
    assert r.status_code == 400


def test_S6_reset_returns_defaults(client):
    client.put("/api/settings", json={"poll_mode": "sharp", "theme": "light"})
    r = client.post("/api/settings/reset")
    assert r.status_code == 200
    d = r.json()
    assert d["poll_mode"] == "balanced"
    assert d["theme"] == "dark"


def test_S7_unknown_key_ignored(client):
    # SettingsPatch 가 model 에 없는 키는 자동 drop (Pydantic v2 기본 동작)
    r = client.put("/api/settings", json={"poll_mode": "sharp", "made_up_key": "x"})
    assert r.status_code == 200
    assert r.json()["poll_mode"] == "sharp"
    assert "made_up_key" not in r.json()


def test_S8_effective_poll_interval():
    from app.services.settings_service import effective_poll_interval_sec, DEFAULTS

    assert effective_poll_interval_sec(DEFAULTS) == 60  # balanced default
    assert effective_poll_interval_sec({**DEFAULTS, "poll_mode": "relaxed"}) == 300
    assert effective_poll_interval_sec({**DEFAULTS, "poll_mode": "sharp"}) == 30
    assert effective_poll_interval_sec(
        {**DEFAULTS, "poll_mode": "custom", "poll_interval_sec": 90}
    ) == 90


def test_S9_quiet_hours_normal_and_wrap():
    from app.services.settings_service import is_in_quiet_hours, DEFAULTS

    # disabled → 항상 False
    assert is_in_quiet_hours(DEFAULTS, datetime(2026, 1, 1, 3, 0)) is False

    s = {**DEFAULTS, "quiet_hours_enabled": True,
         "quiet_hours_start": "01:00", "quiet_hours_end": "07:00"}
    assert is_in_quiet_hours(s, datetime(2026, 1, 1, 3, 0)) is True
    assert is_in_quiet_hours(s, datetime(2026, 1, 1, 8, 0)) is False
    assert is_in_quiet_hours(s, datetime(2026, 1, 1, 0, 30)) is False

    # 자정 wrap (22:00 ~ 07:00)
    s2 = {**DEFAULTS, "quiet_hours_enabled": True,
          "quiet_hours_start": "22:00", "quiet_hours_end": "07:00"}
    assert is_in_quiet_hours(s2, datetime(2026, 1, 1, 23, 0)) is True
    assert is_in_quiet_hours(s2, datetime(2026, 1, 1, 3, 0)) is True
    assert is_in_quiet_hours(s2, datetime(2026, 1, 1, 12, 0)) is False


def test_S10_alert_kind_enabled_default_true_for_unknown():
    from app.services.settings_service import is_alert_kind_enabled, DEFAULTS

    assert is_alert_kind_enabled(DEFAULTS, "new_show") is True
    assert is_alert_kind_enabled(DEFAULTS, "sold_out") is False
    # 알 수 없는 종류 → fail-open
    assert is_alert_kind_enabled(DEFAULTS, "totally_new_kind") is True


# ─── ntfy 토픽 wiring (UI 환경설정 → 실제 발송) ──────────────────────────

def test_S11_effective_ntfy_topic_prefers_appsettings_over_env(
    patch_engine, monkeypatch
):
    """UI에서 토픽을 바꾸면 env(NTFY_TOPIC)와 무관하게 그 값이 쓰여야.

    오늘 사고 회귀: 사용자가 Settings 화면에서 토픽 입력 → 저장됨 → 그러나
    record_and_send 는 settings.ntfy_topic(env) 만 보고 있어서 실제로는 발송 안 됨.
    """
    from app.config import settings as cfg
    from app.services.notifier import effective_ntfy_topic
    from app.services.settings_service import update_settings
    from sqlmodel import Session

    # env 에는 'env-topic' 박혀있는 상태 가정
    monkeypatch.setattr(cfg, "ntfy_topic", "env-topic")

    # AppSettings 비어있으면 env fallback
    assert effective_ntfy_topic() == "env-topic"

    # AppSettings 에 ui-topic 저장
    with Session(patch_engine, expire_on_commit=False) as db:
        update_settings(db, {"ntfy_topic": "ui-topic"})
        db.commit()

    # 이제 UI 값이 우선
    assert effective_ntfy_topic() == "ui-topic"

    # UI 에서 빈 문자열로 바꾸면 다시 env fallback
    with Session(patch_engine, expire_on_commit=False) as db:
        update_settings(db, {"ntfy_topic": ""})
        db.commit()
    assert effective_ntfy_topic() == "env-topic"


def test_S12_record_and_send_uses_effective_topic(
    patch_engine, monitor, monkeypatch
):
    """record_and_send 는 alert.channel 에 effective_ntfy_topic 을 박아야."""
    from app.config import settings as cfg
    from app.services import notifier
    from app.services.notifier import record_and_send
    from app.services.settings_service import update_settings
    from sqlmodel import Session

    # env 는 비어있고 UI 만 'my-phone' 으로 설정
    monkeypatch.setattr(cfg, "ntfy_topic", "")
    sent_calls: list[tuple] = []
    monkeypatch.setattr(
        notifier, "send_ntfy",
        lambda title, body, **kw: (sent_calls.append((title, kw.get("topic"))), True)[1],
    )

    with Session(patch_engine, expire_on_commit=False) as db:
        update_settings(db, {"ntfy_topic": "my-phone"})
        db.commit()
        alert = record_and_send(
            db, monitor_id=monitor.id,
            kind="new_show", title="테스트", body="메시지",
        )

    assert alert.channel == "ntfy:my-phone", \
        f"alert.channel 이 UI 토픽을 반영해야: {alert.channel!r}"
    assert sent_calls and sent_calls[0][1] == "my-phone", \
        f"send_ntfy 호출이 UI 토픽으로 이루어져야: {sent_calls!r}"


def test_S13_health_endpoint_exposes_effective_ntfy_topic(client, monkeypatch):
    """/api/health 가 effective topic 을 노출 — Dashboard 가 표시할 값."""
    from app.config import settings as cfg

    # env 비어있고 UI 도 비어있으면 ntfy_topic_set=False, ntfy_topic=""
    monkeypatch.setattr(cfg, "ntfy_topic", "")
    r = client.get("/api/health")
    assert r.status_code == 200
    h = r.json()
    assert h["settings"]["ntfy_topic_set"] is False
    assert h["settings"]["ntfy_topic"] == ""

    # UI 에서 토픽 등록 → health 가 즉시 반영
    client.put("/api/settings", json={"ntfy_topic": "abc-xyz"})
    r2 = client.get("/api/health")
    h2 = r2.json()
    assert h2["settings"]["ntfy_topic_set"] is True
    assert h2["settings"]["ntfy_topic"] == "abc-xyz"
    # env 는 여전히 비어있음
    assert h2["settings"]["ntfy_topic_env_set"] is False
