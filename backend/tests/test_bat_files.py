"""루트의 .bat 런처들이 사고 없이 동작 가능한지 정적 검증.

오늘 실제 사고 (Korean Windows + chcp 65001 에서 em-dash '—' 가 cmd.exe 의
토큰화를 깨뜨려 'onitor' 'otification' 'ntfy' 등 부분 단어가 명령으로 실행됨)
를 회귀 테스트.

검증:
  B-1  세 개 .bat 가 모두 존재
  B-2  ASCII-only (non-ASCII 바이트 0개)  ← 오늘 사고 회귀
  B-3  CRLF 또는 LF (혼합 금지) — cmd 가 이상하게 자르지 않게
  B-4  필수 sentinel 들 존재 (chcp 65001, pause, port cleanup loop)
  B-5  start-* 는 finally 정리 루프가 있어야 (Ctrl+C 외 종료 시 leak 방지)
  B-6  실제 `cmd /c <bat> <flag>` 를 짧게 실행해서 parse 에러 없는지
       (실제 backend/frontend 는 띄우지 않고 종료. Windows 에서만 실행)
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

# backend/tests 에서 두 단계 위 = repo root
ROOT = Path(__file__).resolve().parent.parent.parent
BAT_FILES = ["start-backend.bat", "start-frontend.bat", "stop-all.bat"]


@pytest.mark.parametrize("name", BAT_FILES)
def test_B1_bat_exists(name):
    p = ROOT / name
    assert p.exists(), f"{name} 가 repo root 에 없음 ({p})"
    assert p.stat().st_size > 0, f"{name} 가 비어있음"


@pytest.mark.parametrize("name", BAT_FILES)
def test_B2_bat_is_ascii_only(name):
    """Korean Windows + chcp 65001 조합에서 em-dash 등 multi-byte UTF-8 이
    cmd.exe 토큰화를 깨뜨림. ASCII-only 가 가장 안전.

    오늘 사고: `echo === backend exited (code %EXITCODE%) — cleaning up port 9876 ===`
    의 em-dash '—' (U+2014) 때문에 'onitor' 'otification' 'ntfy' 등이
    명령으로 파싱돼 폭주.
    """
    raw = (ROOT / name).read_bytes()
    non_ascii = [(i, b) for i, b in enumerate(raw) if b >= 0x80]
    if non_ascii:
        # 사람이 읽기 좋게 위치 + 컨텍스트
        first_off = non_ascii[0][0]
        ctx_start = max(0, first_off - 30)
        ctx = raw[ctx_start : first_off + 30].decode("utf-8", errors="replace")
        pytest.fail(
            f"{name} 에 non-ASCII 바이트 {len(non_ascii)} 개 — Korean Windows 에서 깨질 위험. "
            f"첫 위치 offset={first_off}: ...{ctx!r}..."
        )


@pytest.mark.parametrize("name", BAT_FILES)
def test_B3_bat_consistent_line_endings(name):
    raw = (ROOT / name).read_bytes()
    # CRLF 만이거나 LF 만 — 혼합이면 cmd 가 어떤 라인은 이중으로 잘라먹음
    has_crlf = b"\r\n" in raw
    lone_lf = re.search(rb"(?<!\r)\n", raw)
    if has_crlf and lone_lf:
        pytest.fail(
            f"{name} 라인 종료 혼합 (CRLF 와 LF 둘 다). 한쪽으로 통일 필요."
        )


@pytest.mark.parametrize("name", BAT_FILES)
def test_B4_required_sentinels(name):
    text = (ROOT / name).read_text(encoding="ascii")
    assert "@echo off" in text, f"{name}: '@echo off' 누락"
    assert "chcp 65001" in text, f"{name}: 'chcp 65001' 누락 (UTF-8 출력 안전)"
    assert "pause" in text, f"{name}: 'pause' 누락 (창이 즉시 닫혀 에러를 못 봄)"


@pytest.mark.parametrize("name", ["start-backend.bat", "start-frontend.bat"])
def test_B5_start_bat_has_cleanup_loop(name):
    """창 X 닫기 / 비정상 종료 시 자식 프로세스 leak 방지를 위한 정리 루프."""
    text = (ROOT / name).read_text(encoding="ascii")
    assert "taskkill" in text, f"{name}: taskkill 정리 루프 누락 (leak 위험)"
    assert "netstat" in text, f"{name}: netstat 으로 잔여 PID 찾는 코드 누락"
    # 안전장치 — port 번호 매칭
    expected_port = "9876" if "backend" in name else "5173"
    assert expected_port in text, f"{name}: 포트 {expected_port} 참조 누락"


@pytest.mark.skipif(
    sys.platform != "win32",
    reason="cmd.exe 는 Windows 전용 — non-Windows 에서는 syntax check 스킵",
)
@pytest.mark.parametrize("name", BAT_FILES)
def test_B6_bat_parses_in_cmd(name, tmp_path):
    """실제로 cmd.exe 가 .bat 를 'parse 에러 없이' 처리하는지.
    backend/frontend 를 띄우지 않기 위해 .bat 안의 핵심 명령(`python -u -m app.main`,
    `npx vite`, taskkill, netstat) 을 no-op 으로 shadow 한 후 실행한다.
    """
    src = (ROOT / name).read_bytes()

    # 부작용 (긴 실행, 포트 점유) 을 일으키는 명령들을 stub 으로 치환.
    # 'python -u -m app.main' 같은 라인은 즉시 종료하게 'rem' 처리.
    stubs = [
        b"python -u -m app.main",
        b"call npx vite",
        b"npx vite",
    ]
    text = src
    for s in stubs:
        text = text.replace(s, b"rem [stubbed-by-test] " + s)
    # taskkill / netstat 은 그대로 둬도 무해 (대상 PID 없으면 그냥 0건 처리)
    # pause 는 stdin 을 기다리므로 자동으로 EOF 받게 stdin=DEVNULL.
    # pause 라인을 'rem stubbed' 로 치환해 hanging 방지.
    text = re.sub(rb"(?im)^\s*pause\s*$", b"rem [stubbed-by-test] pause", text)

    work = tmp_path / name
    work.write_bytes(text)

    proc = subprocess.run(
        ["cmd", "/c", str(work)],
        capture_output=True,
        cwd=str(ROOT),
        timeout=30,
        # cp949 가 default 일 수 있어 errors=replace 로 디코딩만 무사히
        encoding="cp949",
        errors="replace",
        # stdin 차단 — pause 가 살아남았다면 즉시 EOF
        stdin=subprocess.DEVNULL,
    )

    # cmd.exe 가 라인을 잘못 파싱하면 stderr 에 '...은(는) 내부 또는 외부 명령'
    # 같은 메시지가 나옴. ASCII-only 만 통과.
    parse_err_signature = "내부 또는 외부 명령"
    if parse_err_signature in proc.stdout or parse_err_signature in proc.stderr:
        pytest.fail(
            f"{name} 실행 중 cmd parse 에러:\n"
            f"--- stdout ---\n{proc.stdout[:1500]}\n"
            f"--- stderr ---\n{proc.stderr[:1500]}"
        )

    # 영문 변형 (영어 윈도우 / non-Korean locale)
    parse_err_en = "is not recognized as an internal or external"
    if parse_err_en in proc.stdout or parse_err_en in proc.stderr:
        pytest.fail(
            f"{name} 실행 중 cmd parse 에러 (en):\n"
            f"--- stdout ---\n{proc.stdout[:1500]}\n"
            f"--- stderr ---\n{proc.stderr[:1500]}"
        )
