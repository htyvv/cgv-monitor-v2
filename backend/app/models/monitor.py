"""모니터 정의 + 폴링 결과(crawl_runs) + 알림 이력(alerts)."""
from __future__ import annotations
from datetime import datetime
from typing import Optional

from sqlmodel import Field, SQLModel


class Monitor(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str                                            # 사용자 친화 이름
    site_no: str = Field(foreign_key="site.site_no")
    mov_no: str = Field(foreign_key="movie.mov_no")
    category_code: Optional[str] = Field(default=None, foreign_key="category.code")
    active: bool = True
    poll_interval_sec: int = 60
    notification_channel: Optional[str] = None          # 'ntfy:topic' (None=전역기본)
    # 부분 캡처 가드 임계값 (B5):
    #   직전 정상 폴링 일자 수가 partial_min_dates_to_check 이상일 때만 가드 발동.
    #   이번 캡처 일자수가 (직전 / partial_skip_divisor) 미만이면 부분 캡처로 간주.
    # 기본 (3, 2): 직전 ≥3일치이고 이번이 그 절반 미만이면 skip — 일반 영화에 적합.
    # IMAX 같은 특별관 (평균 일자가 적음)은 (5, 3) 처럼 완화 가능.
    partial_min_dates_to_check: int = 3
    partial_skip_divisor: int = 2
    created_at: datetime = Field(default_factory=datetime.now)
    updated_at: datetime = Field(default_factory=datetime.now)


class MonitorRun(SQLModel, table=True):
    """단일 폴링 사이클 결과 — 최근 N건만 보존."""
    id: Optional[int] = Field(default=None, primary_key=True)
    monitor_id: int = Field(foreign_key="monitor.id", index=True)
    ts: datetime = Field(default_factory=datetime.now, index=True)
    cycle_dur_sec: float = 0.0
    status: str = "success"                              # success | fail | partial_skip
    shows_count: int = 0
    date_range_start: Optional[str] = None               # 'YYYYMMDD'
    date_range_end: Optional[str] = None
    error_message: Optional[str] = None
    # 회차별 잔여석 스냅샷 (잔여석 추세 그래프 + 대시보드 진행바용)
    # JSON list of {date, time, hall, prod_name, free, total}
    shows_json: Optional[str] = None


class MonitorBaseline(SQLModel, table=True):
    """모니터별 직전 정상 폴링의 회차 키 집합 — 재시작에도 유지되는 diff baseline.

    monitor_id 1개당 행 1개. 폴링이 성공할 때마다 덮어씀.
    `_LAST_SNAPSHOTS` 메모리 캐시의 영속화 백업.
    """

    monitor_id: int = Field(foreign_key="monitor.id", primary_key=True)
    last_date: str = ""                                  # 'YYYYMMDD'
    n_dates: int = 0
    n_shows: int = 0
    keys_json: str = "[]"                                # JSON array of show keys
    updated_at: datetime = Field(default_factory=datetime.now)


class Alert(SQLModel, table=True):
    """발사된 알림."""
    id: Optional[int] = Field(default=None, primary_key=True)
    monitor_id: int = Field(foreign_key="monitor.id", index=True)
    ts: datetime = Field(default_factory=datetime.now, index=True)
    kind: str                                            # date_extension | new_show | startup | heartbeat_ok | heartbeat_warn
    title: str
    body: str
    channel: Optional[str] = None
    sent: bool = False
