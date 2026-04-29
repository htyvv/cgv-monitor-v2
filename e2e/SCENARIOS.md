# E2E 시나리오 카탈로그 (v3)

각 시나리오는 사용자가 실제로 보고 행동하는 흐름을 검증한다.
구현된 함수가 아니라 화면 결과 (DOM, 텍스트, 데이터 속성) 만 본다.

backend 는 `e2e/run_backend.py` 가 mock 크롤러 + 임시 DB 로 띄운다.

## 네비게이션 (N)

| ID   | 시나리오 |
|------|----------|
| N-01 | 루트 `/` → `/dashboard` 자동 리다이렉트 |
| N-02 | 헤더에 워드마크 `cgv monitor` + backend 인디케이터 (ok) |
| N-03 | 4개 nav (대시보드 / 알람 만들기 / 알림 이력 / 환경설정) 클릭 시 각 페이지로 이동 |
| N-04 | 구버전 URL `/monitor/edit` → `/alarm/new` 리다이렉트 |

## Dashboard (D)

| ID   | 시나리오 |
|------|----------|
| D-01 | 알람 0개 → empty card "아직 알람이 없어요" |
| D-02 | 알람 생성 직후 → Hero 가 `data-armed=true` + "감시 중" 텍스트 |
| D-03 | "지금 확인" 클릭 → 라벨이 "확인 중..." + disabled |
| D-04 | 17초 후 결과 반영 — heartbeat strip + showtimes timeline 노출 |
| D-05 | "일시정지" 클릭 → `data-armed=false` + "지금 확인" disabled |
| D-06 | 일시정지 상태에서 "감시 시작" → 다시 감시 중 + "지금 확인" enabled |

## Wizard (W) — 알람 만들기

| ID   | 시나리오 |
|------|----------|
| W-01 | `/alarm/new` 진입 → step 1 활성 |
| W-02 | step indicator 클릭으로 step 임의 이동 |
| W-03 | 사이트 미선택 → "다음" disabled |
| W-04 | 검색 "용산" → 카드 필터링 |
| W-05 | 사이트 카드 클릭 → "다음" enable + 2단계 이동 |
| W-06 | 영화 선택 → 3단계 이동 |
| W-07 | "전체 관" 선택 → 4단계 + 자동 알람 이름 생성 |
| W-08 | "미리 확인" → ValidationResult 카드 (data-ok=true) |
| W-09 | "알람 저장하기" → /dashboard + Hero 에 영화 노출 |

## AlertHistory (A)

| ID   | 시나리오 |
|------|----------|
| A-01 | 알람 0개 → 알림 이력 alerts 탭 안내 문구 |
| A-02 | 카탈로그 변경 탭 → 'added' 칩 1개 이상 (mock sync 결과) |

## Settings (S) — 신규

| ID   | 시나리오 |
|------|----------|
| S-01 | `/settings` 진입 → 7개 섹션 모두 렌더 |
| S-02 | 확인 주기 "여유 모드" 클릭 → 자동 저장 + selected 표시 |
| S-03 | "직접 설정" 클릭 → slider 노출 / 30s 에서 warning 없음 |
| S-04 | 방해 금지 토글 ON → 시작/종료 input 노출 |
| S-05 | 알림 채널 Discord 클릭 → 라벨이 "웹훅 URL"로 변경 |
| S-06 | 알림 종류 sold_out 체크박스 토글 → 상태 반전 |
| S-07 | 메시지 톤 "친근" 클릭 → 미리보기 본문이 친근체로 변경 |
| S-08 | "초기화" 버튼 → defaults 복귀 (balanced + quiet OFF) |
