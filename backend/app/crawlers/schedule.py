"""특정 (극장 × 영화) 조합의 상영 시간표 크롤러.

flow: /cnm/movieBook/movie?movNo={movNo} → '자주가는 CGV 목록 수정' →
       지역별 → 사이트 클릭 → '극장선택' → searchSchByMov 응답 캡처
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Iterable

from .base import CgvSession, safe_click

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Showtime:
    """단일 상영 회차."""

    site_no: str
    site_name: str
    mov_no: str
    mov_name: str
    prod_name: str           # 'expoProdNm' = '프로젝트 헤일메리(IMAX LASER 2D)'
    hall: str                # 'IMAX관' / '11관 (Laser)' / etc
    movknd_label: str        # 'IMAX LASER 2D' / '2D' / etc
    date: str                # 'YYYYMMDD'
    time: str                # 'HHMM'
    seq: str                 # 'scnSseq'
    free_seats: int
    total_seats: int

    def key(self) -> str:
        return f"{self.site_no}|{self.date}|{self.time}|{self.hall}|{self.seq}"

    @classmethod
    def from_api(cls, row: dict) -> "Showtime":
        return cls(
            site_no=str(row.get("siteNo") or "").strip(),
            site_name=row.get("siteNm", "") or "",
            mov_no=str(row.get("movNo") or "").strip(),
            mov_name=row.get("movNm", "") or "",
            prod_name=row.get("expoProdNm") or row.get("prodNm") or "",
            hall=row.get("expoScnsNm") or row.get("scnsNm") or "",
            movknd_label=row.get("movkndDsplNm", "") or "",
            date=str(row.get("scnYmd") or "").strip(),
            time=str(row.get("scnsrtTm") or "").strip(),
            seq=str(row.get("scnSseq") or "").strip(),
            free_seats=int(row.get("frSeatCnt") or 0),
            total_seats=int(row.get("cpSeatCnt") or 0),
        )


@dataclass
class ScheduleSnapshot:
    """단일 폴링의 결과 — 모든 관 회차 + 메타."""

    site_no: str
    mov_no: str
    crawled_at: datetime
    all_shows: list[Showtime] = field(default_factory=list)
    raw_responses_count: int = 0       # searchSchByMov 응답 개수 (= 일자 수와 동일해야 정상)

    def filter_by_keywords(self, keywords: Iterable[str]) -> list[Showtime]:
        """관 이름/movknd 라벨에 키워드가 포함된 회차만 추출."""
        kws = [k.upper() for k in keywords if k]
        if not kws:
            return list(self.all_shows)
        out: list[Showtime] = []
        seen: set[str] = set()
        for s in self.all_shows:
            blob = f"{s.hall} {s.movknd_label}".upper()
            if any(k in blob for k in kws):
                if s.key() in seen:
                    continue
                seen.add(s.key())
                out.append(s)
        return out

    @property
    def date_range(self) -> tuple[str, str]:
        if not self.all_shows:
            return ("", "")
        ds = sorted({s.date for s in self.all_shows})
        return (ds[0], ds[-1])


# ─────────────────────────────────────────────────────────────────────────────
def fetch_schedule(
    session: CgvSession, *, site_no: str, site_name: str, mov_no: str
) -> ScheduleSnapshot:
    """주어진 (사이트 × 영화) 조합의 모든 일자 시간표를 수집."""
    snap = ScheduleSnapshot(site_no=site_no, mov_no=mov_no, crawled_at=datetime.now())
    site_short = site_name.replace("CGV ", "").strip()

    with session.page_capture() as (page, cap):
        page.goto(
            f"https://cgv.co.kr/cnm/movieBook/movie?movNo={mov_no}",
            wait_until="networkidle",
            timeout=30_000,
        )
        page.wait_for_timeout(2500)
        page.keyboard.press("Escape")
        page.wait_for_timeout(500)

        # 즐겨찾기 모달 열기 → 지역별로 사이트 토글 → '극장선택'
        if not safe_click(page, 'button:has-text("자주가는 CGV 목록 수정")'):
            log.warning("'자주가는 CGV 목록 수정' 버튼 클릭 실패")
            return snap
        page.wait_for_timeout(1500)

        if not safe_click(page, f'button:has-text("{site_short}")'):
            log.warning("사이트 버튼 클릭 실패: %s", site_short)
            return snap
        page.wait_for_timeout(800)

        if not safe_click(page, 'button:has-text("극장선택")'):
            log.warning("'극장선택' 버튼 클릭 실패")
            return snap
        # 일자별 searchSchByMov가 순차 호출됨. 충분히 대기 (CGV는 보통 ~7-10일치 풀어서 9 calls)
        page.wait_for_timeout(7000)

        # 캡처된 searchSchByMov 응답 파싱
        sch_resps = cap.by_endpoint("searchSchByMov")
        snap.raw_responses_count = len(sch_resps)
        for r in sch_resps:
            data = (r.body or {}).get("data") if isinstance(r.body, dict) else None
            if not isinstance(data, list):
                continue
            for row in data:
                if isinstance(row, dict):
                    snap.all_shows.append(Showtime.from_api(row))

    return snap
