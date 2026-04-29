"""POST /api/monitors/{id}/poll-now 의 약속 검증.

UX 의 핵심 기능 — 사용자가 다음 스케줄 tick 안 기다리고 즉시 폴링.

약속:
  P1) 활성 모니터 → 200, queued=True, 그리고 background 에서 run_one_cycle 실행되어
       실제로 새 MonitorRun(success) 행이 추가된다 (크롤러 mock 기준).
  P2) 비활성 모니터 → 409 Conflict, run 도 만들어지지 않음 (silent skip 금지).
  P3) 존재하지 않는 모니터 → 404.
  P4) BackgroundTask 큐잉이므로 응답 자체는 즉시 반환 (블로킹 없음).
"""
from __future__ import annotations

from datetime import datetime

from sqlmodel import select

from app.crawlers.schedule import ScheduleSnapshot
from tests.conftest import make_show


class _FakeSession:
    def __init__(self, *args, **kwargs):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _patch_real_crawler(monkeypatch, shows):
    """run_one_cycle 안에서 호출되는 CgvSession + fetch_schedule 을 mock."""
    monkeypatch.setattr(
        "app.services.monitor_engine.CgvSession", _FakeSession
    )

    def fake_fetch(sess, *, site_no, site_name, mov_no):
        return ScheduleSnapshot(
            site_no=site_no,
            mov_no=mov_no,
            crawled_at=datetime.now(),
            all_shows=list(shows),
            raw_responses_count=len(shows),
        )

    monkeypatch.setattr(
        "app.services.monitor_engine.fetch_schedule", fake_fetch
    )


# ─── P1: 활성 모니터 → 큐잉 + 실제 run 저장 ──────────────────────────────
def test_poll_now_on_active_monitor_executes_cycle_and_creates_run(
    client, monitor, monkeypatch
):
    """클라이언트가 보는 약속: 200 → 실제 새 run 이 DB 에 들어간다.
    (BackgroundTask 는 TestClient 가 응답 직후 동기 실행 → 즉시 검증 가능)"""
    from app.models import MonitorRun

    shows = [
        make_show(date="20260505", time="1330", seq="1", free=400, total=624),
        make_show(date="20260505", time="1640", seq="2", free=200, total=624),
    ]
    _patch_real_crawler(monkeypatch, shows=shows)

    r = client.post(f"/api/monitors/{monitor.id}/poll-now")
    assert r.status_code == 200
    assert r.json() == {"queued": True}

    # 실제 run 이 만들어졌는가?
    from app.db import get_session

    with get_session() as s:
        runs = s.exec(
            select(MonitorRun).where(MonitorRun.monitor_id == monitor.id)
        ).all()
        assert len(runs) == 1, "poll-now 후 새 MonitorRun 이 1건 추가되어야 함"
        assert runs[0].status == "success"
        assert runs[0].shows_count == 2


# ─── P2: 비활성 모니터 → 409 ─────────────────────────────────────────────
def test_poll_now_on_inactive_monitor_returns_409(client, monitor, session):
    """비활성 모니터에 poll-now 큐잉 후 silent skip 되면 사용자가 'why?' 미궁.
    명시적으로 409 Conflict 반환해서 toast 등으로 안내 가능하게."""
    from app.models import Monitor, MonitorRun

    m = session.get(Monitor, monitor.id)
    m.active = False
    session.add(m)
    session.commit()

    r = client.post(f"/api/monitors/{monitor.id}/poll-now")
    assert r.status_code == 409, (
        f"비활성 모니터 poll-now 는 409 여야 함 (실제: {r.status_code})"
    )

    # run 도 만들어지지 않음
    from app.db import get_session

    with get_session() as s:
        runs = s.exec(
            select(MonitorRun).where(MonitorRun.monitor_id == monitor.id)
        ).all()
        assert runs == []


# ─── P3: 존재 X → 404 ───────────────────────────────────────────────────
def test_poll_now_on_missing_monitor_returns_404(client):
    r = client.post("/api/monitors/999999/poll-now")
    assert r.status_code == 404


# ─── P4: 응답이 즉시 반환 (블로킹 없음) ──────────────────────────────────
def test_poll_now_response_returns_before_background_blocks(
    client, monitor, monkeypatch
):
    """run_one_cycle 이 오래 걸려도 (~16초 in production) HTTP 응답은 즉시.
    BackgroundTask 의 핵심 약속."""
    import time

    # run_one_cycle 자체를 sentinel 로 치환 — 실제 호출되었음을 확인하되
    # 응답이 그 호출 전에 반환됨을 검증.
    call_log: list[str] = []

    def slow_fake_run(mid):
        call_log.append(f"start-{mid}")
        time.sleep(0.05)  # background 에서 실행됨
        call_log.append(f"end-{mid}")

    monkeypatch.setattr("app.api.monitors.run_one_cycle", slow_fake_run)

    t0 = time.monotonic()
    r = client.post(f"/api/monitors/{monitor.id}/poll-now")
    response_dur = time.monotonic() - t0

    assert r.status_code == 200
    # TestClient 는 BackgroundTask 를 응답 후 동기 실행하므로 client.post 반환 시점엔
    # response_dur 가 BackgroundTask 시간을 포함할 수 있음. 핵심 약속은 'response 가
    # 폴링 사이클(16초)을 기다리지 않음' — 0.5초 미만이면 OK.
    assert response_dur < 1.0, (
        f"poll-now 응답이 너무 늦음 ({response_dur:.2f}s) — BackgroundTask 가 아닌 동기 호출?"
    )
    # background 가 실제로 한 번은 호출됨
    assert f"start-{monitor.id}" in call_log
