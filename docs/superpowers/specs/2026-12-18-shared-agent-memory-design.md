# 에이전트 공용 메모리 설계

**상태:** 초안 v2 (2026-12-18). jev-architect 검토를 반영했다. 구현 전이다.
**v1 목표:** (1) 실행 중인 에이전트끼리의 공유, (2) 턴마다 한 번 내리는 수정 금지 판정. 그 밖의 것은 §9 "뒤로 미룸"으로 보낸다.

## 1. 문제

병렬 실행이 기본이 됐지만 에이전트들은 실행 중에 아무것도 공유하지 못한다.

- **훅:** 매번 새 `tsx` 프로세스로 뜬다. Agent 호출 한 번마다 대화 기록(최대 64MB)과 events.jsonl(최대 16MB)을 여러 번 스캔하고 분류기를 다시 부른다. N개를 병렬로 띄우면 같은 사용자 메시지에 대해 이 일을 N번 한다.
- **판정:** 같은 턴의 형제 에이전트끼리 수정 금지 판정이 갈릴 수 있다.
  - 에이전트마다 분류기를 따로 부르고, 경로마다 규칙이 다르다(`model:`을 지정하면 정규식, 아니면 분류기).
  - Explore는 읽기 전용인데도 수정 금지 때문에 막힌다(2026-12-18 실제로 발생).
- **에이전트:** 정보가 오가는 시점이 SubagentStart(보고서 목록) 하나뿐이다. 같은 배치의 에이전트끼리는 서로를 못 보고, 같은 탐색을 반복하고, 같은 버그를 따로 고친다.
- **범위:** 보고서 공유는 jev-* 에이전트만 된다(`install.sh:98` matcher, `bin/claude-handoff.ts:26`). Explore와 Plan은 CLAUDE.md와 rules도 받지 않는다.

## 2. 확인된 사실 (2026-12-18)

| 사실 | 근거 |
|---|---|
| matcher 없는 SubagentStart 훅은 Explore와 general-purpose에서도 실행되고, `additionalContext`가 그 에이전트에게 보인다 | 실험(headless, 임시 `--settings`). 문서 hooks.md |
| 서브 에이전트가 도구를 쓴 뒤 PostToolUse 훅이 넣은 `additionalContext`는 그 서브 에이전트에게 보인다 | 실험 |
| PreToolUse 훅으로 서브 에이전트의 SendMessage를 `tool_input.to`에 따라 거부할 수 있고, 거부 사유는 에이전트에게 오류로 보인다. 입력 필드: `to`, `message`, `summary`, `recipient`, `recipient_kind` | 실험 |
| 서브 에이전트가 `main`에게 보낸 SendMessage는 main의 다음 턴에 전달된다(큐). 보낸 쪽은 기다리지 않는다 | 실험 |
| SubagentStart는 이어서 실행(resume)할 때도 다시 실행된다. 같은 내용이 컨텍스트에 이미 있으면 다시 넣지 않는다 | 문서 |
| `additionalContext`는 최대 1만 자다. 사실 서술로 써야 주입 방어에 걸리지 않는다 | 문서 |
| Explore, Plan, web-fetch는 CLAUDE.md와 rules를 읽지 않는다. web-fetch는 managed 설정의 훅만 실행한다 | 문서, 실험 |
| 서브 에이전트끼리의 SendMessage에는 순환 감지가 없다 | 문서 |
| 훅 프로세스 시작 시간(이 기계, WSL): `sh→node .mjs` p95 15ms, `sh→tsx` p95 120ms | 측정 40회 / 15회 |

**확인 안 된 것**
- 큐에 들어간 SendMessage가 전달될 때 UserPromptSubmit이 실행되는지
- 포크 에이전트가 SubagentStart를 실행하는지

## 3. 원칙

1. **질문과 답은 lead를 거친다.** 서브 에이전트끼리 직접 대화하지 않는다. 데드락이 구조적으로 불가능하다.
2. **아무도 기다리지 않는다.** 질문하면 가정을 적고 계속 일한다. 답은 다음 도구 호출 때 도착한다.
3. **쓰기는 좁게, 읽기는 넓게.** 공용 기록에 쓰는 것은 훅과 lead CLI뿐이다.
4. **공용 기록은 데이터다.** 사실 서술로 넣고, 작성자를 붙인다.
5. **증분만 준다.** 시작할 때는 요약을, 도중에는 마지막으로 본 뒤 새로 생긴 것만 준다.
6. **판정은 턴에 한 번.**

## 4. P1 — 턴 상태와 판정 통일

### 턴 파일
- 위치: `jev-router/turn/<sessionId>.json`. `sessionId`가 `SAFE` 패턴을 통과할 때만 쓴다. `"unknown"`으로 쓰지 않는다(`claude-fork.ts:42`의 대체값).
- 쓰는 쪽: 프롬프트 훅(`bin/claude-hook.ts`). **`userText(prompt)`가 비어 있지 않을 때만** 쓴다. 하네스가 넣은 텍스트(에이전트 메시지, 작업 알림, 큐에서 온 QUESTION)가 사용자의 판정을 덮어쓰지 못하게 하기 위해서다. 슬래시 명령 경로에서도 쓴다.
- 내용: `{banKey, prohibited, readOnly, transcriptSizeAtSubmit, writtenAt}`
- 읽는 쪽: fork 훅.
  - 대화 기록에서 최신 사용자 메시지를 찾고 `banKey`가 맞는지 확인하는 일은 그대로 한다. 다만 스캔을 `transcriptSizeAtSubmit` 끝 지점부터 시작한다. 이를 위해 `src/lines-backwards.ts`에 끝 위치(end offset) 인자를 추가한다.
  - 키가 맞으면 저장된 판정을 쓴다. events.jsonl 스캔과 분류기 재호출은 하지 않는다.
  - 같은 fork 프로세스 안에서 `latestUser`와 `userBan`은 한 번만 계산해서 `routeClaudeTask`에 넘긴다. 지금은 `claude-fork.ts:52-58`와 `claude-routing.ts:70,119`에서 두세 번 계산한다.

### 수정 금지 판정 규칙 — **사용자 결정 필요**
지금은 분류기 답이 정규식을 **대체**한다(`claude-ban.ts:44`, `claude-routing.ts:116`, `claude-fork.ts:178`). `test/claude-ban.test.ts:37-40`가 이 동작을 검증한다.

- **(A) 지금 동작 유지 + 일관성만 확보:** 프롬프트 단계에서 분류기가 결정하고, 분류기 답이 없을 때만 정규식을 쓴다. 이 답을 턴 파일에 한 번 저장하고, 모든 fork 경로가 그 값을 쓴다. 위임된 작업 텍스트에 `hardBan(task)`를 쓰는 건 분류기 답이 없는 경로에서만이다. 오탐(예: "X 밖의 파일은 고치지 말 것"이 들어간 builder 작업)이 늘지 않는다.
- **(B) 분류기는 금지를 추가만 가능:** 사용자 프롬프트에 정규식 금지가 걸리면, 분류기가 아니라고 해도 금지다. 명시적인 금지는 놓치지 않지만, "테스트에서는 파일을 고치지 말고 버그를 고쳐줘" 같은 범위 한정 문장이 금지로 잡힌다. 바뀌는 테스트는 `claude-ban.test.ts:37-40`, `claude-ban-reroute.test.ts`이고, 범위 한정 오탐 케이스를 새로 추가한다.
- **추천: (A)를 기본으로, 정규식이 강하게 걸리면 예외.** 정규식이 "아무 파일도 고치지 마"처럼 범위 한정 없이 강하게 걸렸는데 분류기 확신도가 `PROHIBITED_BAR`보다 크게 낮지 않으면 금지로 둔다. 자세한 기준은 P1 구현 때 테스트 케이스로 정한다.
- 어느 쪽이든 **위임된 작업 텍스트에는 정규식을 OR로 걸지 않는다.**

### 읽기 전용 판정
- `isReadOnlyAgent`가 내장 읽기 전용 에이전트 목록(`Explore`, `Plan`)을 알게 한다. 이들은 정의 파일이 없다. 그래서 수정 금지 턴에도 막히지 않는다.

### P1 파일
- 신규: `src/claude-turn.ts`
- 수정: `bin/claude-hook.ts`, `bin/claude-fork.ts`, `src/claude-routing.ts`, `src/claude-intent.ts`, `src/claude-ban.ts`, `src/lines-backwards.ts`, `src/claude-agent-tools.ts`
- 테스트: `test/claude-ban*.test.ts`, `test/claude-mutability.test.ts`, 신규 `test/claude-turn.test.ts`

## 5. P2 — 세션 보드와 실행 중 전달

### 보드
위치: `jev-router/handoffs/<sessionId>/board.jsonl`. 기존 보고서 폴더와 같은 곳이라 7일 `prune`이 함께 지운다.

항목은 한 줄 JSON이고, `appendFileSync` 한 번으로 쓴다.
```json
{"n":12,"t":"2026-12-18T10:00:00Z","by":"aa36c4bc","role":"jev-builder","kind":"FACT","text":"utils/date.ts parse()는 UTC 오프셋을 버린다"}
```
- `kind`는 `RUNNING`, `DONE`, `FACT`, `NEED`, `QUESTION`, `ANSWER`, `DECISION` 중 하나다.
- `text`는 최대 300자다. QUESTION만 400자까지 허용한다.
- 신뢰도는 쓴 쪽으로 정해진다. lead CLI가 쓴 것만 `ANSWER`와 `DECISION`이고, 나머지는 worker가 쓴 것이다.
- `n`(일련번호)은 lead CLI와 훅이 `board.jsonl`의 줄 수를 세서 매긴다. 동시에 쓰면 번호가 겹칠 수 있다. 번호는 참조용일 뿐이라 겹쳐도 허용하고, 답(ANSWER)의 대상은 `re` 필드에 `by`+`n`으로 적는다.

### 쓰는 경로 (이것 말고는 없음)

| 누가 | 시점·방법 | 쓰는 것 |
|---|---|---|
| handoff 훅, SubagentStart | 모든 에이전트 시작 시 | `RUNNING` (역할 + 작업 첫 줄) |
| handoff 훅, SubagentStop / handback | 끝날 때 | `DONE`. 보고서 안의 `FACT:` / `NEED:` 줄을 추출해 게시 |
| 서브 에이전트 | `SendMessage(to:"main", message:"BOARD: FACT …")` | send-policy 훅이 가로채 게시하고, 전달은 거부 |
| 서브 에이전트 | `SendMessage(to:"main", message:"QUESTION: …")` | lead에게 전달(다음 턴). 사본은 보드에 |
| lead | `bin/board.mjs post --kind ANSWER --re <by>#<n> "…"` | `ANSWER`, `DECISION` |

### 읽는 경로

| 시점 | 훅 | 주는 것 | 상한 |
|---|---|---|---|
| 서브 에이전트 시작 | SubagentStart, **matcher 없음** | 공용 규칙 요약(고정 문구) + 실행 중인 에이전트 + 열린 NEED/QUESTION + 최근 FACT/DECISION + 보고서 목록 | 4,000자. `board.jsonl`의 마지막 64KB만 읽음 |
| 서브 에이전트 도구 사용 후 | PostToolUse, `agent_id`가 있을 때만 | 커서 이후 새 항목(자기 것 제외) | 1,500자. 넘으면 "+N개 더" |
| lead 프롬프트 | UserPromptSubmit (`bin/claude-hook.ts`) | 열린 QUESTION/NEED 개수와 목록 | 1,000자 |

- **커서:** `handoffs/<session>/cursor/<agent_id>`에 둔다.
  - **SubagentStart 때 그 시점의 보드 크기로 정한다.** 시작 요약이 거기까지는 이미 보여줬기 때문이다.
  - 상한 때문에 잘렸으면, 실제로 보여준 항목까지만 커서를 옮긴다.
- **고정 문구:** 시작 요약의 규칙 부분은 매번 같은 문자열이다. 이어서 실행하거나 컨텍스트가 압축된 뒤 다시 들어갈 때 중복을 판단하기 위해서다.
- **PostToolUse 훅은 plain `node` `.mjs`로 만든다.** 측정값은 p95 15ms다. 첫 동작은 `board.jsonl` 크기와 커서를 비교하는 `stat` 한 번이고, 같으면 바로 끝낸다. lead의 도구 호출에서는 `agent_id`가 없으므로 바로 끝낸다. 목표는 p95 30ms다. 넘으면 matcher를 Read|Grep|Glob|Bash|Edit|Write로 좁힌다.

### 메시지 정책 (PreToolUse, matcher `SendMessage`, `bin/board-send-policy.mjs`)
- `agent_id`가 있는 호출(서브 에이전트)은 `to:"main"`만 허용한다. 다른 대상은 거부한다. 사유: "Subagents message only main; post facts with BOARD:."
- `BOARD:`로 시작하는 메시지는 게시하고 전달은 거부한다. 거부 사유는 사실 서술로 쓴다: `Posted to the session board as #12. Not delivered to the lead by design; nothing to retry.` 같은 글을 다시 보내면 게시하지 않고 같은 사유를 돌려준다.
- QUESTION 상한:
  - 에이전트당 3개
  - **세션 전체에서 lead의 한 턴당 5개**: 턴 파일의 `writtenAt` 이후로 센다.
  - 길이 400자
  - 넘으면 거부하고 "가정을 적고 진행하라"는 사유를 돌려준다.
- lead(main)는 제한하지 않는다.

### 질문 흐름 (데드락 없음)
1. 서브 에이전트가 `QUESTION`을 보내고, 가정을 정해 계속 일한다.
2. lead는 다음 턴에 질문을 받아 답한다. 직접 알거나, 보고서를 보거나, 사용자에게 묻는다.
3. lead가 `bin/board.mjs post --kind ANSWER`로 보드에 쓴다.
4. 질문한 에이전트는 다음 도구 호출 때 답을 받는다. 이미 끝났다면 lead가 SendMessage로 이어서 실행하거나 후속 작업에 반영한다.
5. 끝까지 답이 없으면 보고서에 "Q 미답, X로 가정"을 남긴다.

### 문구와 규칙 변경
- `src/claude-handoff.ts`의 ROSTER에서 "you cannot call or message them"을 "질문은 SendMessage to main, 사실은 `BOARD:`"로 바꾼다.
- `.claude/agents/jev-*.md`: `tools`에 `SendMessage`를 추가한다. 위 사용 규칙(기다리지 않기, `BOARD:` 형식, 보고서의 `FACT:`/`NEED:` 줄)을 넣는다.
- `rules/superpowers.md`: lead가 QUESTION에 답하는 방법, `bin/board.mjs` 사용법을 넣는다.

### install.sh
- 지금은 모든 훅이 `exec ./node_modules/.bin/tsx bin/{script}`다(`install.sh:558`). `.mjs`는 `node`로 실행하는 분기를 추가한다.
- `scripts` 목록에 다음을 추가하거나 바꾼다. 그래야 `is_managed`, `status`, uninstall이 함께 처리한다.
  - `("SubagentStart", None, "claude-handoff.ts")`: matcher를 제거한다. **`bin/claude-handoff.ts:26`의 `if (!mine …) return`도 같은 단계에서 바꾼다.**
  - `("PostToolUse", None, "board-post-tool.mjs")`
  - `("PreToolUse", "SendMessage", "board-send-policy.mjs")`
- 기존 matcher가 `jev-.*`인 항목은 업데이트할 때 교체되어야 한다. 테스트: `test/install-rule.test.ts`

### P2 파일
- 신규: `src/claude-board.ts` 또는 `bin/board-lib.mjs`. `.mjs` 훅과 `.ts`가 함께 쓰므로 **보드 로직은 `.mjs` 하나로 두고 `.ts`에서 import한다.** 그리고 `bin/board.mjs`, `bin/board-post-tool.mjs`, `bin/board-send-policy.mjs`.
- 수정: `src/claude-handoff.ts`, `bin/claude-handoff.ts`, `install.sh`, `.claude/agents/jev-*.md`, `rules/superpowers.md`
- 테스트: `test/claude-handoff.test.ts`, `test/claude-harness-text.test.ts`(비 jev 에이전트도 시작 컨텍스트를 받게 바뀜), `test/install-rule.test.ts`, 신규 `test/board.test.ts`
- lead 프롬프트의 읽기 경로(`bin/claude-hook.ts`)는 P1과 파일이 겹치므로 **P1이 끝난 뒤 P2에서** 추가한다.

## 6. 순서와 병렬화
1. **P1**과 **P2의 보드 라이브러리·훅·install**은 파일이 겹치지 않는다. 병렬로 진행한다. P2는 `claude-agent-tools.ts`를 import만 한다.
2. P1이 끝나면 P2가 `bin/claude-hook.ts`에 lead 읽기 경로를 붙인다.
3. 단계마다 jev-reviewer 리뷰 → `codex-task.sh verify --unit p1-turn` / `--unit p2-board`.

## 7. 위험과 방어

| 위험 | 방어 | 수준 |
|---|---|---|
| 동시 쓰기 충돌 | `appendFileSync` 한 번에 한 줄, 커서는 에이전트별 파일, 턴 파일은 임시 파일 후 이름 바꾸기 | 로컬 파일시스템에서는 사실상 안전 (drvfs 미확인) |
| 비대해짐, 같은 것 N번 읽기 | 시작 시 64KB·4,000자, 도중에는 커서 이후만 1,500자 | 확실 |
| 서브 에이전트끼리 데드락 | SendMessage는 `main`으로만(훅), 질문은 기다리지 않음 | 확실 (실험으로 거부 확인) |
| lead 컨텍스트가 불어남 | BOARD는 lead에게 전달하지 않음, QUESTION은 에이전트당 3개·턴당 5개·400자 | 확실 |
| 형제 간 판정 불일치 | 턴 파일 하나, 모든 경로가 같은 값 | 확실 |
| `BOARD:` 거부를 오류로 보고 재시도 | 사유를 사실 서술로, 같은 글 반복은 무시 | 부분: 모델 행동에 달림 |
| 오염 (주입) | 쓰기 경로 제한, kind·길이 제한, 사실 서술로 감싸 주입, 세션이 끝나면 사라짐 | 부분: 그럴듯하게 틀린 사실은 못 막는다 |
| 보드 파일에 직접 쓰기 | 규칙으로만 금지. Write/Bash가 있는 에이전트는 우회 가능 | 부분 |
| PostToolUse 지연 | plain node, `stat` 하나로 끝내기, 목표 p95 30ms (측정 15ms) | 측정됨, 구현 후 다시 잼 |
| web-fetch는 닿지 않음 | 웹 읽기 전용이라 수용 | 수용 |

## 8. 검증
- **단위 테스트(vitest):**
  - 턴 파일: 빈 사용자 텍스트일 때 쓰지 않음, unknown 세션 거부, 끝 위치부터 스캔
  - 판정 규칙: 선택한 A 또는 B
  - Explore와 Plan은 읽기 전용
  - 보드: 덧붙이기, 커서 시작점과 잘림, FACT·NEED 추출
  - 메시지 정책: `to` 허용·거부, BOARD 가로채기와 반복, QUESTION 상한
  - install: 등록, 교체, 제거
- **통합(headless, 임시 `--settings`):** `test/e2e/board-probe.sh`. 서브 에이전트 둘을 병렬로 띄워, A가 `BOARD: FACT`로 게시한 내용을 B가 다음 도구 호출 때 받는지 확인한다. 서브 에이전트끼리의 SendMessage가 거부되는지도 확인한다. 네트워크와 토큰을 쓰므로 수동 실행한다.
- **성능:** N=5 병렬에서 P1 전후로 fork 훅 시간과 읽은 바이트를 비교한다. PostToolUse 훅의 p95도 잰다.

## 9. 뒤로 미룸 (v1 이후)
- **L2 프로젝트 메모리:** lead만 쓰고 근거 파일 해시로 무효화. v1의 효과를 본 뒤에 한다.
- **QA 연결:** Codex에 DECISION, 열린 지적사항, 리뷰 보고서 경로를 넣는다. FINDING kind, `--unit` 필수화, `--check` 허용 목록.
- **캐시:** 라우팅 결과 캐시, 스킬 목록 캐시, `provider-blocks.json` 원자적 쓰기, events.jsonl 정리.
- **텔레메트리 지표:** 형제 간 중복 읽기 비율 등.

## 10. 결정 (2026-12-18, 사용자)
- **수정 금지 판정은 지금 동작 유지(A).** 분류기가 결정하고, 턴 안에서 일관되게만 맞춘다.
- **질문은 개수 상한 없이, 짧은 요약 한 줄(200자 이하)만 허용.** §5의 개수 상한은 적용하지 않는다.
- **v1 범위는 P1 + P2.** 구현 계획은 `docs/superpowers/plans/2026-12-18-shared-agent-memory-v1.md`.

### (참고) 결정 전 선택지
1. **수정 금지 판정 규칙:** (A) 지금 동작 유지 + 일관성, (B) 분류기는 추가만, 또는 추천안(A + 강한 정규식 예외).
2. **QUESTION 상한:** 에이전트당 3개, 턴당 5개, 400자가 적절한지.
3. **v1 범위:** §9를 빼고 P1 + P2만 진행하는 것에 동의하는지.
