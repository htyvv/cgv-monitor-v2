"""catalog_sync._apply_snapshot 의 행동 검증.

CGV 카탈로그가 시간이 지나며 변하는 시나리오들을 모사하고,
시스템이 약속한 변경 추적을 정확히 수행하는지 검증한다.

약속:
  S1) 신규 site/movie/category 가 등장하면 'added' 이벤트로 기록
  S2) 기존 항목 이름이 바뀌면 'renamed' 이벤트 + DB 의 name 갱신
  S3) 기존 항목이 사라지면 'removed' 이벤트 + active=False (soft delete)
  S4) soft-deleted 항목이 다시 나타나면 active=True 로 복구
  S5) 변화 없는 sync 는 새 CatalogChange 를 만들지 않음
  S6) movie 의 부가 메타(eng_name, duration_min 등) 갱신 시 이벤트는 기록하지 않음 (이름·정체성 변경만 추적)
"""
from __future__ import annotations

from datetime import datetime

from sqlmodel import select

from app.crawlers.catalog import (
    CatalogSnapshot,
    Category as CategoryDTO,
    Movie as MovieDTO,
    Site as SiteDTO,
)
from app.services.catalog_sync import _apply_snapshot


def _snap(*, sites=None, movies=None, categories=None) -> CatalogSnapshot:
    return CatalogSnapshot(
        sites=list(sites or []),
        movies=list(movies or []),
        categories=list(categories or []),
        crawled_at=datetime.now(),
    )


# ─── S1: 신규 추가 ───────────────────────────────────────────────────────
def test_first_sync_records_added_events_for_everything(patch_engine, session):
    snap = _snap(
        sites=[
            SiteDTO(site_no="0013", name="CGV 용산아이파크몰",
                    area_code="01", area_name="서울", bzplc_no=None)
        ],
        movies=[
            MovieDTO(mov_no="30000994", name="프로젝트 헤일메리",
                     eng_name="PROJECT HAIL MARY",
                     rating_code="03", duration_min=125, poster_filename=None)
        ],
        categories=[CategoryDTO(code="04", name="IMAX",
                                keywords=("IMAX", "아이맥스"))],
    )
    rep = _apply_snapshot(snap)

    assert rep.sites_added == 1
    assert rep.movies_added == 1
    assert rep.categories_added == 1
    assert rep.sites_removed == rep.movies_removed == 0
    assert rep.sites_renamed == rep.movies_renamed == 0

    from app.models import CatalogChange, Site, Movie, Category

    sites = session.exec(select(Site)).all()
    assert len(sites) == 1 and sites[0].site_no == "0013"
    assert sites[0].active is True

    movies = session.exec(select(Movie)).all()
    assert len(movies) == 1 and movies[0].name == "프로젝트 헤일메리"

    cats = session.exec(select(Category)).all()
    assert len(cats) == 1 and cats[0].keywords == ["IMAX", "아이맥스"]

    changes = session.exec(select(CatalogChange)).all()
    kinds = {(c.entity_type, c.change_type) for c in changes}
    assert ("site", "added") in kinds
    assert ("movie", "added") in kinds
    assert ("category", "added") in kinds


# ─── S2: 이름 변경 ───────────────────────────────────────────────────────
def test_movie_rename_records_renamed_event_and_updates_name(patch_engine, session):
    initial = _snap(movies=[
        MovieDTO(mov_no="30000994", name="프로젝트 헤일메리",
                 eng_name=None, rating_code=None,
                 duration_min=None, poster_filename=None)
    ])
    _apply_snapshot(initial)

    # 이름이 약간 바뀐 채로 다시 등장 (예: 부제 추가)
    updated = _snap(movies=[
        MovieDTO(mov_no="30000994", name="프로젝트 헤일메리: 디 IMAX 익스피리언스",
                 eng_name=None, rating_code=None,
                 duration_min=None, poster_filename=None)
    ])
    rep = _apply_snapshot(updated)
    assert rep.movies_renamed == 1
    assert rep.movies_added == 0

    from app.models import CatalogChange, Movie

    m = session.exec(select(Movie)).first()
    assert m.name == "프로젝트 헤일메리: 디 IMAX 익스피리언스"

    renames = session.exec(
        select(CatalogChange).where(CatalogChange.change_type == "renamed")
    ).all()
    assert len(renames) == 1
    r = renames[0]
    assert r.entity_type == "movie"
    assert r.entity_id == "30000994"
    assert r.old_value == "프로젝트 헤일메리"
    assert r.new_value == "프로젝트 헤일메리: 디 IMAX 익스피리언스"


# ─── S3: 사라짐 → soft delete ────────────────────────────────────────────
def test_disappeared_site_is_soft_deleted_with_removed_event(patch_engine, session):
    s_yongsan = SiteDTO(site_no="0013", name="CGV 용산아이파크몰",
                        area_code="01", area_name="서울", bzplc_no=None)
    s_gangnam = SiteDTO(site_no="0001", name="CGV 강남",
                        area_code="01", area_name="서울", bzplc_no=None)
    _apply_snapshot(_snap(sites=[s_yongsan, s_gangnam]))

    # 강남이 사라짐
    rep = _apply_snapshot(_snap(sites=[s_yongsan]))
    assert rep.sites_removed == 1
    assert rep.sites_added == 0

    from app.models import CatalogChange, Site

    rows = session.exec(select(Site).order_by(Site.site_no)).all()
    by_no = {s.site_no: s for s in rows}
    assert by_no["0013"].active is True
    assert by_no["0001"].active is False, "사라진 사이트는 active=False (hard delete X)"

    removed_events = session.exec(
        select(CatalogChange).where(
            (CatalogChange.change_type == "removed")
            & (CatalogChange.entity_type == "site")
        )
    ).all()
    assert len(removed_events) == 1 and removed_events[0].entity_id == "0001"


# ─── S4: 부활 ────────────────────────────────────────────────────────────
def test_reappeared_entity_becomes_active_again(patch_engine, session):
    s = SiteDTO(site_no="0001", name="CGV 강남",
                area_code="01", area_name="서울", bzplc_no=None)
    _apply_snapshot(_snap(sites=[s]))
    _apply_snapshot(_snap(sites=[]))  # 사라짐

    from app.models import Site

    row = session.exec(select(Site).where(Site.site_no == "0001")).first()
    assert row.active is False

    # 다시 등장
    _apply_snapshot(_snap(sites=[s]))
    session.refresh(row)
    assert row.active is True, (
        "다시 보이면 active=True 로 복구되어야 (영구 hard-delete 면 안 됨)"
    )


# ─── S5: 변화 없는 sync ──────────────────────────────────────────────────
def test_idempotent_sync_creates_no_new_change_events(patch_engine, session):
    snap = _snap(
        sites=[SiteDTO(site_no="0013", name="CGV 용산아이파크몰",
                       area_code="01", area_name="서울", bzplc_no=None)],
        movies=[MovieDTO(mov_no="30000994", name="프로젝트 헤일메리",
                         eng_name=None, rating_code=None,
                         duration_min=None, poster_filename=None)],
    )
    _apply_snapshot(snap)

    from app.models import CatalogChange

    n1 = len(session.exec(select(CatalogChange)).all())

    # 동일 snapshot 재 적용 → 새 change 없어야
    rep = _apply_snapshot(snap)
    assert rep.sites_added == 0 and rep.movies_added == 0
    assert rep.sites_renamed == 0 and rep.movies_renamed == 0

    n2 = len(session.exec(select(CatalogChange)).all())
    assert n2 == n1, "변화 없는 sync 는 CatalogChange 를 추가하면 안 된다"


# ─── S6: 메타데이터(이름 외) 변경은 이벤트 없음 ──────────────────────────
def test_metadata_only_change_does_not_record_renamed_event(
    patch_engine, session
):
    """eng_name / duration_min 같은 메타만 바뀌면 renamed 이벤트는 발생하지 않아야.
    (사용자가 신경 쓰는 것은 이름·정체성 변경이다)"""
    initial = MovieDTO(
        mov_no="30000994",
        name="프로젝트 헤일메리",
        eng_name=None,
        rating_code=None,
        duration_min=None,
        poster_filename=None,
    )
    _apply_snapshot(_snap(movies=[initial]))

    enriched = MovieDTO(
        mov_no="30000994",
        name="프로젝트 헤일메리",  # 동일
        eng_name="PROJECT HAIL MARY",  # 추가
        rating_code="03",  # 추가
        duration_min=125,  # 추가
        poster_filename="i320.jpg",  # 추가
    )
    rep = _apply_snapshot(_snap(movies=[enriched]))
    assert rep.movies_renamed == 0
    assert rep.movies_added == 0

    from app.models import CatalogChange, Movie

    m = session.exec(select(Movie)).first()
    # 메타데이터는 enrich 됨
    assert m.eng_name == "PROJECT HAIL MARY"
    assert m.duration_min == 125

    # rename 이벤트는 발생 X
    renames = session.exec(
        select(CatalogChange).where(CatalogChange.change_type == "renamed")
    ).all()
    assert renames == []


# ─── 카테고리 keywords 보존 ──────────────────────────────────────────────
def test_category_keywords_persist_through_sync(patch_engine, session):
    """카테고리의 매칭 키워드는 회차 매칭에 핵심이므로 sync 후에도 유지."""
    cat = CategoryDTO(
        code="04", name="IMAX", keywords=("IMAX", "아이맥스")
    )
    _apply_snapshot(_snap(categories=[cat]))

    from app.models import Category

    row = session.exec(select(Category)).first()
    assert row.keywords == ["IMAX", "아이맥스"]

    # 다시 sync (변화 없음)
    _apply_snapshot(_snap(categories=[cat]))
    session.refresh(row)
    assert row.keywords == ["IMAX", "아이맥스"]
