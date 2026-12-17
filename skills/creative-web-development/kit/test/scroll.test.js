import test from 'node:test';
import assert from 'node:assert/strict';
import { createScroll, scrollProgress, segment } from '../src/modules/scroll.js';

test('scrollProgress is 0..1 and safe when nothing scrolls', () => {
  assert.equal(scrollProgress(0, 2000, 1000), 0);
  assert.equal(scrollProgress(500, 2000, 1000), 0.5);
  assert.equal(scrollProgress(1200, 2000, 1000), 1); // overscroll bounce
  assert.equal(scrollProgress(-30, 2000, 1000), 0);
  assert.equal(scrollProgress(0, 800, 1000), 0);
});

test('segment remaps a sub-range', () => {
  assert.ok(Math.abs(segment(0.35, 0.2, 0.3) - 0.5) < 1e-9);
  assert.equal(segment(0.1, 0.2, 0.3), 0);
  assert.equal(segment(0.9, 0.2, 0.3), 1);
});

test('createScroll tracks an element and removes its listener on dispose', () => {
  const el = Object.assign(new EventTarget(), { scrollTop: 0, scrollHeight: 300, clientHeight: 100 });
  const scroll = createScroll({ element: el, target: el });
  el.scrollTop = 100;
  el.dispatchEvent(new Event('scroll'));
  assert.equal(scroll.progress, 0.5);
  scroll.dispose();
  el.scrollTop = 200;
  el.dispatchEvent(new Event('scroll'));
  assert.equal(scroll.progress, 0.5);
});
