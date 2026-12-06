// Reusable controls: action buttons with an inline, keyboard-friendly confirm step.
import {h, whenChanged, svgIcon} from './dom.js';
import {S, say, askConfirm, cancelConfirm} from './core.js';

async function execute(spec, button) {
  S.pending = '';
  if (button) button.disabled = true;
  say((spec.busy || spec.label) + ' 요청 중…');
  try {
    const message = await spec.run();
    say(typeof message === 'string' && message ? message : (spec.done || spec.label + ' 완료'));
  } catch (error) {
    say((spec.failPrefix || spec.label + ' 실패') + ': ' + error.message, true);
  } finally {
    if (button) button.disabled = false;
    S.focusKey = spec.key;
    S.refresh();
  }
}

function makeButton(spec, extraClass) {
  const classes = ['btn', spec.variant ? 'btn-' + spec.variant : '', extraClass || ''].filter(Boolean).join(' ');
  return h('button', {type: 'button', class: classes, disabled: spec.disabled ? true : null, title: spec.title || null,
    data: {key: spec.key}, testid: spec.testid || null}, spec.icon ? svgIcon(spec.icon, 14) : null, spec.label);
}

// specs: [{key, label, run | click, confirm?: promptText, variant?: 'primary'|'danger'|'ghost', disabled?, done?, testid?}]
export function renderActions(container, specs) {
  const signature = specs.map((s) => [s.key, s.label, s.variant || '', s.disabled ? 1 : 0, s.confirm ? (S.pending === s.key ? 1 : 0) : -1, s.confirm || '']);
  const focusedKey = container.contains(document.activeElement) ? document.activeElement.dataset?.key : '';
  const changed = whenChanged(container, 'actions', signature, () => {
    container.replaceChildren(...specs.map((spec) => {
      if (spec.confirm && S.pending === spec.key) {
        const ok = h('button', {type: 'button', class: 'btn btn-danger', data: {key: spec.key + ':confirm'}, testid: 'confirm-button'}, '확인');
        const no = h('button', {type: 'button', class: 'btn', data: {key: spec.key + ':cancel'}, testid: 'cancel-button'}, '취소');
        ok.addEventListener('click', () => execute(spec, null));
        no.addEventListener('click', () => cancelConfirm(spec.key));
        return h('span', {class: 'confirm', role: 'group', 'aria-label': spec.label + ' 확인'}, h('span', {class: 'confirm-text'}, spec.confirm), ok, no);
      }
      const button = makeButton(spec);
      button.addEventListener('click', () => (spec.click ? spec.click(button) : spec.confirm ? askConfirm(spec.key) : execute(spec, button)));
      return button;
    }));
  });
  if (changed && focusedKey) {
    const again = [...container.querySelectorAll('[data-key]')].find((el) => el.dataset.key === focusedKey);
    if (again) again.focus({preventScroll: true});
  }
}

export function badge(text, tone, icon) {
  return h('span', {class: 'badge', data: {tone: tone || 'neutral'}}, icon ? svgIcon(icon, 12) : null, text);
}

export function emptyState(title, hint) {
  return h('div', {class: 'empty'}, h('strong', null, title), hint ? h('p', {class: 'muted'}, hint) : null);
}
