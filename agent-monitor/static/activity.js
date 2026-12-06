// 활동 tab: routing event timeline with source/agent/failure filters and failure reasons.
import {h, reconcile, setText, setAttr, setHidden, whenChanged, svgIcon} from './dom.js';
import {S} from './core.js';
import {badge, emptyState} from './widgets.js';
import {timeOf, when, resultOf, KIND_LABEL, isFailureEvent, statusLabel, stamp} from './fmt.js';

let built = null;
const perProject = new Map();   // project path -> its own filter state (filters never leak across projects)
let filters = null;
let shownPath = '';
const filtersFor = (path) => { if (!perProject.has(path)) perProject.set(path, {source: '', agent: '', failOnly: false, limit: 80}); return perProject.get(path); };

function build(panel) {
  const source = h('select', {id: 'f-source'}, ...[['', '전체 출처'], ['jev', 'jev'], ['fallback', 'fallback'], ['shortcut', 'shortcut'], ['cache', 'cache'], ['other', '기타']].map(([v, l]) => h('option', {value: v}, l)));
  const agent = h('select', {id: 'f-agent'}, h('option', {value: ''}, '전체 에이전트'));
  const fail = h('input', {type: 'checkbox', id: 'f-fail'});
  const count = h('span', {class: 'muted small', 'aria-live': 'polite'});
  const bar = h('div', {class: 'filters', role: 'group', 'aria-label': '이벤트 필터'},
    h('label', {for: 'f-source'}, '출처'), source, h('label', {for: 'f-agent'}, '에이전트'), agent,
    h('label', {class: 'check', for: 'f-fail'}, fail, '실패만'), count);
  const reasons = h('section', {class: 'card', 'aria-labelledby': 'reasons-h'}, h('h2', {id: 'reasons-h'}, '실패 사유'), h('ul', {class: 'reasons plain'}), h('p', {class: 'muted reasons-empty'}));
  const list = h('ol', {class: 'timeline', testid: 'timeline'});
  const more = h('button', {type: 'button', class: 'btn', hidden: true}, '더 보기');
  const tl = h('section', {class: 'card', 'aria-labelledby': 'tl-h'}, h('h2', {id: 'tl-h'}, '이벤트 타임라인 (최근 24시간, 최신순)'), bar, list, h('p', {class: 'muted tl-empty'}), more);
  panel.append(reasons, tl);
  source.addEventListener('change', () => { filters.source = source.value; filters.limit = 80; S.render(); });
  agent.addEventListener('change', () => { filters.agent = agent.value; filters.limit = 80; S.render(); });
  fail.addEventListener('change', () => { filters.failOnly = fail.checked; filters.limit = 80; S.render(); });
  more.addEventListener('click', () => { filters.limit += 80; S.render(); });
  built = {source, agent, fail, count, reasons, list, more, empty: tl.querySelector('.tl-empty')};
  return built;
}

const srcKey = (e) => (['jev', 'fallback', 'shortcut', 'cache'].includes(e.source) ? e.source : 'other');

export function renderActivity(project) {
  const b = built || build(document.getElementById('panel-activity'));
  filters = filtersFor(project.path);
  if (shownPath !== project.path) {
    shownPath = project.path;
    b.source.value = filters.source;
    b.fail.checked = filters.failOnly;
    b.agent.__sig = null;
  }
  const events = [...project.data.events].sort((a, b2) => b2.updated - a.updated);
  // agent filter options follow the data, keeping the current choice
  const agents = [...new Set(events.map((e) => e.agent).filter(Boolean))].sort();
  whenChanged(b.agent, 'opts', [project.path, agents], () => {
    b.agent.replaceChildren(h('option', {value: ''}, '전체 에이전트'), ...agents.map((a) => h('option', {value: a}, a)));
    b.agent.value = agents.includes(filters.agent) ? filters.agent : '';
    filters.agent = b.agent.value;
  });
  // failure reasons (this project only)
  const groups = new Map();
  for (const e of events.filter(isFailureEvent)) {
    const reason = resultOf(e).reason || '사유 기록 없음';
    const g = groups.get(reason) || {reason, n: 0, last: 0, agents: new Set()};
    g.n += 1;
    g.last = Math.max(g.last, e.updated);
    if (e.agent) g.agents.add(e.agent);
    groups.set(reason, g);
  }
  const rows = [...groups.values()].sort((a, c) => c.last - a.last);
  for (const s of project.failedSessions) rows.push({reason: s.name + ' 세션 실패', n: 1, last: s.updated, agents: new Set()});
  for (const p of project.lanes.failed) rows.push({reason: '기획 ' + statusLabel(p.status) + ': ' + p.title, n: 1, last: p.updated, agents: new Set()});
  const rl = b.reasons.querySelector('.reasons');
  reconcile(rl, rows, (r) => r.reason, () => h('li', {class: 'reason'}, svgIcon('x', 14), h('span', {class: 'r-text'}), h('span', {class: 'muted small r-meta'})),
    (li, r) => { setText(li.children[1], r.reason); setText(li.children[2], r.n + '건 · 마지막 ' + when(r.last) + (r.agents.size ? ' · ' + [...r.agents].join(', ') : '')); });
  const re = b.reasons.querySelector('.reasons-empty');
  setText(re, rows.length ? '' : '최근 24시간 실패가 없습니다.');
  setHidden(re, rows.length > 0);

  const filtered = events.filter((e) => (!filters.source || srcKey(e) === filters.source) && (!filters.agent || e.agent === filters.agent) && (!filters.failOnly || isFailureEvent(e)));
  const shown = filtered.slice(0, filters.limit);
  setText(b.count, filtered.length + '건' + (filtered.length !== events.length ? ' / 전체 ' + events.length + '건' : ''));
  const seen = new Map();
  const keyed = shown.map((e) => {
    const base = [e.session, e.updated, e.kind, e.agent, e.stage].join('|');
    const n = (seen.get(base) || 0) + 1;
    seen.set(base, n);
    return {key: base + '|' + n, e};
  });
  reconcile(b.list, keyed, (k) => k.key,
    () => h('li', {class: 'tl-item', testid: 'event-row'}, h('time', {class: 'mono'}), h('span', {class: 'tl-kind'}), h('span', {class: 'tl-main'}), h('span', {class: 'tl-result'}), h('span', {class: 'tl-reason small'})),
    (li, {e}) => {
      const r = resultOf(e);
      const [time, kind, main, result, reason] = li.children;
      setText(time, stamp(e.updated).slice(-5) === timeOf(e.updated).slice(0, 5) ? timeOf(e.updated) : stamp(e.updated));
      setText(kind, KIND_LABEL[e.kind] || e.kind);
      setText(main, [e.agent || '–', e.model, e.stage, e.source, Number.isFinite(e.latencyMs) ? Math.round(e.latencyMs) + 'ms' : ''].filter(Boolean).join(' · '));
      whenChanged(result, 'r', r.tone + r.label, () => result.replaceChildren(badge(r.label, r.tone, r.tone === 'bad' ? 'x' : r.tone === 'warn' ? 'warn' : 'check')));
      setText(reason, r.reason ? '사유: ' + r.reason : '');
      setHidden(reason, !r.reason);
      setAttr(li, 'data-tone', r.tone);
    });
  setText(b.empty, shown.length ? '' : events.length ? '필터에 맞는 이벤트가 없습니다. 필터를 바꿔 보세요.' : '이 프로젝트의 라우팅 이벤트가 없습니다. JEV 라우터가 요청을 처리하면 여기에 쌓입니다.');
  setHidden(b.empty, shown.length > 0);
  setHidden(b.more, filtered.length <= shown.length);
}
