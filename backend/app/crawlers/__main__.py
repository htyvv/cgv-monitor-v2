"""크롤러 검증용 엔트리포인트.

실행:
  python -m app.crawlers catalog          # 카탈로그(사이트/영화/카테고리) 출력
  python -m app.crawlers schedule 0013 30000994
                                          # 특정 (사이트, 영화) 시간표 출력
  python -m app.crawlers e2e              # 전체 경로 검증 (용산/헤일메리/IMAX)
"""
from __future__ import annotations

import json
import logging
import sys
from pathlib import Path

from .base import CgvSession
from .catalog import fetch_catalog
from .schedule import fetch_schedule


def setup_logging():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(name)s] %(levelname)s %(message)s",
        datefmt="%H:%M:%S",
    )


def cmd_catalog():
    print("=== CGV 카탈로그 크롤 (전체 1회) ===\n")
    with CgvSession() as sess:
        snap = fetch_catalog(sess)
    print(f"크롤 시각: {snap.crawled_at.isoformat(timespec='seconds')}")
    print(f"확인된 API 엔드포인트: {len(snap.raw_endpoints_seen)}개")
    for ep in snap.raw_endpoints_seen:
        print(f"   ─ {ep}")
    print()
    print(f"=== 사이트(극장) {len(snap.sites)}개 ===")
    for s in snap.sites[:50]:
        area = f"[{s.area_name}] " if s.area_name else ""
        print(f"  {s.site_no}  {area}{s.name}")
    if len(snap.sites) > 50:
        print(f"  ... 외 {len(snap.sites) - 50}개")
    print()
    print(f"=== 영화 {len(snap.movies)}편 ===")
    for m in snap.movies[:30]:
        rating = f"[{m.rating_code}]" if m.rating_code else ""
        dur = f"{m.duration_min}분" if m.duration_min else ""
        print(f"  {m.mov_no}  {m.name}  {rating} {dur}")
    if len(snap.movies) > 30:
        print(f"  ... 외 {len(snap.movies) - 30}편")
    print()
    print(f"=== 특별관 카테고리 {len(snap.categories)}개 ===")
    for c in snap.categories:
        kw = f"  ← keywords: {','.join(c.keywords)}" if c.keywords else ""
        print(f"  code={c.code:<6} {c.name}{kw}")

    # JSON 덤프
    out_path = Path("data") / "catalog_dump.json"
    out_path.parent.mkdir(exist_ok=True, parents=True)
    out_path.write_text(
        json.dumps(
            {
                "crawled_at": snap.crawled_at.isoformat(),
                "endpoints": snap.raw_endpoints_seen,
                "sites": [s.__dict__ for s in snap.sites],
                "movies": [m.__dict__ for m in snap.movies],
                "categories": [c.__dict__ for c in snap.categories],
            },
            ensure_ascii=False,
            indent=2,
            default=lambda x: list(x) if isinstance(x, tuple) else str(x),
        ),
        encoding="utf-8",
    )
    print(f"\n→ {out_path}")


def cmd_schedule(site_no: str, mov_no: str):
    print(f"=== 스케줄 크롤 site_no={site_no} mov_no={mov_no} ===")
    with CgvSession() as sess:
        # 사이트 이름 알려면 카탈로그 조회 필요. 간단히 버튼 검색에 쓸 이름 추측 — 실패하면 수동.
        cat = fetch_catalog(sess)
        site = cat.site_by_no(site_no)
        movie = cat.movie_by_no(mov_no)
        if not site:
            print(f"!! site_no={site_no} 카탈로그에 없음. 종료.")
            return
        if not movie:
            print(f"!! mov_no={mov_no} 카탈로그에 없음. 그래도 시도.")
        print(f"site:  {site.name} ({site.area_name})")
        if movie:
            print(f"movie: {movie.name}")
        print()
        snap = fetch_schedule(sess, site_no=site_no, site_name=site.name, mov_no=mov_no)

    print(f"raw 응답: {snap.raw_responses_count}개 (= 일자 수)")
    print(f"전체 회차: {len(snap.all_shows)}개")
    if snap.all_shows:
        d0, d1 = snap.date_range
        print(f"날짜 범위: {d0} ~ {d1}")
    halls: dict[str, int] = {}
    for s in snap.all_shows:
        halls[s.hall] = halls.get(s.hall, 0) + 1
    print(f"\n=== 관별 회차 ===")
    for hall, cnt in sorted(halls.items()):
        print(f"  {hall}: {cnt}회차")


def cmd_e2e():
    """전체 경로 검증: 용산아이파크모 → 헤일메리 → IMAX."""
    print("=== E2E: 용산아이파크모 + 헤일메리 + IMAX ===\n")
    with CgvSession() as sess:
        cat = fetch_catalog(sess)
        # DEBUG
        print(f"[debug] fetched: sites={len(cat.sites)} movies={len(cat.movies)} categories={len(cat.categories)}")
        print(f"[debug] endpoints seen: {cat.raw_endpoints_seen}")

        # 1) 용산 사이트 찾기
        target = next(
            (s for s in cat.sites if "용산아이파크" in s.name), None
        )
        print(f"[1] 용산아이파크모 검색:")
        if target:
            print(f"    ✓ 찾음 — site_no={target.site_no} name={target.name}")
        else:
            print(f"    ✗ 카탈로그에 없음. 사이트 {len(cat.sites)}개 중 후보:")
            for s in cat.sites[:5]:
                print(f"        {s.site_no} {s.name}")
            return

        # 2) 헤일메리 영화 찾기
        movie = next((m for m in cat.movies if "헤일메리" in m.name), None)
        print(f"\n[2] 프로젝트 헤일메리 검색:")
        if movie:
            print(f"    ✓ 찾음 — mov_no={movie.mov_no} name={movie.name}")
        else:
            print(f"    ✗ 카탈로그에 없음 (또는 'searchAtktTopPostrList'에 미포함)")
            return

        # 3) IMAX 카테고리
        imax = cat.category_by_name("IMAX")
        print(f"\n[3] IMAX 카테고리:")
        if imax:
            print(f"    ✓ 찾음 — code={imax.code} keywords={imax.keywords}")
        else:
            print(f"    ✗ 카테고리 미발견")
            return

        # 4) 시간표 크롤
        print(f"\n[4] 시간표 크롤 ({target.name} × {movie.name}):")
        snap = fetch_schedule(
            sess, site_no=target.site_no, site_name=target.name, mov_no=movie.mov_no
        )
        print(f"    raw 응답: {snap.raw_responses_count}개")
        print(f"    전체 회차: {len(snap.all_shows)}개")
        d0, d1 = snap.date_range
        print(f"    날짜 범위: {d0} ~ {d1}")

        # 5) IMAX 키워드로 필터
        imax_shows = snap.filter_by_keywords(imax.keywords)
        print(f"\n[5] IMAX 회차 필터 (키워드 {imax.keywords}):")
        print(f"    매칭: {len(imax_shows)}개 / 전체 {len(snap.all_shows)}개")
        for s in imax_shows[:5]:
            t = f"{s.time[:2]}:{s.time[2:]}" if len(s.time) >= 4 else s.time
            d = f"{s.date[:4]}-{s.date[4:6]}-{s.date[6:]}"
            print(f"      {d} {t} [{s.hall}] {s.prod_name}  잔여 {s.free_seats}/{s.total_seats}")
        if len(imax_shows) > 5:
            print(f"      ... 외 {len(imax_shows) - 5}개")

    print("\n=== E2E 완료 ✓ ===")


def main():
    setup_logging()
    args = sys.argv[1:]
    if not args or args[0] == "catalog":
        cmd_catalog()
    elif args[0] == "schedule" and len(args) >= 3:
        cmd_schedule(args[1], args[2])
    elif args[0] == "e2e":
        cmd_e2e()
    else:
        print(__doc__)
        sys.exit(1)


if __name__ == "__main__":
    main()
