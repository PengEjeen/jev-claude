# 작업 지도: 상태 (2026-12-24, 세 조각 모두 구현)

커밋하지 않았다. 작업 전 백업: `~/jev-backups/2026-12-24-before-map`, 다듬기 전: `~/jev-backups/2026-12-24-map-v1`.

## 된 것
| 조각 | 파일 | 확인 |
|---|---|---|
| 서버: `work.task`, `work.history`(3시간), 새로 붙은 줄만 읽기 | `agent-monitor/session_work.py`, `server.py`, `tests/test_session_work.py` | 단위 168개 통과(1개 건너뜀) |
| 지도 화면(시안 A, 섬) | `agent-monitor/app.html`, `static/map*.js` 등, `tests/ui/*` | 화면 테스트 모든 구역 통과 |
| JEV 훅: Workflow 없을 때 대안, 요청 파일 절대 경로 | `jev-harness-router/src/claude-gate.ts`, `mod/hooks/register.js`, 테스트 2개 | 전체 1,615개 통과, Codex QA PASS |

카드 화면(`home.js`, `work.js`)은 지웠다. 화면 사진은 `final/`(실제 데이터: `real-data.png`).

## Codex QA에서 남은 것
세 번 제한까지 돌렸고 서버와 화면은 마지막 판정이 FAIL이다. 마지막 화면 지적은 고쳤지만 그 뒤 Codex를 다시 돌리지 않았다. 기록 읽기(`monitor-history`)는 한 번만 돌렸고 FAIL이다. 고치지 않은 것:
- 늦게 적힌 기록이 있으면 시간 막대가 몇 분 겹칠 수 있다. 미래 시각 기록이 섞이면 24칸 중 한 칸이 빠질 수 있다.
- 세션 도중 옆 폴더로 옮기면 요청 문구가 빌 수 있다.
- 기록 파일의 중간만 고쳐 쓰면 옛 기록이 남는다. (형식이 깨진 기록 때문에 세션이 빠지거나 상태 응답이 500이 되던 문제는 2026-12-24에 고쳤다. `tests/test_session_work.py`의 `test_damaged_*`, `test_extreme_*`)
- 끝난 서브에이전트의 설명이 나중에 생기면 이름이 빈 채로 남을 수 있다.
- 시간 막대 줄이 사라질 때 섬이 조금 움직인다.

## 사용자가 정할 것
- 이미 떠 있는 모니터 서버는 다시 시작해야 새 정보가 나온다.
- 훅은 새 세션이나 `/reload-plugins`부터 적용된다. 이 컴퓨터에서는 `./install.sh`를 다시 돌릴 필요가 없다.
- (끝남, 2026-12-24) `Workflow` 허용과 Codex QA 끄기(`JEV_CODEX_DISABLED=1`)를 `~/.claude/settings.json`과 `install.sh`에 넣었다. Codex QA는 사용자가 다시 켜라고 할 때까지 돌리지 않는다.
- 주소만 열면 마지막 프로젝트가 아니라 지도가 열린다.
- 실제 ChatGPT 연결(다리, 배)은 시험 데이터로만 확인했다.

## 확인 방법
- 단위: `cd agent-monitor && python3 -m unittest discover -s tests` (파일별로는 `-p <파일>`을 붙인다)
- 화면: `work/map-mockups/ui-test-parts.sh` (나눠서 약 2분 30초. 환경 변수는 `agent-monitor/tests/ui/README.md`. `^control` 구역은 다른 구역과 동시에 돌리면 안 된다)
