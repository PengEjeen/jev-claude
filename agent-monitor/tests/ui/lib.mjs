// Reusable helpers for the dashboard UI smoke test. Only dependency: playwright-core (installed outside the repo).
import { spawn, execFileSync } from 'node:child_process';
import { chmodSync, copyFileSync, existsSync, mkdirSync, mkdtempSync, writeFileSync } from 'node:fs';
import net from 'node:net';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

export const HERE = path.dirname(fileURLToPath(import.meta.url));
export const APP = path.resolve(HERE, '..', '..');
export const VIEWPORTS = { desktop: { width: 1440, height: 900 }, phone: { width: 390, height: 844 }, small: { width: 360, height: 740 } };
export const CONTROL_KEY = 'ui-smoke-test-key-0123456789abcdefABCDEF'; // 32-128 chars of [A-Za-z0-9_-]

/* ---------- results ---------- */
export class Report {
  constructor() { this.rows = []; }
  check(name, ok, detail = '') { this.rows.push({ name, ok: !!ok, detail }); console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${detail ? '  -- ' + detail : ''}`); return !!ok; }
  note(name, detail) { this.rows.push({ name, ok: true, note: true, detail }); console.log(`NOTE  ${name}  -- ${detail}`); }
  get failed() { return this.rows.filter(r => !r.ok); }
}

/* ---------- ports / servers ---------- */
export function freePort(start) {
  return new Promise((resolve, reject) => {
    const tryPort = p => {
      if (p > start + 200) return reject(new Error('no free port'));
      const s = net.createServer();
      s.once('error', () => tryPort(p + 1));
      s.listen(p, '127.0.0.1', () => s.close(() => resolve(p)));
    };
    tryPort(start);
  });
}
async function waitHttp(url, ms = 15000) {
  const end = Date.now() + ms;
  while (Date.now() < end) {
    try { if ((await fetch(url)).ok) return; } catch { /* not up yet */ }
    await new Promise(r => setTimeout(r, 200));
  }
  throw new Error('server did not start: ' + url);
}

/** Create the seeded fake HOME (new directory outside /tmp/) and return the manifest printed by seed.py. */
export function seedHome(baseDir = process.env.SEED_BASE || '/var/tmp') {
  mkdirSync(baseDir, { recursive: true });
  const root = mkdtempSync(path.join(baseDir, 'jev-ui-seed-'));
  const out = execFileSync('python3', ['-I', path.join(HERE, 'seed.py'), root], { encoding: 'utf8' });
  return JSON.parse(out.trim().split('\n').pop());
}

/**
 * Start server.py against the seeded HOME. control=true uses --control --control-key-stdin with CONTROL_KEY and
 * registers alpha and beta (NOT 'outside'). Returns {url, pid, stop()}. stop() only signals the child it started.
 */
export async function startServer(manifest, { control = false, port } = {}) {
  port = await freePort(port || Number(process.env.PORT_BASE || 8780));
  const args = [path.join(APP, 'server.py'), '--port', String(port)];
  if (control) args.push('--control', '--control-key-stdin', '--project', 'alpha=' + manifest.alpha, '--project', 'beta=' + manifest.beta,
    '--inbox', path.join(manifest.root, 'inbox'));
  const env = { ...process.env, HOME: manifest.home, XDG_STATE_HOME: path.join(manifest.home, '.local', 'state'), JEV_CLAUDE_BIN: '/bin/false' };
  delete env.CLAUDE_CONFIG_DIR; delete env.CODEX_HOME;
  const child = spawn('python3', args, { env, stdio: ['pipe', 'pipe', 'pipe'] });
  let log = '';
  child.stdout.on('data', d => { log += d; }); child.stderr.on('data', d => { log += d; });
  if (control) child.stdin.write(CONTROL_KEY + '\n');
  try { await waitHttp(`http://localhost:${port}/dashboard`); }
  catch (e) { child.kill('SIGTERM'); throw new Error(e.message + '\n' + log); }
  return {
    url: `http://localhost:${port}`, pid: child.pid, log: () => log,
    stop: () => new Promise(res => { child.once('exit', res); if (control) child.stdin.end(); setTimeout(() => child.kill('SIGTERM'), 1500); }),
  };
}

/** A harmless process the server recognises as an agent: a copy of `sleep` named `claude` running in cwd. */
export function fakeAgentProcess(manifest, cwd) {
  const bin = path.join(manifest.root, 'bin');
  mkdirSync(bin, { recursive: true });
  const exe = path.join(bin, 'claude');
  if (!existsSync(exe)) { copyFileSync('/bin/sleep', exe); chmodSync(exe, 0o755); }
  const child = spawn(exe, ['600'], { cwd, stdio: 'ignore', detached: false });
  return { pid: child.pid, alive: () => { try { process.kill(child.pid, 0); return true; } catch { return false; } }, kill: () => { try { process.kill(child.pid, 'SIGTERM'); } catch { /* gone */ } } };
}
export const alive = pid => { try { process.kill(pid, 0); return true; } catch { return false; } };

/* ---------- browser ---------- */
/**
 * Korean glyphs need a CJK font. Pass FONT_DIR (e.g. /mnt/c/Windows/Fonts on WSL, where malgun.ttf already exists) to
 * expose an already-installed font dir to Chromium through a private fontconfig file. Nothing is installed or downloaded.
 */
export function fontEnv(manifestRoot) {
  const dir = process.env.FONT_DIR;
  if (!dir || !existsSync(dir)) return {};
  const conf = path.join(manifestRoot || mkdtempSync('/var/tmp/jev-ui-font-'), 'fonts.conf');
  writeFileSync(conf, `<?xml version="1.0"?><!DOCTYPE fontconfig SYSTEM "fonts.dtd"><fontconfig><include ignore_missing="yes">/etc/fonts/fonts.conf</include><dir>${dir}</dir></fontconfig>`);
  return { FONTCONFIG_FILE: conf };
}
export async function launch(chromium, extraEnv = {}) {
  const executablePath = process.env.CHROME_PATH;
  if (!executablePath) throw new Error('CHROME_PATH is required');
  return chromium.launch({ executablePath, args: ['--no-sandbox'], env: { ...process.env, ...extraEnv } });
}

/** New page with console/page-error/failed-request capture. problems[] must stay empty for a pass. */
export async function newPage(browser, viewport, { hasTouch = false } = {}) {
  const context = await browser.newContext({ viewport, hasTouch, isMobile: hasTouch && viewport.width < 600, locale: 'ko-KR' });
  const page = await context.newPage();
  const problems = [];
  const benign = [];
  const expected403 = [];  // the browser logs every 403 fetch; a rejected control key is a deliberate probe
  page.on('console', m => {
    if (!['error', 'warning'].includes(m.type())) return;
    const t = `[console.${m.type()}] ${m.text()} @ ${m.location().url}`;
    if (m.type() === 'error' && /status of 403/.test(m.text()) && /\/api\/control/.test(m.location().url)) { expected403.push(t); return; }
    (/favicon\.ico/.test(t) || /Failed to load resource.*404/.test(m.text()) && /favicon/.test(m.location().url) ? benign : problems).push(t);
  });
  page.on('pageerror', e => problems.push('[pageerror] ' + e.message));
  // ERR_ABORTED is the browser cancelling an in-flight poll on navigation/close, not a failed request.
  page.on('requestfailed', r => { const e = (r.failure() || {}).errorText; (e === 'net::ERR_ABORTED' ? benign : problems).push('[requestfailed] ' + r.url() + ' ' + e); });
  return { context, page, problems, benign, expected403 };
}

/* ---------- selector-agnostic lookups: data-testid first, ARIA role/name fallback ---------- */
export const tid = (page, id) => page.locator(`[data-testid="${id}"]`);
export async function any(page, id, fallback) { const l = tid(page, id); return (await l.count()) ? l : fallback(); }
export const projectTabs = page => any(page, 'project-tab', () => page.getByRole('tab'));
export const tabNamed = (page, re) => page.getByRole('tab', { name: re });
export const usageBar = page => any(page, 'usage-bar', () => page.getByRole('region', { name: /사용량|usage/i }).first());
export const healthBanner = page => any(page, 'health-banner', () => page.getByRole('alert'));
export const sessionToggles = page => any(page, 'session-toggle', () => page.locator('button[aria-expanded]'));
export const planCards = page => any(page, 'plan-card', () => page.locator('tr, li, article').filter({ hasText: /ALPHA-ONLY|BETA-ONLY/ }));
export const text = async page => (await page.locator('body').innerText());

/** Open a project by clicking its island (exact slug, else the first island whose name starts with `name`). */
export async function selectProject(page, name) {
  await page.waitForSelector('[data-testid=project-tab]');
  const slug = await page.evaluate(n => {
    const all = [...document.querySelectorAll('[data-testid=project-tab]')];
    const hit = all.find(t => t.dataset.slug === n)
      || all.filter(t => t.getAttribute('aria-label').startsWith(n)).sort((a, b) => a.getAttribute('aria-label').localeCompare(b.getAttribute('aria-label')))[0];
    return hit?.dataset.slug;
  }, name);
  const island = page.locator(`[data-testid=project-tab][data-slug="${slug}"]`);
  await island.click();
  await page.waitForFunction(n => !document.getElementById('view-project').hidden && document.getElementById('ph-name').textContent.startsWith(n), name, { timeout: 5000 });
  await page.waitForTimeout(700);   // the map narrows or widens and the islands glide to their new places
}

/** The menu bar (usage, health, control key, automation, theme) is shown on demand. */
export async function openMenu(page) {
  if (await page.locator('#app').getAttribute('data-menu') !== 'open') await tid(page, 'menu-button').click();
}
export async function closeMenu(page) {
  if (await page.locator('#app').getAttribute('data-menu') === 'open') await tid(page, 'menu-button').click();
}

export const TAB_IDS = ['chat', 'plan', 'agents', 'activity', 'usage'];
/** One workspace tab per concern (data-testid tab-<id>); while the chat is open they sit behind the panel's "more" control. */
export async function openTab(page, id) {
  const tab = page.locator(`[data-testid="tab-${id}"]`);
  if (!await tab.isVisible()) await tid(page, 'panel-more').click();
  await tab.click();
  await page.waitForFunction(i => document.querySelector(`[data-testid="tab-${i}"]`)?.getAttribute('aria-selected') === 'true', id, { timeout: 5000 });
  await page.waitForTimeout(250);
}
export const panelText = page => page.locator('#view-project').innerText();
/** Text of every workspace tab of the open project (the map behind shows every project by design, so it is left out). */
export async function allTabsText(page) {
  let out = '';
  for (const id of TAB_IDS) { await openTab(page, id); await page.waitForTimeout(id === 'agents' ? 1000 : 150); out += '\n' + await panelText(page) + '\n' + await page.locator('#feed').textContent(); }
  return out;
}

/* ---------- layout probes (run in page) ---------- */
export function layoutProbe(page) {
  return page.evaluate(() => {
    const vw = document.documentElement.clientWidth;
    const out = { vw, scrollW: document.documentElement.scrollWidth, bodyScrollW: document.body.scrollWidth, small: [], clipped: [] };
    const sel = 'button, a[href], [role=tab], summary, input, select, textarea, [role=button]';
    const inScroller = el => { for (let p = el.parentElement; p && p !== document.body; p = p.parentElement) { const o = getComputedStyle(p).overflowX; if ((o === 'auto' || o === 'scroll') && p.scrollWidth > p.clientWidth) return p; } return null; };
    for (const el of document.querySelectorAll(sel)) {
      const r = el.getBoundingClientRect();
      const cs = getComputedStyle(el);
      if (!r.width || !r.height || cs.visibility === 'hidden' || el.closest('[hidden]')) continue;
      const name = (el.getAttribute('aria-label') || el.textContent || el.type || el.tagName).trim().slice(0, 30);
      if (r.height < 36 || r.width < 36) out.small.push(`${el.tagName.toLowerCase()}"${name}" ${Math.round(r.width)}x${Math.round(r.height)}`);
      if (r.right > vw + 1 && !inScroller(el)) out.clipped.push(`${el.tagName.toLowerCase()}"${name}" right=${Math.round(r.right)} vw=${vw}`);
    }
    for (const el of document.querySelectorAll('h1,h2,h3,p,span,b,td,th,div')) {
      if (el.children.length) continue;
      const r = el.getBoundingClientRect();
      if (r.width && r.right > vw + 1 && !inScroller(el) && !el.closest('[hidden]')) out.clipped.push(`${el.tagName.toLowerCase()}"${(el.textContent || '').trim().slice(0, 30)}" right=${Math.round(r.right)}`);
    }
    out.small = [...new Set(out.small)]; out.clipped = [...new Set(out.clipped)].slice(0, 15);
    return out;
  });
}

/* ---------- number matching for "usage bar equals /api/status" ---------- */
export function numberVariants(n) {
  const v = new Set([String(n), n.toLocaleString('en-US'), n.toLocaleString('ko-KR')]);
  const abbr = (d, s, div) => { v.add((n / div).toFixed(d) + s); v.add((n / div).toFixed(d).replace(/\.0$/, '') + s); };
  if (n >= 1e3) { abbr(0, 'k', 1e3); abbr(1, 'k', 1e3); abbr(0, 'K', 1e3); abbr(1, 'K', 1e3); }
  if (n >= 1e6) { abbr(0, 'M', 1e6); abbr(1, 'M', 1e6); }
  return [...v];
}
export const textHasNumber = (s, n) => numberVariants(n).some(x => new RegExp('(^|[^0-9.,])' + x.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '($|[^0-9])').test(s));
export const json = async url => (await fetch(url)).json();
