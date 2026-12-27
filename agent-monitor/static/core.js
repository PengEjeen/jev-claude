// Shared state, the /api/control client and user feedback. The control key lives in memory only.
import {setText, setHidden} from './dom.js';

export const TABS = [
  {id: 'chat', label: '채팅'},
  {id: 'plan', label: '기획'},
  {id: 'agents', label: '에이전트'},
  {id: 'activity', label: '활동'},
  {id: 'usage', label: '사용량'},
];

export const S = {
  snap: null,
  model: null,
  ctl: null,          // last successful {action:'state'} response (needs the control key)
  etag: '',
  key: '',            // never persisted, never logged
  connection: 'connecting',
  route: {kind: 'overview', slug: '', tab: 'chat'},
  pending: '',        // key of the inline confirm that is currently open
  focusKey: '',       // data-key to focus after the next render
  open: new Set(),    // ids of expanded details/cards (survives refreshes and project switches)
  configs: new Map(), // project path -> {ok, data, at}
  render: () => {},   // set by app.js
  refresh: () => {},  // set by app.js: poll status + control state now
  openControl: () => {},  // set by app.js: show the control key form
};

export const controllerAvailable = () => Boolean(S.snap?.controller);
export const controlActive = () => Boolean(S.snap?.controller && S.key && S.ctl);
export const canControlPath = (path) => Boolean(controlActive() && (S.snap.registered || []).some((r) => r.path === path));

export class ControlError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

export async function control(data) {
  let response;
  try {
    response = await fetch('/api/control', {
      method: 'POST',
      headers: {'Content-Type': 'application/json', 'X-JEV-Control': S.key},
      body: JSON.stringify(data),
    });
  } catch {
    throw new ControlError('모니터 서버에 연결할 수 없습니다.', 0);
  }
  const result = await response.json().catch(() => ({}));
  if (response.status === 403) {
    S.keyRejected = true;
    S.key = '';
    S.ctl = null;
    S.render();
  }
  if (!response.ok) throw new ControlError(result.error || '제어 요청이 실패했습니다.', response.status);
  return result;
}

export async function refreshControl() {
  if (!S.key || !S.snap?.controller) return;
  S.ctl = await control({action: 'state'});
  S.keyRejected = false;
}

// ---- feedback ----
let toastTimer = 0;
export function say(message, bad = false) {
  const root = document.getElementById('toast');
  setText(document.getElementById('toast-text'), bad ? '' : message);
  setText(document.getElementById('toast-alert'), bad ? message : '');
  root.dataset.tone = bad ? 'bad' : 'ok';
  setHidden(root, !message);
  clearTimeout(toastTimer);
  if (message) toastTimer = setTimeout(() => setHidden(root, true), bad ? 15000 : 8000);
}

// ---- inline confirm (replaces window.confirm so it is testable and keyboard friendly) ----
export function askConfirm(key) {
  S.pending = key;
  S.focusKey = key + ':confirm';
  S.render();
}

export function cancelConfirm(key) {
  S.pending = '';
  S.focusKey = key;
  S.render();
}

export function applyFocus() {
  if (!S.focusKey) return;
  const target = [...document.querySelectorAll('[data-key]')].find((el) => el.dataset.key === S.focusKey && !el.closest('[hidden]'));
  S.focusKey = '';
  if (target) target.focus({preventScroll: true});
}

export function trackOpen(details, id) {
  details.open = S.open.has(id);
  details.addEventListener('toggle', () => {
    if (details.open) S.open.add(id);
    else S.open.delete(id);
  });
}
