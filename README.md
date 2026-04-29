# CGV Monitor v2

CGV 임의의 극장 × 영화 × 특별관 카테고리(IMAX/4DX/...) 조합으로
예매 오픈 알림을 받는 로컬 웹앱.

```
cgv-monitor-v2/
├── backend/        FastAPI + SQLite + Playwright 크롤러
│   ├── app/
│   │   ├── crawlers/   CGV API 크롤러 (catalog/schedule)
│   │   ├── models/     SQLModel 엔티티
│   │   ├── services/   카탈로그 동기화 / 모니터 엔진 / diff / 알림
│   │   ├── api/        REST 엔드포인트
│   │   └── tasks/      APScheduler 작업
│   └── tests/
├── frontend/       Vite + React + TypeScript
├── data/           SQLite DB (cgv_monitor.db)
└── logs/
```

## 빠른 시작

### 0) 한 번만 (의존성)
```powershell
cd backend
python -m pip install -r requirements.txt
python -m playwright install chromium chromium-headless-shell

cd ..\frontend
npm install
```

### 1) 부트스트랩 — 카탈로그 sync + 기본 모니터(헤일메리/용산/IMAX) 생성
```powershell
cd backend
python -m app.bootstrap poll-once
```
한 번만 돌리면 `data/cgv_monitor.db` 가 만들어지고 모니터 #1이 등록됨. 이후 sync는 매일 자동.

### 2) 평소 사용
- `start-backend.bat` — FastAPI on http://127.0.0.1:9876
- `start-frontend.bat` — Vite on http://127.0.0.1:5173
- 브라우저로 http://127.0.0.1:5173 접속
- `stop-all.bat` — 둘 다 종료

### ntfy 알림 받기
1. 폰에 ntfy 앱 설치
2. 앱에서 충분히 긴 unique topic 구독 (예: `cgv-mon-7k3p2x`)
3. `start-backend.bat` 안의 `set NTFY_TOPIC=` 에 같은 topic 입력
4. 백엔드 재시작

## 설계 메모

- **단위**: 극장(siteNo) × 영화(movNo) × 특별관 카테고리(attrCd 또는 키워드)
  구체적 관 인덱스(예: IMAX-1 vs IMAX-2)는 다루지 않음.
- **카탈로그**: 매일 자동 갱신 + 변경 추적(추가/제거/이름변경 이벤트 기록).
- **상태 retention**: 모니터별 크롤 결과 최근 100건만 보존.
- **알림 채널**: ntfy.sh (전역 설정 1개).
