// 사용량 tab: per-project usage by model; the JEV router overhead is its own block and is never added.
import {h, reconcile, setText, setHidden, whenChanged} from './dom.js';
import {S} from './core.js';
import {emptyState} from './widgets.js';
import {nf, usd} from './fmt.js';

let built = null;

function modelCost(model, t, table) {
  const p = table && table[model];
  if (!p) return null;
  return (t.in * p.in + t.out * p.out + (p.cacheRead != null ? t.cacheRead * p.cacheRead : 0)) / 1e6;
}

function build(panel) {
  const totals = h('ul', {class: 'tiles', id: 'u-tiles'});
  const bars = h('div', {class: 'u-bars'});
  const table = h('div', {class: 'table-wrap', tabindex: 0, role: 'region', 'aria-label': '모델별 사용량 표'},
    h('table', null, h('caption', {class: 'sr'}, '이 프로젝트의 모델별 토큰 사용량'),
      h('thead', null, h('tr', null, ...['기간', '모델', '입력', '출력', '캐시 읽기', '캐시 쓰기', '호출', '추정 비용'].map((t) => h('th', {scope: 'col'}, t)))),
      h('tbody', {id: 'u-body'})));
  const cards = h('ul', {class: 'u-cards plain', id: 'u-cards'});
  const main = h('section', {class: 'card', 'aria-labelledby': 'u-h'}, h('h2', {id: 'u-h'}, '이 프로젝트의 토큰 사용량'), h('p', {class: 'muted small'}, 'Claude Code 대화 기록 기준 · 프로젝트별로 분리됨'), totals, bars, table, cards, h('p', {class: 'muted u-empty'}));
  const router = h('section', {class: 'card router-card', testid: 'router-usage', 'aria-labelledby': 'rt-h'}, h('h2', {id: 'rt-h'}, 'JEV 라우터 오버헤드'), h('p', {class: 'rt-body'}), h('p', {class: 'muted small'}));
  const notes = h('section', {class: 'card', 'aria-labelledby': 'n-h'}, h('h2', {id: 'n-h'}, '읽는 법'), h('ul', {class: 'plain muted small'},
    h('li', null, '비용은 공개 정가 기준 추정이며 캐시 쓰기 토큰은 가격이 확인되지 않아 제외합니다. 가격표에 없는 모델은 토큰만 표시합니다.'),
    h('li', null, '요금제 한도(rate limit)의 잔여량은 로컬에서 알 수 없어 표시하지 않습니다.'),
    h('li', null, 'Codex 세션은 사용량 기록을 읽지 않아 포함되지 않았습니다.')));
  panel.append(main, router, notes);
  built = {totals, bars, body: table.querySelector('#u-body'), table, cards, empty: main.querySelector('.u-empty'), router};
  return built;
}

export function renderUsage(project) {
  const b = built || build(document.getElementById('panel-usage'));
  const usage = S.snap.usage;
  const pu = project.usage;
  const has = Boolean(pu && pu.today.total.calls + pu.last5h.total.calls);
  setHidden(b.table, !has);
  setHidden(b.bars, !has);
  setHidden(b.totals, !has);
  setText(b.empty, has ? '' : usage ? '오늘 이 프로젝트의 사용량 기록이 없습니다. 이 프로젝트에서 Claude Code를 쓰면 여기에 모델별로 나타납니다.' : '사용량 정보를 읽지 못했습니다. Claude Code 대화 기록(~/.claude/projects)이 있는지 확인하세요.');
  setHidden(b.empty, has);
  const scopes = has ? [['오늘', pu.today], ['최근 5시간', pu.last5h]] : [];
  const tiles = scopes.map(([label, sc]) => ({key: label, label, value: '입력 ' + nf(sc.total.in) + ' · 출력 ' + nf(sc.total.out) + ' · 캐시 읽기 ' + nf(sc.total.cacheRead) + ' · ' + sc.total.calls + '회',
    cost: sc.cost.unpricedModels.length && !sc.cost.usd ? '토큰만' : usd(sc.cost.usd) + ' (추정)'}));
  reconcile(b.totals, tiles, (t) => t.key, () => h('li', {class: 'tile wide'}, h('span', {class: 'k'}), h('b', {class: 'v'}), h('span', {class: 'muted small cost'})),
    (li, t) => { setText(li.children[0], t.label); setText(li.children[1], t.value); setText(li.children[2], t.cost); });

  const rows = [];
  for (const [label, sc] of scopes) {
    for (const [model, t] of Object.entries(sc.models).sort((a, c) => c[1].out - a[1].out)) {
      const cost = modelCost(model, t, usage.priceTable);
      rows.push({key: label + '|' + model, label, model, t, cost, max: Math.max(...Object.values(sc.models).map((m) => m.out), 1)});
    }
  }
  reconcile(b.body, rows, (r) => r.key, () => h('tr', null, ...Array.from({length: 8}, () => h('td'))),
    (tr, r) => {
      const c = tr.children;
      setText(c[0], r.label); setText(c[1], r.model); setText(c[2], nf(r.t.in)); setText(c[3], nf(r.t.out));
      setText(c[4], nf(r.t.cacheRead)); setText(c[5], nf(r.t.cacheWrite)); setText(c[6], String(r.t.calls));
      setText(c[7], r.cost == null ? '토큰만' : usd(r.cost));
    });
  // output-token bars (today), with numbers beside them so colour/length is never the only signal
  const today = rows.filter((r) => r.label === '오늘');
  reconcile(b.bars, today, (r) => r.model, () => h('div', {class: 'u-bar'}, h('span', {class: 'u-name mono'}), h('span', {class: 'u-track'}, h('i')), h('span', {class: 'u-val mono'})),
    (el, r) => {
      setText(el.children[0], r.model);
      el.children[1].firstChild.style.setProperty('--w', Math.max(2, (r.t.out * 100) / r.max) + '%');
      setText(el.children[2], '출력 ' + nf(r.t.out));
    });
  // phone-friendly stacked cards mirror the table
  reconcile(b.cards, rows, (r) => r.key, () => h('li', {class: 'u-card'}, h('strong'), h('span', {class: 'muted small'})),
    (li, r) => { setText(li.children[0], r.label + ' · ' + r.model); setText(li.children[1], '입력 ' + nf(r.t.in) + ' · 출력 ' + nf(r.t.out) + ' · 캐시 읽기 ' + nf(r.t.cacheRead) + ' · 호출 ' + r.t.calls + ' · ' + (r.cost == null ? '토큰만' : usd(r.cost))); });

  const rt = usage && usage.router;
  const [body, note] = [b.router.querySelector('.rt-body'), b.router.lastChild];
  setText(body, rt ? '오늘 입력 ' + nf(rt.today.in) + ' · 출력 ' + nf(rt.today.out) + ' · 호출 ' + rt.today.calls + '회 / 최근 5시간 ' + nf(rt.last5h.in + rt.last5h.out) + ' 토큰' : '라우터 사용량 정보가 없습니다.');
  setText(note, '분류 모델 호출만 센 전체 합계입니다. 프로젝트별로 나눌 수 없고, 위의 에이전트 사용량에 합산하지 않았습니다. 이 프로젝트의 라우팅 요청은 ' + project.health.routes.length + '건입니다.');
}
