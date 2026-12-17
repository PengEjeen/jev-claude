import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { existsSync, mkdtempSync, readFileSync } from 'node:fs';
import { createServer } from 'node:http';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';

const script = join(import.meta.dirname, '..', 'screenshot.mjs');
const kit = join(import.meta.dirname, '..', '..', 'kit');
const skip = !existsSync(join(kit, 'node_modules', 'playwright')) && 'run npm install in kit/ first';
const meta = '<!doctype html><meta name="viewport" content="width=device-width, initial-scale=1">';
const pages = {
  '/ok': `${meta}<div style="height:3000px">ok</div><script>window.__stats=()=>({n:1});window.__ready=true</script>`,
  '/bad': `${meta}<div style="width:2000px">wide</div><img src="/missing.png"><script>console.error('boom-console');window.__ready=true;throw new Error('boom-page')</script>`,
  '/never': `${meta}never ready`,
};

async function shoot(path, cwd = kit) {
  const server = createServer((req, res) => {
    const body = pages[req.url];
    res.writeHead(body ? 200 : 404, { 'content-type': 'text/html' }).end(body);
  });
  await new Promise((done) => server.listen(0, '127.0.0.1', done));
  const out = mkdtempSync(join(tmpdir(), 'cwd-shots-'));
  const child = spawn(process.execPath,
    [script, `http://127.0.0.1:${server.address().port}${path}`, '--out', out, '--wait', '50'], { cwd });
  let stderr = '';
  child.stderr.on('data', (d) => { stderr += d; });
  child.stdout.resume();
  const status = await new Promise((done) => child.on('close', done));
  server.close();
  const file = join(out, 'report.json');
  return { status, stderr, out, report: existsSync(file) ? JSON.parse(readFileSync(file, 'utf8')) : null };
}

test('captures both viewports at three scroll positions and exits 0', { skip }, async () => {
  const { status, stderr, out, report } = await shoot('/ok');
  assert.equal(status, 0, stderr);
  for (const v of ['desktop', 'phone']) {
    for (const s of [0, 50, 100]) assert.ok(existsSync(join(out, `${v}-${s}.png`)), `${v}-${s}`);
    const r = report.viewports[v];
    assert.equal(r.ready, true);
    assert.equal(r.horizontalOverflow, false);
    assert.deepEqual(r.stats, { n: 1 });
    assert.deepEqual(r.pageErrors, []);
    assert.equal(typeof r.renderer, 'string');
    assert.equal(typeof r.softwareRenderer, 'boolean');
    assert.ok(r.frameTimeMs > 0);
  }
  // PNG width is at offset 16: the phone is captured at DPR 3
  assert.equal(readFileSync(join(out, 'phone-0.png')).readUInt32BE(16), 390 * 3);
});

test('exits 1 on a page that throws and reports what broke', { skip }, async () => {
  const { status, report } = await shoot('/bad');
  assert.equal(status, 1);
  const r = report.viewports.phone;
  assert.match(r.pageErrors.join(), /boom-page/);
  assert.match(r.consoleErrors.join(), /boom-console/);
  assert.match(r.failedRequests.join(), /404.*missing\.png/);
  assert.equal(r.horizontalOverflow, true);
});

test('exits 1 when the page never sets __ready', { skip, timeout: 90_000 }, async () => {
  const { status, report } = await shoot('/never');
  assert.equal(status, 1);
  assert.equal(report.viewports.desktop.ready, false);
});

test('says how to get playwright when the cwd has none', async () => {
  const { status, stderr } = await shoot('/ok', tmpdir());
  assert.equal(status, 2);
  assert.match(stderr, /npm (i|install) -D playwright/);
});
