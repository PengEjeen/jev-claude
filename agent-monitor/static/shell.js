// Chrome behind the map: the menu bar (usage, health, control key), the alert list and the live feed.
import {h, reconcile, setText, setAttr, setHidden, setClass, whenChanged, svgIcon} from './dom.js';
import {S, controllerAvailable, controlActive, refreshControl, say} from './core.js';
import {nf, usd, timeShort, baseName, statusLabel, routeSummary, resultOf, KIND_LABEL, BRIDGE_TEXT, HIDDEN_TEXT} from './fmt.js';
import {activityItems} from './model.js';
import {headlineOf, stepText} from './map-data.js';
import {automationView} from './automation.js';

const $ = (id) => document.getElementById(id);

export const currentProject = () => (S.route.kind === 'project' ? S.model.bySlug.get(S.route.slug) : null);
export const hrefFor = (project, tab) => '#/' + project.slug + '/' + (tab || S.route.tab);

export function pairingOf(project) {
  const ctl = S.ctl;
  const session = ctl && project.alias ? ctl.sessions.find((s) => s.project === project.alias) : null;
  if (!session) return {session: null, matched: false, visible: false, text: '', bridge: ''};
  const matched = ctl.activeChat === session.chat;
  const visible = Boolean(ctl.visibleChats?.includes(session.chat));
  if (!ctl.bridgeHidden) return {session, matched, visible, linked: false, text: matched ? '연결됨' : visible ? '앱에 대화 표시됨' : '대화 연결 필요', bridge: BRIDGE_TEXT[ctl.bridgeIssue] || ''};
  // Hidden app: the bridge opens and creates chats itself, so only a chat it has lost needs the user.
  const started = ctl.jobs.some((j) => j.session_id === session.id && ['sent', 'registered', 'uncertain'].includes(j.status));
  const state = matched || visible ? 'linked' : started ? (ctl.bridgeCanCreate ? 'lost' : 'linking') : ctl.bridgeCanCreate ? 'fresh' : 'preparing';
  return {session, matched, visible, linked: state !== 'lost', text: HIDDEN_TEXT[state][0], bridge: [HIDDEN_TEXT.how, HIDDEN_TEXT[state][1]].filter(Boolean).join(' ')};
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

  renderUsageTable();
  renderHealth();
  renderControlMode();
  renderAlerts();
}

function renderUsageTable() {
  reconcile($('ov-usage-body'), S.model.projects.filter((p) => p.usage?.today), (p) => p.path,
    () => h('tr', null, ...Array.from({length: 6}, () => h('td'))),
    (tr, p) => {
      const t = p.usage.today;
      [p.label, nf(t.total.in), nf(t.total.out), nf(t.total.cacheRead), String(t.total.calls), t.cost.unpricedModels.length && !t.cost.usd ? '토큰만' : usd(t.cost.usd)]
        .forEach((value, i) => setText(tr.children[i], value));
    });
  const count = S.model.unattributed;
  setText($('unattributed'), count ? '프로젝트 미상 세션 ' + count + '건' : '');
  setHidden($('unattributed'), !count);
}

// One small mark on the map; the list opens on demand.
const BRIDGE_PROBLEMS = ['offline', 'no-window', 'chat-unidentified', 'scan-error'];
function renderAlerts() {
  const lines = [];
  if (S.connection === 'lost') lines.push('서버 연결 끊김');
  const auto = automationView();
  if (auto.tone !== 'ok') lines.push(auto.text);
  const unnamedIsFine = S.ctl?.bridgeHidden && S.ctl.bridgeIssue === 'chat-unidentified';   // it creates or opens the chat itself
  if (S.ctl && !unnamedIsFine && (!S.ctl.bridgeOnline || BRIDGE_PROBLEMS.includes(S.ctl.bridgeIssue))) lines.push(BRIDGE_TEXT[S.ctl.bridgeOnline ? S.ctl.bridgeIssue : 'offline']);
  const list = $('alert-list');
  whenChanged(list, 'alerts', lines, () => list.replaceChildren(...lines.map((line) => h('li', null, line))));
  const total = lines.length + ($('health-banner').hidden ? 0 : $('health-banner').children.length);
  const button = $('alert-btn');
  if (!total && document.activeElement === button) $('menu-btn').focus();
  setHidden(button, !total);
  setAttr(button, 'aria-label', '경고 ' + total + '건');
  if (!total) { setHidden($('alerts'), true); setAttr(button, 'aria-expanded', 'false'); }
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
    lines.push('JEV 장애 · 최근 3건 폴백 · ' + (scope.health.reason || '사유 없음'));
  } else if (scope.kind === 'all') {
    for (const p of scope.down) lines.push('JEV 장애 · ' + p.label + ' · ' + (p.health.reason || '사유 없음'));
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
  const steps = project.data.sessions.flatMap((s) => (s.work?.steps || []).map((step) => ({id: 'st|' + s.id + '|' + step.at + '|' + step.tool + '|' + step.target, at: step.at || 0, type: s.engine, step})));
  const items = [...activityItems(project.data), ...steps].sort((a, b) => b.at - a.at).slice(0, 60);
  reconcile(list, items, (i) => i.id,
    () => h('li', {class: 'feed-item'}, h('time', {class: 'mono'}), h('span', {class: 'tag'}), h('span', {class: 'feed-text'})),
    (li, item) => {
      const [time, tag, text] = li.children;
      setText(time, timeShort(item.at));
      let tone = 'neutral';
      let label;
      if (item.step) {
        label = stepText(item.step);
      } else if (item.event) {
        const r = resultOf(item.event);
        tone = r.tone === 'ok' ? 'neutral' : r.tone;
        label = KIND_LABEL[item.event.kind] + ' · ' + routeSummary(item.event) + (r.tone === 'bad' ? ' — ' + r.reason : '');
      } else if (item.session) {
        tone = item.session.status === 'failed' ? 'bad' : item.session.status === 'running' ? 'ok' : 'neutral';
        label = headlineOf(item.session) + ' · ' + statusLabel(item.session.status);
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
