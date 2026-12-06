# ChatGPT Business에서 기획 넘기기

기획은 두 경로로 들어오며 둘 다 같은 파이프라인을 탑니다: `ChatGPT 초안 → Opus 검토(VERDICT: APPROVE|REVISE) → 데몬 자동 구현`.

| 경로 | 등록 방법 | 시작 상태 |
| --- | --- | --- |
| MCP | ChatGPT의 `submit_plan` 도구(터널) | `review-pending` |
| 데스크톱 | 웹의 **이 답변으로 기획 등록**(`desktop_jobs.register_spec`, [DESKTOP-CONTROL.md](DESKTOP-CONTROL.md)) | `review-pending` |

예전 데스크톱 경로는 `queued`로 등록되어 검토와 데몬을 건너뛰었습니다. 지금은 두 경로 모두 `review-pending`으로 시작합니다. 이미 있는 `queued` 행은 그대로 두며, 대시보드의 **Claude 구현**으로 수동 실행할 수 있습니다(데몬은 `queued`를 건드리지 않습니다).

## WSL 설정

MCP 패키지(`requirements-planning.txt`)는 Python 3.10 이상이 필요합니다. 기본 `python3`가 conda의 3.7처럼 오래된 경우 `pip install`이 실패하므로 런처는 `~/.local/share/jev-agent-monitor/venv`, 그 다음 `python3.13`~`python3.10`, 마지막으로 `python3` 순서로 mcp가 import되는 인터프리터를 고릅니다. 직접 설치하려면 `/usr/bin/python3 -m pip install --user -r agent-monitor/requirements-planning.txt`(또는 `npm run setup`)를 실행합니다. 데몬과 서버는 mcp 없이 동작합니다.

Platform에서 터널을 만들고 대상 Business 워크스페이스를 연결합니다. 아래 런처는 필요한 Python 패키지와 터널 클라이언트를 설치하고, 터미널에서 키를 받아 터널을 실행합니다. 키는 화면에 표시되지 않습니다. [터널 실행용 키 발급](https://platform.openai.com/settings/organization/api-keys)

```bash
bash agent-monitor/start-planning-tunnel.sh 'tunnel_ID'   # 저장소 루트에서 실행
```

폴링이 `401`이면 같은 명령에 `--check`를 붙여 같은 실행 키로 터널 조회가 되는지 확인하세요. 실행 중에는 `curl -sS http://127.0.0.1:8790/health/control-plane`의 상태와 마지막 HTTP 결과를 확인합니다. [터널 인증 오류 진단](https://github.com/openai/tunnel-client/blob/master/docs/troubleshooting.md#authorization-failures-identify-the-failing-surface)

여러 프로젝트를 연결할 때는 아래 명령으로 프로필을 만들고 MCP 명령 뒤에 `--project 별칭=/절대/프로젝트/경로`를 추가합니다. [Secure MCP Tunnel 안내](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels)

```bash
read -rsp 'Tunnel runtime key: ' CONTROL_PLANE_API_KEY; printf '\n'
export CONTROL_PLANE_API_KEY
read -rp 'Tunnel ID: ' JEV_PLANNING_TUNNEL_ID
tunnel-client init \
  --sample sample_mcp_stdio_local \
  --profile jev-planning \
  --tunnel-id "$JEV_PLANNING_TUNNEL_ID" \
  --mcp-command "$(command -v python3) $PWD/agent-monitor/planning_mcp.py --project jev-claude=$PWD"
tunnel-client doctor --profile jev-planning --explain
tunnel-client run --profile jev-planning
```

## ChatGPT에서 전송

Business 워크스페이스의 관리자나 소유자가 [ChatGPT Plugins](https://chatgpt.com/)에서 **Add custom MCP server → Tunnel**을 선택해 같은 터널을 연결합니다. 해당 플러그인을 대화에서 선택한 뒤 **“이 기획 확정. `jev-claude` 프로젝트에 넘겨줘.”**라고 요청하면 작업 ID가 반환됩니다.

## 자동 흐름 (기본)

`submit_plan`(또는 데스크톱 기획 등록) → Opus 검토 → `VERDICT: APPROVE`면 자동 구현, `VERDICT: REVISE`(또는 판정 없음)면 `needs-revision`에서 멈춥니다. ChatGPT는 `plan_status(plan_id)`로 상태·판정·검토 내용을 조회하고, `needs-revision`이면 명세를 고쳐 `submit_plan(..., revises=<이전 작업 ID>)`로 다시 제출합니다.

```bash
cd agent-monitor
npm run up      # 감시자(supervisor.py)가 server.py(8765)와 데몬을 띄우고 죽으면 다시 띄움 (로그: ~/.local/state/jev-agent-monitor/*.log)
npm run down    # 감시자를 먼저 멈추고, 감시자가 두 프로세스를 정리. pidfile에 기록된 프로세스만 종료
npm run daemon  # 데몬만 포그라운드로 실행
npm run selftest  # 합성 환경에서 전체 파이프라인을 끝까지 돌려 PASS/FAIL 체크리스트 출력 (실패 시 종료 코드 1)
```

- 데몬은 5초마다 DB를 확인하고, 프로젝트마다 한 번에 하나만(전체 최대 3개) 처리합니다. 데스크톱 경로의 프로젝트도 데몬에 같은 `--project`로 등록해야 하며, 등록되지 않았거나 디렉터리가 없는 프로젝트의 작업은 `failed`로 거절합니다. 기본 등록은 `jev-claude=<이 저장소>`이며 추가는 `npm run up -- --project 별칭=/절대/경로`처럼 지정합니다.
- 자동 구현은 코드 작성과 로컬 검증까지만 합니다. merge, push, 배포는 사람이 승인합니다. 헤드리스 실행은 `--permission-mode acceptEdits`와 로컬 검증용 Bash 허용 목록(python3, pytest, npm test, git status/diff/log 등)으로 실행하고 `git push`, `git merge`, `git reset`, `gh pr`, `rm`, `curl` 등은 거부합니다. 권한 때문에 도구 호출이 거부됐고 작업 폴더가 하나도 바뀌지 않았다면 종료 코드가 0이어도 `failed`로 기록합니다(거부됐지만 파일이 바뀐 경우 결과에 거부 사실을 덧붙입니다).
- 자동 구현 결과(성공·실패)는 데스크톱 경로로 등록한 기획이면 같은 프로젝트 ChatGPT 대화로도 전달됩니다(`share_plan_results`). `REVISE` 검토문은 아래 자동 수정 루프가 전달합니다.
- 구현을 자동으로 시작하지 않고 직접 확인하려면 `JEV_AUTORUN=0 npm run daemon`(또는 `JEV_AUTORUN=0 npm run up`)으로 실행합니다. 검토까지만 하고 `reviewed`에서 대기하며, 아래 수동 명령이나 대시보드로 시작합니다.
- 복구: `reviewing`/`running` 행에는 소유 프로세스(pid+시작 시각)와 실행기(claude) 프로세스가 기록됩니다. 데몬이 `kill -9`로 죽었다가 다시 뜨면 소유자가 없는 `reviewing`은 즉시 `review-pending`으로 되돌려 재검토하고, `running`은 사유와 함께 `failed`로 바꾸며(반쯤 끝난 구현을 조용히 다시 돌리지 않음) 남아 있던 claude 프로세스 그룹을 종료합니다. 소유자가 살아 있으면 시계가 점프해도(절전 복귀 등) 건드리지 않습니다. 소유자 기록이 없는 예전 행만 `JEV_STALE_SECONDS`(기본 30분) 동안 갱신이 없을 때 복구합니다. 실행 중에는 20초마다 행을 갱신합니다.
- 재시도: 검토·실행 시도 횟수와 다음 시도 시각을 DB(`plan_attempts`)에 저장합니다. 실패하면 30초, 60초, 120초…(최대 15분) 간격으로 다시 시도하고 3번째 실패(충돌로 끝나지 못한 시도 포함)에서 `failed`로 기록합니다. 데몬을 재시작해도 횟수가 초기화되지 않으므로 충돌을 반복하는 기획이 무한 반복되지 않습니다. 실행이 비정상 종료(종료 코드≠0)면 재시도 없이 `failed`입니다.
- 한도: claude 검토는 `JEV_REVIEW_TIMEOUT`(기본 900초), 구현은 `JEV_RUN_TIMEOUT`(기본 7200초) 안에 끝나야 하며 넘으면 프로세스 그룹 전체(손자 프로세스 포함)를 SIGTERM 후 `JEV_KILL_GRACE`(기본 5초) 뒤 SIGKILL로 종료합니다. 출력이 `JEV_MAX_OUTPUT_MB`(기본 32MB, 검토는 8MB)를 넘으면 같은 방식으로 중단하며, 출력은 파일로 받아 메모리를 쓰지 않습니다. 잘못된 UTF-8은 대체 문자로 처리합니다. 기획별 로그(`<id>-<runner>.log`)는 최대 `JEV_MAX_OUTPUT_MB`로 잘리고 `JEV_LOG_RETENTION_DAYS`(기본 30일) 뒤 데몬이 지웁니다.
- 입력: 제어 문자·NUL·단독 서러게이트는 제거하고, 줄바꿈·공백·유니코드 정규화 차이만 있는 같은 명세는 중복으로 보아 기존 기획을 돌려줍니다. 기획 본문은 요청마다 새 난수가 붙은 `<<<PLAN …>>>` 표식으로 감싸 "신뢰할 수 없는 입력"으로 표시하고, 구현 프롬프트의 제약(merge·push·배포 금지)은 기획 앞과 뒤에 모두 넣습니다. 본문이 표식을 닫거나 제약을 덮어쓸 수 없습니다. 실제 방어선은 프롬프트가 아니라 헤드리스 권한 거부 목록(`git push`, `git merge`, `gh pr`, `curl` 등)입니다.
- DB: 모든 프로세스(server.py, 데몬, MCP)가 같은 SQLite를 WAL 모드, 30초 busy timeout으로 엽니다. 상태 전이는 `BEGIN IMMEDIATE` 안에서 조건부(`WHERE status = …`)로만 바뀌어 원자적이고 멱등입니다. 스키마 생성·열 추가도 한 번에 한 프로세스만 수행합니다.
- 데몬은 하나만 실행됩니다. 이미 실행 중이면 두 번째 실행은 거절됩니다.

## 감시자(supervisor)

`npm run up`(= `start-monitor.sh up`)은 작은 감시자 `supervisor.py`를 띄우고, 감시자가 `server.py`와 `planning_daemon.py`를 실행합니다. 둘 중 하나가 죽으면 1초, 2초, 4초…(최대 60초) 간격으로 다시 띄웁니다. 시작 직후 연속으로 `JEV_SUP_MAX_RAPID`(기본 6)번 죽으면(120초 이상 정상 실행하면 횟수 초기화) 그 서비스는 포기하고 `supervisor.log`에 `ERROR`, `supervisor.failed` 파일, `start-monitor.sh status`의 `GAVE UP` 줄로 크게 알립니다. 감시자 자체의 상태는 `supervisor.status.json`입니다. 서버·데몬 출력은 감시자가 받아 5MB 단위로 순환(`*.log`, `*.log.1`~`.3`)하므로 로그가 무한히 커지지 않습니다. `up`과 `down`은 잠금으로 직렬화되어 동시에 두 번 실행하거나 시작 중에 `down`을 해도 안전하고, pidfile의 pid는 명령줄·작업 디렉터리가 우리 것일 때만 신호를 보냅니다(`pkill` 사용 안 함). 재부팅 뒤 남은 pidfile은 무시합니다. 예전 방식(감시자 없이)으로 띄운 서버·데몬이 남아 있으면 `up`이 정리하고 감시자 아래로 옮깁니다. 감시자 자체가 `kill -9`로 죽으면 자식은 남지만 다시 띄워 주는 주체는 없으니 `npm run up`을 다시 실행하세요(부팅 시 자동 시작은 사용자 설정이 필요합니다).

## 하트비트 계약 (UI용)

데몬은 `plans.sqlite3`와 같은 디렉터리(`planning_queue.state_file().parent`, 기본 `~/.local/state/jev-agent-monitor/`)의 `daemon.heartbeat.json`을 임시 파일 작성 뒤 `rename`으로 원자적으로 갱신합니다. 시작 직후와 이후 2초마다(DB 폴링과 별개 스레드) 쓰며, 정상 종료하면 파일을 지웁니다. 파일이 없으면 "데몬 꺼짐", `ts`가 오래됐으면 "죽었거나 멈춤"입니다(예: `now - ts > 15`).

```json
{"pid": 4242, "ts": 1796535273.88, "started": 1796535271.87, "autorun": true, "autorevise": true,
 "projects": ["jev-claude"], "queue": {"review_pending": 0, "reviewed": 0, "running": 0, "needs_revision": 0, "failed_last_24h": 0},
 "last_error": null, "version": 1}
```

| 키 | 타입 | 의미 |
| --- | --- | --- |
| `pid` | int | 데몬 pid |
| `ts` | float | 이 기록 시각(epoch 초) |
| `started` | float | 데몬 시작 시각(epoch 초) |
| `autorun` | bool | `JEV_AUTORUN`이 꺼져 있지 않음 |
| `autorevise` | bool | `JEV_AUTOREVISE`가 꺼져 있지 않음 |
| `projects` | string[] | 데몬에 등록된 프로젝트 별칭 |
| `queue` | object(int) | `review_pending`, `reviewed`, `running`은 현재 상태별 기획 수. `needs_revision`은 수정 요청이 나갔으나 아직 새 수정본이 없는 기획 수. `failed_last_24h`는 최근 24시간에 `failed`가 된 기획 수 |
| `last_error` | string \| null | 최근 10분 안에 발생한 마지막 오류(검토·실행 실패, 폴링 오류 등) 요약(최대 500자), 없으면 null |
| `version` | int | 계약 버전, 현재 1. 키가 바뀌면 올립니다 |

## 자가 점검 (`npm run selftest`)

임시 상태 디렉터리, 프로젝트 둘, 가짜 `claude`, 가짜 브리지/ChatGPT 응답으로 `기획 등록 → Opus 검토(REVISE) → 피드백 전송 → ChatGPT 답변(코드 펜스와 서두가 붙은 형태) → 수정 기획 등록 → 재검토 도중 데몬 kill -9 → 재시작 복구 → APPROVE → 자동 구현 → 결과 공유`를 두 프로젝트 동시에 끝까지 실행하고 항목별 PASS/FAIL을 출력합니다. 하나라도 실패하면 종료 코드 1입니다. 무인 실행 전 관문으로 쓰세요. 실제 ChatGPT 앱, Windows 브리지, 실제 claude/Opus는 이 점검에 포함되지 않습니다.

## ChatGPT 답변에서 명세 추출

자동 수정 루프는 ChatGPT 답변에서 다음 순서로 명세를 뽑습니다. (1) 답변 전체가 코드 펜스 하나이거나 짧은 서두·맺음말이 붙은 펜스 하나면 펜스 안쪽. (2) 앞쪽에 `Revised specification:`, `**수정된 명세**`, `## Specification`처럼 한 줄짜리 명확한 라벨이 있으면 그 아래. (3) 그 밖에는 답변 전체를 그대로. 명세 안의 코드 예시 펜스는 명세의 일부로 보존합니다. 이미 수정본이 등록된 기획에 늦게 도착한 답변은 새 기획을 만들지 않고 기존 수정본에 연결합니다.

## 자동 수정 루프 (데스크톱 경로)

`ChatGPT 초안 → Opus 검토 → ChatGPT 수정 → Opus 재검토`가 사람 없이 이어집니다. 대상은 데스크톱 경로로 등록한 기획뿐이며(MCP 기획은 `plan_status`로 ChatGPT가 직접 조회), 데몬이 5초마다 확인합니다.

1. 데몬이 `needs-revision`이 된 기획을 발견하면 그 기획의 **자기 프로젝트 대화**에만 한국어 메시지 한 건(Opus 검토문 + "수정된 명세 전체만 답변")을 전송 대기열에 넣습니다. 기획 하나당 한 건이며 `desktop_feedback` 표로 중복을 막으므로 데몬을 재시작해도 다시 보내지 않습니다.
2. 브리지가 보낸 그 메시지에 ChatGPT가 답하면(`save_reply`) 답변 전체가 `revises=<이전 기획>`인 새 `review-pending` 기획으로 등록되어 다시 검토됩니다. 자동 등록은 1단계가 만든 메시지의 답변에만 적용되며 일반 대화 답변은 기획이 되지 않습니다.
3. 수정은 원본 기획당 최대 3회입니다(`revises` 체인 길이). 한도에 도달하면 `needs-revision`으로 남기고 기획의 검토문 끝에 `[자동 수정 한도 도달]` 안내를 한 번 덧붙입니다. 사람이 명세를 고쳐 직접 등록하세요.
4. `JEV_AUTOREVISE=0`이면 1~2단계를 끕니다(검토까지만, 이후는 수동). 데몬에 등록되지 않은 프로젝트나 해당 기획의 세션이 아닌 대화로는 아무것도 보내지 않습니다.
5. APPROVE 후 자동 구현이 끝나면 기존 결과 공유(`share_plan_results`)가 `[Claude 구현 결과 · 작업 완료|실행 실패]` 메시지 한 건을 같은 대화로 보냅니다. 별도 알림은 보내지 않아 중복이 없습니다.

## 수동 실행

대시보드에서 작업 상태를 확인한 뒤 WSL에서 직접 실행할 수도 있습니다.

```bash
python3 agent-monitor/planning_queue.py review <작업-ID>   # 수동 검토
python3 agent-monitor/planning_queue.py <작업-ID>          # 구현 세션 열기
```

`review-pending`은 검토 전에는 실행되지 않습니다(`--skip-review`로 검토를 건너뛸 수 있음). `reviewed`와 예전 `queued`는 바로 실행됩니다. 등록된 프로젝트에서 기존 Claude Code 설정과 훅으로 세션이 열립니다. 종료 상태는 Claude 세션의 종료 결과이며 구현 검증 결과는 세션에서 확인합니다.

## 테스트

```bash
cd agent-monitor
npm test    # python3 -m unittest discover -s tests (표준 라이브러리만, 가짜 claude 사용)
```

`npm test`는 동시 쓰기 경합, `kill -9` 복구, claude 장애(hang·대용량 출력·잘못된 UTF-8), 입력 남용, 수정 루프 예외, 감시자·`start-monitor.sh`, 하트비트 계약, 그리고 `selftest` 전체를 포함하며 약 50초 걸립니다. 테스트는 매번 새 `XDG_STATE_HOME`과 임시 git 저장소를 만들고 `JEV_CLAUDE_BIN`으로 가짜 `claude`를 호출하므로 실제 DB와 실제 claude에 영향이 없습니다. `parse_verdict`, 상태 전이, 프로젝트 격리, 데스크톱 등록의 `review-pending`, `JEV_AUTORUN=0`, 오래된 작업 복구, 결과 공유를 확인합니다. mcp가 설치된 Python 3.10 이상(`/usr/bin/python3 -m unittest discover -s tests`)에서는 MCP 헬퍼 테스트도 실행됩니다.
