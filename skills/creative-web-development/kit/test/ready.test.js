import assert from 'node:assert/strict';
import test from 'node:test';
import { createRenderer } from '../src/modules/ready.js';

const note = { setAttribute() {}, textContent: 'hint' };
globalThis.document = { querySelector: () => note };

test('createRenderer returns the renderer and leaves the page alone', () => {
  assert.ok(createRenderer(class {}) instanceof Object);
  assert.equal(note.textContent, 'hint');
});

test('createRenderer shows a message and never resolves when the context cannot be created', async (t) => {
  t.mock.method(console, 'warn', () => {});
  const result = createRenderer(class { constructor() { throw new Error('no context'); } });
  assert.equal(await Promise.race([result, 'pending']), 'pending');
  assert.match(note.textContent, /needs WebGL2/);
});
