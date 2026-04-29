"""CGV 카탈로그 크롤러 — 극장 / 영화 / 특별관 카테고리.

한 번의 브라우저 가동으로 다음을 모두 수집:
  1) 모든 극장 (지역별)            ← searchAllRegionAndSite + searchRegnList
  2) 현재 상영/예정 영화 목록      ← searchAtktTopPostrList (전체)
  3) 특별관 카테고리 목록          ← searchAtktTopPostrAttrList
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

from .base import CgvSession, safe_click

log = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class Site:
    site_no: str            # '0013'
    name: str               # 'CGV 용산아이파크몰'
    area_code: str | None   # '01' (서울)
    area_name: str | None   # '서울'
    bzplc_no: str | None    # '0013001'

    @classmethod
    def from_api(cls, row: dict, area_code: str | None = None, area_name: str | None = None) -> "Site":
        # 다양한 응답 구조에 대응
        return cls(
            site_no=str(row.get("siteNo") or row.get("SITE_NO") or "").zfill(4),
            name=row.get("siteNm") or row.get("SITE_NM") or row.get("name") or "",
            area_code=area_code or row.get("areaCd") or row.get("regnCd"),
            area_name=area_name or row.get("areaNm") or row.get("regnNm"),
            bzplc_no=row.get("bzplcNo") or row.get("BZPLC_NO"),
        )


@dataclass(frozen=True)
class Movie:
    mov_no: str             # '30000994'
    name: str               # '프로젝트 헤일메리'
    eng_name: str | None    # 'PROJECT HAIL MARY'
    rating_code: str | None # '03' (12세이상)
    duration_min: int | None
    poster_filename: str | None  # 'i320Fnm'

    @classmethod
    def from_api(cls, row: dict) -> "Movie":
        scn_tm = row.get("scnBssTm")
        duration = None
        try:
            duration = int(scn_tm) if scn_tm else None
        except Exception:
            pass
        return cls(
            mov_no=str(row.get("movNo") or "").strip(),
            name=row.get("movNm") or row.get("name") or "",
            eng_name=row.get("movEnm") or row.get("engNm"),
            rating_code=row.get("cratgClsCd"),
            duration_min=duration,
            poster_filename=row.get("i320Fnm"),
        )


@dataclass(frozen=True)
class Category:
    """특별관 카테고리. 예: IMAX(04), 4DX(09), SCREENX(02), DOLBY(...)."""

    code: str            # attrCd, 예: '04'
    name: str            # 'IMAX'
    keywords: tuple[str, ...] = field(default_factory=tuple)
    """매칭용 키워드 (예: ('IMAX', '아이맥스')). 카테고리 코드를 모를 때 회차 텍스트 매칭으로도 식별 가능."""

    @classmethod
    def from_api(cls, row: dict) -> "Category":
        code = str(row.get("attrCd") or row.get("code") or "").strip()
        name = (row.get("attrNm") or row.get("name") or "").strip()
        return cls(code=code, name=name, keywords=_keywords_for(name))


def _keywords_for(name: str) -> tuple[str, ...]:
    """카테고리 이름에서 회차 매칭에 쓸 키워드 추출.
    예: 'IMAX' → ('IMAX', '아이맥스')
    """
    n = name.upper()
    base = (name,) if name else ()
    if "IMAX" in n:
        return base + ("IMAX", "아이맥스")
    if "4DX" in n:
        return base + ("4DX",)
    if "SCREENX" in n:
        return base + ("SCREENX", "스크린X")
    if "DOLBY" in n:
        return base + ("DOLBY", "ATMOS", "돌비")
    if "ULTRA" in n:
        return base + ("ULTRA 4DX", "ULTRA4DX")
    return base


# ─────────────────────────────────────────────────────────────────────────────
@dataclass
class CatalogSnapshot:
    sites: list[Site] = field(default_factory=list)
    movies: list[Movie] = field(default_factory=list)
    categories: list[Category] = field(default_factory=list)
    crawled_at: datetime = field(default_factory=datetime.now)
    raw_endpoints_seen: list[str] = field(default_factory=list)

    def site_by_no(self, site_no: str) -> Site | None:
        return next((s for s in self.sites if s.site_no == site_no), None)

    def movie_by_no(self, mov_no: str) -> Movie | None:
        return next((m for m in self.movies if m.mov_no == mov_no), None)

    def category_by_name(self, name: str) -> Category | None:
        n = name.upper()
        return next((c for c in self.categories if c.name.upper() == n), None)


# ─────────────────────────────────────────────────────────────────────────────
def fetch_catalog(session: CgvSession) -> CatalogSnapshot:
    """단일 페이지 세션으로 sites/movies/categories를 모두 수집."""
    snap = CatalogSnapshot()

    with session.page_capture() as (page, cap):
        # 1) 영화 예매 페이지 진입 — 영화 목록 + (있으면) 카테고리 목록 호출됨
        page.goto(
            "https://cgv.co.kr/cnm/movieBook/movie",
            wait_until="networkidle",
            timeout=30_000,
        )
        page.wait_for_timeout(2500)
        page.keyboard.press("Escape")
        page.wait_for_timeout(500)

        # 2) "자주가는 CGV 목록 수정" 모달 → 지역+사이트 목록 트리거
        if safe_click(page, 'button:has-text("자주가는 CGV 목록 수정")'):
            page.wait_for_timeout(2500)
        # 모달 닫기
        if not safe_click(page, 'button:has-text("닫기")'):
            page.keyboard.press("Escape")
        page.wait_for_timeout(500)

        snap.raw_endpoints_seen = cap.all_endpoints()

        # ── 영화 목록 추출 ──
        # searchAtktTopPostrList 는 보통 1~2번 호출됨. 마지막 호출의 data 사용
        movie_resps = cap.by_endpoint("searchAtktTopPostrList")
        movies_seen: dict[str, Movie] = {}
        for r in movie_resps:
            data = (r.body or {}).get("data") if isinstance(r.body, dict) else None
            if not isinstance(data, list):
                continue
            for row in data:
                if not isinstance(row, dict):
                    continue
                mov_no = str(row.get("movNo") or "").strip()
                if not mov_no:
                    continue
                if mov_no not in movies_seen:
                    movies_seen[mov_no] = Movie.from_api(row)
        # searchOnlyCgvMovList 도 영화 정보 — 합치기
        for r in cap.by_endpoint("searchOnlyCgvMovList"):
            data = (r.body or {}).get("data") if isinstance(r.body, dict) else None
            if not isinstance(data, list):
                continue
            for row in data:
                if not isinstance(row, dict):
                    continue
                mov_no = str(row.get("movNo") or "").strip()
                if not mov_no:
                    continue
                if mov_no not in movies_seen:
                    movies_seen[mov_no] = Movie.from_api(row)
        snap.movies = sorted(movies_seen.values(), key=lambda m: m.name)

        # ── 카테고리 목록 추출 ──
        cat_resp = cap.first("searchAtktTopPostrAttrList")
        if cat_resp and isinstance(cat_resp.body, dict):
            data = cat_resp.body.get("data")
            if isinstance(data, list):
                cats: list[Category] = []
                for row in data:
                    if isinstance(row, dict):
                        c = Category.from_api(row)
                        if c.code or c.name:
                            cats.append(c)
                snap.categories = cats
        # fallback: 알려진 코드 매핑
        if not snap.categories:
            snap.categories = _DEFAULT_CATEGORIES.copy()

        # ── 사이트 목록 추출 ──
        snap.sites = _extract_sites(cap)

    return snap


def _extract_sites(cap) -> list[Site]:
    """searchAllRegionAndSite 응답에서 사이트 추출.

    응답 구조 (2026-04 기준):
      data: {
        regionInfo: [ { comCdval(=areaCode), comCdvalNm(=areaName), cnt, ... } ],
        siteInfo:   [ { regnGrpCd, siteNo, siteNm, distance, ... } ],
        ...
      }
    siteInfo의 regnGrpCd로 regionInfo의 comCdval을 매칭해 area_name 결정.
    """
    sites_by_no: dict[str, Site] = {}

    for r in cap.by_endpoint("searchAllRegionAndSite"):
        if not isinstance(r.body, dict):
            continue
        data = r.body.get("data")
        if not isinstance(data, dict):
            continue

        # 1) 지역 정보 매핑
        region_map: dict[str, str] = {}  # regnGrpCd → 지역명
        for region in data.get("regionInfo") or []:
            if isinstance(region, dict):
                code = str(region.get("comCdval") or region.get("regnCd") or "")
                name = region.get("comCdvalNm") or region.get("regnNm") or ""
                if code:
                    region_map[code] = name

        # 2) 사이트 목록
        for row in data.get("siteInfo") or []:
            if not isinstance(row, dict):
                continue
            site_no = str(row.get("siteNo") or "").strip()
            if not site_no:
                continue
            if site_no in sites_by_no:
                continue
            regn_code = str(row.get("regnGrpCd") or "")
            sites_by_no[site_no] = Site(
                site_no=site_no.zfill(4) if site_no.isdigit() else site_no,
                name=row.get("siteNm") or "",
                area_code=regn_code or None,
                area_name=region_map.get(regn_code) or None,
                bzplc_no=row.get("bzplcNo") or None,
            )

    # 보조: searchRegnList 가 같이 떴으면 추가
    for r in cap.by_endpoint("searchRegnList"):
        if not isinstance(r.body, dict):
            continue
        data = r.body.get("data")
        if not isinstance(data, list):
            continue
        for region in data:
            if not isinstance(region, dict):
                continue
            area_code = region.get("regnCd") or region.get("comCdval")
            area_name = region.get("regnNm") or region.get("comCdvalNm")
            for key in ("siteList", "sites", "biteList", "siteInfo"):
                lst = region.get(key)
                if isinstance(lst, list):
                    for row in lst:
                        if isinstance(row, dict):
                            s = Site.from_api(row, area_code=area_code, area_name=area_name)
                            if s.site_no and s.site_no not in sites_by_no:
                                sites_by_no[s.site_no] = s

    return sorted(sites_by_no.values(), key=lambda s: (s.area_name or "", s.name))


# CGV 카테고리 코드 (수동 fallback — API가 안 돌려줄 때).
# searchAtktTopPostrList?attrCd=04 가 IMAX 필터링이라는 걸 이전 탐색에서 확인.
_DEFAULT_CATEGORIES: list[Category] = [
    Category(code="04", name="IMAX", keywords=("IMAX", "아이맥스")),
    Category(code="09", name="4DX", keywords=("4DX",)),
    Category(code="02", name="SCREENX", keywords=("SCREENX", "스크린X")),
    Category(code="11", name="DOLBY ATMOS", keywords=("DOLBY", "ATMOS", "돌비")),
    Category(code="13", name="ULTRA 4DX", keywords=("ULTRA 4DX", "ULTRA4DX")),
]
