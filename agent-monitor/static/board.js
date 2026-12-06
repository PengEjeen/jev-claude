// 기획 tab: plan board (검토 대기 -> 검토 완료 -> 실행 중 -> 완료, plus 수정 필요 / 실패 lanes).
import {h, reconcile, setText, setAttr, setHidden, whenChanged, svgIcon} from './dom.js';
import {S, canControlPath, controlActive, control, trackOpen} from './core.js';
import {renderActions, badge, emptyState} from './widgets.js';
import {LANES} from './model.js';
import {statusLabel, RUNNERS, stamp, when} from './fmt.js';
import {showLog, runnerOfLog} from './logs.js';
import {hrefFor} from './shell.js';

const CAP_MARKER = '[자동 수정 한도 도달]';   // the planning daemon appends this to the review of a plan that hit the revision cap
let built = null;

function build(panel) {
  const intro = h('div', {class: 'board-intro'});
  const lanes = h('div', {class: 'lanes', testid: 'plan-board'}, ...LANES.map((lane) =>
    h('section', {class: 'lane', testid: 'plan-lane-' + lane.id, data: {lane: lane.id}, 'aria-labelledby': 'lane-h-' + lane.id},
      h('header', {class: 'lane-head'}, h('h3', {id: 'lane-h-' + lane.id}, lane.label), h('span', {class: 'lane-count'}, '0')),
      h('p', {class: 'lane-hint muted small'}, lane.hint),
      h('ol', {class: 'cards'}),
      h('p', {class: 'lane-empty muted small'}, '없음'))));
  panel.append(intro, lanes);
  built = {intro, lanes};
  return built;
}

function makeCard() {
  const title = h('h4', {class: 'plan-title'});
  const verdict = h('span', {class: 'verdict'});
  const status = h('span', {class: 'status-slot'});
  const meta = h('p', {class: 'plan-meta muted small'});
  const review = h('details', {class: 'review', hidden: true}, h('summary', null, '검토 내용 보기'), h('pre', {tabindex: 0}));
  const actions = h('div', {class: 'card-actions'});
  const note = h('p', {class: 'plan-note muted small', hidden: true});
  const cap = h('p', {class: 'plan-cap', testid: 'plan-capped', role: 'note', hidden: true});
  return h('li', {class: 'plan-card', testid: 'plan-card'}, h('div', {class: 'plan-head'}, title, verdict), h('div', {class: 'plan-status'}, status), meta, review, cap, note, actions);
}

function updateCard(li, plan, project) {
  const [head, statusRow, meta, review, cap, note, actions] = li.children;
  setAttr(li, 'data-status', plan.status);
  setAttr(li, 'data-plan', plan.id);
  setText(head.firstChild, plan.title || '(제목 없음)');
  const verdict = head.lastChild;
  const v = plan.verdict;
  whenChanged(verdict, 'v', v || '', () => verdict.replaceChildren(...(v ? [v === 'APPROVE' ? badge('승인', 'ok', 'check') : v === 'REVISE' ? badge('수정 요청', 'warn', 'warn') : badge(String(v), 'neutral')] : [])));
  const slot = statusRow.firstChild;
  // Automatic revision chain: revisionRound counts the plans this one revises (server side); the cap is 3 per original.
  const round = Number.isInteger(plan.revisionRound) && plan.revisionRound > 0 ? plan.revisionRound : 0;
  const limit = Number.isInteger(plan.revisionCap) && plan.revisionCap > 0 ? plan.revisionCap : 3;
  const capped = plan.capped === true || (typeof plan.review === 'string' && plan.review.includes(CAP_MARKER));
  whenChanged(slot, 's', [plan.status, round, limit], () => slot.replaceChildren(badge(statusLabel(plan.status), plan.status === 'running' ? 'ok' : plan.status === 'failed' || plan.status === 'stopped' ? 'bad' : plan.status === 'needs-revision' ? 'warn' : 'neutral',
    plan.status === 'running' ? 'play' : plan.status === 'failed' ? 'x' : null),
    ...(round ? [badge('수정 라운드 ' + round + '/' + limit, round >= limit ? 'warn' : 'info', 'clock')] : [])));
  if (round) setAttr(statusRow, 'data-round', String(round)); else setAttr(statusRow, 'data-round', null);
  setHidden(cap, !capped);
  setText(cap, capped ? '자동 수정 한도(' + limit + '회)에 도달했습니다. 더 이상 자동으로 고치지 않으니 사람이 명세를 고쳐 직접 다시 등록해야 합니다.' : '');
  setText(meta, ['접수 ' + stamp(plan.created), plan.started ? '시작 ' + stamp(plan.started) : '', '갱신 ' + when(plan.updated), '#' + String(plan.id).slice(0, 8)].filter(Boolean).join(' · '));
  setHidden(review, !plan.review);
  if (plan.review) {
    if (!review.__tracked) { review.__tracked = true; trackOpen(review, 'review:' + plan.id); }
    setText(review.lastChild, plan.review);
  }
  const allowed = canControlPath(project.path);
  const specs = [];
  if (allowed) {
    const eligible = (runner) => plan.status === 'queued' || plan.status === 'reviewed' || (plan.status === 'session_ended' && runner === 'verify');
    for (const [label, runner] of RUNNERS) {
      if (!eligible(runner)) continue;
      specs.push({key: 'run:' + plan.id + ':' + runner, testid: 'plan-run', label, variant: runner === 'claude' ? 'primary' : '',
        confirm: label + ' 실행을 시작합니다. 에이전트가 이 프로젝트의 파일을 수정할 수 있습니다.',
        done: label + ' 실행을 요청했습니다. 결과는 이 프로젝트의 채팅으로 보냅니다.',
        run: () => control({action: 'run', plan: plan.id, runner})});
    }
    const runner = runnerOfLog(plan);
    if (runner) {
      const label = RUNNERS.find(([, id]) => id === runner)?.[0] || runner;
      specs.push({key: 'log:' + plan.id, testid: 'plan-log', label: '로그 보기', click: () => showLog(plan, runner, label)});
    }
  }
  renderActions(actions, specs);
  let text = '';
  if (!allowed) text = controlActive() ? '등록되지 않은 프로젝트라 조작할 수 없습니다.' : '실행·로그는 “조작 가능” 모드에서만 사용할 수 있습니다.';
  else if (plan.status === 'running') text = '실행 중인 프로세스를 멈추려면 에이전트 탭의 프로세스에서 중지하세요.';
  else if (plan.status === 'needs-revision') text = 'ChatGPT에서 명세를 고쳐 이전 작업 ID를 revises로 다시 제출하세요.';
  else if (plan.status === 'review-pending' || plan.status === 'reviewing') text = 'Opus 검토가 끝나면 실행할 수 있습니다.';
  setHidden(note, !text);
  whenChanged(note, 'n', [text, project.slug], () => {
    note.replaceChildren(text, ...(plan.status === 'running' && allowed ? [' ', h('a', {href: hrefFor(project, 'agents')}, '프로세스 보기')] : []));
  });
}

export function renderBoard(project) {
  const b = built || build(document.getElementById('panel-plan'));
  const total = LANES.reduce((n, l) => n + project.lanes[l.id].length, 0);
  whenChanged(b.intro, 'i', [total, project.slug], () => {
    b.intro.replaceChildren(...(total ? [] : [emptyState('아직 접수된 기획이 없습니다',
      '채팅 탭에서 ChatGPT 답변을 “이 답변으로 기획 등록”하거나, ChatGPT의 submit_plan 도구로 기획을 제출하면 여기에 나타납니다.')]));
  });
  setHidden(b.lanes, !total);
  for (const lane of LANES) {
    const section = b.lanes.querySelector('[data-lane="' + lane.id + '"]');
    const plans = project.lanes[lane.id];
    setText(section.querySelector('.lane-count'), String(plans.length));
    setAttr(section, 'data-empty', plans.length ? '0' : '1');
    setHidden(section, lane.id === 'other' && !plans.length);
    reconcile(section.querySelector('.cards'), plans, (p) => p.id, makeCard, (li, plan) => updateCard(li, plan, project));
  }
}
