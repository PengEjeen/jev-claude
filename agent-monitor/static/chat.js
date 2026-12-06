// 채팅 tab: ChatGPT desktop conversation per project (ported from the old controller page).
import {h, reconcile, setText, setAttr, setHidden, setClass, whenChanged, svgIcon} from './dom.js';
import {S, control, say, controllerAvailable, controlActive, trackOpen, ControlError} from './core.js';
import {renderActions, badge, emptyState} from './widgets.js';
import {statusLabel, RUNNERS, RUNNER_NAMES, fileSize, timeShort} from './fmt.js';
import {pairingOf} from './shell.js';
import {showLog, runnerOfLog} from './logs.js';

const FILE_LIMIT = 5;
const BYTE_LIMIT = 8 * 1024 * 1024;
const drafts = new Map();   // project path -> {text, files: File[], sending}
const editors = new Map();  // project path -> {job, action, text}
let built = null;
let shownPath = '';

const draftOf = (path) => {
  if (!drafts.has(path)) drafts.set(path, {text: '', files: [], sending: false});
  return drafts.get(path);
};

function renderAnswer(text) {
  const body = h('div', {class: 'answer-body'});
  const sections = text.replace(/\r\n/g, '\n').split(/^[ \t]*```[^\n]*$/m);
  sections.forEach((section, index) => {
    if (index % 2) {
      body.append(h('pre', null, h('code', null, section.replace(/^\n|\n$/g, ''))));
      return;
    }
    for (const paragraph of section.trim().split(/\n{2,}/)) {
      if (!paragraph) continue;
      const heading = /^#{1,6}\s+([^\n]+)(?:\n|$)/.exec(paragraph);
      if (heading) body.append(h('h4', null, heading[1]));
      const content = heading ? paragraph.slice(heading[0].length) : paragraph;
      if (content) body.append(h('p', null, content));
    }
  });
  return body;
}

function build(panel) {
  const gate = h('div', {class: 'gate'});
  const info = h('div', {class: 'ch-info'}, h('h2', {class: 'ch-title'}), h('p', {class: 'ch-pair small'}));
  const copy = h('button', {type: 'button', class: 'btn', data: {key: 'copy-name'}}, '연결 이름 복사');
  const head = h('header', {class: 'chat-head'}, info, copy);
  const bridge = h('p', {class: 'bridge-line small', 'aria-live': 'polite'});
  const transcript = h('ol', {class: 'transcript', 'aria-label': '대화 내용', tabindex: 0, testid: 'transcript'});
  const history = h('details', {class: 'history', hidden: true}, h('summary', null, '이전 대화 기록'), h('div', {class: 'history-body'}));

  const editorLabel = h('label', {for: 'editor-text', class: 'editor-label'});
  const editorText = h('textarea', {id: 'editor-text', rows: 6, maxlength: 40000, required: true});
  const editorSubmit = h('button', {type: 'submit', class: 'btn btn-primary'}, '등록');
  const editorClose = h('button', {type: 'button', class: 'btn'}, '닫기');
  const editor = h('form', {class: 'editor', hidden: true, testid: 'editor'}, editorLabel, editorText, h('div', {class: 'row'}, editorSubmit, editorClose));

  const text = h('textarea', {id: 'composer-text', rows: 2, maxlength: 12000, 'aria-label': '메시지', placeholder: 'ChatGPT에 메시지 보내기 (Enter 전송, Shift+Enter 줄바꿈)'});
  const fileInput = h('input', {type: 'file', multiple: true, class: 'sr-input', 'aria-describedby': 'attach-limit'});
  const fileLabel = h('label', {class: 'btn file-btn'}, fileInput, svgIcon('chat', 14), '파일 첨부');
  const attached = h('ul', {class: 'attached', 'aria-label': '첨부 파일'});
  const limit = h('small', {id: 'attach-limit', class: 'muted'}, '최대 5개 · 합계 8MB');
  const send = h('button', {type: 'submit', class: 'btn btn-primary send', testid: 'send-button'}, '전송');
  const composer = h('form', {class: 'composer', testid: 'composer'}, text,
    h('div', {class: 'composer-row'}, fileLabel, limit, h('span', {class: 'spacer'}), send), attached);

  const wrap = h('div', {class: 'chat'}, head, bridge, transcript, history, editor, composer);
  panel.append(gate, wrap);
  built = {panel, gate, wrap, info, copy, bridge, transcript, history, editor, editorLabel, editorText, editorSubmit, editorClose, text, fileInput, attached, limit, send, composer};

  text.addEventListener('input', () => { if (shownPath) draftOf(shownPath).text = text.value; });
  text.addEventListener('keydown', (event) => {
    if (event.key !== 'Enter' || event.shiftKey || event.isComposing || event.keyCode === 229) return;
    event.preventDefault();
    if (!send.disabled) composer.requestSubmit(send);
  });
  fileInput.addEventListener('change', () => {
    const draft = draftOf(shownPath);
    for (const file of fileInput.files) {
      if (!draft.files.some((f) => f.name === file.name && f.size === file.size)) draft.files.push(file);
    }
    fileInput.value = '';
    renderAttached(draft);
  });
  composer.addEventListener('submit', (event) => { event.preventDefault(); submitMessage(); });
  editor.addEventListener('submit', (event) => { event.preventDefault(); submitEditor(); });
  editorText.addEventListener('input', () => { const e = editors.get(shownPath); if (e) e.text = editorText.value; });
  editorClose.addEventListener('click', () => { editors.delete(shownPath); S.render(); text.focus(); });
  copy.addEventListener('click', copyName);
  return built;
}

async function copyName() {
  const project = S.model.byPath.get(shownPath);
  const session = project && pairingOf(project).session;
  if (!session) return;
  try {
    await navigator.clipboard.writeText(session.chat);
    say('ChatGPT 앱에서 이 프로젝트의 대화 제목을 ' + session.chat + '(으)로 설정하세요.');
  } catch {
    say('복사할 수 없습니다. 화면의 ' + session.chat + ' 이름을 직접 선택해 복사하세요.', true);
  }
}

function renderAttached(draft) {
  const b = built;
  const total = draft.files.reduce((sum, f) => sum + f.size, 0);
  const over = draft.files.length > FILE_LIMIT || total > BYTE_LIMIT;
  setText(b.limit, '최대 5개 · 합계 8MB' + (draft.files.length ? ' · 선택 ' + draft.files.length + '개 ' + fileSize(total) : ''));
  setAttr(b.limit, 'data-tone', over ? 'bad' : null);
  reconcile(b.attached, draft.files, (f) => f.name + '|' + f.size,
    () => {
      const remove = h('button', {type: 'button', class: 'chip-x'}, '×');
      return h('li', {class: 'attach-chip'}, h('span', {class: 'attach-name'}), remove);
    },
    (li, file) => {
      setText(li.firstChild, file.name + ' (' + fileSize(file.size) + ')');
      const remove = li.lastChild;
      setAttr(remove, 'aria-label', file.name + ' 첨부 삭제');
      remove.onclick = () => {
        const d = draftOf(shownPath);
        d.files = d.files.filter((f) => f !== file);
        renderAttached(d);
        b.text.focus();
      };
    });
}

function readFile(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error(file.name + ' 파일을 읽을 수 없습니다.'));
    reader.onload = () => resolve({name: file.name, content: String(reader.result).split(',')[1]});
    reader.readAsDataURL(file);
  });
}

async function submitMessage() {
  const path = shownPath;
  const project = S.model.byPath.get(path);
  const session = project && pairingOf(project).session;
  const draft = draftOf(path);
  if (!session || draft.sending) return;
  draft.sending = true;
  updateSend(draft);
  try {
    const sentText = draft.text;
    const sentFiles = draft.files.slice();
    if (sentFiles.length > FILE_LIMIT || sentFiles.reduce((sum, f) => sum + f.size, 0) > BYTE_LIMIT) {
      throw new ControlError('파일은 최대 5개, 합계 8MB까지 첨부할 수 있습니다.', 0);
    }
    const attachments = await Promise.all(sentFiles.map(readFile));
    await control({action: 'create', session: session.id, prompt: sentText, attachments});
    if (draft.text === sentText) draft.text = '';
    draft.files = draft.files.filter((f) => !sentFiles.includes(f));
    if (shownPath === path) {
      built.text.value = draft.text;
      renderAttached(draft);
    }
    say('ChatGPT 전송 대기열에 등록했습니다.');
    S.stickBottom = path;
    S.refresh();
  } catch (error) {
    say(error.message, true);
  } finally {
    draft.sending = false;
    updateSend(draft);
  }
}

function updateSend(draft) {
  if (draft !== draftOf(shownPath)) return; // the button belongs to the project on screen, not to whichever send finished
  built.send.disabled = draft.sending;
  setText(built.send, draft.sending ? '전송 중…' : '전송');
}

async function submitEditor() {
  const path = shownPath;
  const editor = editors.get(path);
  if (!editor) return;
  built.editorSubmit.disabled = true;
  try {
    const field = editor.action === 'reply' ? 'reply' : 'specification';
    await control({action: editor.action, job: editor.job, [field]: built.editorText.value});
    editors.delete(path);
    say(editor.action === 'reply' ? '답변을 대화에 추가했습니다.' : '기획을 JEV 대기열에 등록했습니다.');
    S.refresh();
    S.render();
    built.text.focus();
  } catch (error) {
    say(error.message, true);
  } finally {
    built.editorSubmit.disabled = false;
  }
}

function openEditor(path, job, action) {
  editors.set(path, {job: job.id, action, text: action === 'register' ? job.reply || '' : ''});
  S.render();
  built.editorText.focus();
}

// ---------------------------------------------------------------- transcript
function makeTurn() {
  const who = h('strong');
  const state = h('small', {class: 'state'});
  const outcome = h('small', {class: 'state', hidden: true});
  const own = h('div', {class: 'message'}, h('div', {class: 'mhead'}, who, state, outcome), h('div', {class: 'mbody'}), h('ul', {class: 'files'}));
  const reply = h('div', {class: 'message answer reply', hidden: true}, h('strong', null, 'ChatGPT'), h('div', {class: 'mbody'}));
  return h('li', {class: 'turn', testid: 'chat-turn'}, own, reply, h('p', {class: 'muted waiting', hidden: true}, 'ChatGPT 답변 동기화 대기 중'),
    h('p', {class: 'muted detail', hidden: true}), h('div', {class: 'turn-controls'}));
}

function updateTurn(li, job, ctx) {
  const [own, reply, waiting, detail, controls] = li.children;
  const fromAgent = Boolean(job.result_runner);
  setClass(own, 'user', !fromAgent);
  setClass(own, 'answer', fromAgent);
  const [mhead, mbody, files] = own.children;
  const [who, state, outcome] = mhead.children;
  setText(who, fromAgent ? RUNNER_NAMES[job.result_runner] || job.result_runner : '나');
  const shared = {waiting: 'ChatGPT 공유 대기', sending: 'ChatGPT에 공유 중', sent: 'ChatGPT에 공유됨'};
  const statusText = fromAgent ? shared[job.status] || statusLabel(job.status) : statusLabel(job.status);
  setText(state, statusText);
  setAttr(state, 'data-status', job.status);
  setHidden(outcome, !fromAgent);
  if (fromAgent) {
    setText(outcome, statusLabel(job.result_status));
    setAttr(outcome, 'data-status', job.result_status);
  }
  const bodyText = fromAgent ? job.result_message || '실행기에서 공유할 최종 답변이 반환되지 않았습니다.' : job.prompt || '';
  whenChanged(mbody, 'body', [fromAgent, bodyText], () => {
    mbody.replaceChildren(...(fromAgent ? [renderAnswer(bodyText)] : bodyText ? [h('p', null, bodyText)] : []));
  });
  whenChanged(files, 'files', job.attachments || [], () => files.replaceChildren(...(job.attachments || []).map((f) => h('li', {class: 'muted'}, '첨부 · ' + f))));

  setHidden(reply, !job.reply);
  if (job.reply) whenChanged(reply.lastChild, 'reply', job.reply, () => reply.lastChild.replaceChildren(renderAnswer(job.reply)));
  setHidden(waiting, Boolean(job.reply) || !['sent', 'registered'].includes(job.status));
  const showDetail = job.detail && ['uncertain', 'failed'].includes(job.status);
  setHidden(detail, !showDetail);
  if (showDetail) setText(detail, job.detail);

  const {project, session, canSendCurrent, path} = ctx;
  const specs = [];
  if (job.status === 'failed' && !canSendCurrent) {
    specs.push({key: 'retry:' + job.id, label: '다시 보내기', done: '실패한 메시지를 대기열에 다시 넣었습니다.',
      run: () => control({action: 'retry', job: job.id})});
  }
  if (['waiting', 'failed'].includes(job.status) && canSendCurrent) {
    specs.push({key: 'current:' + job.id, label: job.status === 'failed' ? '열어 둔 대화에 다시 보내기' : '열어 둔 대화에 이 메시지 보내기',
      confirm: 'ChatGPT 앱에서 ' + session.chat + ' 대화가 열려 있으면 확인을 누르세요. 이 메시지 1건을 전송합니다.',
      done: '선택한 메시지 1건을 Windows 브리지에 전달했습니다.', run: () => control({action: 'send_current', job: job.id})});
  }
  if (job.status === 'uncertain') {
    specs.push({key: 'confirm:' + job.id, label: '앱에서 전송 확인함', done: '전송을 확인했습니다.', run: () => control({action: 'confirm', job: job.id})});
  }
  if (!job.reply && ['sent', 'registered'].includes(job.status)) {
    specs.push({key: 'reply:' + job.id, label: '답변 붙여넣기', click: () => openEditor(path, latestJob(job.id) || job, 'reply')});
  }
  if (job.status === 'sent' && (!fromAgent || job.reply)) {
    specs.push({key: 'register:' + job.id, label: job.reply ? '이 답변으로 기획 등록' : '확정 명세 등록', variant: job.reply ? 'primary' : '',
      click: () => openEditor(path, latestJob(job.id) || job, 'register')});
  }
  const plan = job.plan_id ? (S.snap.plans || []).find((p) => p.id === job.plan_id && p.cwd === project.path) : null;
  if (plan) {
    const eligible = (runner) => plan.status === 'queued' || plan.status === 'reviewed' || (plan.status === 'session_ended' && runner === 'verify');
    for (const [label, runner] of RUNNERS) {
      if (!eligible(runner)) continue;
      specs.push({key: 'run:' + plan.id + ':' + runner, label, confirm: label + ' 실행을 시작합니다. 에이전트가 이 프로젝트의 파일을 수정할 수 있습니다.',
        done: label + ' 실행을 요청했습니다. 끝나면 결과를 이 프로젝트의 ChatGPT 대화로 보냅니다.', run: () => control({action: 'run', plan: plan.id, runner})});
    }
    if (!['queued', 'reviewed', 'review-pending'].includes(plan.status)) {
      for (const [label, runner] of RUNNERS) {
        specs.push({key: 'log:' + plan.id + ':' + runner, label: label + ' 로그', click: () => showLog(plan, runner, label)});
      }
    }
  }
  setAttr(li, 'data-plan', plan ? plan.id : null);
  // The plan state badge sits in front of the buttons and only changes when the plan status does.
  whenChanged(controls, 'planbadge', plan ? plan.status : '', () => {
    const old = controls.querySelector(':scope > .plan-state');
    if (old) old.remove();
    if (plan) controls.prepend(h('span', {class: 'plan-state'}, badge('기획 ' + statusLabel(plan.status), plan.status === 'failed' ? 'bad' : plan.status === 'running' ? 'ok' : 'info')));
  });
  const actionBox = controls.querySelector(':scope > .actions') || controls.appendChild(h('span', {class: 'actions'}));
  renderActions(actionBox, specs);
  setHidden(controls, !plan && specs.length === 0);
}

function latestJob(id) {
  return S.ctl?.jobs.find((j) => j.id === id);
}

// ---------------------------------------------------------------- panel render
export function renderChat(project) {
  const panel = document.getElementById('panel-chat');
  const b = built || build(panel);
  const path = project.path;
  const projectChanged = shownPath !== path;
  const pairing = pairingOf(project);
  const session = pairing.session;

  // Gate: why the conversation is not available (always says what to do next).
  let gate = null;
  if (!project.registered) {
    gate = emptyState('이 프로젝트는 ChatGPT 대화에 연결되어 있지 않습니다',
      '서버를 --control --project 별칭=' + project.path + ' 로 시작하면 이 프로젝트의 채팅을 쓸 수 있습니다. 지금은 기획·에이전트·활동·사용량 탭에서 읽기 전용으로 볼 수 있습니다.');
  } else if (!controllerAvailable()) {
    gate = emptyState('읽기 전용 모드입니다', '채팅과 실행 조작은 서버를 --control 로 시작해야 켤 수 있습니다. 다른 탭은 그대로 볼 수 있습니다.');
  } else if (!S.key) {
    gate = emptyState('제어 키가 필요합니다', '상단의 “읽기 전용” 버튼에서 로컬 제어 키를 입력하세요. 런처로 열었다면 주소의 #control= 키가 자동으로 쓰입니다.');
  } else if (!S.ctl) {
    gate = emptyState('제어 연결 중…', '잠시 후에도 이 안내가 계속되면 상단 연결 상태를 확인하세요.');
  } else if (!session) {
    gate = emptyState('프로젝트의 대화를 준비하는 중입니다', '곧 이 프로젝트의 ChatGPT 대화가 자동으로 만들어집니다.');
  }
  whenChanged(b.gate, 'gate', gate ? gate.textContent : '', () => b.gate.replaceChildren(...(gate ? [gate] : [])));
  setHidden(b.gate, !gate);
  setHidden(b.wrap, Boolean(gate));
  if (gate) return;

  if (projectChanged) {
    shownPath = path;
    const draft = draftOf(path);
    b.text.value = draft.text;
    renderAttached(draft);
    updateSend(draft);
  }

  // Header
  setText(b.info.firstChild, 'ChatGPT · ' + project.label);
  const pair = b.info.lastChild;
  whenChanged(pair, 'pair', [pairing.text, session.chat, pairing.matched], () => {
    pair.replaceChildren(h('span', {class: pairing.matched ? 'ok-text' : 'muted'}, pairing.text + ' · '), h('code', {class: 'selectable', title: '이 이름을 ChatGPT 앱의 대화 제목으로 설정하세요'}, session.chat));
  });
  whenChanged(b.bridge, 'bridge', [pairing.bridge, S.ctl.bridgeOnline], () => {
    b.bridge.replaceChildren(svgIcon(S.ctl.bridgeIssue === 'paired' ? 'check' : 'info', 14), pairing.bridge || 'Windows 브리지 상태 확인 중');
  });
  setAttr(b.bridge, 'data-tone', S.ctl.bridgeIssue === 'paired' ? 'ok' : 'warn');

  // Editor vs composer (the old page hid the composer while the editor is open; drafts are kept either way)
  const editor = editors.get(path);
  setHidden(b.editor, !editor);
  setHidden(b.composer, Boolean(editor));
  if (editor) {
    setText(b.editorLabel, editor.action === 'reply' ? 'ChatGPT 답변' : '확정한 기획 명세');
    setText(b.editorSubmit, editor.action === 'reply' ? '답변 추가' : '기획 등록');
    if (b.editorText.dataset.job !== path + editor.job + editor.action) {
      b.editorText.dataset.job = path + editor.job + editor.action;
      b.editorText.value = editor.text;
    }
  } else {
    delete b.editorText.dataset.job;
  }

  // Transcript
  const jobs = S.ctl.jobs.filter((j) => j.session_id === session.id);
  const canSendCurrent = !pairing.matched && !S.ctl.activeChat && Boolean(S.ctl.visibleChats?.includes(session.chat));
  const ctx = {project, session, canSendCurrent, path};
  const t = b.transcript;
  const atBottom = t.scrollHeight - t.scrollTop - t.clientHeight < 60;
  const replies = jobs.filter((j) => j.reply).length;
  reconcile(t, jobs, (j) => j.id, makeTurn, (li, job) => updateTurn(li, job, ctx));
  let empty = t.querySelector(':scope > .empty-turn');
  if (!jobs.length) {
    if (!empty) t.append(empty = h('li', {class: 'empty-turn'}));
    const text = pairing.visible || pairing.matched ? '이 프로젝트에 대한 첫 메시지를 아래에 입력하세요.' : '“연결 이름 복사”를 눌러 ChatGPT 앱에서 이 프로젝트 대화의 제목으로 설정하세요. 그다음 첫 메시지를 보내면 됩니다.';
    whenChanged(empty, 't', text, () => empty.replaceChildren(emptyState('아직 대화가 없습니다', text)));
  } else if (empty) {
    empty.remove();
  }
  const marker = jobs.length + ':' + replies;
  if (projectChanged || S.stickBottom === path || (atBottom && t.dataset.marker !== marker)) {
    t.scrollTop = t.scrollHeight;
    if (S.stickBottom === path) S.stickBottom = '';
  }
  t.dataset.marker = marker;

  renderArchived(project, session);
}

function renderArchived(project, session) {
  const archived = (S.ctl.archivedSessions || []).filter((s) => s.project === project.alias);
  const hist = built.history;
  setHidden(hist, !archived.length);
  const ids = new Set(archived.map((s) => s.id));
  const records = S.ctl.jobs.filter((j) => ids.has(j.session_id));
  const body = hist.lastChild;
  whenChanged(body, 'hist', [project.path, archived, records], () => {
    body.replaceChildren(...archived.map((s) => {
      const details = h('details', null, h('summary', null, s.title + ' · ' + s.chat));
      trackOpen(details, 'arch:' + s.id);
      for (const job of records.filter((r) => r.session_id === s.id)) {
        if (job.prompt) details.append(h('p', null, '나 · ' + job.prompt));
        for (const file of job.attachments || []) details.append(h('p', null, '첨부 · ' + file));
        if (job.reply) details.append(h('p', null, 'ChatGPT · ' + job.reply));
      }
      return details;
    }));
  });
}

export {timeShort, runnerOfLog};
