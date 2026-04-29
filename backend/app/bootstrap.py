"""부트스트랩 스크립트 — DB 초기화 + 카탈로그 sync + 기본 모니터(헤일메리/용산/IMAX) 생성.

  python -m app.bootstrap            # 위 전체 플로우
  python -m app.bootstrap poll-once  # 위 + 모니터 1번 1회 폴링
"""
from __future__ import annotations

import logging
import sys

from sqlmodel import select

from .db import get_session, init_db
from .models import Category, Monitor, Movie, Site
from .services.catalog_sync import sync_catalog
from .services.monitor_engine import run_one_cycle

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("bootstrap")


DEFAULT_MONITOR = {
    "name": "헤일메리 — 용산 IMAX",
    "site_match": "용산아이파크",     # name contains
    "mov_match": "헤일메리",
    "category_name": "IMAX",
}


def ensure_default_monitor() -> int:
    """기본 모니터(헤일메리/용산/IMAX)가 없으면 생성. id 반환."""
    with get_session() as db:
        # 이미 있는지
        existing = db.exec(select(Monitor).where(Monitor.name == DEFAULT_MONITOR["name"])).first()
        if existing:
            log.info("기본 모니터 이미 존재: id=%s", existing.id)
            return existing.id

        # site/movie/category 매칭
        site = db.exec(
            select(Site).where(Site.name.contains(DEFAULT_MONITOR["site_match"]))
        ).first()
        movie = db.exec(
            select(Movie).where(Movie.name.contains(DEFAULT_MONITOR["mov_match"]))
        ).first()
        category = db.exec(
            select(Category).where(Category.name == DEFAULT_MONITOR["category_name"])
        ).first()

        if not site:
            raise SystemExit(f"site '{DEFAULT_MONITOR['site_match']}' 없음 — 카탈로그 sync 먼저")
        if not movie:
            raise SystemExit(f"movie '{DEFAULT_MONITOR['mov_match']}' 없음")
        if not category:
            raise SystemExit(f"category '{DEFAULT_MONITOR['category_name']}' 없음")

        m = Monitor(
            name=DEFAULT_MONITOR["name"],
            site_no=site.site_no,
            mov_no=movie.mov_no,
            category_code=category.code,
            poll_interval_sec=60,
        )
        db.add(m)
        db.flush()
        log.info("기본 모니터 생성 완료: id=%s name=%s (site=%s, mov=%s, cat=%s)",
                 m.id, m.name, site.name, movie.name, category.name)
        return m.id


def main():
    init_db()
    log.info("DB 초기화 완료")

    log.info("카탈로그 sync 시작 (한 번)")
    rep = sync_catalog()
    log.info("sync 완료 — sites: +%d/-%d/~%d  movies: +%d/-%d/~%d",
             rep.sites_added, rep.sites_removed, rep.sites_renamed,
             rep.movies_added, rep.movies_removed, rep.movies_renamed)

    mid = ensure_default_monitor()

    if len(sys.argv) > 1 and sys.argv[1] == "poll-once":
        log.info("모니터 #%s 1회 폴링", mid)
        run = run_one_cycle(mid)
        log.info("폴링 결과: status=%s shows=%d range=%s..%s dur=%.1fs",
                 run["status"], run["shows_count"],
                 run["date_range_start"], run["date_range_end"], run["cycle_dur_sec"])


if __name__ == "__main__":
    main()
