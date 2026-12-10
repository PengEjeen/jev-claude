// Pure data derivation. Every project is scoped by its exact path: nothing here ever merges two projects.
import {baseName, isFailureEvent} from './fmt.js';

const IGNORED_PREFIXES = ['/tmp/'];

export const LANES = [
  {id: 'review-pending', label: '검토 대기', hint: 'Opus 검토를 기다리는 기획'},
  {id: 'reviewed', label: '검토 완료', hint: '승인되어 실행할 수 있는 기획'},
  {id: 'running', label: '실행 중', hint: '에이전트가 구현·검증 중'},
  {id: 'done', label: '완료', hint: '구현 또는 검증이 끝남'},
  {id: 'needs-revision', label: '수정 필요', hint: '검토에서 수정 요청 — 명세를 고쳐 다시 제출'},
  {id: 'failed', label: '실패', hint: '실행 실패 또는 중단'},
  {id: 'other', label: '기타', hint: '알 수 없는 상태'},
];

export function laneOf(plan) {
  switch (plan.status) {
    case 'review-pending': case 'reviewing': return 'review-pending';
    case 'queued': return plan.reviewed ? 'reviewed' : 'review-pending';
    case 'reviewed': return 'reviewed';
    case 'running': return 'running';
    case 'session_ended': case 'verification_ended': case 'complete': case 'done': return 'done';
    case 'needs-revision': return 'needs-revision';
    case 'failed': case 'stopped': case 'verification_failed': case 'verification_no_verdict': return 'failed';
    default: return 'other';
  }
}

export const isIgnored = (path) => IGNORED_PREFIXES.some((prefix) => String(path).startsWith(prefix));

// cyrb53: small, well-distributed 53-bit string hash (no dependencies).
function hash53(text) {
  let h1 = 0xdeadbeef;
  let h2 = 0x41c6ce57;
  for (let i = 0; i < text.length; i += 1) {
    const ch = text.charCodeAt(i);
    h1 = Math.imul(h1 ^ ch, 2654435761);
    h2 = Math.imul(h2 ^ ch, 1597334677);
  }
  h1 = Math.imul(h1 ^ (h1 >>> 16), 2246822507) ^ Math.imul(h2 ^ (h2 >>> 13), 3266489909);
  h2 = Math.imul(h2 ^ (h2 >>> 16), 2246822507) ^ Math.imul(h1 ^ (h1 >>> 13), 3266489909);
  return (4294967296 * (2097151 & h2) + (h1 >>> 0)).toString(16).padStart(14, '0');
}

// Slugs depend only on the project itself, never on list order or on which other projects exist:
// registered projects use their (server-unique) alias; everything else is "<folder>~<hash of the full path>".
// A '~' cannot appear in an alias, so the two families never collide, and nothing can be called "overview".
export function slugFor(path, alias) {
  const folder = (baseName(path).replace(/[^A-Za-z0-9가-힣_-]+/g, '-').replace(/^-+|-+$/g, '') || 'project').slice(0, 40);
  if (alias && alias !== 'overview') return alias;
  return (alias ? 'overview' : folder) + '~' + hash53(path).slice(0, 10);
}

export function buildModel(snap, ctl) {
  const registered = Array.isArray(snap.registered) ? snap.registered : [];
  const known = new Map(); // path -> {path, alias}
  const addProject = (path, alias) => {
    if (!path || typeof path !== 'string') return;
    if (!alias && isIgnored(path)) return;
    if (!known.has(path)) known.set(path, {path, alias: alias || ''});
    else if (alias) known.get(path).alias = alias;
  };
  for (const item of registered) addProject(item.path, item.name);
  const registeredCount = known.size;
  for (const s of snap.sessions || []) addProject(s.project);
  for (const p of snap.processes || []) addProject(p.project);
  for (const p of snap.plans || []) addProject(p.cwd);
  for (const e of snap.events || []) addProject(e.project);

  const entries = [...known.values()];
  const names = entries.map((p) => p.alias || baseName(p.path));
  entries.forEach((p, i) => {
    const dupes = names.filter((n) => n === names[i]).length > 1;
    p.label = dupes ? names[i] + ' (' + p.path.split('/').filter(Boolean).slice(-2).join('/') + ')' : names[i];
    p.registered = Boolean(p.alias);
  });
  const ordered = entries.slice(0, registeredCount).concat(entries.slice(registeredCount).sort((a, b) => a.label.localeCompare(b.label, 'ko')));
  const seen = new Set();
  for (const p of ordered) {
    p.slug = slugFor(p.path, p.alias);
    if (seen.has(p.slug)) p.slug += '-' + hash53(p.path + '#').slice(0, 6); // astronomically unlikely 40-bit clash
    seen.add(p.slug);
  }

  const buckets = new Map(ordered.map((p) => [p.path, {sessions: [], events: [], plans: [], processes: []}]));
  let unattributed = 0;
  for (const s of snap.sessions || []) (buckets.get(s.project) || {sessions: {push() { unattributed += 1; }}}).sessions.push(s);
  for (const e of snap.events || []) buckets.get(e.project)?.events.push(e);
  for (const p of snap.plans || []) buckets.get(p.cwd)?.plans.push(p);
  for (const p of snap.processes || []) buckets.get(p.project)?.processes.push(p);

  const projects = ordered.map((project) => {
    const data = buckets.get(project.path);
    return Object.assign(project, summarize(data, snap.usage?.projects?.[project.path]), {data});
  });
  return {projects, bySlug: new Map(projects.map((p) => [p.slug, p])), byPath: new Map(projects.map((p) => [p.path, p])), unattributed};
}

export function routeHealth(events) {
  const routes = events.filter((e) => e.kind === 'route').sort((a, b) => b.updated - a.updated);
  const recent = routes.slice(0, 50);
  const counts = {};
  for (const e of recent) {
    const key = ['jev', 'fallback', 'shortcut', 'cache'].includes(e.source) ? e.source : 'other';
    counts[key] = (counts[key] || 0) + 1;
  }
  const last3 = routes.slice(0, 3);
  const outage = last3.length === 3 && last3.every((e) => e.source === 'fallback');
  const lastFail = routes.find((e) => isFailureEvent(e));
  const reason = (outage ? last3.find((e) => typeof e.failure === 'string' && e.failure)?.failure : '') || (lastFail?.failure || '');
  const fallbackShare = recent.length ? (counts.fallback || 0) / recent.length : 0;
  let state = 'none';
  if (recent.length) state = outage ? 'bad' : fallbackShare >= 0.5 ? 'warn' : 'ok';
  return {routes, recent, counts, outage, reason, lastFail, state, fallbackShare, total: recent.length};
}

function summarize(data, usage) {
  const lanes = Object.fromEntries(LANES.map((l) => [l.id, []]));
  for (const plan of data.plans) lanes[laneOf(plan)].push(plan);
  for (const list of Object.values(lanes)) list.sort((a, b) => (b.updated || 0) - (a.updated || 0));
  const running = data.sessions.filter((s) => s.status === 'running');
  const failedSessions = data.sessions.filter((s) => s.status === 'failed');
  const failedEvents = data.events.filter((e) => isFailureEvent(e));
  const failedPlans = lanes.failed;
  const health = routeHealth(data.events);
  const failures = failedSessions.length + failedEvents.length + failedPlans.length;
  const planWork = lanes.running.length;
  const pending = lanes['review-pending'].length + lanes.reviewed.length + lanes['needs-revision'].length;
  let state = 'idle';
  if (running.length || planWork) state = 'running';
  else if (failures) state = 'failed';
  else if (pending) state = 'pending';
  return {lanes, running, failedSessions, failedEvents, failures, pending, health, state, usage: usage || null};
}

export function agentStats(events) {
  const stats = new Map();
  for (const e of events) {
    const key = String(e.agent || '').toLowerCase();
    if (!key) continue;
    const t = stats.get(key) || {name: e.agent, last: 0, models: new Set(), ok: 0, fail: 0, lastFail: null, source: ''};
    if (e.updated > t.last) {
      t.last = e.updated;
      t.source = e.source || t.source;
    }
    if (e.model) t.models.add(e.model);
    if (isFailureEvent(e)) {
      t.fail += 1;
      if (!t.lastFail || e.updated > t.lastFail.updated) t.lastFail = e;
    } else {
      t.ok += 1;
    }
    stats.set(key, t);
  }
  return stats;
}

// Latest activity first; used by the feed and overview.
export function activityItems(data, labelOf) {
  const items = [];
  const seen = new Map();
  for (const e of data.events) {
    const base = ['ev', e.session, e.updated, e.kind, e.agent, e.stage].join('|');
    const n = (seen.get(base) || 0) + 1;
    seen.set(base, n);
    items.push({id: base + '|' + n, at: e.updated, type: 'JEV', event: e});
  }
  for (const s of data.sessions) items.push({id: 'ss|' + s.id, at: s.updated, type: s.engine, session: s});
  for (const p of data.plans) items.push({id: 'pl|' + p.id, at: p.updated, type: '기획', plan: p});
  items.sort((a, b) => b.at - a.at);
  return items;
}

export function sessionTree(sessions) {
  const byId = new Map(sessions.map((s) => [s.id, s]));
  const children = new Map();
  for (const s of sessions) {
    const parent = s.parent && byId.has(s.parent) ? s.parent : '';
    if (!children.has(parent)) children.set(parent, []);
    children.get(parent).push(s);
  }
  const rank = {running: 0, unconfirmed: 1, failed: 2};
  const sorter = (a, b) => (rank[a.status] ?? 3) - (rank[b.status] ?? 3) || b.updated - a.updated;
  const out = [];
  const visit = (parent, depth, lineage) => {
    for (const s of (children.get(parent) || []).sort(sorter)) {
      if (lineage.has(s.id)) continue;
      out.push({session: s, depth});
      visit(s.id, depth + 1, new Set([...lineage, s.id]));
    }
  };
  visit('', 0, new Set());
  return out;
}
