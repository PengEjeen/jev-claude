// Always-visible chrome: top bar, project rail, "now" strip, live feed and the overview page.
import {h, fill, reconcile, setText, setAttr, setHidden, setClass, whenChanged, svgIcon} from './dom.js';
import {S, controllerAvailable, controlActive, TABS, refreshControl, say} from './core.js';
import {nf, usd, timeShort, timeOf, when, baseName, statusLabel, routeSummary, resultOf, isFailureEvent, KIND_LABEL, BRIDGE_TEXT} from './fmt.js';
import {LANES, activityItems} from './model.js';
import {badge, emptyState} from './widgets.js';

const $ = (id) => document.getElementById(id);
const STATE_TEXT = {running: '실행 중', failed: '실패 있음', pending: '기획 대기', idle: '유휴'};
const STATE_ICON = {running: 'play', failed: 'x', pending: 'clock', idle: 'dot'};

export const currentProject = () => (S.route.kind === 'project' ? S.model.bySlug.get(S.route.slug) : null);
export const hrefFor = (project, tab) => '#/' + project.slug + '/' + (tab || S.route.tab);

export function pairingOf(project) {
  const ctl = S.ctl;
  const session = ctl && project.alias ? ctl.sessions.find((s) => s.project === project.alias) : null;
  if (!session) return {session: null, matched: false, visible: false, text: '', bridge: ''};
  const matched = ctl.activeChat === session.chat;
  const visible = Boolean(ctl.visibleChats?.includes(session.chat));
  return {session, matched, visible, text: matched ? '연결됨' : visible ? '앱에 대화 표시됨' : '대화 연결 필요', bridge: BRIDGE_TEXT[ctl.bridgeIssue] || ''};
}

// ------------------------------------------------------------------ top bar
export function renderTopbar() {
  const usage = S.snap.usage;
  const bar = $('usage-bar');
  const items = [];
  if (!usage) {
    items.push({key: 'na', label: '', value: '사용량 정보를 읽지 못했습니다', opt: false});
  } else {
    const t = usage.today.total;
    const projectLabel = usage.topProject ? (S.model.byPath.get(usage.topProject)?.label || baseName(usage.topProject)) : '–';
    const cost = usage.today.cost;
    const costText = cost.unpricedModels.length && !cost.usd ? '토큰만' : usd(cost.usd) + ' (추정)';
    items.push(
      {key: 'today', label: '오늘', value: '입력 ' + nf(t.in) + ' · 출력 ' + nf(t.out) + ' · 캐시 ' + nf(t.cacheRead), opt: false,
        title: '오늘 전체 계정의 Claude Code 사용량 (캐시 쓰기 ' + nf(t.cacheWrite) + ' 토큰 별도)'},
      {key: 'cost', label: '비용', value: costText, opt: false,
        title: '공개 정가 기준 추정치입니다. 캐시 쓰기는 제외' + (cost.unpricedModels.length ? ', 가격표에 없는 모델: ' + cost.unpricedModels.join(', ') : '')},
      {key: 'top', label: '최다 프로젝트', value: projectLabel, opt: true},
      {key: 'h5', label: '5시간 창', value: '출력 ' + nf(usage.last5h.total.out) + ' · ' + usage.last5h.total.calls + '회 (' + timeShort(usage.since5h) + '~)', opt: true,
        title: '요금제 한도 잔여량은 로컬에서 알 수 없어 표시하지 않습니다.'},
    );
    if (usage.partial) items.push({key: 'partial', label: '', value: '집계 중', opt: true, tone: 'warn'});
  }
  reconcile(bar, items, (i) => i.key,
    (i) => h('li', {data: {key: i.key}}, h('span', {class: 'k'}), h('b', {class: 'v'})),
    (node, i) => {
      setText(node.firstChild, i.label);
      setText(node.lastChild, i.value);
      setClass(node, 'opt', i.opt);
      setAttr(node, 'title', i.title || null);
      setAttr(node, 'data-tone', i.tone || null);
    });

  renderHealth();
  renderControlMode();
}

function healthScope() {
  const project = currentProject();
  if (project) return {kind: 'project', project, health: project.health};
  const down = S.model.projects.filter((p) => p.health.outage);
  const any = S.model.projects.some((p) => p.health.total);
  return {kind: 'all', down, state: down.length ? 'bad' : any ? 'ok' : 'none'};
}

function renderHealth() {
  const scope = healthScope();
  const pill = $('health-pill');
  const banner = $('health-banner');
  let state, text, href;
  if (scope.kind === 'project') {
    const hl = scope.health;
    state = hl.state;
    href = hrefFor(scope.project, 'activity');
    if (state === 'none') text = 'JEV 기록 없음';
    else {
      const share = (key) => Math.round(((hl.counts[key] || 0) * 100) / hl.total);
      text = state === 'bad' ? 'JEV 장애 의심 · 폴백 연속 3건' : (state === 'warn' ? 'JEV 주의 · ' : 'JEV 정상 · ') + 'jev ' + share('jev') + '% · 폴백 ' + share('fallback') + '%';
    }
  } else {
    state = scope.state;
    href = '#/overview';
    text = state === 'bad' ? 'JEV 장애 의심 · ' + scope.down.length + '개 프로젝트' : state === 'ok' ? 'JEV 정상' : 'JEV 기록 없음';
  }
  whenChanged(pill, 'pill', [state, text, href], () => {
    pill.dataset.state = state;
    pill.setAttribute('href', href);
    pill.replaceChildren(svgIcon(state === 'bad' ? 'x' : state === 'warn' ? 'warn' : state === 'ok' ? 'check' : 'dot', 14), h('span', null, text));
  });

  const lines = [];
  if (scope.kind === 'project' && scope.health.outage) {
    lines.push('JEV 라우터 장애 의심: 이 프로젝트의 최근 3건 요청이 모두 폴백으로 처리됐습니다. 사유: ' + (scope.health.reason || '기록된 사유 없음'));
  } else if (scope.kind === 'all') {
    for (const p of scope.down) lines.push('JEV 라우터 장애 의심 — ' + p.label + ': 최근 3건 모두 폴백 (사유: ' + (p.health.reason || '기록된 사유 없음') + ')');
  }
  whenChanged(banner, 'banner', lines, () => banner.replaceChildren(...lines.map((line) => h('p', {class: 'banner-line'}, svgIcon('x', 16), line))));
  setHidden(banner, lines.length === 0);
  setAttr(banner, 'data-tone', 'bad');
}

export function renderControlMode() {
  const button = $('control-mode');
  const active = controlActive();
  const label = active ? '조작 가능' : '읽기 전용';
  setText(button, label);
  button.dataset.state = active ? 'control' : 'readonly';
  setAttr(button, 'title', active ? '제어 키로 인증됨 — 등록된 프로젝트만 조작합니다' :
    controllerAvailable() ? '제어 키를 입력하면 조작할 수 있습니다' : '서버가 --control 없이 실행 중입니다');
  const pop = $('control-pop');
  whenChanged(pop, 'pop', [controllerAvailable(), Boolean(S.key), Boolean(S.keyRejected)], () => {
    if (!controllerAvailable()) {
      pop.replaceChildren(h('p', null, '이 서버는 읽기 전용입니다.'),
        h('p', {class: 'muted'}, '실행·중지·채팅 같은 조작은 서버를 --control 모드로 시작해야 켤 수 있습니다.'));
    } else if (!S.key) {
      const input = h('input', {type: 'password', id: 'control-key', testid: 'control-key-input', autocomplete: 'off', required: true, 'aria-describedby': 'control-key-note', spellcheck: 'false'});
      const form = h('form', {class: 'keyform'}, h('label', {for: 'control-key'}, '로컬 제어 키'), input, h('button', {class: 'btn btn-primary', type: 'submit'}, '제어 연결'));
      form.addEventListener('submit', async (event) => {
        event.preventDefault();
        S.key = input.value.trim();
        try {
          await refreshControl();
          input.value = '';
          setHidden(pop, true);
          button.setAttribute('aria-expanded', 'false');
          say('제어 연결 완료');
          S.render();
        } catch (error) {
          S.key = '';
          S.ctl = null;
          say(error.message, true);
        }
      });
      pop.replaceChildren(...(S.keyRejected ? [h('p', {class: 'bad-text', role: 'alert'}, '제어 키가 거절되었습니다. 키를 다시 확인하세요.')] : []), form, h('p', {class: 'muted', id: 'control-key-note'}, '키는 이 탭의 메모리에만 보관되고 새로고침하면 지워집니다. 주소에 #control=키 를 붙여 열면 자동으로 연결됩니다.'));
    } else {
      const clear = h('button', {class: 'btn', type: 'button'}, '제어 키 지우기');
      clear.addEventListener('click', () => {
        S.key = '';
        S.ctl = null;
        setHidden(pop, true);
        button.setAttribute('aria-expanded', 'false');
        say('제어 키를 지웠습니다. 읽기 전용으로 전환됩니다.');
        S.render();
      });
      pop.replaceChildren(h('p', null, '제어 활성 — 등록된 프로젝트만 조작합니다.'), clear);
    }
  });
}

// ------------------------------------------------------------------ rail
function railSummary(p) {
  const parts = [];
  if (p.running.length) parts.push('실행 ' + p.running.length);
  if (p.lanes.running.length) parts.push('기획 실행 ' + p.lanes.running.length);
  return parts;
}

export function renderRail() {
  const list = $('rail-list');
  const overview = $('rail-overview');
  const mark = (a, on) => { setAttr(a, 'aria-selected', String(on)); setAttr(a, 'tabindex', on ? '0' : '-1'); setAttr(a, 'aria-current', on ? 'page' : null); };
  mark(overview, S.route.kind === 'overview');
  reconcile(list, S.model.projects, (p) => p.path,
    () => h('a', {class: 'rail-item', role: 'tab', testid: 'project-tab'},
      h('span', {class: 'rail-main'}, h('span', {class: 'state-icon'}), h('span', {class: 'rail-name'})),
      h('span', {class: 'rail-state'}),
      h('span', {class: 'rail-counts'}),
      h('span', {class: 'rail-sub'})),
    (a, p) => {
      setAttr(a, 'href', hrefFor(p));
      mark(a, S.route.kind === 'project' && S.route.slug === p.slug);
      setAttr(a, 'data-state', p.state);
      setAttr(a, 'data-project', p.slug);
      setAttr(a, 'title', p.path);
      const main = a.children[0];
      whenChanged(main.firstChild, 'icon', p.state, () => main.firstChild.replaceChildren(svgIcon(STATE_ICON[p.state], 14)));
      setText(main.lastChild, p.label);
      const stateText = p.state === 'running' ? '실행 중 ' + (p.running.length + p.lanes.running.length) : STATE_TEXT[p.state];
      setText(a.children[1], stateText);
      const counts = [];
      if (p.failures) counts.push({text: '실패 ' + p.failures, tone: 'bad'});
      if (p.pending) counts.push({text: '기획 ' + p.pending, tone: 'info'});
      if (p.health.outage) counts.push({text: 'JEV 장애', tone: 'bad'});
      whenChanged(a.children[2], 'counts', counts, () => a.children[2].replaceChildren(...counts.map((c) => h('span', {class: 'count', data: {tone: c.tone}}, c.text))));
      setText(a.children[3], p.registered ? 'ChatGPT 연결 대상' : '읽기 전용 (세션에서 발견)');
    });
  const note = $('rail-note');
  const count = S.model.unattributed;
  setText(note, count ? '프로젝트를 알 수 없는 세션 ' + count + '건은 어느 프로젝트에도 넣지 않았습니다.' : '');
  setHidden(note, !count);
}

// ------------------------------------------------------------------ project header + "now" strip
const STAGES = ['review-pending', 'reviewed', 'running', 'done'];

function latestFailure(project) {
  const picks = [
    ...project.failedEvents.map((e) => ({at: e.updated, text: (e.agent || '라우팅') + ' — ' + (resultOf(e).reason || '실패')})),
    ...project.failedSessions.map((s) => ({at: s.updated, text: s.name + ' 세션 실패'})),
    ...project.lanes.failed.map((p) => ({at: p.updated, text: '기획 “' + p.title + '” ' + statusLabel(p.status)})),
  ].sort((a, b) => b.at - a.at);
  return picks[0] || null;
}

export function renderNow(project) {
  setText($('ph-name'), project.label);
  setText($('ph-path'), project.path);
  setText($('ph-note'), project.registered ? '등록된 프로젝트 · ChatGPT 대화와 실행을 조작할 수 있습니다 (조작 가능 모드에서)' : '세션에서 발견된 프로젝트 · 읽기 전용');

  const running = project.running;
  const fail = latestFailure(project);
  const stage = STAGES.map((id) => [id, project.lanes[id].length]);
  const newest = Object.entries(project.lanes).flatMap(([id, plans]) => plans.map((p) => ({id, p}))).sort((a, b) => b.p.updated - a.p.updated)[0];
  const summary = [
    running.length ? '실행 중 ' + running.length : '대기 중',
    '기획 ' + (newest ? LANES.find((l) => l.id === newest.id).label : '없음'),
    fail ? '실패 ' + project.failures : '실패 없음',
  ].join(' · ');
  setText($('now-summary'), summary);
  $('now').dataset.state = fail ? 'bad' : running.length ? 'running' : 'idle';

  whenChanged($('now-work'), 'work', [running.map((s) => [s.id, s.name, s.engine, s.model, s.updated]), project.lanes.running.map((p) => p.title), project.path], () => {
    const items = [
      ...running.slice(0, 4).map((s) => {
        const last = project.data.events.filter((e) => e.session === s.id).sort((a, b) => b.updated - a.updated)[0];
        return h('li', null, h('span', {class: 'tag', data: {engine: s.engine}}, s.engine), ' ', h('strong', null, s.name),
          h('span', {class: 'muted'}, ' · ' + (last ? routeSummary(last) : s.model || '모델 미확인')));
      }),
      ...project.lanes.running.slice(0, 2).map((p) => h('li', null, h('span', {class: 'tag', data: {engine: '기획'}}, '기획'), ' ', h('strong', null, p.title), h('span', {class: 'muted'}, ' · 실행 중'))),
    ];
    fill($('now-work'), h('h2', null, svgIcon('play', 14), '지금 일하는 중'),
      items.length ? h('ul', {class: 'plain'}, ...items, running.length > 4 ? h('li', {class: 'muted'}, '외 ' + (running.length - 4) + '개') : null) :
        h('p', {class: 'muted'}, '지금 실행 중인 에이전트가 없습니다.'));
  });

  whenChanged($('now-plan'), 'plan', [stage, project.lanes['needs-revision'].length, project.lanes.failed.length, newest && newest.id, S.route.tab, project.slug], () => {
    const steps = stage.map(([id, n], i) => h('li', {class: 'step', data: {on: newest && newest.id === id ? '1' : '0', empty: n ? '0' : '1'}},
      h('a', {href: hrefFor(project, 'plan')}, h('span', {class: 'step-n'}, String(n)), h('span', {class: 'step-l'}, LANES.find((l) => l.id === id).label))));
    const attention = [];
    if (project.lanes['needs-revision'].length) attention.push(badge('수정 필요 ' + project.lanes['needs-revision'].length, 'warn', 'warn'));
    if (project.lanes.failed.length) attention.push(badge('실패 ' + project.lanes.failed.length, 'bad', 'x'));
    fill($('now-plan'), h('h2', null, svgIcon('clock', 14), '기획 단계'),
      h('ol', {class: 'stepper', 'aria-label': '기획 진행 단계별 개수'}, ...steps),
      attention.length ? h('p', {class: 'attention'}, ...attention) : null,
      newest ? h('p', {class: 'muted small'}, '가장 최근: ' + newest.p.title) : h('p', {class: 'muted'}, '접수된 기획이 없습니다.'));
  });

  whenChanged($('now-fail'), 'fail', [fail, project.failures, project.slug], () => {
    fill($('now-fail'), h('h2', null, svgIcon(fail ? 'x' : 'check', 14), '실패'),
      fail ? h('p', {class: 'bad-text'}, '최근 24시간 실패 ' + project.failures + '건') : h('p', {class: 'ok-text'}, '최근 24시간 실패 없음'),
      fail ? h('p', {class: 'small'}, h('a', {href: hrefFor(project, 'activity')}, fail.text), h('span', {class: 'muted'}, ' · ' + when(fail.at))) : null);
  });

  const pairing = pairingOf(project);
  const lastRoute = project.health.routes[0];
  const engineLine = (engine) => {
    const runs = project.data.sessions.filter((s) => s.engine === engine && s.status === 'running').length;
    const opened = project.data.processes.filter((p) => p.engine === engine).length;
    const latest = project.data.sessions.find((s) => s.engine === engine);
    return runs ? '실행 중 ' + runs : opened ? '열린 프로세스 ' + opened : latest ? statusLabel(latest.status) : '실행 기록 없음';
  };
  const flow = [
    ['ChatGPT', project.registered ? (pairing.text || (controlActive() ? '대화 준비 중' : '제어 키 필요')) : '연결 대상 아님'],
    ['JEV', lastRoute ? routeSummary(lastRoute) : '라우팅 기록 대기'],
    ['Claude', engineLine('Claude')],
    ['Codex', engineLine('Codex')],
  ];
  reconcile($('now-flow'), flow, (f) => f[0],
    (f) => h('li', {data: {engine: f[0]}}, h('b'), h('span')),
    (li, f) => { setText(li.firstChild, f[0]); setText(li.lastChild, f[1]); });
}

// ------------------------------------------------------------------ live feed
export function renderFeed() {
  const project = currentProject();
  const list = $('feed-list');
  const scope = $('feed-scope');
  if (!project) {
    setText(scope, '');
    reconcile(list, [], (i) => i.id, () => h('li'), () => {});
    if (!list.querySelector('.feed-empty')) list.append(h('li', {class: 'feed-empty muted'}, '프로젝트를 선택하면 그 프로젝트의 활동만 여기에 표시됩니다.'));
    return;
  }
  list.querySelector('.feed-empty')?.remove();
  setText(scope, project.label);
  const items = activityItems(project.data).slice(0, 60);
  reconcile(list, items, (i) => i.id,
    () => h('li', {class: 'feed-item'}, h('time', {class: 'mono'}), h('span', {class: 'tag'}), h('span', {class: 'feed-text'})),
    (li, item) => {
      const [time, tag, text] = li.children;
      setText(time, timeShort(item.at));
      let tone = 'neutral';
      let label;
      if (item.event) {
        const r = resultOf(item.event);
        tone = r.tone === 'ok' ? 'neutral' : r.tone;
        label = KIND_LABEL[item.event.kind] + ' · ' + routeSummary(item.event) + (r.tone === 'bad' ? ' — ' + r.reason : '');
      } else if (item.session) {
        tone = item.session.status === 'failed' ? 'bad' : item.session.status === 'running' ? 'ok' : 'neutral';
        label = item.session.name + ' · ' + statusLabel(item.session.status);
      } else {
        tone = item.plan.status === 'failed' ? 'bad' : item.plan.status === 'running' ? 'ok' : 'neutral';
        label = item.plan.title + ' · ' + statusLabel(item.plan.status);
      }
      setText(tag, item.type);
      setAttr(tag, 'data-engine', item.type);
      setText(text, label);
      setAttr(li, 'data-tone', tone);
    });
}

// ------------------------------------------------------------------ overview
export function renderOverview() {
  const root = $('view-overview');
  if (!root.__built) {
    root.__built = true;
    root.append(h('h1', null, '프로젝트 개요'),
      h('p', {class: 'muted'}, '프로젝트는 서로 분리되어 있습니다. 카드를 눌러 해당 프로젝트의 작업 공간으로 이동하세요.'),
      h('ul', {class: 'cards', id: 'ov-cards'}), h('div', {id: 'ov-empty'}),
      h('section', {class: 'card', id: 'ov-usage', 'aria-labelledby': 'ov-usage-h'},
        h('h2', {id: 'ov-usage-h'}, '프로젝트별 오늘 사용량'),
        h('div', {class: 'table-wrap', tabindex: 0, role: 'region', 'aria-label': '프로젝트별 오늘 사용량 표'},
          h('table', null, h('caption', {class: 'sr'}, '프로젝트별 오늘 사용량 (프로젝트별로 따로 표시, 합산하지 않음)'),
            h('thead', null, h('tr', null, ...['프로젝트', '입력', '출력', '캐시 읽기', '호출', '추정 비용'].map((t) => h('th', {scope: 'col'}, t)))),
            h('tbody', {id: 'ov-usage-body'}))),
        h('p', {class: 'muted small'}, '합계는 상단 바의 전체 계정 사용량을 보세요. 비용은 공개 정가 기준 추정입니다.')));
  }
  const cards = $('ov-cards');
  reconcile(cards, S.model.projects, (p) => p.path,
    () => h('li', null, h('a', {class: 'pcard', testid: 'overview-card'},
      h('span', {class: 'pcard-head'}, h('span', {class: 'state-icon'}), h('b')), h('span', {class: 'pcard-state'}),
      h('span', {class: 'pcard-stats'}), h('span', {class: 'pcard-fail'}), h('span', {class: 'mono muted path'}))),
    (li, p) => {
      const a = li.firstChild;
      setAttr(a, 'href', hrefFor(p, S.route.tab));
      setAttr(a, 'data-state', p.state);
      const [head, state, stats, fail, path] = a.children;
      whenChanged(head.firstChild, 'i', p.state, () => head.firstChild.replaceChildren(svgIcon(STATE_ICON[p.state], 16)));
      setText(head.lastChild, p.label);
      setText(state, STATE_TEXT[p.state]);
      setText(stats, ['실행 ' + (p.running.length + p.lanes.running.length), '기획 ' + p.pending, '실패 ' + p.failures,
        p.health.total ? 'JEV 폴백 ' + Math.round(p.health.fallbackShare * 100) + '%' : 'JEV 기록 없음'].join(' · '));
      const f = latestFailure(p);
      setText(fail, p.health.outage ? 'JEV 장애 의심 · ' + (p.health.reason || '사유 없음') : f ? '최근 실패: ' + f.text : '');
      setAttr(fail, 'data-tone', p.health.outage || f ? 'bad' : null);
      setText(path, p.path);
    });
  whenChanged($('ov-empty'), 'e', S.model.projects.length, () => {
    $('ov-empty').replaceChildren(...(S.model.projects.length ? [] : [emptyState('감지된 프로젝트가 없습니다', 'Claude Code 또는 Codex 세션을 시작하거나 서버를 --project 별칭=경로 로 시작하면 여기에 나타납니다.')]));
  });
  const rows = S.model.projects.map((p) => ({p, t: p.usage?.today}));
  reconcile($('ov-usage-body'), rows, (r) => r.p.path,
    () => h('tr', null, ...Array.from({length: 6}, () => h('td'))),
    (tr, {p, t}) => {
      const c = tr.children;
      setText(c[0], p.label);
      setText(c[1], t ? nf(t.total.in) : '–');
      setText(c[2], t ? nf(t.total.out) : '–');
      setText(c[3], t ? nf(t.total.cacheRead) : '–');
      setText(c[4], t ? String(t.total.calls) : '–');
      setText(c[5], t ? (t.cost.unpricedModels.length && !t.cost.usd ? '토큰만' : usd(t.cost.usd)) : '기록 없음');
    });
}

export {STATE_TEXT, STATE_ICON, TABS, timeOf, isFailureEvent};
