// What each project is doing, derived from session.work (see session_work.py). Pure: no DOM.
import {when} from './fmt.js';

const QUIET_LIMIT = 30 * 60;   // a session silent for longer than this is history, not current work
export const HISTORY_SPAN = 3 * 3600;
const KINDS = {
  read: ['읽기', '읽는 중'], edit: ['수정', '수정 중'], run: ['실행', '실행 중'],
  web: ['검색', '찾는 중'], delegate: ['위임', '맡기는 중'], other: ['기타', '사용 중'],
};
export const kindOf = (step) => (KINDS[step.kind] ? step.kind : 'other');
export const kindName = (kind) => (KINDS[kind] || KINDS.other)[0];
const plain = (text) => String(text || '').replace(/\*\*|`/g, '').replace(/\s+/g, ' ').trim();

export const headlineOf = (s) => plain(s.work?.title || s.work?.request) || (s.parent ? s.name : '작업 내용이 기록되지 않은 세션');
export const stepText = (step) => (step.target || step.tool || '도구') + ' ' + KINDS[kindOf(step)][0];

// First words that fit in `limit` characters (a single long word is cut).
export function firstWords(text, limit = 16) {
  const words = plain(text).split(' ');
  let out = words.shift() || '';
  for (const word of words) {
    if ((out + ' ' + word).length > limit) break;
    out += ' ' + word;
  }
  return out.length > limit ? out.slice(0, limit - 1) + '…' : out;
}
export const shortTask = (s) => plain(s.work?.task) || firstWords(s.work?.title || s.work?.request || (s.parent ? s.name : ''));

// Top-level sessions with their direct and indirect subagents. A session whose parent is unknown counts as top-level.
export function tasksOf(project, now = Date.now() / 1000) {
  const sessions = project.data.sessions;
  const byId = new Map(sessions.map((s) => [s.id, s]));
  const rootOf = (s) => {
    const seen = new Set();
    while (s.parent && byId.has(s.parent) && !seen.has(s.id)) { seen.add(s.id); s = byId.get(s.parent); }
    return s;
  };
  const tasks = new Map();
  for (const s of sessions) {
    const lead = rootOf(s);
    if (!tasks.has(lead.id)) tasks.set(lead.id, {lead, workers: [], updated: lead.updated});
    const task = tasks.get(lead.id);
    if (s !== lead) task.workers.push(s);
    task.updated = Math.max(task.updated, s.updated);
  }
  for (const task of tasks.values()) {
    task.workers.sort((a, b) => (b.status === 'running') - (a.status === 'running') || b.updated - a.updated);
    task.active = [task.lead, ...task.workers].some((s) => s.status === 'running')
      || (task.lead.status === 'unconfirmed' && now - task.updated < QUIET_LIMIT);
  }
  return [...tasks.values()].sort((a, b) => b.active - a.active || b.updated - a.updated);
}

// The latest distinct targets touched by these sessions, newest first; `now` marks what a session is on right now.
function filesOf(sessions) {
  const files = new Map();
  for (const s of sessions) {
    const steps = (s.work?.steps || []).filter((step) => step.target);
    steps.forEach((step, i) => {
      const at = step.at || 0;
      const old = files.get(step.target);
      const current = i === steps.length - 1 && s.status === 'running';
      if (!old || at >= old.at) files.set(step.target, {name: step.target, kind: kindOf(step), at, owner: s.id, now: current || Boolean(old?.now)});
      else if (current) old.now = true;
    });
  }
  return [...files.values()].sort((a, b) => b.now - a.now || b.at - a.at);
}

const JOIN = 10 * 60;   // a sub-agent starting this soon after the lead's last record was started by that stretch

// A session's stretches of work; the last one of a running session is still open.
function stretches(s, now) {
  const list = s.work?.history || (s.work?.since ? [{from: s.work.since, to: s.updated, task: shortTask(s)}] : []);
  return list.map((h, i) => ({from: h.from, to: s.status === 'running' && i === list.length - 1 ? now : Math.min(now, h.to), task: plain(h.task) || shortTask(s)}));
}

// The time sub-agents worked counts for the lead's stretch that started them: it is extended, never renamed.
export function joinCrew(lead, crew, name) {
  const out = lead.map((h) => ({...h})).sort((a, b) => a.from - b.from);
  for (const w of [...crew].sort((a, b) => a.from - b.from)) {
    let i = out.findLastIndex((h) => h.from <= w.from);
    if (i < 0) i = out.findIndex((h) => h.from <= w.to);   // the lead's earlier records are gone
    const at = out[i];
    if (!at || w.from > at.to + JOIN) {
      out.push({from: w.from, to: w.to, task: name});
      out.sort((a, b) => a.from - b.from);
      continue;
    }
    const next = out[i + 1];
    at.from = Math.min(at.from, w.from);
    at.to = Math.max(at.to, next ? Math.min(w.to, next.from) : w.to);
    if (next) next.to = Math.max(next.to, w.to);
  }
  return out;
}

export function historyOf(tasks, now) {
  const from = now - HISTORY_SPAN;
  const out = [];
  for (const {lead, workers = []} of tasks) {
    const list = joinCrew(stretches(lead, now), workers.flatMap((w) => stretches(w, now)), shortTask(lead));
    if ([lead, ...workers].some((s) => s.status === 'running')) {
      if (!list.length) list.push({from: lead.work?.since || lead.updated, to: now, task: shortTask(lead) || '작업 중'});
      const last = list.reduce((a, b) => (b.to >= a.to ? b : a));
      last.to = now;
      last.now = true;
    }
    for (const h of list) if (h.to > from && h.from < now) out.push({from: Math.max(from, h.from), to: h.to, task: h.task, now: Boolean(h.now)});
  }
  return out.sort((a, b) => a.from - b.from);
}

// Neighbouring bars too short to read (under `minSpan`, at most `gap` apart) become one that lists their tasks.
export function mergeSlivers(segments, minSpan, gap) {
  const out = [];
  for (const s of segments) {
    const thin = s.to - s.from < minSpan;
    const prev = out.at(-1);
    if (thin && prev?.thin && s.from - prev.to <= gap) {
      prev.to = Math.max(prev.to, s.to);
      prev.now = prev.now || s.now;
      prev.task = s.task;
      prev.names.add(s.task);
    } else out.push({...s, thin, names: new Set([s.task])});
  }
  return out.map(({thin, names, ...s}) => ({...s, title: [...names].join(' · ')}));
}

// Colour slot per project path. A slot once given is kept (memo lives as long as the page); among the working
// projects a clash moves the newcomer, or else the later path, to the next free slot.
export const COLOURS = 8;
export function assignColours(memo, working, home) {
  const used = new Set();
  const keys = [...working].sort();
  for (const key of [...keys.filter((k) => memo.has(k)), ...keys.filter((k) => !memo.has(k))]) {
    let slot = memo.get(key) ?? home(key) % COLOURS;
    for (let i = 0; used.has(slot) && i < COLOURS; i++) slot = (slot + 1) % COLOURS;
    memo.set(key, slot);
    used.add(slot);
  }
  return memo;
}

export function projectView(project, now = Date.now() / 1000) {
  const tasks = tasksOf(project, now);
  // the headline must not flip between sessions as they write in turn: named ones first, then the longest at work
  const active = tasks.filter((t) => t.active).sort((a, b) => !shortTask(a.lead) - !shortTask(b.lead)
    || (a.lead.work?.since || now) - (b.lead.work?.since || now) || String(a.lead.id).localeCompare(String(b.lead.id)));
  const plan = project.lanes.running[0];
  const main = active[0];
  const crew = main ? main.workers.filter((s) => s.status === 'running') : [];
  const people = main ? [main.lead, ...crew, ...active.slice(1).map((t) => t.lead)] : [];
  const files = filesOf(active.flatMap((t) => [t.lead, ...t.workers]));
  const since = main?.lead.work?.since || 0;
  const task = main ? shortTask(main.lead) || (plan ? firstWords(plan.title) : '') || '작업 중' : plan ? firstWords(plan.title) : '';
  const view = {
    key: project.path, slug: project.slug, label: project.label, registered: project.registered, alias: project.alias,
    working: Boolean(main || plan),
    task,
    full: main ? (main.lead.work ? headlineOf(main.lead) : '') : plan ? plain(plan.title) : '',
    since: since || (plan && !main ? plan.updated : 0),
    last: Math.max(0, ...tasks.map((t) => t.updated), ...project.data.plans.map((p) => p.updated || 0)),
    agents: people.map((s, i) => ({id: s.id, lead: !s.parent || i === 0, child: i > 0 && crew.includes(s), name: i === 0 || !crew.includes(s) ? s.engine : s.name, full: headlineOf(s)})),
    files,
    history: historyOf(tasks, now),
  };
  if (plan && !view.history.some((h) => h.to >= now)) view.history.push({from: Math.max(now - HISTORY_SPAN, Math.min(now, plan.updated || now)), to: now, task, now: true});
  return view;
}

export const ago = (seconds, now) => (seconds ? when(seconds, now) : '쉬는 중');
export function minutesText(since, now = Date.now() / 1000) {
  if (!since) return '';
  const m = Math.floor(Math.max(0, now - since) / 60);
  return m < 1 ? '방금' : m < 60 ? m + '분' : Math.floor(m / 60) + '시간 ' + (m % 60) + '분';
}
