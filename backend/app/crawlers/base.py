"""CGV 크롤러 공통 — Playwright 세션 + API 응답 캡처 헬퍼.

설계:
- CGV 신규 사이트(2025말 리뉴얼)는 모든 api.cgv.co.kr 호출에 x-signature(HMAC) 헤더를
  페이지 내 axios 인터셉터로 부착한다. 직접 HTTP 호출은 401.
- 따라서 헤드리스 Chromium으로 자연 클릭 플로우를 흉내내고 응답을 가로채는 게 안정적.
"""
from __future__ import annotations

import json
import logging
import re
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Callable, Iterator

from playwright.sync_api import BrowserContext, Page, sync_playwright

log = logging.getLogger(__name__)

DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)
API_HOST = "api.cgv.co.kr"


@dataclass
class CapturedResponse:
    url: str
    status: int
    body: dict | list | None  # parsed JSON or None on parse error

    @property
    def endpoint(self) -> str:
        """URL의 마지막 경로 컴포넌트 (쿼리 제외). 예: 'searchSchByMov'."""
        path = self.url.split("?", 1)[0]
        return path.rsplit("/", 1)[-1]

    @property
    def query(self) -> dict[str, str]:
        if "?" not in self.url:
            return {}
        from urllib.parse import parse_qs

        return {k: v[0] for k, v in parse_qs(self.url.split("?", 1)[1]).items()}


@dataclass
class Captures:
    """단일 Playwright 페이지에서 캡처한 모든 api.cgv.co.kr 응답을 보관."""

    items: list[CapturedResponse] = field(default_factory=list)

    def by_endpoint(self, name: str) -> list[CapturedResponse]:
        return [c for c in self.items if c.endpoint == name]

    def first(self, name: str) -> CapturedResponse | None:
        m = self.by_endpoint(name)
        return m[0] if m else None

    def all_endpoints(self) -> list[str]:
        return sorted({c.endpoint for c in self.items})


class CgvSession:
    """장기 실행 Playwright 컨텍스트 매니저.

    하나의 세션에서 여러 페이지 작업을 할 수 있어 카탈로그 + 스케줄 크롤을
    한 번의 브라우저 가동으로 처리 가능.
    """

    def __init__(self, headless: bool = True, ua: str = DEFAULT_UA):
        self.headless = headless
        self.ua = ua
        self._pw = None
        self._browser = None
        self._ctx: BrowserContext | None = None

    def __enter__(self) -> "CgvSession":
        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch(headless=self.headless)
        self._ctx = self._browser.new_context(
            locale="ko-KR",
            viewport={"width": 1600, "height": 1000},
            user_agent=self.ua,
        )
        return self

    def __exit__(self, *exc):
        try:
            if self._browser:
                self._browser.close()
        finally:
            if self._pw:
                self._pw.stop()

    @contextmanager
    def page_capture(self) -> Iterator[tuple[Page, Captures]]:
        """새 페이지 + 응답 캡처 context.

        with sess.page_capture() as (page, cap):
            page.goto(...)
            page.click(...)
            ...
        # cap.items 에 모든 api.cgv.co.kr 응답이 누적
        """
        assert self._ctx is not None, "CgvSession not entered"
        page = self._ctx.new_page()
        cap = Captures()

        def on_response(resp):
            if API_HOST not in resp.url:
                return
            body = None
            try:
                if resp.status == 200:
                    body = json.loads(resp.text())
            except Exception:
                body = None
            cap.items.append(
                CapturedResponse(url=resp.url, status=resp.status, body=body)
            )

        page.on("response", on_response)
        try:
            yield page, cap
        finally:
            try:
                page.close()
            except Exception:
                pass


def safe_click(page: Page, selector: str, *, timeout: int = 5000) -> bool:
    """버튼 클릭을 best-effort로 시도. 실패해도 예외 안 던짐."""
    try:
        loc = page.locator(selector).first
        if loc.count() == 0:
            return False
        loc.click(force=True, timeout=timeout)
        return True
    except Exception as e:
        log.debug("safe_click failed for %s: %s", selector, e)
        return False
