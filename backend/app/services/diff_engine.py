"""직전 폴링 결과 vs 이번 결과 diff → 알림 결정.

직전 결과는 가장 최근의 success MonitorRun + 그 시점에 사용한 회차 키 집합.
회차 키 집합은 retention을 줄이기 위해 별도 테이블이 아닌 MonitorRun.error_message에
'date_range_start..end + count'만 보존하고 실제 keys는 메모리(또는 마지막 1건의 별도 캐시)로
관리한다. 단순화를 위해 이번 v2는 last successful run의 (count, last_date, dates_set)을
DB의 별도 마지막-스냅샷 테이블에 두지 않고 in-memory 상태로 관리.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Iterable

from ..crawlers.schedule import Showtime

log = logging.getLogger(__name__)


@dataclass
class LastSnapshot:
    """모니터별 마지막 정상 폴링 스냅샷 (메모리 캐시)."""
    keys: set[str] = field(default_factory=set)
    last_date: str = ""
    n_dates: int = 0
    n_shows: int = 0


@dataclass
class AlertSpec:
    kind: str            # 'date_extension' | 'new_show'
    title: str
    body: str
    priority: int = 4
    tags: list[str] = field(default_factory=lambda: ["clapper"])


def compute_alert(prev: LastSnapshot, curr_shows: list[Showtime]) -> AlertSpec | None:
    """diff 결정.

    가드:
      - prev가 비어있거나 단일 날짜뿐 → 알림 억제 (부분 캡처 의심)
      - 이번 결과가 0개 → 호출 측에서 미리 처리되어 호출되지 않아야 함
      - 이번 결과의 일자 수가 prev의 절반 미만 → 호출 측에서 partial_skip 처리

    트리거:
      - new_last > prev_last → 'date_extension'
      - 같은 기간 신규 회차 → 'new_show'
      - 회차 사라짐만 → 무알림
    """
    if not curr_shows:
        return None

    prev_dates_count = prev.n_dates
    if prev_dates_count <= 1:
        log.info("prev 단일/빈 날짜 — diff 알림 억제, baseline 재설정")
        return None

    curr_keys = {s.key() for s in curr_shows}
    new_last = max((s.date for s in curr_shows), default="")
    added = [s for s in curr_shows if s.key() not in prev.keys]

    if new_last and new_last > (prev.last_date or ""):
        added_dates = sorted({s.date for s in added if s.date > (prev.last_date or "")})
        lines = []
        for d in added_dates[:7]:
            day_shows = [s for s in added if s.date == d]
            times = ", ".join(f"{s.time[:2]}:{s.time[2:]}" for s in day_shows[:6])
            lines.append(f"  • {d[:4]}-{d[4:6]}-{d[6:]}: {len(day_shows)}회차 {times}")
        new_last_pretty = f"{new_last[:4]}-{new_last[4:6]}-{new_last[6:]}"
        prev_last_pretty = (
            f"{prev.last_date[:4]}-{prev.last_date[4:6]}-{prev.last_date[6:]}"
            if prev.last_date else "(미상)"
        )
        return AlertSpec(
            kind="date_extension",
            title=f"🎬 예매 오픈! ({new_last_pretty}까지)",
            body=(
                f"📅 예매 가능 일자 확장: ~{prev_last_pretty} → ~{new_last_pretty}\n"
                f"신규 {len(added)}회차:\n" + "\n".join(lines)
            ),
            priority=4,
            tags=["clapper"],
        )

    if added:
        lines = []
        for s in added[:8]:
            t = f"{s.time[:2]}:{s.time[2:]}" if len(s.time) >= 4 else s.time
            d = f"{s.date[:4]}-{s.date[4:6]}-{s.date[6:]}"
            lines.append(f"  • {d} {t}  [{s.hall}]")
        return AlertSpec(
            kind="new_show",
            title=f"🎟 신규 {len(added)}회차",
            body=f"같은 기간 내 신규 회차 추가:\n" + "\n".join(lines),
            priority=4,
        )

    return None
