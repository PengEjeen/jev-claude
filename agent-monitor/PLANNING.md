# ChatGPT Business에서 기획 넘기기

ChatGPT의 `submit_plan` 도구는 확정된 명세를 로컬 대기열에 등록합니다. 대시보드에서 작업 ID와 상태를 볼 수 있고, 그 ID로 Claude Code를 시작하면 기획과 실행이 한 그래프에 이어집니다.

## WSL 설정

Platform에서 터널을 만들고 대상 Business 워크스페이스를 연결합니다. 아래 런처는 필요한 Python 패키지와 터널 클라이언트를 설치하고, 터미널에서 키를 받아 터널을 실행합니다. 키는 화면에 표시되지 않습니다. [터널 실행용 키 발급](https://platform.openai.com/settings/organization/api-keys)

```bash
bash agent-monitor/start-planning-tunnel.sh 'tunnel_ID'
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

`submit_plan` → Opus 검토 → `VERDICT: APPROVE`면 자동 구현, `VERDICT: REVISE`(또는 판정 없음)면 `needs-revision`에서 멈춥니다. ChatGPT는 `plan_status(plan_id)`로 상태·판정·검토 내용을 조회하고, `needs-revision`이면 명세를 고쳐 `submit_plan(..., revises=<이전 작업 ID>)`로 다시 제출합니다.

```bash
cd agent-monitor
npm run up      # server.py(8765)와 데몬을 함께 백그라운드로 시작 (로그: ~/.local/state/jev-agent-monitor/*.log)
npm run down    # pidfile에 기록된 두 프로세스만 종료
npm run daemon  # 데몬만 포그라운드로 실행
```

- 데몬은 5초마다 DB를 확인하고, 프로젝트마다 한 번에 하나만(전체 최대 3개) 처리합니다. 등록되지 않았거나 디렉터리가 없는 프로젝트의 작업은 `failed`로 거절합니다. 기본 등록은 `jev-claude=<이 저장소>`이며 추가는 `npm run up -- --project 별칭=/절대/경로`처럼 지정합니다.
- 자동 구현은 코드 작성과 로컬 검증까지만 합니다. merge, push, 배포는 사람이 승인합니다.
- 구현을 자동으로 시작하지 않고 직접 확인하려면 `JEV_AUTORUN=0 npm run daemon`(또는 `JEV_AUTORUN=0 npm run up`)으로 실행합니다. 검토까지만 하고 `reviewed`에서 대기하며, 아래 수동 명령이나 대시보드로 시작합니다.
- 30분 넘게 `reviewing`이면 `review-pending`으로 되돌리고, `running`이면 사유와 함께 `failed`로 바꿉니다(`JEV_STALE_SECONDS`로 조정).
- 데몬은 하나만 실행됩니다. 이미 실행 중이면 두 번째 실행은 거절됩니다.

## 수동 실행

대시보드에서 작업 상태를 확인한 뒤 WSL에서 직접 실행할 수도 있습니다.

```bash
python3 agent-monitor/planning_queue.py review <작업-ID>   # 수동 검토
python3 agent-monitor/planning_queue.py <작업-ID>          # 구현 세션 열기
```

등록된 프로젝트에서 기존 Claude Code 설정과 훅으로 세션이 열립니다. 종료 상태는 Claude 세션의 종료 결과이며 구현 검증 결과는 세션에서 확인합니다.
