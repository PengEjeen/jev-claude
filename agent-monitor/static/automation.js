// Automation (planning daemon) liveness: the top-bar pill, its detail popover and the per-project line.
// Source: snapshot.automation, built by the server from the daemon heartbeat file. Counts in it are GLOBAL (all projects).
import {h, setText, setAttr, setHidden, whenChanged, svgIcon} from './dom.js';
import {S} from './core.js';
import {nf, timeShort} from './fmt.js';

const $ = (id) => document.getElementById(id);
const QUEUE_LABELS = [['review_pending', '검토 대기'], ['reviewed', '검토 완료'], ['running', '실행 중'], ['needs_revision', '수정 필요'], ['failed_last_24h', '최근 24시간 실패']];
const ERROR_IN_PILL = 40;

function ago(seconds) {
  const n = Math.max(0, Math.round(seconds));
  return n < 60 ? n + '초 전' : n < 3600 ? Math.round(n / 60) + '분 전' : Math.round(n / 3600) + '시간 전';
}

const onOff = (value) => (value === true ? '켜짐' : value === false ? '꺼짐' : '알 수 없음');

// Everything the UI needs, derived in one place. `state`: running | stale | missing | unknown (no usable data).
export function automationView() {
  const a = S.snap?.automation;
  const lost = S.connection === 'lost';
  if (!a || typeof a !== 'object' || !['running', 'stale', 'missing'].includes(a.state)) {
    return {state: 'unknown', tone: 'warn', icon: 'warn', text: '자동화 상태 알 수 없음', a: null, lost};
  }
  if (lost) return {state: 'unknown', tone: 'warn', icon: 'warn', text: '자동화 상태 확인 불가 · 서버 연결 끊김', a, lost};
  const view = {state: a.state, a, lost, error: a.last_error || ''};
  if (a.state === 'running') {
    const manual = a.autorun === false;
    Object.assign(view, {tone: manual ? 'warn' : 'ok', icon: manual ? 'warn' : 'check', text: '자동화 동작 중' + (manual ? ' · 자동 실행 꺼짐' : '')});
  } else if (a.state === 'stale') {
    // The age keeps growing in the browser between polls (an unchanged answer is a 304 and carries no new age).
    const age = typeof a.ageSeconds === 'number' ? a.ageSeconds + (Date.now() - (S.snapAt || Date.now())) / 1000 : null;
    view.age = age;
    view.text = '자동화 응답 없음 · ' + (age === null ? '상태 파일 읽기 실패' : ago(age));
    Object.assign(view, {tone: 'bad', icon: 'x'});
  } else {
    Object.assign(view, {tone: 'neutral', icon: 'dot', text: '자동화 꺼짐'});
  }
  return view;
}

function row(label, ...value) {
  return [h('dt', null, label), h('dd', null, ...value)];
}

function popBody(view) {
  const a = view.a;
  const lines = [];
  if (!a) {
    lines.push(h('p', null, view.lost ? '서버에 연결되어 있지 않아 자동화 상태를 확인할 수 없습니다. 마지막으로 받은 값도 믿을 수 없습니다.' : '서버가 자동화 정보를 보내지 않았습니다.'));
    return lines;
  }
  if (view.state === 'missing') {
    lines.push(h('p', {class: 'bad-text'}, '자동화가 꺼져 있습니다. 새 기획은 자동으로 검토·실행되지 않습니다.'),
      h('p', {class: 'muted'}, '기획 데몬(planning_daemon.py)의 신호 파일이 없습니다. npm run up 으로 모니터와 데몬을 함께 시작할 수 있습니다.'));
    return lines;
  }
  if (view.lost) lines.push(h('p', {class: 'bad-text'}, '서버 연결이 끊겨 아래 값은 마지막으로 받은 기록입니다.'));
  if (view.state === 'stale') {
    const why = a.problem === 'process-gone' ? '데몬 프로세스(PID ' + a.pid + ')가 더 이상 존재하지 않습니다.'
      : a.problem === 'clock' ? '신호 시각이 미래입니다(시계 불일치).'
      : a.problem ? '신호 파일을 읽을 수 없습니다.' : '데몬이 20초 넘게 신호를 보내지 않았습니다.';
    lines.push(h('p', {class: 'bad-text', role: 'alert'}, '자동화가 멈췄을 수 있습니다. ' + why + ' 새 기획은 검토·실행되지 않을 수 있습니다.'));
  }
  if (a.autorun === false) lines.push(h('p', {class: 'warn-text', 'data-testid': 'autorun-off-note'}, '자동 실행이 꺼져 있어 검토를 통과한(승인된) 기획도 사람이 직접 실행할 때까지 대기합니다.'));
  const q = a.queue || {};
  const queue = QUEUE_LABELS.map(([key, label]) => label + ' ' + (typeof q[key] === 'number' ? nf(q[key]) : '–')).join(' · ');
  lines.push(h('dl', {class: 'kv'},
    ...row('마지막 신호', view.state === 'running' ? '방금 (20초 이내)' : view.age === null || view.age === undefined ? '알 수 없음' : ago(view.age)),
    ...row('자동 실행', h('b', null, onOff(a.autorun)), h('span', {class: 'muted'}, a.autorun ? ' · 승인된 기획을 자동으로 시작' : ' · 승인된 기획은 사람이 실행')),
    ...row('자동 수정 요청', h('b', null, onOff(a.autorevise))),
    ...row('감시 프로젝트', a.projects?.length ? a.projects.join(', ') : '없음'),
    ...row('대기열 (전체 합계)', queue, h('span', {class: 'muted small'}, ' — 프로젝트별 수치가 아니라 모든 프로젝트의 합계입니다')),
    ...row('시작', typeof a.started === 'number' ? timeShort(a.started) + ' (' + ago(Date.now() / 1000 - a.started).replace(' 전', '') + ' 전부터)' : '알 수 없음'),
    ...row('프로세스', a.pid ? 'PID ' + a.pid + (a.pidAlive === false ? ' · 없음' : a.pidAlive === true ? ' · 실행 중' : '') : '알 수 없음'),
    ...row('마지막 오류', a.last_error ? h('span', {class: 'bad-text', 'data-testid': 'automation-last-error'}, a.last_error) : '없음')));
  return lines;
}

export function renderAutomation() {
  const view = automationView();
  const pill = $('auto-pill');
  const errorText = view.state === 'stale' && view.error ? view.error : '';
  whenChanged(pill, 'pill', [view.state, view.tone, view.text, errorText], () => {
    pill.dataset.state = view.tone;
    pill.dataset.automation = view.state;
    pill.replaceChildren(...[svgIcon(view.icon, 14), h('span', null, view.text),
      errorText ? h('span', {class: 'pill-sub'}, ' · ' + (errorText.length > ERROR_IN_PILL ? errorText.slice(0, ERROR_IN_PILL - 1) + '…' : errorText)) : null].filter(Boolean));
  });
  setAttr(pill, 'title', '기획 자동화 데몬 상태 — 눌러서 자세히 보기' + (view.error ? ' · 마지막 오류: ' + view.error : ''));
  const pop = $('auto-pop');
  if (!pop.hidden) whenChanged(pop, 'body', [view.state, view.text, view.a, view.lost], () => pop.replaceChildren(h('h2', null, '기획 자동화'), ...popBody(view)));
  renderProjectLine(view);
}

// Heartbeat only has GLOBAL queue counts, so the project header says what applies to this project (is it watched? is
// autorun on?) and labels any number as a total over all projects.
function renderProjectLine(view) {
  const line = $('ph-auto');
  const project = S.route.kind === 'project' ? S.model?.bySlug.get(S.route.slug) : null;
  if (!project) { setHidden(line, true); return; }
  const a = view.a;
  const parts = [];
  let tone = view.tone;
  if (view.state === 'running') {
    // The daemon lists project ALIASES. A read-only server does not know them, but every plan carries its alias in `project`.
    const aliases = new Set([project.alias, ...(project.data?.plans || []).map((p) => p.project)].filter(Boolean));
    const watched = [...aliases].some((alias) => (a.projects || []).includes(alias));
    const unknown = aliases.size === 0;
    parts.push(watched ? '자동화가 이 프로젝트를 감시 중' : unknown ? '이 프로젝트가 자동화 감시 대상인지 확인할 수 없습니다 (별칭을 알 수 없음)' : '자동화가 이 프로젝트를 감시하지 않습니다 (데몬의 감시 목록에 없음)');
    if (!watched) tone = 'warn';
    if (!unknown && watched && a.autorun === false) parts.push('자동 실행 꺼짐 — 승인된 기획은 사람이 실행할 때까지 대기합니다');
    const q = a.queue || {};
    parts.push('전체 대기열(모든 프로젝트 합계): 검토 대기 ' + nf(q.review_pending) + ' · 실행 중 ' + nf(q.running) + ' · 수정 필요 ' + nf(q.needs_revision));
  } else if (view.state === 'stale') {
    parts.push('자동화 응답 없음 — 이 프로젝트의 새 기획이 자동으로 처리되지 않을 수 있습니다');
  } else if (view.state === 'missing') {
    parts.push('자동화 꺼짐 — 이 프로젝트의 새 기획은 자동으로 검토·실행되지 않습니다');
  } else {
    parts.push('자동화 상태를 확인할 수 없습니다');
  }
  setHidden(line, false);
  setAttr(line, 'data-tone', tone);
  setAttr(line, 'data-automation', view.state);
  setText(line, parts.join(' · '));
}

export function bindAutomation(closeOthers) {
  const pill = $('auto-pill');
  const pop = $('auto-pop');
  const close = () => { setHidden(pop, true); pill.setAttribute('aria-expanded', 'false'); };
  pill.addEventListener('click', () => {
    const open = pop.hidden;
    if (open) closeOthers();
    setHidden(pop, !open);
    pill.setAttribute('aria-expanded', String(open));
    if (open) { pop.__sig = null; renderAutomation(); }
  });
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && !pop.hidden) { close(); pill.focus(); }
  });
  return close;
}
