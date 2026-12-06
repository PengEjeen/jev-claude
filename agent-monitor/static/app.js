// Entry point: routing (#/<project>/<tab>), polling, tabs, theme, feed toggle.
import {setText, setAttr, setHidden, setClass, reconcile, h} from './dom.js';
import {S, TABS, applyFocus, refreshControl, say, controllerAvailable} from './core.js';
import {buildModel} from './model.js';
import {timeOf} from './fmt.js';
import {renderTopbar, renderRail, renderNow, renderFeed, renderOverview, currentProject, hrefFor} from './shell.js';
import {renderChat} from './chat.js';
import {renderBoard} from './board.js';
import {renderAgents} from './agents.js';
import {renderActivity} from './activity.js';
import {renderUsage} from './usage.js';
import {initLogs, closeLog} from './logs.js';
import {renderAutomation, bindAutomation} from './automation.js';

const $ = (id) => document.getElementById(id);
const RENDERERS = {chat: renderChat, plan: renderBoard, agents: renderAgents, activity: renderActivity, usage: renderUsage};
const store = {
  get(key) { try { return localStorage.getItem(key); } catch { return null; } },
  set(key, value) { try { localStorage.setItem(key, value); } catch { /* private mode */ } },
};

// ------------------------------------------------------------------ control key from #control=KEY (memory only)
let lastRouteHash = '';
// Consume a #control=KEY hash (at load and whenever it is set later): validate, keep in memory, strip it from the URL.
function consumeControlHash() {
  if (!/(^#|&)control=/.test(location.hash)) return false;
  const key = new URLSearchParams(location.hash.slice(1)).get('control') || '';
  history.replaceState(null, '', location.pathname + location.search + lastRouteHash);
  if (['127.0.0.1', 'localhost'].includes(location.hostname) && /^[a-zA-Z0-9_-]{32,128}$/.test(key)) {
    S.key = key;
    S.keyRejected = false;
    return true;
  }
  say('주소의 제어 키 형식이 올바르지 않아 무시했습니다.', true);
  return false;
}
consumeControlHash();

// ------------------------------------------------------------------ routing
function parseRoute() {
  try {
    const parts = location.hash.replace(/^#\/?/, '').split('/').filter(Boolean).map(decodeURIComponent);
    return {slug: parts[0] || '', tab: parts[1] || ''};
  } catch {
    return {slug: 'overview', tab: ''};   // malformed escape such as #/%E0: show the overview instead of throwing
  }
}

function resolveRoute() {
  const {slug, tab} = parseRoute();
  const fallbackTab = controllerAvailable() ? 'chat' : 'plan';
  if (slug === 'overview') return {kind: 'overview', slug: '', tab: S.route.tab};
  const project = S.model.bySlug.get(slug);
  if (project) return {kind: 'project', slug, tab: TABS.some((t) => t.id === tab) ? tab : S.route.kind === 'project' ? S.route.tab : fallbackTab};
  if (!slug) {
    // No hash: reopen where the user left off, otherwise start on the overview (who is doing what, everywhere).
    const saved = (store.get('jev.route') || '').replace(/^#\/?/, '').split('/');
    const last = S.model.bySlug.get(saved[0]);
    if (last) return {kind: 'project', slug: last.slug, tab: TABS.some((t) => t.id === saved[1]) ? saved[1] : fallbackTab};
    return {kind: 'overview', slug: '', tab: fallbackTab};
  }
  return {kind: 'overview', slug: '', tab: S.route.tab};
}

function go(hash) {
  if (location.hash === hash) S.render();
  else location.hash = hash;
}

// ------------------------------------------------------------------ tabs (workspace)
function buildTabs() {
  const tablist = $('tabs');
  tablist.append(...TABS.map((tab) => h('button', {type: 'button', role: 'tab', id: 'tab-' + tab.id, class: 'tab', testid: 'tab-' + tab.id, 'aria-controls': 'panel-' + tab.id, tabindex: '-1', 'aria-selected': 'false', data: {tab: tab.id}},
    h('span', {class: 'tab-label'}, tab.label), h('span', {class: 'tab-count', hidden: true}))));
  tablist.addEventListener('click', (event) => {
    const tab = event.target.closest('[role=tab]');
    const project = currentProject();
    if (tab && project) go(hrefFor(project, tab.dataset.tab));
  });
  tablist.addEventListener('keydown', (event) => {
    const tabs = [...tablist.querySelectorAll('[role=tab]')];
    const index = tabs.indexOf(document.activeElement);
    const project = currentProject();
    if (index < 0 || !project) return;
    const target = {ArrowRight: index + 1, ArrowLeft: index - 1, Home: 0, End: tabs.length - 1}[event.key];
    if (target === undefined) return;
    event.preventDefault();
    const next = tabs[(target + tabs.length) % tabs.length];
    go(hrefFor(project, next.dataset.tab));
    next.focus();
  });
}

function renderTabs(project) {
  const counts = {
    plan: project.pending ? [String(project.pending), 'info', '검토·실행 대기 기획 ' + project.pending + '건'] : null,
    agents: project.running.length ? [String(project.running.length), 'ok', '실행 중 에이전트 ' + project.running.length + '개'] : null,
    activity: project.failures ? [String(project.failures), 'bad', '실패 ' + project.failures + '건'] : null,
  };
  for (const tab of $('tabs').children) {
    const id = tab.dataset.tab;
    const on = id === S.route.tab;
    setAttr(tab, 'aria-selected', String(on));
    setAttr(tab, 'tabindex', on ? '0' : '-1');
    const badge = tab.lastChild;
    const c = counts[id];
    setHidden(badge, !c);
    if (c) {
      setText(badge, c[0]);
      setAttr(badge, 'data-tone', c[1]);
      setAttr(badge, 'aria-label', c[2]);
    }
    setHidden($('panel-' + id), !on);
  }
}

// ------------------------------------------------------------------ rail keyboard (project tablist)
function bindRail() {
  const list = $('rail-list');
  list.addEventListener('keydown', (event) => {
    const tabs = [...list.querySelectorAll('[role=tab]')];
    const index = tabs.indexOf(document.activeElement);
    if (index < 0) return;
    const step = {ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1}[event.key];
    const target = step !== undefined ? index + step : event.key === 'Home' ? 0 : event.key === 'End' ? tabs.length - 1 : undefined;
    if (target === undefined) return;
    event.preventDefault();
    const next = tabs[(target + tabs.length) % tabs.length];
    go(next.getAttribute('href'));
    next.focus();
  });
  list.addEventListener('click', (event) => {
    const a = event.target.closest('a[role=tab]');
    if (a && location.hash === a.getAttribute('href')) S.render();
  });
}

// ------------------------------------------------------------------ render
function render() {
  if (!S.snap || !S.model) return;
  S.route = resolveRoute();
  const project = currentProject();
  renderTopbar();
  renderAutomation();
  renderRail();
  const overview = S.route.kind === 'overview';
  $('app').dataset.route = overview ? 'overview' : 'project';
  setHidden($('view-overview'), !overview);
  setHidden($('view-project'), overview);
  document.title = (project ? project.label + ' · ' : '') + 'Agent Monitor';
  if (overview) {
    if (S.lastSlug) { closeLog(); S.lastSlug = ''; }
    renderOverview();
  } else {
    renderNow(project);
    renderTabs(project);
    RENDERERS[S.route.tab](project);
    store.set('jev.route', hrefFor(project));
    if (S.lastSlug !== project.slug) closeLog();
    S.lastSlug = project.slug;
  }
  renderFeed();
  applyFocus();
}

// ------------------------------------------------------------------ polling
let timer = 0;
let running = false;
let again = false;

function setConnection(state) {
  S.connection = state;
  const root = $('conn');
  if (root.dataset.state !== state) {
    root.dataset.state = state;
    setText($('conn-text'), state === 'ok' ? '연결됨' : state === 'lost' ? '연결 끊김 · 마지막 기록 표시 중' : '연결 중');
  }
  setText($('conn-time'), state === 'ok' ? timeOf(Date.now() / 1000) : '');
}

const FETCH_TIMEOUT_MS = 10000;

async function fetchStatus() {
  const controller = new AbortController();
  const abort = setTimeout(() => controller.abort(), FETCH_TIMEOUT_MS);
  try {
    // The timeout covers the headers and the body, so a hung server is reported as disconnected.
    const response = await fetch('/api/status', {cache: 'no-store', signal: controller.signal, headers: S.etag ? {'If-None-Match': S.etag} : {}});
    if (response.status === 304) return;   // unchanged snapshot: keep the data, nothing to parse
    if (!response.ok) throw new Error('status ' + response.status);
    const snap = await response.json();
    S.snap = snap;
    S.snapAt = Date.now();   // the automation age keeps counting from here while later answers are 304
    S.etag = response.headers.get('ETag') || '';
    S.model = buildModel(snap);
  } finally {
    clearTimeout(abort);
  }
}

function showRenderError(error) {
  if (error) console.error('render error', error);   // visible in the console; the connection indicator stays truthful
  const badge = $('render-error');
  setHidden(badge, !error);
  if (error) setAttr(badge, 'title', String(error && error.message ? error.message : error));
}

async function tick() {
  if (running) { again = true; return; }
  running = true;
  clearTimeout(timer);
  try {
    let connected = false;
    try {
      await fetchStatus();
      connected = true;
      setConnection('ok');
      if (S.key && S.snap.controller) {
        try { await refreshControl(); } catch (error) { if (error.status === 403) say('제어 키가 거절되었습니다. 상단의 “읽기 전용”에서 키를 다시 입력하세요.', true); }
      }
    } catch (error) {
      setConnection(S.snap ? 'lost' : 'connecting');
      if (!S.snap) setText($('conn-text'), '모니터 서버에 연결할 수 없어요');
    }
    if (connected || S.snap) {
      try {
        render();
        showRenderError(null);
      } catch (error) {
        showRenderError(error);
      }
    }
  } finally {
    running = false;
    timer = setTimeout(tick, document.hidden ? 10000 : 3000);
    if (again) { again = false; tick(); }
  }
}

// ------------------------------------------------------------------ chrome controls
function applyTheme(mode) {
  const root = document.documentElement;
  if (mode === 'light' || mode === 'dark') root.dataset.theme = mode;
  else delete root.dataset.theme;
  const label = mode === 'light' ? '밝게' : mode === 'dark' ? '어둡게' : '자동';
  setText($('theme-toggle'), '테마 ' + label);
  setAttr($('theme-toggle'), 'aria-label', '테마 전환 (현재 ' + label + ')');
}

function init() {
  initLogs();
  buildTabs();
  bindRail();
  S.render = () => { try { render(); } catch (error) { showRenderError(error); } };
  S.refresh = () => { clearTimeout(timer); tick(); };

  let theme = store.get('jev.theme') || 'auto';
  applyTheme(theme);
  $('theme-toggle').addEventListener('click', () => {
    theme = theme === 'auto' ? 'light' : theme === 'light' ? 'dark' : 'auto';
    store.set('jev.theme', theme);
    applyTheme(theme);
  });

  const stored = store.get('jev.feed');
  const wide = matchMedia('(min-width: 1100px)').matches;
  const setFeed = (open) => {
    $('app').dataset.feed = open ? 'open' : 'closed';
    setAttr($('feed-toggle'), 'aria-expanded', String(open));
  };
  setFeed(stored ? stored === 'open' : wide);
  $('feed-toggle').addEventListener('click', () => {
    const open = $('app').dataset.feed !== 'open';
    setFeed(open);
    store.set('jev.feed', open ? 'open' : 'closed');
  });

  const pop = $('control-pop');
  const mode = $('control-mode');
  const closePop = () => { setHidden(pop, true); mode.setAttribute('aria-expanded', 'false'); };
  const closeAuto = bindAutomation(closePop);
  mode.addEventListener('click', () => {
    const open = pop.hidden;
    if (open) closeAuto();
    setHidden(pop, !open);
    mode.setAttribute('aria-expanded', String(open));
    if (open) (pop.querySelector('input, button') || pop).focus?.();
  });
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && !pop.hidden) { closePop(); mode.focus(); }
  });

  $('now-toggle').addEventListener('click', () => {
    const open = $('now').dataset.open !== '1';
    $('now').dataset.open = open ? '1' : '0';
    setAttr($('now-toggle'), 'aria-expanded', String(open));
  });
  $('toast-close').addEventListener('click', () => say(''));
  window.addEventListener('hashchange', () => {
    if (consumeControlHash()) S.refresh();
    else if (!/control=/.test(location.hash)) lastRouteHash = location.hash;
    render();
  });
  document.querySelector('.skip').addEventListener('click', (event) => {
    event.preventDefault();   // the link must not change the route hash
    $('main').focus();
  });
  document.addEventListener('visibilitychange', () => { if (!document.hidden) S.refresh(); });
  tick();
}

lastRouteHash = /control=/.test(location.hash) ? '' : location.hash;
init();
