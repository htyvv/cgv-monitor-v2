"""카탈로그 조회 + 수동 갱신 엔드포인트."""
from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks
from sqlmodel import select

from ..db import get_session
from ..models import Category, CatalogChange, Movie, Site
from ..services.catalog_sync import sync_catalog

router = APIRouter(prefix="/api/catalog", tags=["catalog"])


@router.get("/sites")
def list_sites(active_only: bool = True):
    with get_session() as db:
        q = select(Site)
        if active_only:
            q = q.where(Site.active == True)
        rows = db.exec(q.order_by(Site.area_name, Site.name)).all()
        return [
            {
                "site_no": r.site_no, "name": r.name,
                "area_code": r.area_code, "area_name": r.area_name,
                "active": r.active,
            }
            for r in rows
        ]


@router.get("/movies")
def list_movies(active_only: bool = True, q: str | None = None):
    with get_session() as db:
        sel = select(Movie)
        if active_only:
            sel = sel.where(Movie.active == True)
        rows = db.exec(sel.order_by(Movie.name)).all()
        if q:
            ql = q.lower()
            rows = [r for r in rows if ql in r.name.lower() or (r.eng_name or "").lower().find(ql) != -1]
        return [
            {
                "mov_no": r.mov_no, "name": r.name, "eng_name": r.eng_name,
                "rating_code": r.rating_code, "duration_min": r.duration_min,
                "poster_filename": r.poster_filename, "active": r.active,
            }
            for r in rows
        ]


@router.get("/categories")
def list_categories(active_only: bool = True):
    with get_session() as db:
        q = select(Category)
        if active_only:
            q = q.where(Category.active == True)
        rows = db.exec(q.order_by(Category.name)).all()
        return [
            {
                "code": r.code, "name": r.name, "keywords": r.keywords,
                "active": r.active,
            }
            for r in rows
        ]


@router.get("/changes")
def recent_changes(limit: int = 50):
    with get_session() as db:
        rows = db.exec(
            select(CatalogChange).order_by(CatalogChange.ts.desc()).limit(limit)
        ).all()
        return [
            {
                "id": r.id, "ts": r.ts.isoformat(),
                "entity_type": r.entity_type, "entity_id": r.entity_id,
                "change_type": r.change_type,
                "old_value": r.old_value, "new_value": r.new_value,
            }
            for r in rows
        ]


@router.post("/refresh")
def manual_refresh(bg: BackgroundTasks):
    bg.add_task(sync_catalog)
    return {"queued": True}
