// Formatting helpers and Korean labels shared by every view.
const clock = new Intl.DateTimeFormat('ko-KR', {hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false});
const clockShort = new Intl.DateTimeFormat('ko-KR', {hour: '2-digit', minute: '2-digit', hour12: false});
const dateShort = new Intl.DateTimeFormat('ko-KR', {month: 'numeric', day: 'numeric'});

export const timeOf = (seconds) => (seconds ? clock.format(new Date(seconds * 1000)) : '–');
export const timeShort = (seconds) => (seconds ? clockShort.format(new Date(seconds * 1000)) : '–');

export function when(seconds, now = Date.now() / 1000) {
  if (!seconds) return '–';
  const diff = Math.max(0, now - seconds);
  if (diff < 45) return '방금';
  if (diff < 3600) return Math.round(diff / 60) + '분 전';
  if (diff < 86400) return Math.round(diff / 3600) + '시간 전';
  return dateShort.format(new Date(seconds * 1000)) + ' ' + timeShort(seconds);
}

export function nf(n) {
  if (typeof n !== 'number' || !Number.isFinite(n)) return '–';
  if (n >= 1e9) return (n / 1e9).toFixed(1) + 'B';
  if (n >= 1e6) return (n / 1e6).toFixed(n >= 1e7 ? 0 : 1) + 'M';
  if (n >= 1e3) return (n / 1e3).toFixed(n >= 1e4 ? 0 : 1) + 'k';
  return String(n);
}

export const usd = (n) => (typeof n === 'number' ? '≈$' + n.toFixed(n < 10 ? 2 : 1) : '–');

export function baseName(path) {
  return String(path || '').split('/').filter(Boolean).pop() || String(path || '');
}

export const STATUS = {
  running: '실행 중', queued: '접수(검토 전)', 'review-pending': '검토 대기', reviewing: '검토 중',
  reviewed: '검토 완료', 'needs-revision': '수정 필요', session_ended: '구현 종료', verification_ended: '검증 종료',
  verification_failed: '검증 실패', verification_no_verdict: '검증 판정 없음',
  complete: '완료', done: '완료', failed: '실패', stopped: '중단', unknown: '상태 미확인', unconfirmed: '종료 미확인',
  waiting: '전송 대기', sending: '전송 중', sent: 'ChatGPT로 보냄', uncertain: '전송 확인 필요', registered: 'JEV 접수',
};
export const statusLabel = (status) => STATUS[status] || String(status || '상태 미확인');

export const RUNNERS = [['Claude 구현', 'claude'], ['Codex 수정', 'fix'], ['Codex 검증', 'verify']];
export const RUNNER_NAMES = Object.fromEntries(RUNNERS.map(([name, id]) => [id, name]));

export const BRIDGE_TEXT = {
  offline: 'Windows 브리지 응답 없음 · 복사해서 붙여넣는 방식으로 씁니다', 'no-window': '브리지 접속 · ChatGPT 창을 찾을 수 없음',
  'chat-unidentified': '앱 열림 · JEV 이름이 접근성에서 보이지 않음',
  'visible-unconfirmed': 'JEV 이름 감지 · 현재 열린 대화인지 확인할 수 없음',
  'can-open': 'JEV 대화 찾음 · 메시지를 보내면 앱에서 해당 대화를 엽니다',
  'scan-error': '앱의 접근성 정보를 읽을 수 없음',
  unregistered: '현재 ChatGPT 대화가 웹에 등록되지 않음', paired: 'Windows 브리지 · ChatGPT 대화 확인됨',
};

// While ChatGPT runs hidden: [state of this chat, what happens next].
export const HIDDEN_TEXT = {
  how: 'ChatGPT를 화면에 띄우지 않고 실행 중입니다. 직접 쓰려면 런처에서 Ctrl+C를 누른 뒤 ChatGPT를 여세요.',
  linked: ['연결됨', ''],
  fresh: ['새 대화', '첫 메시지를 보내면 ChatGPT에 새 대화를 만들어 연결합니다.'],
  preparing: ['ChatGPT 준비 중', '새 대화를 만들 준비를 하고 있습니다. 계속되면 ChatGPT의 사이드바를 펼쳐 두고 런처를 다시 시작하세요.'],
  linking: ['대화 연결 중', ''],
  lost: ['대화 연결 필요', '이 대화를 ChatGPT에서 찾지 못했습니다. 새 채팅을 시작하거나, ChatGPT에서 대화 이름을 위의 JEV 이름으로 바꾸세요.'],
};

export const isFailureEvent = (e) => Boolean(e.failed || e.interrupted || (e.failure !== null && e.failure !== undefined));

export function resultOf(e) {
  if (e.failure !== null && e.failure !== undefined) return {tone: 'bad', label: '실패', reason: e.failure || '사유 기록 없음'};
  if (e.failed) return {tone: 'bad', label: '실패', reason: '사유 기록 없음'};
  if (e.interrupted) return {tone: 'warn', label: '중단', reason: ''};
  if (e.source === 'fallback') return {tone: 'warn', label: '폴백', reason: ''};
  return {tone: 'ok', label: '정상', reason: ''};
}

export function routeSummary(event) {
  if (event.kind === 'agent_result') {
    const outcome = event.interrupted ? '중단' : event.failed ? '실패' : '완료';
    return [event.agent, outcome].filter(Boolean).join(' · ');
  }
  if (event.kind === 'fork') return ['위임 대상', event.agent].filter(Boolean).join(' · ');
  const destination = event.codexMode ? 'Codex ' + event.codexMode : event.agent;
  const duration = Number.isFinite(event.latencyMs) ? Math.round(event.latencyMs) + ' ms' : '';
  return [event.stage === 'fork' ? '하위 요청' : '요청', destination, event.source, duration].filter(Boolean).join(' · ');
}

export const KIND_LABEL = {route: '요청', fork: '위임', agent_result: '결과'};

export function fileSize(bytes) {
  if (bytes < 1024) return bytes + 'B';
  if (bytes < 1048576) return (bytes / 1024).toFixed(0) + 'KB';
  return (bytes / 1048576).toFixed(1) + 'MB';
}

const dayKey = (date) => date.getFullYear() * 400 + date.getMonth() * 32 + date.getDate();
// "12:03" for today, "12/5 12:03" otherwise.
export function stamp(seconds) {
  if (!seconds) return '–';
  const date = new Date(seconds * 1000);
  return (dayKey(date) === dayKey(new Date()) ? '' : dateShort.format(date) + ' ') + clockShort.format(date);
}
