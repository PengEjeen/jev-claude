const clamp01 = (x) => Math.min(1, Math.max(0, x));

export function scrollProgress(scrollTop, scrollHeight, clientHeight) {
  const range = scrollHeight - clientHeight;
  return range > 0 ? clamp01(scrollTop / range) : 0;
}

/** 0..1 inside [from, from + length] of the overall progress: drives one section. */
export const segment = (progress, from, length) => clamp01((progress - from) / length);

/**
 * Reads native scroll (no hijacking, so touch and keyboard keep working).
 * Smoothing belongs to the consumer, e.g. the camera rig.
 */
export function createScroll({ element = document.scrollingElement, target = window } = {}) {
  let progress = 0;
  const read = () => {
    progress = scrollProgress(element.scrollTop, element.scrollHeight, element.clientHeight);
  };
  target.addEventListener('scroll', read, { passive: true });
  read();
  return {
    get progress() { return progress; },
    update() {},
    resize: read,
    dispose: () => target.removeEventListener('scroll', read),
  };
}
