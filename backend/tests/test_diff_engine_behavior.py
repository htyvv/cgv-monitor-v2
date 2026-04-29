"""diff_engine.compute_alert 가 약속하는 행동 검증.

문서화된 약속 (services/diff_engine.py 의 docstring + 본 프로젝트의 의도):

가드:
  1) prev 가 비었거나 단일 날짜뿐  → None  (부분 캡처 추정 → false alert 방지)
  2) curr_shows 가 빈 리스트       → None  (호출 측에서 미리 필터되어야 정상)

트리거:
  3) new_last > prev_last          → AlertSpec(kind="date_extension")
  4) 같은 기간 신규 회차            → AlertSpec(kind="new_show")
  5) 회차가 줄거나 같음             → None  (취소/마감은 알림 X, 로그만)

알림 메시지의 정보 약속:
  6) date_extension: title 에 새 last 날짜, body 에 신규 회차 수
  7) new_show: body 에 신규 회차 정보 (관/시간)
"""
from __future__ import annotations

from app.services.diff_engine import LastSnapshot, compute_alert
from tests.conftest import make_show


# ─── 가드 케이스 ──────────────────────────────────────────────────────────
def test_returns_none_when_prev_is_empty():
    """prev.n_dates == 0 (재시작/state 손상) → silent.
    이 가드가 깨지면 빈 baseline 으로 인한 'phantom 일자 확장' false alert."""
    prev = LastSnapshot(keys=set(), last_date="", n_dates=0, n_shows=0)
    curr = [
        make_show(date=d, time=t)
        for d in ["20260505", "20260506", "20260507"]
        for t in ["1330", "1640"]
    ]
    assert compute_alert(prev, curr) is None


def test_returns_none_when_prev_has_only_one_date():
    """prev.n_dates == 1 (직전이 부분 캡처였을 가능성) → silent.
    여러 일자 회복 시 마치 '일자 확장'처럼 보이지만 실제로는 정상 복원이므로 알림 X."""
    one_show = make_show(date="20260428")
    prev = LastSnapshot(
        keys={one_show.key()}, last_date="20260428", n_dates=1, n_shows=1
    )
    curr = [
        make_show(date=d, time=t, seq=str(i))
        for d in [
            "20260428",
            "20260429",
            "20260430",
            "20260501",
            "20260502",
            "20260503",
            "20260504",
            "20260505",
        ]
        for i, t in enumerate(["0830", "1330"])
    ]
    assert compute_alert(prev, curr) is None


def test_returns_none_when_curr_is_empty():
    """이번 캡처가 0회차 → None. 호출 측에서 partial_skip 처리되어야 한다."""
    prev = LastSnapshot(
        keys={"k"}, last_date="20260505", n_dates=8, n_shows=10
    )
    assert compute_alert(prev, []) is None


# ─── 트리거 케이스 ────────────────────────────────────────────────────────
def test_fires_date_extension_when_new_dates_appear():
    """5/5까지 보던 baseline → 5/12까지 늘어남 → 'date_extension' 알림."""
    old_dates = ["20260428", "20260429", "20260430", "20260501",
                 "20260502", "20260503", "20260504", "20260505"]
    old_shows = [make_show(date=d, time="1330", seq=str(i))
                 for i, d in enumerate(old_dates)]
    prev = LastSnapshot(
        keys={s.key() for s in old_shows},
        last_date="20260505",
        n_dates=8,
        n_shows=8,
    )
    new_dates = old_dates + ["20260506", "20260507", "20260512"]
    curr = [
        make_show(date=d, time="1330", seq=str(i))
        for i, d in enumerate(new_dates)
    ]
    spec = compute_alert(prev, curr)
    assert spec is not None
    assert spec.kind == "date_extension"
    # title 은 새 last date 를 사람이 읽을 수 있는 형식으로 포함
    assert "2026-05-12" in spec.title
    # body 는 신규 회차 수를 표현
    assert "3" in spec.body or "3회차" in spec.body


def test_fires_new_show_when_extra_shows_within_existing_dates():
    """동일한 last_date 안에 새 회차만 추가됨 → 'new_show'."""
    base = make_show(date="20260428", time="1330", seq="1")
    prev = LastSnapshot(
        keys={base.key()}, last_date="20260428", n_dates=8, n_shows=1
    )
    # 같은 날짜 추가 회차들
    curr = [
        base,
        make_show(date="20260428", time="1640", seq="2"),
        make_show(date="20260428", time="1955", seq="3"),
    ]
    spec = compute_alert(prev, curr)
    assert spec is not None
    assert spec.kind == "new_show"


def test_silent_when_only_shows_disappear():
    """회차가 사라지기만 함 → 알림 X (취소/마감으로 추정 — 로그만)."""
    s1 = make_show(date="20260428", time="1330", seq="1")
    s2 = make_show(date="20260428", time="1640", seq="2")
    prev = LastSnapshot(
        keys={s1.key(), s2.key()},
        last_date="20260428",
        n_dates=8,
        n_shows=2,
    )
    curr = [s1]  # s2 사라짐
    assert compute_alert(prev, curr) is None


def test_silent_when_no_change():
    """이번 == 직전. 알림 X."""
    shows = [
        make_show(date="20260505", time="1330", seq="1"),
        make_show(date="20260505", time="1640", seq="2"),
    ]
    prev = LastSnapshot(
        keys={s.key() for s in shows},
        last_date="20260505",
        n_dates=8,
        n_shows=2,
    )
    assert compute_alert(prev, shows) is None


# ─── 메시지 내용 약속 ─────────────────────────────────────────────────────
def test_date_extension_body_lists_new_dates_and_times():
    """date_extension 알림은 새 회차의 날짜·시간 정보를 포함해야 사용자가 행동 가능."""
    prev_show = make_show(date="20260505", time="1330", seq="1")
    prev = LastSnapshot(
        keys={prev_show.key()},
        last_date="20260505",
        n_dates=4,
        n_shows=1,
    )
    curr = [
        prev_show,
        make_show(date="20260512", time="1430", seq="10"),
        make_show(date="20260512", time="1730", seq="11"),
    ]
    spec = compute_alert(prev, curr)
    assert spec is not None and spec.kind == "date_extension"
    # 새로 추가된 날짜 표시
    assert "2026-05-12" in spec.body
    # 시간 정보 포함 (사용자가 어느 시간대인지 알 수 있어야)
    assert "14:30" in spec.body or "17:30" in spec.body


def test_new_show_body_includes_time_and_hall():
    """new_show 알림은 어느 관 어느 시간인지 보여줘야 한다."""
    s1 = make_show(date="20260428", time="1330", hall="IMAX관", seq="1")
    prev = LastSnapshot(
        keys={s1.key()}, last_date="20260428", n_dates=8, n_shows=1
    )
    curr = [s1, make_show(date="20260428", time="1955", hall="IMAX관", seq="2")]
    spec = compute_alert(prev, curr)
    assert spec is not None and spec.kind == "new_show"
    assert "19:55" in spec.body
    assert "IMAX" in spec.body


def test_priority_is_high_for_actionable_alerts():
    """date_extension 과 new_show 는 사용자가 즉시 행동해야 하는 신호 → high priority."""
    prev = LastSnapshot(
        keys={make_show(date="20260505").key()},
        last_date="20260505",
        n_dates=4,
        n_shows=1,
    )
    spec = compute_alert(
        prev,
        [make_show(date=d, time="1330", seq=str(i))
         for i, d in enumerate(["20260505", "20260506", "20260512"])],
    )
    assert spec is not None
    assert spec.priority >= 4, "actionable alert 는 priority >= 4 여야 한다"
