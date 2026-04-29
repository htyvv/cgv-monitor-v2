"""baseline 영속화 + 모니터 라이프사이클의 행동 검증.

baseline 약속:
  P1) _set_baseline → 메모리 + DB 둘 다에 저장
  P2) _get_baseline → 메모리 우선, 없으면 DB 에서 복원하고 메모리에 캐싱
  P3) reset_baseline → 메모리·DB 둘 다 비움
  P4) 백엔드 재시작 시뮬레이션 (메모리 캐시만 비우고 _get_baseline) → DB 에서 복원

라이프사이클 약속 (services/monitor_engine.reset_baseline 호출 시점):
  L1) start_monitor → baseline 리셋 (새로 시작하니 깨끗)
  L2) update_monitor (설정 변경) → baseline 리셋 (설정 바뀌면 의미 없음)
  L3) delete_monitor → baseline 정리
  L4) stop_monitor → baseline 보존 (재시작 후 이어서 비교 가능하도록)
"""
from __future__ import annotations

import json

from app.services.diff_engine import LastSnapshot
from tests.conftest import make_show


# ─── P1: set 후 메모리 + DB 둘 다 ────────────────────────────────────────
def test_set_baseline_writes_to_both_memory_and_db(monitor, session):
    from app.models import MonitorBaseline
    from app.services.monitor_engine import _LAST_SNAPSHOTS, _set_baseline

    snap = LastSnapshot(
        keys={make_show(date="20260505", seq="1").key()},
        last_date="20260505",
        n_dates=4,
        n_shows=1,
    )
    _set_baseline(monitor.id, snap)

    # 메모리
    assert monitor.id in _LAST_SNAPSHOTS
    assert _LAST_SNAPSHOTS[monitor.id].last_date == "20260505"

    # DB
    row = session.get(MonitorBaseline, monitor.id)
    assert row is not None
    assert row.last_date == "20260505"
    assert row.n_dates == 4
    assert json.loads(row.keys_json) == sorted(snap.keys)


# ─── P2 + P4: 재시작 시뮬레이션 (메모리만 비우고 복원) ────────────────────
def test_baseline_restores_from_db_after_memory_cleared(monitor, session):
    from app.services.monitor_engine import (
        _LAST_SNAPSHOTS,
        _get_baseline,
        _set_baseline,
    )

    original = LastSnapshot(
        keys={
            make_show(date=d, seq=str(i)).key()
            for i, d in enumerate(["20260505", "20260506", "20260507"])
        },
        last_date="20260507",
        n_dates=3,
        n_shows=3,
    )
    _set_baseline(monitor.id, original)

    # 백엔드 재시작 시뮬레이션 — 메모리 캐시만 비움
    _LAST_SNAPSHOTS.clear()
    assert monitor.id not in _LAST_SNAPSHOTS

    # _get_baseline 이 DB 에서 복원하고 메모리에 다시 캐싱해야 한다
    restored = _get_baseline(monitor.id)
    assert restored is not None
    assert restored.last_date == original.last_date
    assert restored.n_dates == original.n_dates
    assert restored.keys == original.keys
    # 메모리에 다시 캐싱됨
    assert monitor.id in _LAST_SNAPSHOTS


# ─── P3: reset → 메모리·DB 둘 다 ─────────────────────────────────────────
def test_reset_baseline_clears_memory_and_db(monitor, session):
    from app.models import MonitorBaseline
    from app.services.monitor_engine import (
        _LAST_SNAPSHOTS,
        _set_baseline,
        reset_baseline,
    )

    _set_baseline(
        monitor.id,
        LastSnapshot(
            keys={"k"}, last_date="20260505", n_dates=1, n_shows=1
        ),
    )
    assert session.get(MonitorBaseline, monitor.id) is not None
    assert monitor.id in _LAST_SNAPSHOTS

    reset_baseline(monitor.id)

    assert monitor.id not in _LAST_SNAPSHOTS
    # 새 세션에서 확인 (이전 세션 캐시 회피)
    from app.db import get_session

    with get_session() as s:
        assert s.get(MonitorBaseline, monitor.id) is None


# ─── L1: start → reset ────────────────────────────────────────────────────
def test_start_monitor_via_api_resets_baseline(client, monitor, session):
    from app.models import MonitorBaseline
    from app.services.monitor_engine import _set_baseline

    _set_baseline(
        monitor.id,
        LastSnapshot(
            keys={"k"}, last_date="20260505", n_dates=4, n_shows=2
        ),
    )
    assert session.get(MonitorBaseline, monitor.id) is not None

    resp = client.post(f"/api/monitors/{monitor.id}/start")
    assert resp.status_code == 200

    from app.db import get_session

    with get_session() as s:
        assert s.get(MonitorBaseline, monitor.id) is None, (
            "start 시 baseline 리셋되지 않으면 stale baseline 으로 false alert 가능"
        )


# ─── L2: update → reset ──────────────────────────────────────────────────
def test_update_monitor_via_api_resets_baseline(
    client, monitor, session, seeded_catalog
):
    from app.services.monitor_engine import _set_baseline

    _set_baseline(
        monitor.id,
        LastSnapshot(
            keys={"k"}, last_date="20260505", n_dates=4, n_shows=2
        ),
    )

    # 카테고리를 IMAX → 4DX 로 바꾸면 baseline 의미가 없어짐
    payload = {
        "name": monitor.name,
        "site_no": monitor.site_no,
        "mov_no": monitor.mov_no,
        "category_code": "09",  # 4DX
        "poll_interval_sec": 60,
    }
    resp = client.put(f"/api/monitors/{monitor.id}", json=payload)
    assert resp.status_code == 200

    from app.models import MonitorBaseline
    from app.db import get_session

    with get_session() as s:
        assert s.get(MonitorBaseline, monitor.id) is None


# ─── L3: delete → reset ──────────────────────────────────────────────────
def test_delete_monitor_via_api_clears_baseline(client, monitor, session):
    from app.services.monitor_engine import _set_baseline

    _set_baseline(
        monitor.id,
        LastSnapshot(
            keys={"k"}, last_date="20260505", n_dates=4, n_shows=2
        ),
    )
    resp = client.delete(f"/api/monitors/{monitor.id}")
    assert resp.status_code == 200

    from app.models import MonitorBaseline
    from app.db import get_session

    with get_session() as s:
        assert s.get(MonitorBaseline, monitor.id) is None


# ─── L4: stop → 보존 ─────────────────────────────────────────────────────
def test_stop_monitor_via_api_preserves_baseline(client, monitor, session):
    """일시 정지일 때 baseline 을 보존해야 재시작 시 이어서 비교 가능.
    stop → start 다음에 다시 비교 baseline 으로 쓸 일은 없지만 (start 가 reset),
    stop 만 했을 때는 데이터를 함부로 날리지 않는 게 약속."""
    from app.models import MonitorBaseline
    from app.services.monitor_engine import _set_baseline

    snap = LastSnapshot(
        keys={make_show(date="20260505").key()},
        last_date="20260505",
        n_dates=4,
        n_shows=1,
    )
    _set_baseline(monitor.id, snap)

    resp = client.post(f"/api/monitors/{monitor.id}/stop")
    assert resp.status_code == 200

    from app.db import get_session

    with get_session() as s:
        bl = s.get(MonitorBaseline, monitor.id)
        assert bl is not None, "stop 만으로는 baseline 을 지우면 안 된다"
        assert bl.last_date == "20260505"


# ─── 무결성: keys_json 직렬화·역직렬화 안정 ─────────────────────────────
def test_baseline_round_trip_preserves_complex_keys(monitor):
    """key 에 한글/특수문자 들어간 회차도 round-trip 안정해야 한다."""
    from app.services.monitor_engine import (
        _LAST_SNAPSHOTS,
        _get_baseline,
        _set_baseline,
    )

    weird = make_show(
        date="20260505",
        time="2330",
        hall="IMAX관 (LASER)",  # 공백·괄호
        seq="A1",
    )
    snap = LastSnapshot(
        keys={weird.key()},
        last_date="20260505",
        n_dates=1,
        n_shows=1,
    )
    _set_baseline(monitor.id, snap)

    _LAST_SNAPSHOTS.clear()
    restored = _get_baseline(monitor.id)
    assert restored is not None
    assert weird.key() in restored.keys
