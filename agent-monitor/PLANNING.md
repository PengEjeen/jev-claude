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

대시보드에서 `기획 접수`를 확인한 뒤 WSL에서 실행합니다.

```bash
python3 agent-monitor/planning_queue.py <작업-ID>
```

등록된 프로젝트에서 기존 Claude Code 설정과 훅으로 세션이 열립니다. 종료 상태는 Claude 세션의 종료 결과이며 구현 검증 결과는 세션에서 확인합니다.
