import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';

const script = join(import.meta.dirname, '..', 'new-project.mjs');
const run = (...args) => spawnSync(process.execPath, [script, ...args], { encoding: 'utf8' });
const temp = () => mkdtempSync(join(tmpdir(), 'cwd-new-'));

test('copies the kit into a new dir without node_modules, dist or shots', () => {
  const dest = join(temp(), 'site');
  const r = run(dest);
  assert.equal(r.status, 0, r.stderr);
  for (const f of ['package.json', '.gitignore', 'src/modules/ready.js']) assert.ok(existsSync(join(dest, f)), f);
  for (const f of ['node_modules', 'dist', 'shots']) assert.ok(!existsSync(join(dest, f)), f);
});

test('accepts an existing empty dir', () => {
  const dest = temp();
  assert.equal(run(dest).status, 0);
  assert.ok(existsSync(join(dest, 'package.json')));
});

test('refuses a non-empty target and leaves it alone', () => {
  const dest = temp();
  writeFileSync(join(dest, 'package.json'), 'mine');
  const r = run(dest);
  assert.notEqual(r.status, 0);
  assert.match(r.stderr, /not empty/);
  assert.equal(readFileSync(join(dest, 'package.json'), 'utf8'), 'mine');
  assert.ok(!existsSync(join(dest, 'src')));
});

test('refuses a file target and a missing argument', () => {
  const file = join(temp(), 'f');
  writeFileSync(file, 'x');
  assert.notEqual(run(file).status, 0);
  assert.equal(readFileSync(file, 'utf8'), 'x');
  assert.match(run().stderr, /usage/i);
});
