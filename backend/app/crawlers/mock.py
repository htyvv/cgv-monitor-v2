"""E2E 테스트용 가짜 크롤러 — CGV_CRAWLER_MOCK=1 환경에서만 활성화.

실제 CGV API/Playwright 호출 없이 결정론적인 시드 데이터를 반환한다.
이것으로 E2E 테스트가 외부 의존성 없이 안정적으로 동작.

  set CGV_CRAWLER_MOCK=1
  python -m app.main
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta

from .catalog import Category, CatalogSnapshot, Movie, Site
from .schedule import ScheduleSnapshot, Showtime


def is_mock_enabled() -> bool:
    return os.environ.get("CGV_CRAWLER_MOCK", "").strip() == "1"


# ─── catalog mock ────────────────────────────────────────────────────────
_MOCK_SITES = [
    Site(site_no="0013", name="CGV 용산아이파크몰",
         area_code="01", area_name="서울", bzplc_no="0013001"),
    Site(site_no="0001", name="CGV 강남",
         area_code="01", area_name="서울", bzplc_no="0001001"),
    Site(site_no="0297", name="CGV 영등포",
         area_code="01", area_name="서울", bzplc_no="0297001"),
    Site(site_no="0146", name="CGV 부산서면",
         area_code="06", area_name="부산", bzplc_no="0146001"),
]
_MOCK_MOVIES = [
    Movie(mov_no="30000994", name="프로젝트 헤일메리",
          eng_name="PROJECT HAIL MARY",
          rating_code="03", duration_min=125, poster_filename=None),
    Movie(mov_no="30001234", name="듄: 파트 쓰리",
          eng_name="DUNE: PART THREE",
          rating_code="03", duration_min=155, poster_filename=None),
    Movie(mov_no="30005678", name="아바타 4",
          eng_name="AVATAR 4",
          rating_code="03", duration_min=180, poster_filename=None),
]
_MOCK_CATEGORIES = [
    Category(code="04", name="IMAX", keywords=("IMAX", "아이맥스")),
    Category(code="09", name="4DX", keywords=("4DX",)),
    Category(code="02", name="SCREENX", keywords=("SCREENX", "스크린X")),
]


def fetch_catalog_mock() -> CatalogSnapshot:
    return CatalogSnapshot(
        sites=list(_MOCK_SITES),
        movies=list(_MOCK_MOVIES),
        categories=list(_MOCK_CATEGORIES),
        crawled_at=datetime.now(),
        raw_endpoints_seen=["mock"],
    )


# ─── schedule mock ───────────────────────────────────────────────────────
def fetch_schedule_mock(
    *, site_no: str, site_name: str, mov_no: str
) -> ScheduleSnapshot:
    """오늘부터 7일치 IMAX 회차 + 일반관 회차 섞은 결정론적 데이터.

    잔여석은 (date, time) 해시로 결정해 매번 같은 값. 하지만 사이클마다
    조금씩 변동하도록 약간의 jitter 추가 (사용자가 차트에서 변화를 봄).
    """
    today = datetime.now().date()
    shows: list[Showtime] = []

    # IMAX 관 — 7일치 × 2 회차/일
    for day_offset in range(7):
        d = (today + timedelta(days=day_offset)).strftime("%Y%m%d")
        for time_idx, t in enumerate(["1330", "1955"]):
            seq = f"{day_offset:02d}{time_idx}"
            # 결정론적이지만 jitter 약간 (분 단위 시간 영향)
            base_free = 300 + (hash(seq) % 200)
            jitter = (datetime.now().minute % 5) * 10
            free = max(0, min(624, base_free + jitter - 25))
            shows.append(
                Showtime(
                    site_no=site_no,
                    site_name=site_name,
                    mov_no=mov_no,
                    mov_name=_movie_name_for(mov_no),
                    prod_name=f"{_movie_name_for(mov_no)}(IMAX LASER 2D)",
                    hall="IMAX관",
                    movknd_label="IMAX LASER 2D",
                    date=d,
                    time=t,
                    seq=seq,
                    free_seats=free,
                    total_seats=624,
                )
            )
        # 일반관 1회차/일 (카테고리 필터 동작 검증용)
        d_general = d
        shows.append(
            Showtime(
                site_no=site_no,
                site_name=site_name,
                mov_no=mov_no,
                mov_name=_movie_name_for(mov_no),
                prod_name=f"{_movie_name_for(mov_no)}(2D)",
                hall=f"{day_offset + 1}관",
                movknd_label="2D",
                date=d_general,
                time="1100",
                seq=f"G{day_offset:02d}",
                free_seats=140,
                total_seats=180,
            )
        )

    return ScheduleSnapshot(
        site_no=site_no,
        mov_no=mov_no,
        crawled_at=datetime.now(),
        all_shows=shows,
        raw_responses_count=7,
    )


def _movie_name_for(mov_no: str) -> str:
    for m in _MOCK_MOVIES:
        if m.mov_no == mov_no:
            return m.name
    return f"Movie #{mov_no}"
