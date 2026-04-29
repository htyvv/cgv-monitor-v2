"""E2E 테스트용 backend launcher — mock 크롤러 + 격리된 DB.

  python e2e/run_backend.py
  (또는 with_server.py 가 호출)
"""
from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"


def _ensure_port_free(port: int) -> None:
    """이전 실행의 stale backend 가 port 를 점유 중이면 kill (Windows)."""
    for attempt in range(2):
        s = socket.socket()
        try:
            s.bind(("127.0.0.1", port))
            s.close()
            return
        except OSError:
            s.close()
        try:
            out = subprocess.run(
                ["netstat", "-ano"],
                capture_output=True,
                text=True,
                encoding="cp949",
                errors="replace",
            ).stdout
        except Exception:
            out = ""
        for line in out.splitlines():
            if f":{port} " in line and "LISTENING" in line.upper():
                pid = line.split()[-1]
                print(f"[e2e] killing stale process PID={pid} on port {port}",
                      flush=True)
                try:
                    subprocess.run(
                        ["taskkill", "/PID", pid, "/F"],
                        capture_output=True,
                    )
                except Exception as e:
                    print(f"[e2e] taskkill failed: {e}", flush=True)
        time.sleep(1)


_ensure_port_free(9876)

# 환경 설정 (app.config 가 import 되기 전에 set)
os.environ["CGV_CRAWLER_MOCK"] = "1"
e2e_db = ROOT / "backend" / "data" / "cgv_e2e.db"
os.environ["DB_PATH"] = str(e2e_db)
# E2E 동안 자동 폴링/sync 가 시나리오 timing 에 끼어들지 않게 충분히 길게
os.environ["MONITOR_POLL_INTERVAL_SEC"] = "3600"
os.environ["HEARTBEAT_INTERVAL_SEC"] = "3600"

# fresh DB 마다 시작
if e2e_db.exists():
    e2e_db.unlink()
print(f"[e2e] using mock crawler + fresh DB at {e2e_db}", flush=True)

# backend 패키지 import 가능하게
sys.path.insert(0, str(BACKEND))

from app.main import main  # noqa: E402

if __name__ == "__main__":
    main()
