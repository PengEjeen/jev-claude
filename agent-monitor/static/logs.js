// Run-log drawer shared by the chat and plan tabs. Logs are only readable through the authenticated control API.
import {setText, setHidden} from './dom.js';
import {S, control, say} from './core.js';

const $ = (id) => document.getElementById(id);
let target = null;
let seq = 0;   // only the newest request may paint (out-of-order completions are dropped)

export function runnerOfLog(plan) {
  const match = /-(claude|fix|verify)\.log$/.exec(String(plan.log || ''));
  return match ? match[1] : '';
}

export async function showLog(plan, runner, label) {
  target = {plan: plan.id, runner, title: plan.title, label, path: plan.cwd};
  await loadLog(true);
}

async function loadLog(focus) {
  if (!target) return;
  const mine = ++seq;
  const wanted = target;
  const out = $('logdrawer-text');
  setText($('logdrawer-title'), (target.label || target.runner) + ' 로그 · ' + target.title);
  try {
    const log = await control({action: 'log', plan: wanted.plan, runner: wanted.runner});
    if (mine !== seq || target !== wanted) return;
    setText(out, log.text || '아직 기록된 로그가 없어요.');
    setHidden($('logdrawer'), false);
    out.scrollTop = out.scrollHeight;
    if (focus) out.focus({preventScroll: true});
  } catch (error) {
    if (mine !== seq) return;
    say('로그를 불러오지 못했습니다: ' + error.message, true);
  }
}

export function closeLog() {
  target = null;
  seq += 1;
  setHidden($('logdrawer'), true);
}

export function initLogs() {
  $('logdrawer-close').addEventListener('click', closeLog);
  $('logdrawer-refresh').addEventListener('click', () => loadLog(false));
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && !$('logdrawer').hidden && $('logdrawer').contains(document.activeElement)) closeLog();
  });
}

export const logOpenFor = () => (target ? target.plan : '');

// The drawer belongs to one project: close it when another one is selected.
export const logProject = () => (target ? target.path : '');
