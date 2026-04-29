"""인프라 sanity check — conftest 픽스처가 약속대로 동작하는가."""
from __future__ import annotations

from sqlmodel import select


def test_engine_is_in_memory_and_isolated(engine):
    """매 테스트마다 새 엔진(in-memory)이 주어지고, 전 테스트의 흔적이 없다."""
    from sqlmodel import Session

    from app.models import Monitor

    with Session(engine) as s:
        # 비어 있어야 한다
        rows = s.exec(select(Monitor)).all()
        assert rows == []


def test_seeded_catalog_has_expected_rows(seeded_catalog, session):
    """시드 픽스처가 약속한 site/movie/category를 정확히 만들었는가."""
    from app.models import Category, Movie, Site

    sites = session.exec(select(Site)).all()
    assert {s.site_no for s in sites} == {"0013", "0001"}

    movies = session.exec(select(Movie)).all()
    assert {m.mov_no for m in movies} == {"30000994", "30001234"}

    cats = session.exec(select(Category)).all()
    assert {c.code for c in cats} == {"04", "09", "02"}
    imax = next(c for c in cats if c.code == "04")
    # keywords_csv 가 keywords property 로 분해되어야 한다 (회차 매칭에 쓰임)
    assert imax.keywords == ["IMAX", "아이맥스"]


def test_monitor_fixture_creates_active_default(monitor, session):
    """monitor 픽스처가 활성 모니터 하나를 만들어준다."""
    from app.models import Monitor

    rows = session.exec(select(Monitor)).all()
    assert len(rows) == 1
    m = rows[0]
    assert m.id == monitor.id
    assert m.active is True
    assert m.site_no == "0013"
    assert m.mov_no == "30000994"
    assert m.category_code == "04"


def test_get_session_uses_patched_engine(patch_engine, monitor):
    """services 가 호출하는 get_session() 도 테스트 엔진을 본다.
    이게 깨지면 모든 service-level 테스트가 prod DB 를 건드린다."""
    from app.db import get_session
    from app.models import Monitor

    with get_session() as s:
        rows = s.exec(select(Monitor)).all()
        assert len(rows) == 1
        assert rows[0].id == monitor.id


def test_reset_caches_clears_baseline(reset_caches):
    """baseline 캐시 픽스처가 진짜로 비웠는지."""
    from app.services.monitor_engine import _LAST_SNAPSHOTS

    # 픽스처 진입 직후엔 비어있어야
    assert _LAST_SNAPSHOTS == {}


def test_make_show_builds_unique_keys():
    """make_show 헬퍼가 의미 있는 key 를 만든다 (date/time/seq 다르면 key 다름)."""
    from tests.conftest import make_show

    a = make_show(date="20260505", time="1330", seq="1")
    b = make_show(date="20260505", time="1640", seq="2")
    c = make_show(date="20260506", time="1330", seq="1")
    assert a.key() != b.key() != c.key()
    assert a.key() == make_show(date="20260505", time="1330", seq="1").key()
