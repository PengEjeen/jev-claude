// Tiny DOM helpers. Everything is built with createElement/textContent: there is no innerHTML anywhere.
const SVG = 'http://www.w3.org/2000/svg';

export function h(tag, props, ...children) {
  const node = document.createElement(tag);
  if (props) {
    for (const [key, value] of Object.entries(props)) {
      if (value === undefined || value === null || value === false) continue;
      if (key === 'class') node.className = value;
      else if (key === 'text') node.textContent = value;
      else if (key === 'on') for (const [type, fn] of Object.entries(value)) node.addEventListener(type, fn);
      else if (key === 'testid') node.setAttribute('data-testid', value);
      else if (key === 'data') for (const [name, v] of Object.entries(value)) node.dataset[name] = v;
      else if (value === true) node.setAttribute(key, '');
      else node.setAttribute(key, String(value));
    }
  }
  append(node, children);
  return node;
}

export function append(node, children) {
  for (const child of children.flat(Infinity)) {
    if (child === null || child === undefined || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

export function setText(node, text) {
  const value = text === null || text === undefined ? '' : String(text);
  if (node.textContent !== value) node.textContent = value;
}

export function setAttr(node, name, value) {
  if (value === null || value === undefined || value === false) {
    if (node.hasAttribute(name)) node.removeAttribute(name);
  } else {
    const next = value === true ? '' : String(value);
    if (node.getAttribute(name) !== next) node.setAttribute(name, next);
  }
}

export function setHidden(node, hidden) {
  if (node.hidden !== Boolean(hidden)) node.hidden = Boolean(hidden);
}

export function setClass(node, name, on) {
  if (node.classList.contains(name) !== Boolean(on)) node.classList.toggle(name, Boolean(on));
}

// Run fn only when the signature changed since the last call for this node.
export function whenChanged(node, slot, signature, fn) {
  const text = typeof signature === 'string' ? signature : JSON.stringify(signature);
  node.__sig = node.__sig || {};
  if (node.__sig[slot] === text) return false;
  node.__sig[slot] = text;
  fn();
  return true;
}

// Keyed reconcile: reuse the element for each key, patch it in place, only move nodes that are out of order.
// Focus is restored if a move dropped it, so a refresh never steals or loses focus.
export function reconcile(parent, items, keyOf, create, update) {
  const store = parent.__keyed || (parent.__keyed = new Map());
  const active = document.activeElement;
  const keep = new Set();
  const order = [];
  for (const item of items) {
    const key = String(keyOf(item));
    if (keep.has(key)) continue;
    keep.add(key);
    let node = store.get(key);
    if (!node) {
      node = create(item, key);
      node.__key = key;
      store.set(key, node);
    }
    update(node, item, key);
    order.push(node);
  }
  for (const [key, node] of store) {
    if (!keep.has(key)) {
      store.delete(key);
      node.remove();
    }
  }
  let cursor = parent.firstElementChild;
  // Elements that are not managed (e.g. a leading empty-state node) are skipped by only tracking managed ones.
  const managed = (node) => node && store.get(node.__key) === node;
  while (cursor && !managed(cursor)) cursor = cursor.nextElementSibling;
  for (const node of order) {
    if (cursor === node) {
      cursor = cursor.nextElementSibling;
      while (cursor && !managed(cursor)) cursor = cursor.nextElementSibling;
    } else {
      parent.insertBefore(node, cursor);
    }
  }
  if (active && active !== document.activeElement && active.isConnected && parent.contains(active)) {
    active.focus({preventScroll: true});
  }
  return order;
}

export function svgIcon(name, size = 16) {
  const paths = {
    play: ['M8 5v14l11-7z'],
    x: ['M6 6l12 12', 'M18 6L6 18'],
    clock: ['M12 7v5l3 2', 'circle'],
    dot: ['circle-small'],
    check: ['M5 12l5 5 9-10'],
    warn: ['M12 4l9 16H3z', 'M12 10v4', 'M12 17v.5'],
    lock: ['M7 11V8a5 5 0 0110 0v3', 'M6 11h12v9H6z'],
    chat: ['M4 5h16v11H9l-5 4z'],
    pause: ['M8 6v12', 'M16 6v12'],
    info: ['circle', 'M12 11v5', 'M12 8v.5'],
    stop: ['M7 7h10v10H7z'],
  };
  const svg = document.createElementNS(SVG, 'svg');
  svg.setAttribute('viewBox', '0 0 24 24');
  svg.setAttribute('width', String(size));
  svg.setAttribute('height', String(size));
  svg.setAttribute('aria-hidden', 'true');
  svg.setAttribute('focusable', 'false');
  svg.setAttribute('class', 'icon icon-' + name);
  for (const d of paths[name] || paths.dot) {
    if (d === 'circle' || d === 'circle-small') {
      const c = document.createElementNS(SVG, 'circle');
      c.setAttribute('cx', '12');
      c.setAttribute('cy', '12');
      c.setAttribute('r', d === 'circle' ? '9' : '5');
      if (d === 'circle-small') c.setAttribute('class', 'fill');
      svg.append(c);
    } else {
      const p = document.createElementNS(SVG, 'path');
      p.setAttribute('d', d);
      svg.append(p);
    }
  }
  return svg;
}

// replaceChildren that skips null/undefined/false (replaceChildren(null) would insert the text "null").
export function fill(node, ...children) {
  node.replaceChildren(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
}
