"""heartbeat 행동 검증.

heartbeat 은 사용자가 받는 가장 빈번한 알림이므로 'healthy' 판정 기준이 정확해야
한다. 너무 엄격하면 알림 폭격, 너무 느슨하면 모니터 다운을 놓침.

문서화된 약속 (services/monitor_engine.send_heartbeat_for_all + monitor.py 의 동등 로직):
  H1) ntfy 미설정 → heartbeat 자체를 발송하지 않음
  H2) healthy = (회차 ≥ 1) AND (최근 성공 ≤ 10분) AND (실패율 < 0.5)
        → kind='heartbeat_ok', priority=2 (silent)
  H3) NOT healthy → kind='heartbeat_warn', priority=4 (vibrate)
        unhealthy 사유 후보: 회차 0개 / 마지막 성공 오래됨 / 실패율 높음
  H4) 활성 모니터 각각에 대해 1개씩 alert 발사 (모니터별 독립 판정)
"""
from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from sqlmodel import select


@pytest.fixture
def captured_ntfy(monkeypatch):
    """send_ntfy 호출을 가로채 (title, body, priority, tags) 만 기록.
    실제 HTTP 안 가게."""
    calls: list[dict] = []

    def fake_send_ntfy(title, body, *, topic=None, priority=None, tags=None, click_url=None):
        calls.append(
            {
                "title": title,
                "body": body,
                "priority": priority,
                "tags": list(tags) if tags else None,
            }
        )
        return True

    monkeypatch.setattr(
        "app.services.notifier.send_ntfy", fake_send_ntfy
    )
    # ntfy_topic 이 비어있으면 record_and_send 가 알림 채널을 'None' 으로 설정만 하고
    # send_ntfy 호출은 우리 fake 가 가로채므로 OK. heartbeat 로직 자체가
    # ntfy_topic 미설정 시 skip 하므로 그 분기를 우회하려면 topic 도 세팅.
    from app.config import settings as _settings

    monkeypatch.setattr(_settings, "ntfy_topic", "test-topic")
    return calls


# ─── H1: ntfy 미설정 시 발송 안 함 ───────────────────────────────────────
def test_heartbeat_skipped_when_ntfy_not_configured(monitor, monkeypatch):
    """ntfy_topic 빈 문자열일 땐 heartbeat 자체를 발송하지 않는다."""
    from app.config import settings as _settings
    from app.models import Alert
    from app.services.monitor_engine import send_heartbeat_for_all

    monkeypatch.setattr(_settings, "ntfy_topic", "")

    send_heartbeat_for_all()

    # DB 에 Alert 행이 추가되지 않아야
    from app.db import get_session

    with get_session() as s:
        rows = s.exec(select(Alert)).all()
        assert rows == [], "ntfy 미설정 시 heartbeat 알림은 만들어지면 안 된다"


# ─── H2: healthy 케이스 ───────────────────────────────────────────────────
def test_healthy_monitor_fires_heartbeat_ok(
    monitor, session, captured_ntfy
):
    """최근 성공 1건 + baseline 회차 있음 + 실패 없음 → heartbeat_ok."""
    from app.models import MonitorRun
    from app.services.diff_engine import LastSnapshot
    from app.services.monitor_engine import (
        _set_baseline,
        send_heartbeat_for_all,
    )

    # baseline: 회차 있음
    _set_baseline(
        monitor.id,
        LastSnapshot(
            keys={"k1"}, last_date="20260507", n_dates=3, n_shows=1
        ),
    )
    # 최근(2분 전) 성공 run 1건
    session.add(
        MonitorRun(
            monitor_id=monitor.id,
            ts=datetime.now() - timedelta(minutes=2),
            status="success",
            shows_count=1,
            cycle_dur_sec=15.0,
        )
    )
    session.commit()

    send_heartbeat_for_all()

    from app.models import Alert

    alerts = session.exec(select(Alert)).all()
    assert len(alerts) == 1
    a = alerts[0]
    assert a.kind == "heartbeat_ok"
    # priority 가 silent 라야 (낮음)
    assert captured_ntfy[0]["priority"] == 2


# ─── H3a: 회차 0개 → unhealthy ───────────────────────────────────────────
def test_zero_shows_baseline_yields_heartbeat_warn(
    monitor, session, captured_ntfy
):
    from app.models import Alert, MonitorRun
    from app.services.diff_engine import LastSnapshot
    from app.services.monitor_engine import (
        _set_baseline,
        send_heartbeat_for_all,
    )

    # baseline 은 있지만 회차 0개
    _set_baseline(
        monitor.id,
        LastSnapshot(keys=set(), last_date="", n_dates=0, n_shows=0),
    )
    session.add(
        MonitorRun(
            monitor_id=monitor.id,
            ts=datetime.now() - timedelta(minutes=2),
            status="success",
            shows_count=0,
            cycle_dur_sec=15.0,
        )
    )
    session.commit()

    send_heartbeat_for_all()

    alerts = session.exec(select(Alert)).all()
    assert len(alerts) == 1
    assert alerts[0].kind == "heartbeat_warn"
    assert captured_ntfy[0]["priority"] == 4


# ─── H3b: 마지막 성공이 오래됨 → unhealthy ───────────────────────────────
def test_stale_last_success_yields_heartbeat_warn(
    monitor, session, captured_ntfy
):
    from app.models import Alert, MonitorRun
    from app.services.diff_engine import LastSnapshot
    from app.services.monitor_engine import (
        _set_baseline,
        send_heartbeat_for_all,
    )

    _set_baseline(
        monitor.id,
        LastSnapshot(keys={"k1"}, last_date="20260507", n_dates=3, n_shows=1),
    )
    # 마지막 성공이 30분 전 (10분 윈도우 초과)
    session.add(
        MonitorRun(
            monitor_id=monitor.id,
            ts=datetime.now() - timedelta(minutes=30),
            status="success",
            shows_count=1,
            cycle_dur_sec=15.0,
        )
    )
    session.commit()

    send_heartbeat_for_all()

    alerts = session.exec(select(Alert)).all()
    assert len(alerts) == 1
    assert alerts[0].kind == "heartbeat_warn"


# ─── H3c: 실패율 50% 이상 → unhealthy ────────────────────────────────────
def test_high_fail_rate_yields_heartbeat_warn(
    monitor, session, captured_ntfy
):
    from app.models import Alert, MonitorRun
    from app.services.diff_engine import LastSnapshot
    from app.services.monitor_engine import (
        _set_baseline,
        send_heartbeat_for_all,
    )

    _set_baseline(
        monitor.id,
        LastSnapshot(keys={"k1"}, last_date="20260507", n_dates=3, n_shows=1),
    )
    # 최근 1시간 안에 1 success / 4 fails → 실패율 80%
    now = datetime.now()
    session.add(
        MonitorRun(
            monitor_id=monitor.id,
            ts=now - timedelta(minutes=2),
            status="success",
            shows_count=1,
            cycle_dur_sec=15.0,
        )
    )
    for i in range(4):
        session.add(
            MonitorRun(
                monitor_id=monitor.id,
                ts=now - timedelta(minutes=10 + i),
                status="fail",
                shows_count=0,
                cycle_dur_sec=15.0,
                error_message="boom",
            )
        )
    session.commit()

    send_heartbeat_for_all()

    alerts = session.exec(select(Alert)).all()
    assert len(alerts) == 1
    assert alerts[0].kind == "heartbeat_warn"


# ─── H3d: 일부 실패 있어도 회복했으면 healthy ─────────────────────────────
def test_few_fails_but_recovered_is_still_healthy(
    monitor, session, captured_ntfy
):
    """간헐적 timeout (1~2회/시간) 은 정상으로 봄.
    healthy 조건: 회차 있음 AND 최근 성공 AND 실패율 < 50%."""
    from app.models import Alert, MonitorRun
    from app.services.diff_engine import LastSnapshot
    from app.services.monitor_engine import (
        _set_baseline,
        send_heartbeat_for_all,
    )

    _set_baseline(
        monitor.id,
        LastSnapshot(keys={"k1"}, last_date="20260507", n_dates=3, n_shows=1),
    )
    now = datetime.now()
    # 4 success / 1 fail → 실패율 20%, 최근 성공 OK
    session.add(
        MonitorRun(
            monitor_id=monitor.id,
            ts=now - timedelta(minutes=1),
            status="success",
            shows_count=1,
            cycle_dur_sec=15.0,
        )
    )
    for i in range(3):
        session.add(
            MonitorRun(
                monitor_id=monitor.id,
                ts=now - timedelta(minutes=2 + i * 5),
                status="success",
                shows_count=1,
                cycle_dur_sec=15.0,
            )
        )
    session.add(
        MonitorRun(
            monitor_id=monitor.id,
            ts=now - timedelta(minutes=20),
            status="fail",
            shows_count=0,
            cycle_dur_sec=15.0,
            error_message="hiccup",
        )
    )
    session.commit()

    send_heartbeat_for_all()

    alerts = session.exec(select(Alert)).all()
    assert len(alerts) == 1
    assert alerts[0].kind == "heartbeat_ok", (
        "일시적 실패는 회복으로 간주해야 함 — 알림 폭격 방지"
    )


# ─── H4: 활성 모니터마다 독립 판정 ────────────────────────────────────────
def test_each_active_monitor_gets_its_own_heartbeat(
    monitor, session, captured_ntfy, seeded_catalog
):
    """모니터 2개가 활성이면 heartbeat 도 2개 발사 (모니터별 독립 판정)."""
    from app.models import Alert, Monitor, MonitorRun
    from app.services.diff_engine import LastSnapshot
    from app.services.monitor_engine import (
        _set_baseline,
        send_heartbeat_for_all,
    )

    # 두 번째 모니터 (다른 영화)
    m2 = Monitor(
        name="M2",
        site_no="0001",
        mov_no="30001234",
        category_code="04",
        active=True,
    )
    session.add(m2)
    session.commit()
    session.refresh(m2)

    # m1: 정상
    _set_baseline(
        monitor.id,
        LastSnapshot(keys={"k1"}, last_date="20260507", n_dates=3, n_shows=1),
    )
    session.add(
        MonitorRun(
            monitor_id=monitor.id,
            ts=datetime.now() - timedelta(minutes=1),
            status="success",
            shows_count=1,
            cycle_dur_sec=15.0,
        )
    )
    # m2: 회차 0
    _set_baseline(
        m2.id,
        LastSnapshot(keys=set(), last_date="", n_dates=0, n_shows=0),
    )
    session.add(
        MonitorRun(
            monitor_id=m2.id,
            ts=datetime.now() - timedelta(minutes=1),
            status="success",
            shows_count=0,
            cycle_dur_sec=15.0,
        )
    )
    session.commit()

    send_heartbeat_for_all()

    alerts = session.exec(select(Alert)).all()
    assert len(alerts) == 2
    by_mid = {a.monitor_id: a for a in alerts}
    assert by_mid[monitor.id].kind == "heartbeat_ok"
    assert by_mid[m2.id].kind == "heartbeat_warn"


# ─── 비활성 모니터는 heartbeat 받지 않음 ────────────────────────────────
def test_inactive_monitor_does_not_receive_heartbeat(
    monitor, session, captured_ntfy
):
    from app.models import Alert, Monitor
    from app.services.monitor_engine import send_heartbeat_for_all

    m = session.get(Monitor, monitor.id)
    m.active = False
    session.add(m)
    session.commit()

    send_heartbeat_for_all()

    alerts = session.exec(select(Alert)).all()
    assert alerts == []
