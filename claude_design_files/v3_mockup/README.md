# Handoff: CGV Monitor v2 — UI Redesign

## Overview
기존 CGV Monitor v2 프론트엔드를 새 디자인 시스템과 IA로 재설계한 패키지.
대시보드 / 알람 만들기 / 알림 이력 / **환경설정(신규)** 4개 페이지를 포함합니다.

## About the Design Files
이 폴더의 `Dashboard Redesign.html` 은 **디자인 레퍼런스(HTML 프로토타입)** 입니다.
- 프로덕션에 그대로 import 할 코드가 아니라, 의도된 시각/동작을 보여주는 참고 자료.
- 실제 구현은 기존 `frontend/`(Vite + React + TS + shadcn/ui + Tailwind v4) 위에 그대로
  올려야 합니다. 컴포넌트 구조, 라이브러리, 라우팅은 기존 코드베이스 패턴 유지.

## Fidelity
**Hi-fi.** 색상 / 타이포 / 간격 / 인터랙션 모두 최종안 기준입니다.
픽셀 단위까지 그대로 재현하되, **기존 shadcn/ui 컴포넌트(Card, Button, Badge, Input,
Tabs)에 매핑** 하면 됩니다 — 인라인 스타일을 그대로 옮기지 마세요.

## Naming changes (한국어)
| 이전 | 신규 |
|---|---|
| 폴링 / poll | **확인** (e.g. "지금 확인", "확인 주기") |
| 하트비트 / heartbeat | **최근 작동 기록** |
| ARMED / PAUSED | **감시 중 / 일시정지** |
| 모니터 설정 | **알람 만들기** |
| (없음) | **환경설정** (신규 페이지) |

라우트도 함께 변경: `/monitor/edit` → `/alarm/new`, `+ /settings`.

## Screens

### 1) Dashboard (`/dashboard`)
- **Status Hero (1열)**: pulse-dot + "감시 중" / "일시정지" 상태, 영화 제목(38px serif),
  극장명·관 종류 배지·추적 회차 메타 한 줄. 우측 상단에 [지금 확인] [일시정지/감시 시작] 버튼.
  하단 4분할 통계 grid: 다음 확인까지 / 마지막 가능일 / 최근 30회 성공률 / 마지막 알림.
- **최근 작동 기록 (선택)**: 30칸 도트 그리드, 좌→우 시간순, opacity 0.35→1.0.
  색: success=ok, partial_skip=warn, fail=danger.
- **회차별 잔여석**: 날짜 그룹 → 회차 카드 (시간/잔여석/총석/막대), 잔여 < 20%면 danger,
  < 50%면 warn, 그 외 ok.
- **최근 알림 (top 3)** + **시스템 패널**: 우측 1.0fr에 stack.

### 2) 알람 만들기 (`/alarm/new`)
4단계 위저드. 상단에 카드형 step indicator (각 스텝: 번호 박스 + 라벨 + desc).
- Step 1 — 극장 선택: 검색 input + 지역 그룹별 SelectCard (3열).
- Step 2 — 영화 선택: 검색 input + SelectCard (2열). subtitle: 영문명·러닝타임.
- Step 3 — 관 종류: SelectCard (3열). "전체 관" + 카테고리들.
- Step 4 — 확인 및 저장: 요약 grid + 알람 이름 input + "미리 확인" 액션 (1.5초 후
  매칭 결과 카드 표출).

### 3) 알림 이력 (`/alerts`)
탭 2개: **발사된 알림** / **카탈로그 변경**.
- 알림 행: `시각(절대+ago) | 종류 chip | 제목+본문 | 전송 상태`
- 변경 행: `시각 | 엔티티 타입 | 변경 chip | 이름(rename은 strikethrough+화살표)`
- 종류 chip의 배경/테두리는 `color-mix(in oklch, <tone> 15%/30%, transparent)` 사용.

### 4) 환경설정 (`/settings`) — **신규**
좌측 sticky side rail (180px) + 우측 본문. 7개 섹션:
1. **CGV 확인 주기** — 4개 프리셋 카드 (여유 300s / 균형 60s / 민감 30s / 직접 설정),
   직접 설정시 15~600s 슬라이더. 30초 미만 사용시 경고 배너.
2. **방해 금지 시간** — Toggle + 시작/종료 time picker.
3. **알림 채널** — ntfy / Discord / Slack 카드 + URL/토픽 input + [테스트 전송].
4. **알림 종류** — 5종 체크박스 행 (new_show, date_extension, sold_out, heartbeat_ok,
   partial_warn). 처음 둘은 "핵심" 배지.
5. **메시지 형식** — 톤 3종(간결/상세/친근) + 이모지 토글 + **라이브 미리보기 카드**.
6. **데이터 보관** — 모니터당 보관 건수 슬라이더(20~500) + CSV 내보내기 / 모두 삭제.
7. **외형** — 어두움/밝음/시스템 자동.

하단 sticky 저장 바: [초기화] [저장] + "변경 사항이 자동으로 저장됩니다" 텍스트.

## Design Tokens

### Colors (oklch)
```
--bg:           oklch(0.16 0.012 260)
--bg-2:         oklch(0.20 0.014 260)
--panel:        oklch(0.215 0.014 260)
--panel-2:      oklch(0.245 0.014 260)
--border:       oklch(1 0 0 / 0.08)
--border-strong:oklch(1 0 0 / 0.16)
--text:         oklch(0.96 0.005 260)
--text-2:       oklch(0.72 0.01 260)
--text-3:       oklch(0.55 0.012 260)
--accent:       oklch(0.66 0.22 25)   /* CGV 레드 */
--ok:           oklch(0.78 0.16 165)
--warn:         oklch(0.78 0.16 75)
--danger:       oklch(0.66 0.22 25)
```
**기존 `frontend/src/index.css` 의 `.dark` 블록을 위 값으로 교체.**

### Typography
- Sans: **Inter** 400/500/600/700 — 본문, UI
- Serif: **Instrument Serif** — 페이지 타이틀, 워드마크 (`cgv monitor`)
- Mono: **JetBrains Mono** — 시간, 숫자, kicker(uppercase + tracking 0.12~0.16em)

기존 `Bebas Neue` 는 제거 권장 (시네마풍이 데이터 UI와 충돌).

### Radii / Spacing
- card: 14px / card-flat: 14px / button: 8px / chip: 99px
- card padding: 24~28px / page padding: 28px
- vertical gap (sections): 20~24px

### Patterns
- Pulse dot: 1.8s ease-out, box-shadow 0→12px expand
- Stripe bg (hero): `repeating-linear-gradient(135deg, oklch(1 0 0 / 0.025) 0 1px, transparent 1px 8px)`
- 페이지 배경: 두 개의 큰 radial-gradient (accent 6%, ok 3%) — fixed, z-index -1

## Interactions
- 모니터 toggle: `api.startMonitor` / `api.stopMonitor` 후 refresh
- 지금 확인: `api.pollNow` → 17초 setTimeout 으로 결과 갱신 (기존 로직 유지)
- 5초 폴링 인터벌은 그대로
- 환경설정 변경: debounce 500ms 후 백엔드 PUT (신규 엔드포인트 필요)
- 알림 종류 토글 / 채널 변경은 `/api/settings` 한 군데로 묶기 권장

## Implementation Notes
- 라우터 추가: `/settings` 라우트 + nav item.
- 헤더 nav 4개로 확장. 기존 Film 아이콘 + Bebas는 dot+Instrument Serif "cgv monitor"로 교체.
- shadcn 컴포넌트 매핑:
  - StatusHero → `Card` + 커스텀 grid
  - SelectCard → `Button asChild` 또는 `<button>` + cn() variants
  - SettingHead → 새 컴포넌트로 추출
  - Toggle → shadcn `Switch`
  - 환경설정 슬라이더 → shadcn `Slider`
- 신규 백엔드 엔드포인트: `GET/PUT /api/settings`, 환경설정 7개 섹션 통합 schema.
- 알림 종류 필터링은 기존 `app/services/alerts/` 에 kind 별 enable flag 추가.

## Files in this bundle
- `Dashboard Redesign.html` — 4개 페이지 통합 프로토타입 (탭/내비로 전환)
- `recommendations.md` — 디자인 의사결정과 개선 근거

## Open Questions for the Developer
- 백엔드 settings 영속화: SQLite 단일 행 + JSON column? 혹은 key-value table?
- ntfy 외 채널(Discord/Slack)은 본 PR scope인지 후속인지?
- 다국어(i18n) 분리 여부 — 현재는 한국어 하드코딩.
