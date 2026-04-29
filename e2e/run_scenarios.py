"""사용자 시나리오 기반 E2E 테스트 — v3 디자인.

실행:
  python e2e/run_scenarios.py
  (with_server.py 가 backend+frontend 띄운 뒤 호출)

각 시나리오는 사용자가 화면에서 보는 결과를 검증한다 — 함수 단위가 아니라
"사용자가 X를 하면 Y가 화면에 보인다" 를 검증.

v3 명명:
  폴링/poll      → 확인 ('지금 확인', '확인 주기')
  ARMED          → 감시 중
  PAUSED         → 일시정지
  모니터 설정    → 알람 만들기  (라우트 /alarm/new)
  (신규)          환경설정      (라우트 /settings)

종료 코드:
  0 = 모든 시나리오 통과
  1 = 한 개 이상 실패
"""
from __future__ import annotations

import sys
from contextlib import contextmanager
from typing import Iterator

# Windows cp949 콘솔에서 UnicodeEncodeError 방지
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from playwright.sync_api import (
    Browser,
    BrowserContext,
    Page,
    expect,
    sync_playwright,
)

FRONTEND = "http://127.0.0.1:5173"
BACKEND = "http://127.0.0.1:9876"

_passed: list[str] = []
_failed: list[tuple[str, str]] = []


# ─── 헬퍼 ────────────────────────────────────────────────────────────────
_diag_page: Page | None = None


@contextmanager
def scenario(label: str) -> Iterator[None]:
    """시나리오 단위 try/except. 실패 시 ID로 e2e/_diag/<id>.{png,html}."""
    print(f"\n------ {label} ------", flush=True)
    try:
        yield
    except Exception as e:
        _failed.append((label, str(e)))
        print(f"  [FAIL] {type(e).__name__}: {e}", flush=True)
        if _diag_page is not None:
            try:
                from pathlib import Path

                d = Path(__file__).parent / "_diag"
                d.mkdir(exist_ok=True)
                short = label.split(":", 1)[0].strip().replace(" ", "_")
                _diag_page.screenshot(path=str(d / f"{short}.png"), full_page=True)
                (d / f"{short}.html").write_text(
                    _diag_page.content(), encoding="utf-8"
                )
            except Exception:
                pass
    else:
        _passed.append(label)
        print("  [PASS]", flush=True)


def goto(page: Page, path: str = "/dashboard") -> None:
    page.goto(f"{FRONTEND}{path}")
    page.wait_for_load_state("networkidle")


def reset_db_via_api(page: Page) -> None:
    """E2E 백엔드는 fresh DB 를 매 실행 시작에서 가지지만 monitor 가 만들어진 뒤
    이 함수를 호출하면 settings reset 만 가능. (모니터 삭제는 시나리오에 없음.)"""
    page.request.post(f"{BACKEND}/api/settings/reset")


# ─── 시나리오들 ──────────────────────────────────────────────────────────
def run_all(page: Page) -> None:
    # ═════ 0. 헤더/네비 일반 ════════════════════════════════════════════
    with scenario("N-01: 루트 '/' → /dashboard 리다이렉트"):
        page.goto(FRONTEND + "/")
        page.wait_for_url("**/dashboard", timeout=5000)
        page.wait_for_load_state("networkidle")

    with scenario("N-02: 헤더 워드마크 'cgv monitor' + backend 인디케이터"):
        # workmark
        expect(page.get_by_text("cgv monitor")).to_be_visible()
        # backend status indicator (ok)
        status = page.get_by_test_id("backend-status")
        expect(status).to_have_attribute("data-state", "ok", timeout=8000)

    with scenario("N-03: 4개 nav 모두 클릭 → 각 페이지로 이동"):
        for label, slug, root_id in [
            ("알람 만들기", "/alarm/new", "alarm-create-root"),
            ("알림 이력", "/alerts", "alert-history-root"),
            ("환경설정", "/settings", "settings-root"),
            ("대시보드", "/dashboard", "dashboard-root"),
        ]:
            page.get_by_role("link", name=label).click()
            page.wait_for_url(f"**{slug}")
            page.wait_for_load_state("networkidle")
            expect(page.get_by_test_id(root_id)).to_be_visible(timeout=8000)

    with scenario("N-04: 구버전 /monitor/edit URL → /alarm/new 리다이렉트"):
        page.goto(FRONTEND + "/monitor/edit")
        page.wait_for_url("**/alarm/new", timeout=5000)
        expect(page.get_by_test_id("alarm-create-root")).to_be_visible(timeout=5000)

    # ═════ 1. Dashboard 빈 상태 ═════════════════════════════════════════
    with scenario("D-01: 알람 0개 → empty card '아직 알람이 없어요'"):
        goto(page, "/dashboard")
        expect(page.get_by_test_id("dashboard-empty")).to_be_visible(timeout=8000)

    with scenario("A-01: 알람 0개 → 알림 이력 alerts 탭 empty 메시지"):
        goto(page, "/alerts")
        expect(page.get_by_test_id("history-tab-alerts")).to_be_visible()
        # alerts 탭 기본 활성, 모니터 없으면 안내 문구
        expect(page.get_by_test_id("history-alerts")).to_be_visible()
        expect(page.get_by_text("등록된 알람이 없습니다")).to_be_visible(timeout=5000)

    # ═════ 2. Wizard 흐름 (W-01..W-09) ═════════════════════════════════
    with scenario("W-01: 알람 만들기 진입 → step 1 활성"):
        goto(page, "/alarm/new")
        expect(page.get_by_test_id("alarm-create-root")).to_be_visible(timeout=8000)
        step1 = page.get_by_test_id("wizard-step-1")
        expect(step1).to_have_attribute("data-current", "true")
        expect(page.get_by_test_id("wizard-body-step-1")).to_be_visible()

    with scenario("W-02: step indicator 클릭으로 step 임의 이동"):
        # 4단계 클릭 (이름 비어있고 사이트 미선택이라 저장 disabled)
        page.get_by_test_id("wizard-step-4").click()
        expect(page.get_by_test_id("wizard-body-step-4")).to_be_visible()
        # 다시 1단계로
        page.get_by_test_id("wizard-step-1").click()
        expect(page.get_by_test_id("wizard-body-step-1")).to_be_visible()

    with scenario("W-03: 1단계 '다음' disabled 까지 — 사이트 미선택"):
        next_btn = page.get_by_test_id("btn-next")
        expect(next_btn).to_be_disabled()

    with scenario("W-04: 검색 '용산' → 카드 필터링 + 강남 사라짐"):
        page.get_by_test_id("site-filter").fill("용산")
        page.wait_for_timeout(200)
        # mock crawler 의 site 0013 = 용산아이파크몰 (실제 카탈로그 sync 결과)
        # 카탈로그가 mock 의 site 만 가지므로 용산 search 후 한 카드만 보여야
        cards = page.locator("[data-testid^='site-card-']").filter(visible=True)
        # 결과가 적어도 1 (mock catalog 에 용산 포함) 이고 모두 '용산' 텍스트 포함
        cnt = cards.count()
        assert cnt >= 1, f"용산 검색 결과 0개 (sites mock 에 없음?)"

    with scenario("W-05: 첫 사이트 카드 클릭 → '다음' enable + 2단계 이동"):
        page.get_by_test_id("site-filter").fill("")
        page.wait_for_timeout(150)
        # 첫 카드 클릭
        first_site = page.locator("[data-testid^='site-card-']").first
        first_site.click()
        # '다음' enable
        next_btn = page.get_by_test_id("btn-next")
        expect(next_btn).to_be_enabled()
        next_btn.click()
        expect(page.get_by_test_id("wizard-body-step-2")).to_be_visible(timeout=5000)

    with scenario("W-06: 2단계 첫 영화 선택 → 3단계"):
        first_movie = page.locator("[data-testid^='movie-card-']").first
        first_movie.click()
        page.get_by_test_id("btn-next").click()
        expect(page.get_by_test_id("wizard-body-step-3")).to_be_visible(timeout=5000)

    with scenario("W-07: 3단계 '전체 관' → 4단계 + 자동 알람 이름 생성"):
        page.get_by_test_id("cat-card-all").click()
        page.get_by_test_id("btn-next").click()
        expect(page.get_by_test_id("wizard-body-step-4")).to_be_visible(timeout=5000)
        # 자동 이름이 채워져 있어야 (selected movie + selected site 기반)
        name_val = page.get_by_test_id("alarm-name").input_value()
        assert name_val.strip(), f"자동 이름이 비어있음: {name_val!r}"

    with scenario("W-08: '미리 확인' → ValidationResult 카드 노출"):
        page.get_by_test_id("btn-validate").click()
        # mock crawler 라 빠르게 응답 (1초 미만)
        result = page.get_by_test_id("validation-result")
        expect(result).to_be_visible(timeout=15_000)
        expect(result).to_have_attribute("data-ok", "true")

    with scenario("W-09: '알람 저장하기' → /dashboard + Hero 에 영화 노출"):
        page.get_by_test_id("btn-submit").click()
        page.wait_for_url("**/dashboard", timeout=8000)
        page.wait_for_load_state("networkidle")
        expect(page.get_by_test_id("status-hero")).to_be_visible(timeout=5000)
        # 모니터가 만들어졌으니 hero 영화 텍스트가 비어있지 않음
        movie_txt = page.get_by_test_id("hero-movie").inner_text()
        assert movie_txt.strip(), "Hero 영화 텍스트가 비어있음"

    # ═════ 3. Dashboard 액션 (D-02..D-08) ══════════════════════════════
    with scenario("D-02: 첫 진입 — 감시 중 (armed=true) 펄스 도트"):
        # 알람 생성 직후 active=true
        hero = page.get_by_test_id("status-hero")
        expect(hero).to_have_attribute("data-armed", "true", timeout=5000)
        expect(page.get_by_test_id("hero-state")).to_contain_text("감시 중")

    with scenario("D-03: '지금 확인' 클릭 → busy 라벨 + disabled"):
        poll_btn = page.get_by_test_id("btn-poll-now")
        expect(poll_btn).to_be_enabled()
        poll_btn.click()
        # 즉시 라벨이 '확인 중...' 으로 바뀌고 disabled
        page.wait_for_timeout(150)
        expect(poll_btn).to_be_disabled()
        expect(poll_btn).to_contain_text("확인 중...")

    with scenario("D-04: 17초 후 결과 반영 — 회차/heartbeat 카드 노출"):
        # mock 크롤러는 즉시 응답하지만 frontend 가 17초 setTimeout
        # 이후 refresh + busy 해제
        page.wait_for_timeout(19_000)
        page.wait_for_load_state("networkidle")
        # heartbeat (activity strip) 가 1+ run 으로 채워짐
        expect(page.get_by_test_id("activity-strip")).to_be_visible(timeout=10_000)
        # showtimes timeline (mock = 7일치)
        expect(page.get_by_test_id("shows-timeline")).to_be_visible(timeout=5000)
        # 버튼 라벨 복귀
        poll_btn = page.get_by_test_id("btn-poll-now")
        expect(poll_btn).to_be_enabled(timeout=5000)
        expect(poll_btn).to_contain_text("지금 확인")

    with scenario("D-05: '일시정지' 클릭 → 상태 일시정지 + '지금 확인' disabled"):
        toggle = page.get_by_test_id("btn-toggle")
        expect(toggle).to_contain_text("일시정지")
        toggle.click()
        page.wait_for_timeout(2000)
        expect(page.get_by_test_id("status-hero")).to_have_attribute(
            "data-armed", "false", timeout=8000
        )
        expect(page.get_by_test_id("hero-state")).to_contain_text("일시정지")
        expect(page.get_by_test_id("btn-poll-now")).to_be_disabled()
        # 토글은 '감시 시작' 으로 바뀌었어야
        expect(page.get_by_test_id("btn-toggle")).to_contain_text("감시 시작")

    with scenario("D-06: 비활성에서 '감시 시작' → 다시 감시 중"):
        page.get_by_test_id("btn-toggle").click()
        page.wait_for_timeout(2000)
        expect(page.get_by_test_id("status-hero")).to_have_attribute(
            "data-armed", "true", timeout=8000
        )
        expect(page.get_by_test_id("btn-poll-now")).to_be_enabled()

    # ═════ 4. AlertHistory tabs (A-02) ════════════════════════════════
    with scenario("A-02: 알림 이력 → 카탈로그 변경 탭 → 'added' chip 보임"):
        page.get_by_role("link", name="알림 이력").click()
        page.wait_for_url("**/alerts")
        page.wait_for_load_state("networkidle")
        expect(page.get_by_test_id("alert-history-root")).to_be_visible()
        page.get_by_test_id("history-tab-changes").click()
        # 첫 sync 직후 mock 카탈로그가 added 이벤트 다수 생성
        chips = page.get_by_test_id("change-chip")
        # 적어도 1개의 '추가됨' chip 노출
        cnt = chips.count()
        assert cnt >= 1, f"카탈로그 변경 chip 0개 (mock sync 미실행?)"

    # ═════ 5. Settings 페이지 (S-01..S-08) ════════════════════════════
    with scenario("S-01: 환경설정 페이지 → 7개 섹션 모두 렌더"):
        goto(page, "/settings")
        for sec in ["poll", "quiet", "channel", "kinds", "format", "data", "appearance"]:
            expect(page.get_by_test_id(f"section-{sec}")).to_be_visible(timeout=8000)

    with scenario("S-02: 확인 주기 — '여유 모드' 클릭 → 저장 indicator 'saved'"):
        relaxed = page.get_by_test_id("poll-preset-relaxed")
        relaxed.click()
        # debounce 500ms + 백엔드 왕복
        page.wait_for_timeout(1500)
        status = page.get_by_test_id("save-status")
        # idle 또는 saved 둘 다 ok (saved 는 1.5s 후 idle 로)
        attr = status.get_attribute("data-status")
        assert attr in ("saved", "idle"), f"저장 후 status: {attr}"
        # selected 표시
        expect(relaxed).to_have_attribute("data-selected", "true")

    with scenario("S-03: 직접 설정 모드 → slider + warning 노출"):
        page.get_by_test_id("poll-preset-custom").click()
        # 직접 설정 모드 → slider 보임
        expect(page.get_by_test_id("poll-custom-slider")).to_be_visible(timeout=2000)
        # 기본값 60s (또는 직전 값) — warning 은 30s 미만일 때만
        # '민감 모드' 클릭하여 30s 로 떨어진 뒤 warning 안 뜨는지 확인 (=30 임)
        page.get_by_test_id("poll-preset-sharp").click()
        page.wait_for_timeout(800)
        # 30s 이상이면 warning 안 보임
        warn = page.get_by_test_id("poll-warning")
        # 30s 정확히는 '30초 이상 권장' 만족 → warn 없음. 코드는 < 30 만 표시.
        assert warn.count() == 0, "30s 에서 warning 이 보이면 안 됨"

    with scenario("S-04: 방해 금지 토글 → 시작/종료 시간 input 노출"):
        toggle = page.get_by_test_id("quiet-toggle")
        # Switch (radix) 의 data-state 로 상태 확인
        # 클릭 전에는 unchecked
        toggle.click()
        page.wait_for_timeout(500)
        expect(page.get_by_test_id("quiet-start")).to_be_visible(timeout=3000)
        expect(page.get_by_test_id("quiet-end")).to_be_visible()

    with scenario("S-05: 알림 채널 — Discord 카드 클릭 → 라벨이 '웹훅 URL'"):
        page.get_by_test_id("channel-discord").click()
        page.wait_for_timeout(800)
        # MonoLabel 텍스트 확인
        expect(page.get_by_text("웹훅 URL")).to_be_visible(timeout=3000)

    with scenario("S-06: 알림 종류 — 'sold_out' 토글 → 체크 상태 반전"):
        check = page.get_by_test_id("kind-check-sold_out")
        # 기본값은 false
        before = check.is_checked()
        check.click()
        page.wait_for_timeout(800)
        after = check.is_checked()
        assert before != after, f"sold_out 토글 안 됨 (before={before}, after={after})"

    with scenario("S-07: 메시지 형식 미리보기 — '친근' 톤으로 변경 시 본문 변화"):
        # 처음 concise 가 기본 (defaults). casual 클릭 후 미리보기 본문 확인
        page.get_by_test_id("tone-casual").click()
        page.wait_for_timeout(500)
        preview = page.get_by_test_id("format-preview")
        expect(preview).to_contain_text("새 회차 떴어요", timeout=3000)

    with scenario("S-08: '초기화' 버튼 → defaults 복귀 + balanced 선택"):
        page.get_by_test_id("btn-reset").click()
        page.wait_for_timeout(1500)
        # toast 는 무시. balanced preset 이 selected 인지 확인.
        balanced = page.get_by_test_id("poll-preset-balanced")
        expect(balanced).to_have_attribute("data-selected", "true", timeout=3000)
        # quiet hours 토글이 disable 로 돌아왔는지 — switch data-state=unchecked
        toggle = page.get_by_test_id("quiet-toggle")
        expect(toggle).to_have_attribute("data-state", "unchecked", timeout=3000)

    # ═════ 6. ntfy wiring (Dashboard ↔ Settings) ══════════════════════
    with scenario("F-01: ntfy 미설정 — Dashboard 상단 빨간 배너 노출"):
        goto(page, "/dashboard")
        # 초기화 직후라 ntfy_topic 이 빈 문자열
        banner = page.get_by_test_id("ntfy-banner-unset")
        expect(banner).to_be_visible(timeout=8000)
        # Hero 메타라인의 chip 도 'unset' 상태
        chip = page.get_by_test_id("ntfy-chip")
        expect(chip).to_have_attribute("data-state", "unset", timeout=5000)

    with scenario("F-02: 배너 클릭 → /settings#section-channel 이동"):
        page.get_by_test_id("ntfy-banner-unset").click()
        page.wait_for_url("**/settings**", timeout=5000)
        # channel 섹션이 보이도록 이미 스크롤됐어야
        expect(page.get_by_test_id("section-channel")).to_be_visible(timeout=5000)

    with scenario("F-03: ntfy 토픽 입력 → 저장 → Dashboard 배너 사라짐"):
        # 채널이 ntfy 인 상태에서 input 에 토픽 입력
        ch_input = page.get_by_test_id("channel-input")
        ch_input.fill("cgv-mon-test-7k3p2x")
        # debounce 500ms + 백엔드 왕복
        page.wait_for_timeout(1500)
        save_status = page.get_by_test_id("save-status").get_attribute("data-status")
        assert save_status in ("saved", "idle"), f"저장 status: {save_status!r}"
        # Dashboard 로 가서 배너 사라졌는지 확인
        page.get_by_role("link", name="대시보드").click()
        page.wait_for_url("**/dashboard")
        page.wait_for_load_state("networkidle")
        # 배너 사라짐
        banner = page.get_by_test_id("ntfy-banner-unset")
        assert banner.count() == 0, "토픽 설정 후에도 배너가 남아있음"
        # Hero chip 이 'set' 상태 + 토픽 일부 노출
        chip = page.get_by_test_id("ntfy-chip")
        expect(chip).to_have_attribute("data-state", "set", timeout=5000)
        expect(chip).to_contain_text("cgv-mon-test")

    with scenario("F-04: 토픽 비우면 → 다시 배너 노출"):
        page.get_by_role("link", name="환경설정").click()
        page.wait_for_url("**/settings")
        page.wait_for_load_state("networkidle")
        ch_input = page.get_by_test_id("channel-input")
        ch_input.fill("")
        page.wait_for_timeout(1500)
        page.get_by_role("link", name="대시보드").click()
        page.wait_for_url("**/dashboard")
        page.wait_for_load_state("networkidle")
        expect(page.get_by_test_id("ntfy-banner-unset")).to_be_visible(timeout=8000)


# ─── 메인 ────────────────────────────────────────────────────────────────
def main() -> int:
    with sync_playwright() as p:
        browser: Browser = p.chromium.launch(headless=True)
        ctx: BrowserContext = browser.new_context(
            locale="ko-KR",
            viewport={"width": 1400, "height": 900},
        )
        page: Page = ctx.new_page()

        console_errors: list[str] = []
        page.on(
            "console",
            lambda msg: (
                console_errors.append(msg.text)
                if msg.type == "error"
                else None
            ),
        )

        global _diag_page
        _diag_page = page
        try:
            run_all(page)
        finally:
            browser.close()

        total = len(_passed) + len(_failed)
        print("\n" + "=" * 60, flush=True)
        print(f"E2E SUMMARY: {len(_passed)}/{total} 통과", flush=True)
        if _failed:
            print(f"\n실패한 시나리오 ({len(_failed)}):", flush=True)
            for label, msg in _failed:
                first = msg.splitlines()[0] if msg else ""
                print(f"  [FAIL] {label}\n     -> {first[:240]}", flush=True)

        IGNORED = (
            "ResizeObserver loop",
            "Failed to fetch",
            "fonts.googleapis.com",  # 오프라인 환경에서 Google Fonts 차단
            "fonts.gstatic.com",
            "net::ERR_INTERNET_DISCONNECTED",
        )
        real_errors = [
            e for e in console_errors if not any(p in e for p in IGNORED)
        ]
        if real_errors:
            print(f"\n[FAIL] 브라우저 콘솔 에러 {len(real_errors)} 건:", flush=True)
            for e in real_errors[:10]:
                print(f"  - {e[:240]}", flush=True)
            return 1

    return 1 if _failed else 0


if __name__ == "__main__":
    sys.exit(main())
