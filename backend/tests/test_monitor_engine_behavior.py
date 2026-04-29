"""monitor_engine.run_one_cycle 의 약속:

가드 (false alert / baseline 오염 방지):
  G1) 모니터 비활성/존재X         → 사이클 skip (run 저장 X)
  G2) 사이트/영화 카탈로그 누락    → fail run, error 에 'catalog 누락' 포함
  G3) 크롤 예외                    → fail run, error 에 예외 타입+메시지
  G4) 0회차 캡처                   → partial_skip run, baseline 갱신 X
  G5) 부분 캡처 (이번 < 직전/div)  → partial_skip run, baseline 갱신 X

정상 경로:
  N1) 첫 정상 폴링               → success run, baseline 저장, 알림 X
  N2) 변화 없는 정상 폴링         → success run, alert 발사 X, baseline 갱신
  N3) 일자 확장 폴링              → success run + Alert 행 1개 추가

운영 약속:
  O1) retention 100건 초과 시 가장 오래된 run 삭제
  O2) shows_json 에 회차별 잔여석 정보가 들어가 (대시보드용)
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

import pytest
from sqlmodel import select

from app.crawlers.schedule import ScheduleSnapshot, Showtime
from tests.conftest import make_show


# ─── 모킹 헬퍼 ────────────────────────────────────────────────────────────
class _FakeSession:
    """CgvSession context manager 의 최소 구현."""

    def __init__(self, *args, **kwargs):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _patch_crawler(
    monkeypatch,
    *,
    shows: Optional[list[Showtime]] = None,
    raise_exc: Optional[Exception] = None,
):
    """monitor_engine 모듈이 보는 CgvSession + fetch_schedule 를 가짜로 교체.

    shows=None 이면 빈 리스트(=0회차 캡처 시뮬레이션).
    raise_exc 가 있으면 fetch_schedule 호출 시 발생.
    """
    monkeypatch.setattr(
        "app.services.monitor_engine.CgvSession", _FakeSession
    )

    def fake_fetch(sess, *, site_no, site_name, mov_no):
        if raise_exc is not None:
            raise raise_exc
        return ScheduleSnapshot(
            site_no=site_no,
            mov_no=mov_no,
            crawled_at=datetime.now(),
            all_shows=list(shows or []),
            raw_responses_count=len(shows or []),
        )

    monkeypatch.setattr("app.services.monitor_engine.fetch_schedule", fake_fetch)


# ─── 가드 G1: 비활성 모니터 ───────────────────────────────────────────────
def test_inactive_monitor_skips_cycle_and_writes_no_run(
    monitor, session, monkeypatch
):
    from app.models import Monitor, MonitorRun
    from app.services.monitor_engine import run_one_cycle

    # monitor 를 비활성화
    m = session.get(Monitor, monitor.id)
    m.active = False
    session.add(m)
    session.commit()

    _patch_crawler(monkeypatch, shows=[make_show(date="20260505")])
    run_one_cycle(monitor.id)

    runs = session.exec(select(MonitorRun)).all()
    assert runs == [], "비활성 모니터에는 새 run 이 저장되면 안 된다"


# ─── 가드 G2: 카탈로그 누락 ───────────────────────────────────────────────
def test_missing_catalog_yields_fail_run_with_message(
    monitor, session, monkeypatch
):
    from app.models import Monitor, MonitorRun, Site
    from app.services.monitor_engine import run_one_cycle

    # site 를 카탈로그에서 제거 (FK 깨짐을 피하려고 monitor.site_no 를 가짜 값으로)
    m = session.get(Monitor, monitor.id)
    m.site_no = "9999"  # 존재하지 않는 site
    session.add(m)
    session.commit()

    _patch_crawler(monkeypatch, shows=[make_show(date="20260505")])
    run_one_cycle(monitor.id)

    runs = session.exec(select(MonitorRun)).all()
    assert len(runs) == 1
    r = runs[0]
    assert r.status == "fail"
    assert r.error_message and "catalog" in r.error_message.lower()


# ─── 가드 G3: 크롤 예외 ────────────────────────────────────────────────────
def test_crawler_exception_yields_fail_run_with_error_text(
    monitor, session, monkeypatch
):
    from app.models import MonitorRun
    from app.services.monitor_engine import run_one_cycle

    _patch_crawler(monkeypatch, raise_exc=RuntimeError("CGV blew up"))
    run_one_cycle(monitor.id)

    runs = session.exec(select(MonitorRun)).all()
    assert len(runs) == 1
    r = runs[0]
    assert r.status == "fail"
    assert r.error_message is not None
    assert "RuntimeError" in r.error_message
    assert "CGV blew up" in r.error_message


# ─── 가드 G4: 0회차 캡처 ──────────────────────────────────────────────────
def test_zero_shows_yields_partial_skip_and_no_baseline_update(
    monitor, session, monkeypatch
):
    from app.models import MonitorBaseline, MonitorRun
    from app.services.monitor_engine import run_one_cycle

    _patch_crawler(monkeypatch, shows=[])
    run_one_cycle(monitor.id)

    runs = session.exec(select(MonitorRun)).all()
    assert len(runs) == 1
    assert runs[0].status == "partial_skip"
    # baseline 이 없어야 한다 — 0회차로 baseline 갱신되면 다음 정상 폴링이 'phantom 확장' 으로 알림 발사
    bl = session.get(MonitorBaseline, monitor.id)
    assert bl is None


# ─── 가드 G5: 부분 캡처 ────────────────────────────────────────────────────
def test_partial_capture_below_divisor_skips_baseline_update(
    monitor, session, monkeypatch
):
    """이전 8일치였는데 이번에 3일치만 → 직전 절반 미만 → partial_skip."""
    from app.models import MonitorBaseline, MonitorRun
    from app.services.monitor_engine import _set_baseline, run_one_cycle
    from app.services.diff_engine import LastSnapshot

    # 이전 baseline: 8일치
    prev_keys = {
        make_show(date=d, time="1330", seq=str(i)).key()
        for i, d in enumerate([
            "20260428", "20260429", "20260430", "20260501",
            "20260502", "20260503", "20260504", "20260505",
        ])
    }
    _set_baseline(
        monitor.id,
        LastSnapshot(
            keys=prev_keys, last_date="20260505", n_dates=8, n_shows=8
        ),
    )

    # 이번 캡처: 3일치만 (절반 미만)
    curr = [
        make_show(date=d, time="1330", seq=str(i))
        for i, d in enumerate(["20260428", "20260429", "20260430"])
    ]
    _patch_crawler(monkeypatch, shows=curr)
    run_one_cycle(monitor.id)

    runs = session.exec(select(MonitorRun)).all()
    assert len(runs) == 1
    assert runs[0].status == "partial_skip"
    # baseline 은 직전 8일치 그대로 (DB 또는 메모리)
    bl = session.get(MonitorBaseline, monitor.id)
    if bl is not None:
        assert bl.n_dates == 8, "부분 캡처에선 baseline 이 갱신되면 안 된다"


def test_partial_capture_threshold_respects_monitor_settings(
    monitor, session, monkeypatch
):
    """모니터별 partial_min_dates_to_check / partial_skip_divisor 가 실제로 적용되는가.

    threshold 를 (5, 3) 으로 설정하면 직전이 4일치일 땐 가드 안 걸려야 한다 (n_dates < 5)."""
    from app.models import Monitor, MonitorRun
    from app.services.monitor_engine import _set_baseline, run_one_cycle
    from app.services.diff_engine import LastSnapshot

    m = session.get(Monitor, monitor.id)
    m.partial_min_dates_to_check = 5  # 5일치 이상에서만 가드 발동
    m.partial_skip_divisor = 3
    session.add(m)
    session.commit()

    # 직전 4일치 (가드 발동 안 함)
    prev_keys = {
        make_show(date=d, seq=str(i)).key()
        for i, d in enumerate(
            ["20260501", "20260502", "20260503", "20260504"]
        )
    }
    _set_baseline(
        monitor.id,
        LastSnapshot(
            keys=prev_keys, last_date="20260504", n_dates=4, n_shows=4
        ),
    )

    # 이번 1일치만 — 4 < 5 라서 partial 가드 미적용 → success 가 되어야
    _patch_crawler(monkeypatch, shows=[make_show(date="20260501", seq="0")])
    run_one_cycle(monitor.id)

    runs = session.exec(select(MonitorRun)).all()
    assert len(runs) == 1
    assert runs[0].status == "success", (
        f"prev.n_dates(4) < min_dates(5) 인데 가드 발동됨: status={runs[0].status}"
    )


# ─── 정상 N1: 첫 폴링 ─────────────────────────────────────────────────────
def test_first_successful_poll_creates_baseline_without_alert(
    monitor, session, monkeypatch
):
    from app.models import Alert, MonitorBaseline, MonitorRun
    from app.services.monitor_engine import run_one_cycle

    shows = [
        make_show(date=d, time="1330", seq=str(i))
        for i, d in enumerate(["20260505", "20260506", "20260507"])
    ]
    _patch_crawler(monkeypatch, shows=shows)
    run_one_cycle(monitor.id)

    # success run 1개
    runs = session.exec(select(MonitorRun)).all()
    assert len(runs) == 1 and runs[0].status == "success"
    assert runs[0].shows_count == 3

    # baseline 저장됨
    bl = session.get(MonitorBaseline, monitor.id)
    assert bl is not None
    assert bl.n_dates == 3
    assert bl.last_date == "20260507"

    # 첫 폴링이라 알림 없음
    alerts = session.exec(select(Alert)).all()
    assert alerts == []


# ─── 정상 N2: 변화 없음 ───────────────────────────────────────────────────
def test_unchanged_poll_creates_run_but_no_alert(
    monitor, session, monkeypatch
):
    from app.models import Alert, MonitorBaseline, MonitorRun
    from app.services.monitor_engine import _set_baseline, run_one_cycle
    from app.services.diff_engine import LastSnapshot

    shows = [
        make_show(date=d, time="1330", seq=str(i))
        for i, d in enumerate(["20260505", "20260506", "20260507", "20260508"])
    ]
    _set_baseline(
        monitor.id,
        LastSnapshot(
            keys={s.key() for s in shows},
            last_date="20260508",
            n_dates=4,
            n_shows=4,
        ),
    )
    _patch_crawler(monkeypatch, shows=shows)
    run_one_cycle(monitor.id)

    runs = session.exec(select(MonitorRun)).all()
    assert len(runs) == 1 and runs[0].status == "success"

    alerts = session.exec(select(Alert)).all()
    assert alerts == [], "변화 없는 폴링엔 알림이 발사되면 안 된다"


# ─── 정상 N3: 일자 확장 ───────────────────────────────────────────────────
def test_date_extension_poll_fires_alert_and_records_it(
    monitor, session, monkeypatch
):
    from app.models import Alert, MonitorRun
    from app.services.monitor_engine import _set_baseline, run_one_cycle
    from app.services.diff_engine import LastSnapshot

    old_dates = ["20260428", "20260429", "20260430", "20260501",
                 "20260502", "20260503", "20260504", "20260505"]
    old_shows = [make_show(date=d, time="1330", seq=str(i))
                 for i, d in enumerate(old_dates)]
    _set_baseline(
        monitor.id,
        LastSnapshot(
            keys={s.key() for s in old_shows},
            last_date="20260505",
            n_dates=8,
            n_shows=8,
        ),
    )

    new_dates = old_dates + ["20260506", "20260512"]
    new_shows = [make_show(date=d, time="1330", seq=str(i))
                 for i, d in enumerate(new_dates)]
    _patch_crawler(monkeypatch, shows=new_shows)
    run_one_cycle(monitor.id)

    runs = session.exec(select(MonitorRun)).all()
    assert len(runs) == 1 and runs[0].status == "success"

    alerts = session.exec(select(Alert)).all()
    assert len(alerts) == 1
    a = alerts[0]
    assert a.kind == "date_extension"
    assert a.monitor_id == monitor.id
    assert "2026-05-12" in a.title


# ─── 운영 O1: retention ───────────────────────────────────────────────────
def test_retention_keeps_at_most_configured_runs(
    monitor, session, monkeypatch
):
    """retention_runs_per_monitor=100 (default) 초과 시 가장 오래된 것 삭제."""
    from app.config import settings
    from app.models import MonitorRun
    from app.services.monitor_engine import run_one_cycle

    keep = settings.retention_runs_per_monitor
    # 절약을 위해 retention 을 작게
    monkeypatch.setattr(settings, "retention_runs_per_monitor", 10)

    _patch_crawler(monkeypatch, shows=[make_show(date="20260505", seq="0")])

    # 12회 폴링 → 10건만 남아야
    for _ in range(12):
        run_one_cycle(monitor.id)

    runs = session.exec(
        select(MonitorRun).where(MonitorRun.monitor_id == monitor.id)
    ).all()
    assert len(runs) == 10, f"retention 위반: {len(runs)} 건 (기대: 10)"

    # 복원
    monkeypatch.setattr(settings, "retention_runs_per_monitor", keep)


# ─── 운영 O2: shows_json ──────────────────────────────────────────────────
def test_success_run_records_per_show_seat_snapshot(
    monitor, session, monkeypatch
):
    """대시보드의 잔여석 진행바를 위해 success run 에 회차별 free/total 이 기록되어야."""
    import json

    from app.models import MonitorRun
    from app.services.monitor_engine import run_one_cycle

    _patch_crawler(
        monkeypatch,
        shows=[
            make_show(
                date="20260505",
                time="1330",
                seq="1",
                hall="IMAX관",
                free=400,
                total=624,
            )
        ],
    )
    run_one_cycle(monitor.id)

    run = session.exec(select(MonitorRun)).first()
    assert run is not None and run.status == "success"
    assert run.shows_json is not None, "success run 은 shows_json 을 기록해야 한다"
    payload = json.loads(run.shows_json)
    assert isinstance(payload, list) and len(payload) == 1
    item = payload[0]
    assert {"date", "time", "hall", "free", "total"}.issubset(item.keys())
    assert item["free"] == 400 and item["total"] == 624
