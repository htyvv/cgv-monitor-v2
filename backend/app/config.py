"""환경 변수 / 기본값."""
from __future__ import annotations
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # 서버
    host: str = "127.0.0.1"
    port: int = 9876
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]

    # DB
    db_path: Path = Path("data") / "cgv_monitor.db"

    # 크롤러
    headless: bool = True

    # 스케줄
    catalog_refresh_cron: str = "0 4 * * *"     # 매일 04:00
    monitor_poll_interval_sec: int = 60          # 1분 주기 (벽시계)
    monitor_poll_jitter_sec: int = 10
    error_backoff_sec: int = 300

    # Heartbeat
    heartbeat_interval_sec: int = 3600
    fail_rate_threshold: float = 0.5
    recent_success_window_sec: int = 600

    # Retention
    retention_runs_per_monitor: int = 100

    # 알림 채널 (전역, 단일)
    ntfy_topic: str = ""
    ntfy_server: str = "https://ntfy.sh"
    ntfy_priority: int = 4


settings = Settings()
