// 에이전트 tab: lead Claude Code -> JEV router -> agents, config summary, sessions (execution graph), processes.
import {headlineOf} from './map-data.js';
import {h, fill, reconcile, setText, setAttr, setHidden, setClass, whenChanged, svgIcon} from './dom.js';
import {S, canControlPath, control, trackOpen} from './core.js';
import {renderActions, badge, emptyState} from './widgets.js';
import {agentStats, sessionTree} from './model.js';
import {statusLabel, timeOf, when, routeSummary, resultOf, baseName, isFailureEvent} from './fmt.js';

let built = null;
const inflight = new Set();
const CONFIG_REFRESH_MS = 20000;

async function loadConfig(path) {
  if (inflight.has(path)) return;
  inflight.add(path);
  try {
    const response = await fetch('/api/project?path=' + encodeURIComponent(path), {cache: 'no-store'});
    if (!response.ok) throw new Error(String(response.status));
    S.configs.set(path, {ok: true, data: await response.json(), at: Date.now()});
  } catch {
    S.configs.set(path, {ok: false, data: null, at: Date.now()});
  } finally {
    inflight.delete(path);
    S.render();
  }
}

function section(id, title, hint) {
  return h('section', {class: 'card', id, 'aria-labelledby': id + '-h'},
    h('div', {class: 'card-head'}, h('h2', {id: id + '-h'}, title), hint ? h('p', {class: 'muted small'}, hint) : null));
}

function build(panel) {
  const lead = h('div', {class: 'node node-lead', testid: 'node-lead'}, h('span', {class: 'node-role'}, '리드'), h('strong', null, 'Claude Code'), h('span', {class: 'node-body'}));
  const router = h('div', {class: 'node node-router', testid: 'node-router'}, h('span', {class: 'node-role'}, '라우터'), h('strong', null, 'JEV 라우터'), h('span', {class: 'node-body'}),
    h('div', {class: 'seg', role: 'img'}), h('p', {class: 'seg-legend small'}));
  const grid = h('ul', {class: 'agent-grid', testid: 'agent-grid'});
  const diagram = h('div', {class: 'diagram'}, lead, h('span', {class: 'arrow', 'aria-hidden': 'true'}), router,
    h('div', {class: 'node-agents'}, h('span', {class: 'node-role'}, '에이전트'), grid, h('p', {class: 'agent-empty muted small'})));
  const comp = section('ag-comp', '에이전트 구성', '리드 Claude Code가 JEV 라우터를 거쳐 각 에이전트에 일을 맡깁니다. 이 프로젝트의 .claude 설정과 사용자 에이전트를 읽기 전용으로 보여 줍니다.');
  comp.append(diagram);
  const settings = section('ag-settings', '설정 요약', '명령·환경변수·규칙 내용은 표시하지 않고 개수만 보여 줍니다.');
  settings.append(h('ul', {class: 'tiles', id: 'ag-tiles'}), h('div', {id: 'ag-lists', class: 'lists'}));
  const sessions = section('ag-sessions', '실행 그래프 · 세션', '리드 세션과 서브에이전트를 부모-자식 순서로 보여 줍니다. 행을 눌러 최근 라우팅 이벤트를 봅니다.');
  sessions.append(h('ul', {class: 'session-list', testid: 'session-list'}), h('p', {class: 'muted session-empty'}));
  const procs = section('ag-procs', '열린 프로세스', '이 프로젝트에서 실행 중인 claude/codex 프로세스입니다.');
  procs.append(h('ul', {class: 'proc-list'}), h('p', {class: 'muted proc-empty'}));
  panel.append(comp, sessions, procs, settings);
  built = {comp, lead, router, grid, settings, sessions, procs, diagramEmpty: diagram.querySelector('.agent-empty')};
  return built;
}

function collectAgents(project, cfg) {
  const stats = agentStats(project.data.events);
  const runningNames = new Set(project.data.sessions.filter((s) => s.status === 'running').map((s) => String(s.name).toLowerCase()));
  const cards = [];
  const seen = new Set();
  for (const agent of cfg ? cfg.agents : []) {
    const key = String(agent.name).toLowerCase();
    seen.add(key);
    cards.push({id: project.path + '|cfg:' + agent.scope + ':' + key, agent, stat: stats.get(key), running: runningNames.has(key)});
  }
  for (const [key, stat] of stats) {
    if (!seen.has(key)) cards.push({id: project.path + '|evt:' + key, agent: {name: stat.name, scope: 'event', tools: [], description: '', role: '', model: '', file: ''}, stat, running: runningNames.has(key)});
  }
  for (const s of project.data.sessions) {
    const key = String(s.name).toLowerCase();
    if (s.engine === 'Codex' && s.name && !seen.has(key) && !stats.has(key) && !cards.some((c) => c.id === project.path + '|ses:' + key)) {
      cards.push({id: project.path + '|ses:' + key, agent: {name: s.name, scope: 'session', tools: [], description: '', role: '', model: s.model || '', file: ''}, stat: null, running: runningNames.has(key)});
    }
  }
  return cards;
}

const SCOPE_TEXT = {project: '프로젝트', user: '사용자', event: '이벤트에서 발견', session: '세션에서 발견'};

function makeAgentCard() {
  const state = h('span', {class: 'agent-state'});
  const dl = h('dl', {class: 'kv'});
  const def = h('details', {class: 'definition'}, h('summary', null, '정의 보기'), h('div', {class: 'def-body'}));
  return h('li', {class: 'agent-card', testid: 'agent-card'},
    h('div', {class: 'agent-head'}, h('strong', {class: 'agent-name'}), h('span', {class: 'scope'}), state),
    h('p', {class: 'agent-role small'}), h('p', {class: 'agent-desc small'}), dl, h('p', {class: 'agent-fail small', hidden: true}), def);
}

function updateAgentCard(li, card) {
  const {agent, stat, running} = card;
  const [head, role, desc, dl, fail, def] = li.children;
  setText(head.children[0], agent.name);
  setText(head.children[1], SCOPE_TEXT[agent.scope] || agent.scope);
  const st = running ? ['running', '실행 중'] : stat && stat.fail ? ['bad', '실패 ' + stat.fail] : stat ? ['ok', '정상'] : ['idle', '기록 없음'];
  const stateEl = head.children[2];
  whenChanged(stateEl, 's', st, () => stateEl.replaceChildren(badge(st[1], st[0] === 'running' ? 'ok' : st[0], st[0] === 'running' ? 'play' : st[0] === 'bad' ? 'x' : st[0] === 'ok' ? 'check' : null)));
  setAttr(li, 'data-state', st[0]);
  setText(role, agent.role || agent.description || '역할 설명이 없습니다.');
  setText(desc, agent.role && agent.description ? agent.description : '');
  setHidden(desc, !(agent.role && agent.description));
  const models = agent.model || (stat ? [...stat.models].join(', ') : '') || '모델 미지정';
  const tools = (agent.tools || []);
  whenChanged(dl, 'kv', [models, tools, stat && [stat.last, stat.ok, stat.fail]], () => {
    dl.replaceChildren(
      h('dt', null, '모델'), h('dd', null, models),
      h('dt', null, '도구'), h('dd', null, tools.length ? h('span', {class: 'chips'}, ...tools.slice(0, 8).map((t) => h('span', {class: 'chip'}, t)), tools.length > 8 ? h('span', {class: 'chip muted'}, '+' + (tools.length - 8)) : null) : '제한 없음/미기재'),
      h('dt', null, '마지막 실행'), h('dd', null, stat ? when(stat.last) + ' (' + timeOf(stat.last) + ')' : '기록 없음'),
      h('dt', null, '성공/실패'), h('dd', null, stat ? h('span', null, h('span', {class: 'ok-text'}, String(stat.ok)), ' / ', h('span', {class: stat.fail ? 'bad-text' : ''}, String(stat.fail))) : '–'));
  });
  const lastFail = stat && stat.lastFail;
  setHidden(fail, !lastFail);
  if (lastFail) setText(fail, '최근 실패 사유: ' + (resultOf(lastFail).reason || '기록 없음') + ' (' + when(lastFail.updated) + ')');
  if (!def.__tracked) { def.__tracked = true; trackOpen(def, 'def:' + card.id); }
  whenChanged(def.lastChild, 'd', [agent], () => {
    fill(def.lastChild, 
      agent.file ? h('p', null, h('b', null, '파일 '), h('code', null, agent.file)) : null,
      agent.description ? h('p', null, h('b', null, '설명 '), agent.description) : null,
      agent.role ? h('p', null, h('b', null, '역할(첫 줄) '), agent.role) : null,
      tools.length ? h('p', null, h('b', null, '도구 '), tools.join(', ')) : null,
      h('p', {class: 'muted small'}, '서버가 읽은 정의 요약입니다. 전체 지침은 해당 파일에서 확인하세요.'));
  });
}

const isConfigurable = (project) => project.registered || project.data.sessions.length > 0;

function renderDiagram(project, cfg, configurable) {
  const b = built;
  const roots = project.data.sessions.filter((s) => s.engine === 'Claude' && !s.parent);
  const runningRoots = roots.filter((s) => s.status === 'running');
  const lead = runningRoots[0] || roots[0];
  whenChanged(b.lead.lastChild, 'lead', [roots.length, runningRoots.length, lead && [lead.status, lead.model]], () => {
    b.lead.lastChild.replaceChildren(
      lead ? badge(runningRoots.length ? '실행 중 ' + runningRoots.length : statusLabel(lead.status), runningRoots.length ? 'ok' : 'neutral', runningRoots.length ? 'play' : null) : badge('기록 없음', 'neutral'),
      h('span', {class: 'muted small'}, lead ? (lead.model || '모델 미확인') + ' · 리드 세션 ' + roots.length + '개' : '최근 24시간 리드 세션이 없습니다'));
  });
  const hl = project.health;
  const forks = project.data.events.filter((e) => e.kind === 'fork').length;
  const lat = hl.routes.map((e) => e.latencyMs).filter((v) => typeof v === 'number');
  const avg = lat.length ? Math.round(lat.reduce((a, c) => a + c, 0) / lat.length) + ' ms' : '–';
  whenChanged(b.router.lastChild.previousSibling.previousSibling, 'r', [hl.routes.length, forks, avg], () => {
    b.router.lastChild.previousSibling.previousSibling.replaceChildren(
      h('span', {class: 'muted small'}, '요청 ' + hl.routes.length + '건 · 위임 ' + forks + '건 · 평균 ' + avg));
  });
  const seg = b.router.querySelector('.seg');
  const legend = b.router.querySelector('.seg-legend');
  const order = ['jev', 'fallback', 'shortcut', 'cache', 'other'];
  const parts = order.filter((k) => hl.counts[k]).map((k) => [k, hl.counts[k], Math.round((hl.counts[k] * 100) / hl.total)]);
  reconcile(seg, parts, (p) => p[0], (p) => h('i', {data: {src: p[0]}}), (node, p) => node.style.setProperty('--w', (p[1] * 100) / hl.total + '%'));
  setAttr(seg, 'aria-label', '라우팅 출처 비율: ' + (parts.map((p) => p[0] + ' ' + p[2] + '%').join(', ') || '데이터 없음'));
  setText(legend, parts.length ? parts.map((p) => p[0] + ' ' + p[2] + '%').join(' · ') + ' (최근 ' + hl.total + '건)' : '라우팅 기록 없음');
  setAttr(b.router, 'data-state', hl.state);

  const cards = collectAgents(project, cfg);
  reconcile(b.grid, cards, (c) => c.id, makeAgentCard, updateAgentCard);
  const entry = S.configs.get(project.path);
  setText(b.diagramEmpty, cards.length ? '' : entry ? (cfg ? '이 프로젝트에 구성된 에이전트가 없습니다. .claude/agents 에 에이전트를 추가하면 여기에 나타납니다.' : '설정을 읽지 못했습니다.') : !configurable ? '등록되지 않은 프로젝트라 에이전트 설정을 읽지 않습니다. 서버를 --project 별칭=경로 로 시작하거나 이 프로젝트에서 세션을 시작하세요.' : '설정을 읽는 중…');
  setHidden(b.diagramEmpty, Boolean(cards.length));
}

function renderSettings(project, cfg) {
  const tiles = document.getElementById('ag-tiles');
  const lists = document.getElementById('ag-lists');
  const st = cfg ? cfg.settings : {files: [], hooks: {}, permissions: {}};
  const hookTotal = Object.values(st.hooks).reduce((a, c) => a + c, 0);
  const items = cfg ? [
    {key: 'hooks', label: 'Hook', value: hookTotal + '개'},
    {key: 'perm', label: '권한 규칙', value: ['allow', 'ask', 'deny'].map((k) => k + ' ' + (st.permissions[k] || 0)).join(' · ')},
    {key: 'skills', label: '스킬', value: cfg.skills.length + '개'},
    {key: 'mcp', label: 'MCP 서버', value: cfg.mcp.length + '개'},
    {key: 'files', label: '설정 파일', value: st.files.length ? st.files.join(', ') : '없음'},
  ] : [{key: 'none', label: '설정', value: !isConfigurable(project) ? '등록되지 않음' : S.configs.has(project.path) ? '읽지 못했습니다' : '읽는 중…'}];
  reconcile(tiles, items, (i) => i.key, (i) => h('li', {class: 'tile'}, h('span', {class: 'k'}), h('b', {class: 'v'})), (li, i) => { setText(li.firstChild, i.label); setText(li.lastChild, i.value); });
  whenChanged(lists, 'l', [project.path, cfg && [st.hooks, cfg.skills, cfg.mcp]], () => {
    const group = (title, rows, empty) => h('div', {class: 'chip-group'}, h('h3', null, title + ' (' + rows.length + ')'),
      rows.length ? h('ul', {class: 'chips'}, ...rows.map((r) => h('li', {class: 'chip', title: r[1] || null}, r[0] + (r[1] ? ' · ' + r[1] : '')))) : h('p', {class: 'muted small'}, empty));
    lists.replaceChildren(...(cfg ? [
      group('Hook 이벤트', Object.entries(st.hooks).map(([e, n]) => [e, n + '개']), '등록된 hook이 없습니다.'),
      group('프로젝트 스킬', cfg.skills.map((k) => [k.name, k.description]), '프로젝트 스킬이 없습니다.'),
      group('MCP 서버', cfg.mcp.map((k) => [k.name, k.type]), '프로젝트 MCP 서버가 없습니다.'),
    ] : []));
  });
}

function renderSessions(project) {
  const list = built.sessions.querySelector('.session-list');
  const empty = built.sessions.querySelector('.session-empty');
  const rows = sessionTree(project.data.sessions);
  const byId = new Map(project.data.sessions.map((s) => [s.id, s]));
  const plans = new Map(project.data.plans.map((p) => [p.id, p]));
  setText(empty, rows.length ? '' : '최근 24시간 세션이 없습니다. Claude Code 또는 Codex 세션을 시작하면 여기에 나타납니다.');
  setHidden(empty, Boolean(rows.length));
  reconcile(list, rows, (r) => r.session.id,
    () => {
      const toggle = h('button', {type: 'button', class: 'sr-toggle', testid: 'session-toggle', 'aria-expanded': 'false'}, svgIcon('play', 12), h('strong'), h('span', {class: 'tag'}));
      return h('li', {class: 'session-row', testid: 'session-row'},
        h('div', {class: 'srow'}, toggle, h('span', {class: 'sr-doing small muted'}), h('span', {class: 'sr-status'}), h('span', {class: 'sr-model small mono'}), h('time', {class: 'small mono muted'})),
        h('div', {class: 'sr-detail', hidden: true}));
    },
    (li, {session: s, depth}) => {
      const [srow, detail] = li.children;
      const [toggle, doing, status, model, time] = srow.children;
      const events = project.data.events.filter((e) => e.session === s.id).sort((a, b) => b.updated - a.updated);
      const last = events[0];
      const plan = plans.get(s.id);
      li.style.setProperty('--depth', String(depth));
      setAttr(li, 'data-status', s.status);
      setAttr(li, 'data-session', s.id);
      const [, name, tag] = toggle.childNodes;
      setText(name, s.name);
      setText(tag, s.engine + (s.parent && byId.has(s.parent) ? ' · 서브에이전트' : ''));
      setAttr(tag, 'data-engine', s.engine);
      const what = s.work?.title || s.work?.request ? headlineOf(s) + ' · ' : '';
      setText(doing, what + (last ? [last.agent, last.stage, resultOf(last).label].filter(Boolean).join(' · ') + ' (' + events.length + '건)' + (plan ? ' · 기획 “' + plan.title + '”' : '') : plan ? '기획 “' + plan.title + '”' : 'JEV 이벤트 없음'));
      whenChanged(status, 'st', s.status, () => status.replaceChildren(badge(statusLabel(s.status), s.status === 'running' ? 'ok' : s.status === 'failed' ? 'bad' : s.status === 'complete' ? 'neutral' : 'warn', s.status === 'running' ? 'play' : s.status === 'failed' ? 'x' : null)));
      setText(model, s.model || '–');
      setText(time, when(s.updated));
      const id = 'sess:' + s.id;
      setAttr(detail, 'id', 'sd-' + s.id);
      setAttr(toggle, 'aria-controls', 'sd-' + s.id);
      const open = S.open.has(id);
      setAttr(toggle, 'aria-expanded', String(open));
      toggle.dataset.sid = id;
      if (!toggle.__bound) {
        toggle.__bound = true;
        toggle.addEventListener('click', () => {
          if (S.open.has(toggle.dataset.sid)) S.open.delete(toggle.dataset.sid);
          else S.open.add(toggle.dataset.sid);
          S.render();
        });
      }
      setHidden(detail, !open);
      if (open) {
        whenChanged(detail, 'd', [events.slice(0, 10), s.updated], () => {
          detail.replaceChildren(events.length ? h('table', null, h('caption', {class: 'sr'}, '이 세션의 최근 라우팅 이벤트'),
            h('thead', null, h('tr', null, ...['시각', '에이전트', '모델', '단계', '결과'].map((t) => h('th', {scope: 'col'}, t)))),
            h('tbody', null, ...events.slice(0, 10).map((e) => {
              const r = resultOf(e);
              return h('tr', null, h('td', {class: 'mono'}, timeOf(e.updated)), h('td', null, e.agent || '–'), h('td', null, e.model || '–'), h('td', null, e.stage || e.kind || '–'),
                h('td', {data: {tone: r.tone}}, r.label + (r.reason ? ' · ' + r.reason : '')));
            }))) : h('p', {class: 'muted'}, '이 세션의 라우팅 이벤트가 없습니다.'));
        });
      }
    });
}

function renderProcesses(project) {
  const list = built.procs.querySelector('.proc-list');
  const empty = built.procs.querySelector('.proc-empty');
  const procs = project.data.processes;
  setText(empty, procs.length ? '' : '이 프로젝트에서 열려 있는 claude/codex 프로세스가 없습니다.');
  setHidden(empty, Boolean(procs.length));
  const allowed = canControlPath(project.path);
  reconcile(list, procs, (p) => p.pid,
    () => h('li', {class: 'proc', testid: 'process-row'}, h('span', {class: 'tag'}), h('span', {class: 'mono'}), h('span', {class: 'muted small proc-cwd'}),
      h('span', {class: 'proc-actions'}, h('span', {class: 'actions'}), h('span', {class: 'muted small ro-note'}, '읽기 전용'))),
    (li, p) => {
      const [tag, pid, cwd, actions] = li.children;
      setText(tag, p.engine);
      setAttr(tag, 'data-engine', p.engine);
      setText(pid, 'PID ' + p.pid);
      setText(cwd, baseName(p.project));
      const specs = allowed ? [{key: 'stop:' + p.pid, label: '중지', variant: 'danger', icon: 'stop', confirm: 'PID ' + p.pid + ' 프로세스를 종료(SIGTERM)합니다.',
        done: 'PID ' + p.pid + ' 에 종료 신호를 보냈습니다.', run: () => control({action: 'stop_process', pid: String(p.pid)})}] : [];
      renderActions(actions.firstChild, specs);   // the only render path: no specs when control is off
      setHidden(actions.lastChild, allowed);       // the read-only label is the mirror image of the button
    });
}

export function renderAgents(project) {
  const panel = document.getElementById('panel-agents');
  if (!built) build(panel);
  const entry = S.configs.get(project.path);
  // The server only serves config for registered projects or ones with sessions; asking for others would 404.
  const configurable = isConfigurable(project);
  if (configurable && (!entry || Date.now() - entry.at > CONFIG_REFRESH_MS)) loadConfig(project.path);
  const cfg = entry && entry.ok ? entry.data : null;
  renderDiagram(project, cfg, configurable);
  renderSessions(project);
  renderProcesses(project);
  renderSettings(project, cfg);
}

export {isFailureEvent, routeSummary};
