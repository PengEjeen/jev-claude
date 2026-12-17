// Contract with scripts/screenshot.mjs: a page is ready once this has run.
export function ready({ renderer } = {}) {
  window.__stats = () => ({
    ...(renderer?.info ? { render: { ...renderer.info.render }, memory: { ...renderer.info.memory } } : {}),
  });
  requestAnimationFrame(() => requestAnimationFrame(() => { window.__ready = true; }));
}

export function pixelRatio() {
  const mobile = matchMedia('(pointer: coarse)').matches;
  return Math.min(window.devicePixelRatio || 1, mobile ? 1.5 : 2);
}

export const reducedMotion = () => matchMedia('(prefers-reduced-motion: reduce)').matches;

/** `await createRenderer(THREE.WebGLRenderer, options)`: without WebGL2 it shows a message instead of throwing. */
export function createRenderer(Renderer, options) {
  try {
    return new Renderer(options);
  } catch (error) {
    console.warn(error);
    const note = document.querySelector('.hud')
      ?? document.body.appendChild(Object.assign(document.createElement('p'), { className: 'hud' }));
    note.setAttribute('role', 'alert');
    note.textContent = 'This demo needs WebGL2, which is not available in this browser.';
    return new Promise(() => {}); // never settles: the calling module stops here, nothing uncaught
  }
}
