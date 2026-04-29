"""카탈로그 동기화 — 크롤한 스냅샷을 DB와 비교해 추가/제거/이름변경 이벤트 기록."""
from __future__ import annotations
import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Iterable

from sqlmodel import select

from ..crawlers import CatalogSnapshot, CgvSession, fetch_catalog
from ..crawlers.catalog import Category as CategoryDTO
from ..crawlers.catalog import Movie as MovieDTO
from ..crawlers.catalog import Site as SiteDTO
from ..db import get_session
from ..models import Category, CatalogChange, Movie, Site

log = logging.getLogger(__name__)


@dataclass
class SyncReport:
    sites_added: int = 0
    sites_removed: int = 0
    sites_renamed: int = 0
    movies_added: int = 0
    movies_removed: int = 0
    movies_renamed: int = 0
    categories_added: int = 0
    categories_removed: int = 0
    categories_renamed: int = 0
    crawled_at: datetime | None = None


def sync_catalog() -> SyncReport:
    """크롤 → diff → DB 반영 → 변경 이벤트 기록.
    mock 모드 (CGV_CRAWLER_MOCK=1) 면 외부 호출 없이 시드 카탈로그 사용."""
    from ..crawlers.mock import fetch_catalog_mock, is_mock_enabled

    log.info("카탈로그 sync 시작 (mock=%s)", is_mock_enabled())
    if is_mock_enabled():
        snap = fetch_catalog_mock()
    else:
        with CgvSession() as sess:
            snap = fetch_catalog(sess)
    rep = _apply_snapshot(snap)
    rep.crawled_at = snap.crawled_at
    log.info(
        "카탈로그 sync 완료 — sites: +%d/-%d/~%d  movies: +%d/-%d/~%d  cats: +%d/-%d/~%d",
        rep.sites_added, rep.sites_removed, rep.sites_renamed,
        rep.movies_added, rep.movies_removed, rep.movies_renamed,
        rep.categories_added, rep.categories_removed, rep.categories_renamed,
    )
    return rep


def _apply_snapshot(snap: CatalogSnapshot) -> SyncReport:
    rep = SyncReport()
    now = snap.crawled_at
    with get_session() as s:
        # ── Sites ──
        existing_sites = {row.site_no: row for row in s.exec(select(Site)).all()}
        seen_site_nos = set()
        for dto in snap.sites:
            seen_site_nos.add(dto.site_no)
            row = existing_sites.get(dto.site_no)
            if row is None:
                s.add(Site(
                    site_no=dto.site_no, name=dto.name,
                    area_code=dto.area_code, area_name=dto.area_name,
                    bzplc_no=dto.bzplc_no,
                    first_seen_at=now, last_seen_at=now,
                ))
                s.add(CatalogChange(
                    ts=now, entity_type="site", entity_id=dto.site_no,
                    change_type="added", new_value=dto.name,
                ))
                rep.sites_added += 1
            else:
                if row.name != dto.name:
                    s.add(CatalogChange(
                        ts=now, entity_type="site", entity_id=dto.site_no,
                        change_type="renamed",
                        old_value=row.name, new_value=dto.name,
                    ))
                    rep.sites_renamed += 1
                row.name = dto.name
                row.area_code = dto.area_code or row.area_code
                row.area_name = dto.area_name or row.area_name
                row.bzplc_no = dto.bzplc_no or row.bzplc_no
                row.last_seen_at = now
                row.active = True
                s.add(row)
        # 사라진 사이트 → soft delete
        for site_no, row in existing_sites.items():
            if site_no not in seen_site_nos and row.active:
                row.active = False
                s.add(row)
                s.add(CatalogChange(
                    ts=now, entity_type="site", entity_id=site_no,
                    change_type="removed", old_value=row.name,
                ))
                rep.sites_removed += 1

        # ── Movies ──
        existing_movies = {row.mov_no: row for row in s.exec(select(Movie)).all()}
        seen_movs = set()
        for dto in snap.movies:
            seen_movs.add(dto.mov_no)
            row = existing_movies.get(dto.mov_no)
            if row is None:
                s.add(Movie(
                    mov_no=dto.mov_no, name=dto.name, eng_name=dto.eng_name,
                    rating_code=dto.rating_code, duration_min=dto.duration_min,
                    poster_filename=dto.poster_filename,
                    first_seen_at=now, last_seen_at=now,
                ))
                s.add(CatalogChange(
                    ts=now, entity_type="movie", entity_id=dto.mov_no,
                    change_type="added", new_value=dto.name,
                ))
                rep.movies_added += 1
            else:
                if row.name != dto.name:
                    s.add(CatalogChange(
                        ts=now, entity_type="movie", entity_id=dto.mov_no,
                        change_type="renamed",
                        old_value=row.name, new_value=dto.name,
                    ))
                    rep.movies_renamed += 1
                row.name = dto.name
                row.eng_name = dto.eng_name or row.eng_name
                row.rating_code = dto.rating_code or row.rating_code
                row.duration_min = dto.duration_min or row.duration_min
                row.poster_filename = dto.poster_filename or row.poster_filename
                row.last_seen_at = now
                row.active = True
                s.add(row)
        for mov_no, row in existing_movies.items():
            if mov_no not in seen_movs and row.active:
                row.active = False
                s.add(row)
                s.add(CatalogChange(
                    ts=now, entity_type="movie", entity_id=mov_no,
                    change_type="removed", old_value=row.name,
                ))
                rep.movies_removed += 1

        # ── Categories ──
        existing_cats = {row.code: row for row in s.exec(select(Category)).all()}
        seen_cats = set()
        for dto in snap.categories:
            if not dto.code:
                continue
            seen_cats.add(dto.code)
            row = existing_cats.get(dto.code)
            kw_csv = ",".join(dto.keywords or ())
            if row is None:
                s.add(Category(
                    code=dto.code, name=dto.name, keywords_csv=kw_csv,
                    first_seen_at=now, last_seen_at=now,
                ))
                s.add(CatalogChange(
                    ts=now, entity_type="category", entity_id=dto.code,
                    change_type="added", new_value=dto.name,
                ))
                rep.categories_added += 1
            else:
                if row.name != dto.name:
                    s.add(CatalogChange(
                        ts=now, entity_type="category", entity_id=dto.code,
                        change_type="renamed",
                        old_value=row.name, new_value=dto.name,
                    ))
                    rep.categories_renamed += 1
                row.name = dto.name
                row.keywords_csv = kw_csv or row.keywords_csv
                row.last_seen_at = now
                row.active = True
                s.add(row)
        for code, row in existing_cats.items():
            if code not in seen_cats and row.active:
                row.active = False
                s.add(row)
                s.add(CatalogChange(
                    ts=now, entity_type="category", entity_id=code,
                    change_type="removed", old_value=row.name,
                ))
                rep.categories_removed += 1

    return rep
