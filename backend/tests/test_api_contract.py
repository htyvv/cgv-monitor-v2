"""주요 REST API 엔드포인트의 계약 검증.

검증 포인트:
  - 약속된 status code (200 / 404)
  - 약속된 응답 schema (필드 존재, 타입)
  - CRUD 라이프사이클 일관성
  - 검증/예외 경로 (잘못된 site/movie 참조)

테스트는 응답 JSON 의 *약속* 만 검증한다 — 구현 디테일(예: 정렬 순서) 은 다루지 않는다.
"""
from __future__ import annotations


# ─── 헬스 ────────────────────────────────────────────────────────────────
def test_health_returns_promised_fields(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    data = r.json()
    # 약속된 키
    for k in ("now", "scheduler_running", "active_monitors", "settings"):
        assert k in data, f"health 응답에 '{k}' 가 없음"
    settings = data["settings"]
    for k in ("monitor_poll_interval_sec", "catalog_refresh_cron", "ntfy_topic_set"):
        assert k in settings


def test_health_reflects_current_scheduler_state(client, monkeypatch):
    """과거 결함: `from .scheduler import scheduler` 로 import 시점의 None 이
    health 모듈에 binding 되어 start_scheduler() 후에도 영원히 stopped 으로 보였음.
    수정 후엔 module attribute 를 매번 lookup 해야 정상."""
    from types import SimpleNamespace

    from app.tasks import scheduler as sm

    fake_running = SimpleNamespace(
        running=True,
        get_jobs=lambda: [SimpleNamespace(id="x", next_run_time=None)],
    )
    monkeypatch.setattr(sm, "scheduler", fake_running)
    body = client.get("/api/health").json()
    assert body["scheduler_running"] is True, (
        "module attribute 가 health 에 매번 lookup 안 되고 import 시점에 박혀있음"
    )
    assert any(j["id"] == "x" for j in body["scheduler_jobs"])

    monkeypatch.setattr(sm, "scheduler", None)
    body = client.get("/api/health").json()
    assert body["scheduler_running"] is False
    assert body["scheduler_jobs"] == []


# ─── 카탈로그 ────────────────────────────────────────────────────────────
def test_list_sites_returns_seeded_sites_with_required_fields(client):
    r = client.get("/api/catalog/sites")
    assert r.status_code == 200
    rows = r.json()
    assert isinstance(rows, list)
    assert len(rows) >= 2  # seeded_catalog 가 2개 시드
    s = rows[0]
    for k in ("site_no", "name", "area_name", "active"):
        assert k in s


def test_list_movies_supports_search_query(client):
    r = client.get("/api/catalog/movies?q=헤일메리")
    assert r.status_code == 200
    movies = r.json()
    assert any("헤일메리" in m["name"] for m in movies)


def test_list_categories_includes_keywords(client):
    r = client.get("/api/catalog/categories")
    assert r.status_code == 200
    cats = r.json()
    assert any(c["code"] == "04" for c in cats)
    imax = next(c for c in cats if c["code"] == "04")
    assert "IMAX" in imax["keywords"]


def test_catalog_changes_initially_empty(client):
    r = client.get("/api/catalog/changes")
    assert r.status_code == 200
    assert isinstance(r.json(), list)


def test_catalog_refresh_queues_background_task(client):
    """refresh 는 sync 를 백그라운드로 큐잉만 하고 즉시 200 반환."""
    r = client.post("/api/catalog/refresh")
    assert r.status_code == 200
    assert r.json() == {"queued": True}


# ─── 모니터 CRUD 라이프사이클 ────────────────────────────────────────────
def test_create_monitor_with_valid_combo_returns_id(client):
    payload = {
        "name": "Test Monitor",
        "site_no": "0013",
        "mov_no": "30000994",
        "category_code": "04",
        "poll_interval_sec": 60,
    }
    r = client.post("/api/monitors", json=payload)
    assert r.status_code == 200, r.text
    body = r.json()
    assert "id" in body and isinstance(body["id"], int)


def test_create_monitor_with_unknown_site_returns_404(client):
    r = client.post(
        "/api/monitors",
        json={
            "name": "Bad",
            "site_no": "9999",
            "mov_no": "30000994",
            "category_code": "04",
        },
    )
    assert r.status_code == 404


def test_create_monitor_with_unknown_movie_returns_404(client):
    r = client.post(
        "/api/monitors",
        json={
            "name": "Bad",
            "site_no": "0013",
            "mov_no": "99999999",
            "category_code": "04",
        },
    )
    assert r.status_code == 404


def test_create_monitor_with_unknown_category_returns_404(client):
    r = client.post(
        "/api/monitors",
        json={
            "name": "Bad",
            "site_no": "0013",
            "mov_no": "30000994",
            "category_code": "ZZ",
        },
    )
    assert r.status_code == 404


def test_full_crud_lifecycle(client):
    """create → list → get → put → delete 가 일관되게 동작."""
    # create
    r = client.post(
        "/api/monitors",
        json={
            "name": "Lifecycle Monitor",
            "site_no": "0013",
            "mov_no": "30000994",
            "category_code": "04",
        },
    )
    assert r.status_code == 200
    mid = r.json()["id"]

    # list 에 포함
    r = client.get("/api/monitors")
    assert r.status_code == 200
    monitors = r.json()
    assert any(m["id"] == mid for m in monitors)

    # get
    r = client.get(f"/api/monitors/{mid}")
    assert r.status_code == 200
    detail = r.json()
    assert detail["id"] == mid
    assert detail["name"] == "Lifecycle Monitor"
    # 약속된 임베드 필드
    for k in (
        "site_name",
        "movie_name",
        "category_name",
        "active",
        "runtime_stats",
    ):
        assert k in detail

    # put (이름 변경)
    r = client.put(
        f"/api/monitors/{mid}",
        json={
            "name": "Renamed",
            "site_no": "0013",
            "mov_no": "30000994",
            "category_code": "04",
            "poll_interval_sec": 60,
        },
    )
    assert r.status_code == 200
    assert client.get(f"/api/monitors/{mid}").json()["name"] == "Renamed"

    # delete
    r = client.delete(f"/api/monitors/{mid}")
    assert r.status_code == 200
    # 이후 get 은 404
    assert client.get(f"/api/monitors/{mid}").status_code == 404


def test_get_nonexistent_monitor_returns_404(client):
    assert client.get("/api/monitors/999999").status_code == 404


# ─── start / stop 토글 ───────────────────────────────────────────────────
def test_start_and_stop_toggle_active_flag(client, monitor):
    # 초기 active=True
    initial = client.get(f"/api/monitors/{monitor.id}").json()
    assert initial["active"] is True

    # stop → active=False
    r = client.post(f"/api/monitors/{monitor.id}/stop")
    assert r.status_code == 200
    assert r.json()["active"] is False
    assert client.get(f"/api/monitors/{monitor.id}").json()["active"] is False

    # start → active=True
    r = client.post(f"/api/monitors/{monitor.id}/start")
    assert r.status_code == 200
    assert r.json()["active"] is True
    assert client.get(f"/api/monitors/{monitor.id}").json()["active"] is True


def test_start_stop_on_missing_monitor_returns_404(client):
    assert client.post("/api/monitors/999999/start").status_code == 404
    assert client.post("/api/monitors/999999/stop").status_code == 404


# ─── poll-now (BackgroundTask) ───────────────────────────────────────────
def test_poll_now_queues_and_does_not_block(client, monitor, monkeypatch):
    """poll-now 는 즉시 200 반환, 실제 폴링은 백그라운드로 처리."""
    called = {"n": 0}

    def fake_run(mid):
        called["n"] += 1

    # BackgroundTasks 가 호출하는 함수만 가짜로
    monkeypatch.setattr(
        "app.api.monitors.run_one_cycle", fake_run
    )

    r = client.post(f"/api/monitors/{monitor.id}/poll-now")
    assert r.status_code == 200
    assert r.json() == {"queued": True}
    # TestClient 는 BackgroundTask 를 응답 직후 동기 실행 → fake_run 이 1회 호출됨
    assert called["n"] == 1


# ─── runs / latest-shows / alerts 응답 schema ────────────────────────────
def test_runs_endpoint_returns_list_with_promised_fields(client, monitor):
    r = client.get(f"/api/monitors/{monitor.id}/runs?limit=5")
    assert r.status_code == 200
    rows = r.json()
    assert isinstance(rows, list)
    # 빈 리스트도 OK (아직 폴링 없음). 하나라도 있으면 약속된 필드 검증
    if rows:
        for k in ("ts", "status", "shows_count", "cycle_dur_sec"):
            assert k in rows[0]


def test_latest_shows_endpoint_returns_promised_envelope(client, monitor):
    r = client.get(f"/api/monitors/{monitor.id}/latest-shows")
    assert r.status_code == 200
    body = r.json()
    assert "ts" in body and "shows" in body
    assert isinstance(body["shows"], list)


def test_alerts_endpoint_returns_list(client, monitor):
    r = client.get(f"/api/monitors/{monitor.id}/alerts")
    assert r.status_code == 200
    assert isinstance(r.json(), list)


# ─── validate (실제 크롤 우회) ───────────────────────────────────────────
def test_validate_endpoint_uses_crawler_and_reports_match(
    client, monitor, monkeypatch
):
    """validate 는 1회 폴링 후 매칭 결과를 반환. crawler 는 mock."""
    from datetime import datetime
    from app.crawlers.schedule import ScheduleSnapshot
    from tests.conftest import make_show

    class _FakeSess:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

    def fake_fetch(sess, *, site_no, site_name, mov_no):
        return ScheduleSnapshot(
            site_no=site_no,
            mov_no=mov_no,
            crawled_at=datetime.now(),
            all_shows=[
                make_show(date="20260505", time="1330", hall="IMAX관", seq="1"),
                make_show(date="20260505", time="1640", hall="IMAX관", seq="2"),
                make_show(
                    date="20260505",
                    time="2000",
                    hall="11관 (Laser)",
                    movknd_label="2D",
                    seq="3",
                ),
            ],
        )

    # validate_combo 는 함수 내에서 `from ..crawlers import CgvSession, fetch_schedule`
    # 로 lazy import 하므로 crawlers 모듈 자체를 패치
    monkeypatch.setattr("app.crawlers.CgvSession", _FakeSess)
    monkeypatch.setattr("app.crawlers.fetch_schedule", fake_fetch)

    r = client.post(
        "/api/monitors/validate",
        json={
            "site_no": "0013",
            "mov_no": "30000994",
            "category_code": "04",  # IMAX
        },
    )
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True, f"validate 응답: {body}"
    assert body["total_shows"] == 3
    # 카테고리 키워드 'IMAX' 로 2회차 매칭
    assert body["matched_shows"] == 2
    assert body["category_name"] == "IMAX"
