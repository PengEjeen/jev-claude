#!/usr/bin/env node
// Real-browser smoke test for the agent-monitor dashboard (served at /dashboard).
//
//   CHROME_PATH=~/.cache/ms-playwright/chromium-1208/chrome-linux64/chrome node smoke.mjs
//
// Env: CHROME_PATH (required), BASE_URL (optional; see README), PORT_BASE (default 8780), OUT_DIR (screenshots),
//      FONT_DIR (optional dir of already-installed fonts, e.g. /mnt/c/Windows/Fonts), SEED_BASE (default /var/tmp).
// Without BASE_URL the test seeds a fake HOME and starts its own read-only and --control servers on PORT_BASE+.
// With BASE_URL only the data-independent checks run (console, layout, keyboard) against that already-running server.
import { execFileSync } from 'node:child_process';
import { mkdirSync } from 'node:fs';
import { createRequire } from 'node:module';
import { pathToFileURL } from 'node:url';
import { APP } from './lib.mjs';
import path from 'node:path';
import {
  CONTROL_KEY, Report, TAB_IDS, openTab, allTabsText, VIEWPORTS, alive, fakeAgentProcess, fontEnv, healthBanner, json, launch, layoutProbe, newPage,
  projectTabs, seedHome, selectProject, sessionToggles, startServer, text, textHasNumber, usageBar,
} from './lib.mjs';

const require = createRequire(import.meta.url);
let chromium;
try { ({ chromium } = require(process.env.PLAYWRIGHT_CORE || 'playwright-core')); }
catch { console.error('playwright-core not found. Install it OUTSIDE the repo and set NODE_PATH, see README.md'); process.exit(2); }

const OUT = process.env.OUT_DIR || path.join(process.env.TMPDIR || '/var/tmp', 'jev-ui-smoke-shots');
mkdirSync(OUT, { recursive: true });
const R = new Report();
const EXTERNAL = !!process.env.BASE_URL;
const shot = (page, name) => page.screenshot({ path: path.join(OUT, name + '.png'), fullPage: true }).catch(() => {});
const section = async (name, fn) => { try { await fn(); } catch (e) { R.check(name + ' (no exception)', false, String(e.stack || e).split('\n').slice(0, 3).join(' | ')); } };
const settle = page => page.waitForResponse(r => r.url().includes('/api/status'), { timeout: 8000 }).catch(() => {});
const selectedTab = async page => (await page.getByRole('tab', { selected: true }).first().textContent().catch(() => '')).trim();

let manifest, plain, ctl, browser;
const cleanup = [];
try {
  let base = process.env.BASE_URL;
  if (!EXTERNAL) {
    manifest = seedHome();
    plain = await startServer(manifest, { control: false });
    cleanup.push(() => plain.stop());
    base = plain.url;
    const api = await json(base + '/api/status');
    R.check('seed: API exposes both seeded projects and every plan status',
      api.sessions.length >= 5 && api.plans.length === 9 && new Set(api.plans.map(p => p.status)).size === 7
      && ['review-pending', 'reviewed', 'needs-revision', 'running', 'session_ended', 'failed', 'queued'].every(s => api.plans.some(p => p.status === s)),
      `sessions=${api.sessions.length} plans=${api.plans.map(p => p.status).join(',')}`);
    R.check('seed: per-project usage in API equals seeded transcripts', api.usage.projects[manifest.alpha]?.today.total.out === manifest.alphaOutputTokens && api.usage.projects[manifest.beta]?.today.total.out === manifest.betaOutputTokens,
      `alpha ${api.usage.projects[manifest.alpha]?.today.total.out}/${manifest.alphaOutputTokens}`);
  }
  const DASH = base + '/dashboard';
  browser = await launch(chromium, fontEnv(manifest && manifest.root));
  cleanup.push(() => browser.close());

  /* ---------- 0. Korean font availability (honest reporting) ---------- */
  await section('korean', async () => {
    const fenv = { ...process.env, ...fontEnv(manifest && manifest.root) };
    let ko = '';
    try { ko = execFileSync('fc-list', [':lang=ko', 'file'], { encoding: 'utf8', env: fenv }); } catch { /* no fc-list */ }
    const scalable = ko.split('\n').filter(l => /\.(ttf|otf|ttc|woff2?)/i.test(l));
    const { page, problems, context } = await newPage(browser, VIEWPORTS.desktop);
    await page.goto(DASH); await page.waitForTimeout(800);
    const distinct = await page.evaluate(() => {
      const c = document.createElement('canvas'); c.width = 40; c.height = 40; const g = c.getContext('2d');
      g.font = '28px ' + getComputedStyle(document.body).fontFamily;
      const h = ch => { g.clearRect(0, 0, 40, 40); g.fillText(ch, 2, 30); return c.toDataURL(); };
      return new Set(['가', '힣', '뷁', '꿻']).size === new Set(['가', '힣', '뷁', '꿻'].map(h)).size;
    });
    await shot(page, 'korean-overview-1440');
    if (distinct && scalable.length) R.check('korean: distinct Hangul glyphs rasterised (not tofu)', true, `fonts: ${scalable.length} scalable ko font files; screenshot ${OUT}/korean-overview-1440.png`);
    else R.note('korean NOT VERIFIED', `no scalable Korean font visible to Chromium (fc-list :lang=ko scalable=${scalable.length}, glyphs distinct=${distinct}). Layout of Korean strings was tested with fallback glyphs only. Set FONT_DIR to an installed font dir.`);
    R.check('korean: no console problems', problems.length === 0, problems.join(' | ')); await context.close();
  });

  /* ---------- 1. viewports: overflow / tap targets / clipping ---------- */
  for (const [vpName, vp] of Object.entries(VIEWPORTS)) {
    await section('viewport ' + vpName, async () => {
      const { page, problems, benign, context } = await newPage(browser, vp, { hasTouch: vp.width < 600 });
      await page.goto(DASH); await settle(page); await page.waitForTimeout(500);
      const views = [['overview', null]];
      if (!EXTERNAL) views.push(['alpha', 'alpha'], ['beta', 'beta']);
      else { const first = await (await projectTabs(page)).count(); if (first > 1) views.push(['first', null]); }
      const probes = [];
      for (const [label, project] of views) {
        if (!project) { probes.push([label, null, null]); continue; }
        for (const tabId of TAB_IDS) probes.push([label + '/' + tabId, project, tabId]);
      }
      for (const [label, project, tabId] of probes) {
        if (project) { await selectProject(page, project); await openTab(page, tabId); }
        if (tabId === 'agents') { const t = await sessionToggles(page); if (await t.count()) await t.first().click(); await page.waitForTimeout(1000); }
        await page.waitForTimeout(300);
        const p = await layoutProbe(page);
        const tag = `${vp.width}px ${label}`;
        R.check(`${tag}: no leaked null/undefined/NaN/[object] text`, !/(^|[^\w])(null|undefined|NaN)([^\w]|$)|\[object /.test(await text(page)), (await text(page)).match(/.{0,30}(null|undefined|NaN|\[object).{0,20}/)?.[0] || '');
        R.check(`${tag}: no horizontal page scroll`, p.scrollW <= p.vw && p.bodyScrollW <= p.vw, `scrollWidth=${p.scrollW} viewport=${p.vw}`);
        R.check(`${tag}: interactive targets >= 36px`, p.small.length === 0, p.small.slice(0, 8).join('; '));
        R.check(`${tag}: nothing clipped past the right edge`, p.clipped.length === 0, p.clipped.slice(0, 5).join('; '));
        await shot(page, `${label.replace('/', '-')}-${vp.width}`);
      }
      R.check(`${vp.width}px: zero console errors/warnings/page errors`, problems.length === 0, problems.join(' | '));
      if (benign.length) R.note('benign browser noise (ignored)', `${benign.length}x ${benign[0]} (aborted polls on navigation/close, or favicon 404)`);
      await context.close();
    });
  }

  /* ---------- 2. project tabs: keyboard + URL hash ---------- */
  await section('tabs', async () => {
    const { page, problems, context } = await newPage(browser, VIEWPORTS.desktop);
    await page.goto(DASH); await settle(page);
    const tabs = await projectTabs(page);
    const n = await tabs.count();
    R.check('tabs: tablist has an overview tab plus project tabs', n >= (EXTERNAL ? 1 : 3), `tabs=${n}`);
    const tabIndexZero = await page.evaluate(() => [...document.querySelectorAll('[role=tablist]')].filter(l => l.getClientRects().length).map(l => [...l.querySelectorAll('[role=tab]')].filter(t => t.tabIndex === 0).length));
    R.check('tabs: roving tabindex (exactly one tab per visible tablist in the Tab order)', tabIndexZero.length >= 1 && tabIndexZero.every(n => n === 1), `tabindex=0 per tablist=${tabIndexZero}`);
    await page.getByRole('tab', { selected: true }).first().focus();
    const before = await selectedTab(page);
    await page.keyboard.press('ArrowRight'); await page.waitForTimeout(300);
    const after = await selectedTab(page);
    R.check('tabs: ArrowRight selects the next tab and keeps focus on it', n < 2 || (after !== before && await page.evaluate(() => document.activeElement.getAttribute('role') === 'tab' && document.activeElement.getAttribute('aria-selected') === 'true')), `${before} -> ${after}`);
    const hash = await page.evaluate(() => location.hash);
    R.check('tabs: selecting a project is reflected in the URL hash', n < 2 || hash.length > 1, `hash=${hash}`);
    await page.reload(); await settle(page); await page.waitForTimeout(500);
    R.check('tabs: deep link (reload with hash) restores the same tab', n < 2 || (await selectedTab(page)) === after, `after reload: ${await selectedTab(page)}`);
    await page.getByRole('tab', { selected: true }).first().focus();
    await page.keyboard.press('End'); await page.waitForTimeout(250);
    const last = await selectedTab(page);
    await page.keyboard.press('Home'); await page.waitForTimeout(250);
    R.check('tabs: End/Home jump to last/first tab', n < 2 || (last !== (await selectedTab(page))), `${last} .. ${await selectedTab(page)}`);
    await page.keyboard.press('Tab'); await page.waitForTimeout(100);
    R.check('tabs: Tab leaves the tablist (single tab stop)', await page.evaluate(() => !document.activeElement.closest('[role=tablist]') || document.activeElement.closest('[role=tablist]').getAttribute('aria-label') !== '프로젝트'));
    R.check('tabs: no console problems', problems.length === 0, problems.join(' | '));
    await context.close();
  });

  /* ---------- 3. sessions: keyboard expand/collapse, aria-expanded, focus across refresh ---------- */
  await section('sessions', async () => {
    const { page, problems, context } = await newPage(browser, VIEWPORTS.desktop);
    await page.goto(DASH); await settle(page);
    if (!EXTERNAL) await selectProject(page, 'alpha');
    else { const t = await projectTabs(page); if (await t.count() > 1) await t.nth(1).click(); await page.waitForTimeout(500); }
    if (await page.locator('[data-testid="tab-agents"]').count()) await openTab(page, 'agents');
    await page.waitForTimeout(800);
    const toggles = await sessionToggles(page);
    const count = await toggles.count();
    R.check('sessions: expandable session rows exist', EXTERNAL ? true : count >= 3, `count=${count}`);
    if (!count) { await context.close(); return; }
    R.check('sessions: all toggles start collapsed with aria-expanded=false', (await toggles.evaluateAll(els => els.every(e => e.getAttribute('aria-expanded') === 'false'))));
    await page.evaluate(() => document.activeElement && document.activeElement.blur());
    let tabs = 0, hit = false;
    for (; tabs < 150; tabs++) {
      await page.keyboard.press('Tab');
      if (await page.evaluate(() => document.activeElement.hasAttribute('aria-expanded') && document.activeElement.tagName === 'BUTTON')) { hit = true; break; }
    }
    R.check('sessions: first session toggle reachable with Tab', hit, `after ${tabs + 1} Tab presses`);
    if (!hit) { await context.close(); return; }
    const info = () => page.evaluate(() => { const a = document.activeElement; const c = a.getAttribute('aria-controls'); const t = c && document.getElementById(c);
      return { label: a.textContent.trim(), expanded: a.getAttribute('aria-expanded'), controls: c, targetVisible: !!(t && !t.hidden && t.getBoundingClientRect().height > 0), tag: a.tagName }; });
    const key = (await info()).label;
    await page.keyboard.press('Enter'); await page.waitForTimeout(150);
    let i = await info();
    R.check('sessions: Enter expands (aria-expanded=true, controlled panel visible)', i.expanded === 'true' && (i.controls ? i.targetVisible : true), JSON.stringify(i));
    await page.keyboard.press('Space'); await page.waitForTimeout(150);
    i = await info();
    R.check('sessions: Space collapses (aria-expanded=false, panel hidden)', i.expanded === 'false' && !i.targetVisible, JSON.stringify(i));
    await page.keyboard.press('Space'); await page.waitForTimeout(150);
    R.check('sessions: Space re-expands', (await info()).expanded === 'true');
    await settle(page); await settle(page); await settle(page); // >= 2 refresh cycles (3 s interval)
    await page.waitForTimeout(300);
    i = await info();
    R.check('sessions: focus + expanded state survive the periodic refresh', i.label === key && i.expanded === 'true' && i.tag === 'BUTTON', JSON.stringify(i));
    await page.keyboard.press('Tab'); await page.keyboard.press('Shift+Tab');
    R.check('sessions: Shift+Tab returns to the same toggle after a refresh', (await info()).label === key);
    R.check('sessions: no console problems', problems.length === 0, problems.join(' | '));
    await context.close();
  });

  if (!EXTERNAL) {
    /* ---------- 4. isolation, plans, health, usage ---------- */
    await section('isolation+usage', async () => {
      const { page, problems, context } = await newPage(browser, VIEWPORTS.desktop);
      await page.goto(DASH); await settle(page); await page.waitForTimeout(500);
      const api = await json(base + '/api/status');
      const over = await text(page);
      R.check('overview: both seeded projects listed', /alpha/.test(over) && /beta/.test(over));
      const banner = await healthBanner(page);
      const bt = (await banner.count()) ? (await banner.first().innerText()) : '';
      R.check('overview: outage banner names beta (3 fallback failures) and not alpha', /beta/.test(bt) && !/alpha/.test(bt), bt.slice(0, 120));

      for (const [me, other, mine, theirs] of [['alpha', 'beta', ['ALPHA-ONLY', 'alpha-planner', 'alpha-skill', 'alpha-mcp', '알파 전용'], ['BETA-ONLY', 'beta-reviewer', 'beta-skill', 'beta-mcp', '베타 전용']], ['beta', 'alpha', ['BETA-ONLY', 'beta-reviewer', 'beta-skill', 'beta-mcp'], ['ALPHA-ONLY', 'alpha-planner', 'alpha-skill', 'alpha-mcp']]]) {
        await selectProject(page, me); await page.waitForTimeout(1200); // config fetch
        const t = await allTabsText(page);
        R.check(`isolation: ${me} page shows its own data`, mine.every(m => t.includes(m)), 'missing: ' + mine.filter(m => !t.includes(m)).join(','));
        R.check(`isolation: ${me} page never shows ${other}'s data`, theirs.every(m => !t.includes(m)), 'leaked: ' + theirs.filter(m => t.includes(m)).join(','));
        const b2 = await healthBanner(page);
        const vis = (await b2.count()) ? await b2.first().isVisible() : false;
        R.check(`health: banner ${me === 'beta' ? 'visible' : 'absent'} on ${me}`, vis === (me === 'beta'), `visible=${vis}`);
        const pu = api.usage.projects[me === 'alpha' ? manifest.alpha : manifest.beta].today.models;
        const miss = Object.entries(pu).flatMap(([m, x]) => [['out', x.out], ['in', x.in]].filter(([, v]) => !textHasNumber(t, v)).map(([k, v]) => `${m}.${k}=${v}`));
        R.check(`usage: ${me} project view shows its own per-model token numbers from /api/status`, miss.length === 0, 'missing: ' + miss.join(', '));
        await shot(page, 'project-' + me + '-1440');
      }
      const plansAlpha = ['검토 대기 기획', '검토 완료 기획', '수정 필요', '실행 중'];
      await selectProject(page, 'alpha');
      const ta = await allTabsText(page);
      R.check('plans: alpha shows review-pending / reviewed / needs-revision / running plans', plansAlpha.every(m => ta.includes(m)), 'missing: ' + plansAlpha.filter(m => !ta.includes(m)).join(','));
      await selectProject(page, 'beta');
      const tb = await allTabsText(page);
      R.check('plans: beta shows queued / reviewed / session_ended / failed plans', ['접수 기획', '검토 완료', '세션 종료', '실패 기획'].every(m => tb.includes(m)));

      // usage bar vs /api/status
      await selectProject(page, 'alpha');
      const bar = await usageBar(page);
      const u = (await json(base + '/api/status')).usage;
      const bt2 = await bar.first().innerText();
      const exp = [['today input', u.today.total.in], ['today output', u.today.total.out], ['today cache read', u.today.total.cacheRead], ['last 5h output', u.last5h.total.out], ['last 5h calls', u.last5h.total.calls]];
      for (const [name, v] of exp) R.check(`usage bar: ${name} equals /api/status (${v})`, textHasNumber(bt2, v), bt2.replace(/\s+/g, ' ').slice(0, 160));
      await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight)); await page.waitForTimeout(200);
      const box = await bar.first().boundingBox();
      R.check('usage bar: stays visible while scrolled to the bottom', !!box && box.y >= -1 && box.y < 120, JSON.stringify(box));
      R.check('isolation+usage: no console problems', problems.length === 0, problems.join(' | '));
      await context.close();
    });


    /* ---------- 4b. regressions found by the independent review (plain, read-only server) ---------- */
    await section('regress: unregistered project seen only through a plan (H1)', async () => {
      const { page, problems, context } = await newPage(browser, VIEWPORTS.desktop);
      const configRequests = [];
      page.on('request', r => { if (r.url().includes('/api/project')) configRequests.push(decodeURIComponent(r.url())); });
      await page.goto(DASH); await settle(page);
      await selectProject(page, 'ghost'); await openTab(page, 'agents'); await page.waitForTimeout(1600);
      const t = await text(page);
      R.check('H1: agents tab of a plan-only unregistered project renders (no console/page error, no render-error badge)', problems.length === 0 && !(await page.locator('#render-error').isVisible()), problems.join(' | '));
      R.check('H1: it explains that the project is not registered instead of crashing', /등록되지 않은 프로젝트/.test(t));
      R.check('H1: connection indicator stays truthful (연결됨)', /연결됨/.test(await page.locator('#conn-text').innerText()));
      R.check('H1: no /api/project request is made for it (would 404)', configRequests.every(u => !u.includes('/ghost')), configRequests.join(','));
      await shot(page, 'ghost-agents-1440');
      for (const id of ['chat', 'plan', 'activity', 'usage']) { await openTab(page, id); }
      R.check('H1: every other tab of that project also renders cleanly', problems.length === 0, problems.join(' | '));
      await context.close();
    });
    await section('regress: render errors are not "connection lost" (H1b)', async () => {
      const { page, context } = await newPage(browser, VIEWPORTS.desktop);
      const errors = [];
      page.on('console', m => { if (m.type() === 'error' && /render error/.test(m.text())) errors.push(m.text()); });
      await page.route('**/api/status', async route => {
        const r = await route.fetch();
        if (r.status() !== 200) return route.fulfill({ response: r });
        const j = await r.json(); j.usage = { today: {} };   // breaks the top bar renderer only
        route.fulfill({ response: r, json: j });
      });
      await page.goto(DASH); await page.waitForTimeout(2500);
      R.check('H1b: a render error shows the render-error badge and logs to the console', await page.locator('#render-error').isVisible() && errors.length >= 1, `errors=${errors.length}`);
      R.check('H1b: the connection indicator still says 연결됨 (server answered)', /연결됨/.test(await page.locator('#conn-text').innerText()) && !/끊김/.test(await page.locator('#conn-text').innerText()));
      await context.close();
    });
    await section('regress: slugs (M1) and malformed hash (M3) and skip link (L1)', async () => {
      const { page, problems, context } = await newPage(browser, VIEWPORTS.desktop);
      await page.goto(DASH); await settle(page); await page.waitForTimeout(500);
      const hrefs = await page.getByTestId('project-tab').evaluateAll(els => els.map(e => [e.textContent, e.getAttribute('href')]));
      const alphas = hrefs.filter(([txt]) => /alpha \(/.test(txt));
      R.check('M1: two projects with the same folder name get different slugs', alphas.length === 2 && alphas[0][1] !== alphas[1][1] && alphas.every(([, h]) => /~[0-9a-f]{10}\//.test(h)), JSON.stringify(alphas));
      const dupHref = alphas.find(([txt]) => /zz\/alpha/.test(txt))[1];
      await page.goto(DASH + dupHref); await settle(page); await page.waitForTimeout(600);
      await page.reload(); await settle(page); await page.waitForTimeout(600);
      const sel = (await page.getByRole('tab', { selected: true }).first().textContent()).trim();
      R.check('M1: the deep link to the second "alpha" survives a reload and is that project (not the other alpha)', /zz\/alpha/.test(sel), sel);
      R.check('M1: that project never shows the real alpha\'s data', !(await allTabsText(page)).includes('ALPHA-ONLY'));
      await page.goto(DASH + '#/%E0'); await settle(page); await page.waitForTimeout(500);
      R.check('M3: malformed hash #/%E0 falls back to the overview without errors', problems.length === 0 && /개요/.test((await page.getByRole('tab', { selected: true }).first().textContent())), problems.join(' | '));
      await page.goto(DASH + '#/alpha~x/plan'); await settle(page);
      R.check('M3: unknown project slug also falls back to the overview', /개요/.test((await page.getByRole('tab', { selected: true }).first().textContent())));
      await selectProject(page, 'ghost'); const before = await page.evaluate(() => location.hash);
      await page.locator('.skip').focus(); await page.keyboard.press('Enter'); await page.waitForTimeout(300);
      R.check('L1: skip link focuses main without changing the route hash', (await page.evaluate(() => location.hash)) === before && await page.evaluate(() => document.activeElement.id === 'main'), before);
      await context.close();
    });
    await section('regress: model slugs are order independent (M1, unit)', async () => {
      const { buildModel, slugFor } = await import(pathToFileURL(path.join(APP, 'static', 'model.js')).href);
      const snap = (paths, registered = []) => ({ sessions: paths.map((p, i) => ({ id: 's' + i, project: p, status: 'complete', updated: 1 })), events: [], plans: [], processes: [], registered });
      const solo = buildModel(snap(['/a/x/app'])).projects[0].slug;
      const pair = buildModel(snap(['/b/y/app', '/a/x/app'])).projects.find(p => p.path === '/a/x/app').slug;
      const reversed = buildModel(snap(['/a/x/app', '/b/y/app'])).projects.find(p => p.path === '/a/x/app').slug;
      R.check('M1: a project keeps its slug whether or not a same-named folder exists, in any order', solo === pair && pair === reversed, [solo, pair, reversed].join(' '));
      R.check('M1: a project registered as "overview" cannot shadow the overview route', slugFor('/p/x', 'overview') !== 'overview' && buildModel(snap([], [{ name: 'overview', path: '/p/x' }])).projects[0].slug !== 'overview');
      R.check('M1: registered aliases are used as they are and can never equal an unregistered slug', slugFor('/p/alpha', 'alpha') === 'alpha' && /~/.test(slugFor('/p/alpha', '')));
      const many = buildModel(snap(Array.from({ length: 300 }, (_, i) => '/p/' + (i % 7) + '/same/' + i))).projects.map(p => p.slug);
      R.check('M1: 300 projects with the same folder name still get unique slugs', new Set(many).size === 300);
    });
    await section('regress: hung server shows disconnected (L3)', async () => {
      const { page, context } = await newPage(browser, VIEWPORTS.desktop);
      await page.goto(DASH); await settle(page); await page.waitForTimeout(600);
      R.check('L3: starts connected', /연결됨/.test(await page.locator('#conn-text').innerText()));
      await page.route('**/api/status', () => { /* never answered */ });
      await page.waitForFunction(() => /끊김/.test(document.getElementById('conn-text').textContent), null, { timeout: 20000 }).then(() => R.check('L3: a hung /api/status turns the indicator to disconnected within ~10 s (AbortController timeout)', true), () => R.check('L3: a hung /api/status turns the indicator to disconnected within ~10 s', false));
      await context.close();
    });
    await section('regress: per-project UI state (L4)', async () => {
      const { page, problems, context } = await newPage(browser, VIEWPORTS.desktop);
      await page.goto(DASH); await settle(page);
      await selectProject(page, 'beta'); await openTab(page, 'activity');
      await page.locator('#f-fail').check(); await page.locator('#f-source').selectOption('fallback');
      await selectProject(page, 'alpha'); await page.waitForTimeout(400);
      R.check('L4: alpha activity filters start clean (beta\'s failure/source filters do not leak)', !(await page.locator('#f-fail').isChecked()) && (await page.locator('#f-source').inputValue()) === '');
      await selectProject(page, 'beta'); await page.waitForTimeout(400);
      R.check('L4: beta\'s own filters come back when returning to it', (await page.locator('#f-fail').isChecked()) && (await page.locator('#f-source').inputValue()) === 'fallback');
      await selectProject(page, 'alpha'); await openTab(page, 'agents'); await page.waitForTimeout(1800);
      await page.getByTestId('agent-card').evaluateAll(els => els.forEach(e => { e.__mine = 1; }));
      await selectProject(page, 'beta'); await page.waitForTimeout(1800);
      const reused = await page.getByTestId('agent-card').evaluateAll(els => els.filter(e => e.__mine).map(e => e.textContent.slice(0, 20)));
      R.check('L4: agent cards (even the shared user-scope agent) are not reused across projects', reused.length === 0 && (await page.getByTestId('agent-card').count()) >= 1, reused.join(','));
      R.check('L4: no console problems', problems.length === 0, problems.join(' | '));
      await context.close();
    });
    await section('regress: server-side L6 / L9', async () => {
      const out = execFileSync('python3', ['-I', '-c', `import sys, types; sys.path.insert(0, ${JSON.stringify(APP)}); import server; srv = types.SimpleNamespace(control_projects={}); print(len(server.allowed_project_paths(srv, [{'project': '/var/tmp/a\\x00b'}, {'project': '/var/tmp'}])))`], { encoding: 'utf8' }).trim();
      R.check('L6: a NUL byte in a session cwd does not crash allowed_project_paths', out === '1', out);
      for (const p of ['/legacy', '/dashboard-old']) {
        const r = await fetch(base + p); const csp = r.headers.get('content-security-policy') || ''; const body = await r.text();
        R.check(`L9: ${p} has nosniff, X-Frame-Options DENY and a frame-ancestors-only CSP (inline scripts still allowed)`, r.status === 200 && r.headers.get('x-content-type-options') === 'nosniff' && r.headers.get('x-frame-options') === 'DENY'
          && csp === "frame-ancestors 'none'" && /<script>/.test(body), `${r.status} csp=${csp}`);
      }
      const app = await fetch(base + '/');
      R.check('L9: the new page keeps its strict script-src CSP', /script-src 'self'/.test(app.headers.get('content-security-policy') || ''));
    });

    /* ---------- 5. control mode ---------- */
    await section('control', async () => {
      ctl = await startServer(manifest, { control: true });
      cleanup.push(() => ctl.stop());
      const post = (body, headers = {}) => fetch(ctl.url + '/api/control', { method: 'POST', headers: { 'Content-Type': 'application/json', ...headers }, body: JSON.stringify(body) });
      R.check('control API: 404 when the server is read-only', (await fetch(base + '/api/control', { method: 'POST', body: '{}' })).status === 404);
      R.check('control API: 403 without a key', (await post({ action: 'state' })).status === 403);
      R.check('control API: 403 with a wrong key', (await post({ action: 'state' }, { 'X-JEV-Control': 'x'.repeat(40) })).status === 403);
      R.check('control API: 403 with the right key but a foreign Origin', (await post({ action: 'state' }, { 'X-JEV-Control': CONTROL_KEY, Origin: 'http://evil.example' })).status === 403);
      const inside = fakeAgentProcess(manifest, manifest.alpha);
      const outside = fakeAgentProcess(manifest, manifest.outside);
      cleanup.push(() => { inside.kill(); outside.kill(); });
      await new Promise(r => setTimeout(r, 500));
      const refused = await post({ action: 'stop_process', pid: String(outside.pid) }, { 'X-JEV-Control': CONTROL_KEY });
      R.check('control API: stop of a process outside registered projects is refused (400) and the process survives', refused.status === 400 && outside.alive(), `status=${refused.status} alive=${outside.alive()}`);

      const { page, problems, context, expected403 } = await newPage(browser, VIEWPORTS.desktop);
      await page.goto(ctl.url + '/dashboard'); await settle(page); await page.waitForTimeout(500);
      await selectProject(page, 'alpha'); await openTab(page, 'plan'); await page.waitForTimeout(500);
      const runBtn = () => page.getByTestId('plan-run');
      const stopBtn = () => page.getByTestId('process-row').filter({ hasText: String(inside.pid) }).getByRole('button', { name: /중지|stop/i });
      const modeText = async () => (await page.getByTestId('control-mode').innerText()).trim();
      const enterKey = async key => {
        await page.getByTestId('control-mode').click();
        const input = page.getByTestId('control-key-input');
        await input.fill(key); await input.press('Enter'); await page.waitForTimeout(800);
      };
      R.check('control: no run/stop buttons before a key is entered', (await runBtn().count()) === 0 && (await stopBtn().count()) === 0);
      R.check('control: mode indicator says read-only before the key', /읽기 전용/.test(await modeText()), await modeText());
      await page.getByTestId('control-mode').click();
      R.check('control: key form is reachable by label', (await page.getByLabel(/제어 키|control key/i).count()) >= 1 && (await page.getByTestId('control-key-input').count()) === 1);
      await page.keyboard.press('Escape');
      // 1) a WRONG key must never show 'control active' and the rejection must be visible (validated with a real authenticated call)
      await enterKey('wrong-key-wrong-key-wrong-key-wrong-key-0000');
      R.check('control: wrong key -> still read-only, no run/stop buttons, rejection visible', /읽기 전용/.test(await modeText()) && (await runBtn().count()) === 0
        && /거절|실패|확인하세요/.test(await text(page)) && inside.alive(), await modeText());
      // 2) the correct key (key lives in memory only, so reload clears the wrong one)
      await page.reload(); await settle(page); await page.waitForTimeout(500);
      await selectProject(page, 'alpha'); await openTab(page, 'plan');
      await enterKey(CONTROL_KEY);
      R.check('control: after the right key the indicator says 조작 가능', /조작 가능/.test(await modeText()), await modeText());
      R.check('control: after entering the key a run button appears for a reviewed/queued plan', (await runBtn().count()) >= 1, `run buttons=${await runBtn().count()}`);
      R.check('control: key is not left in the DOM/URL', !(await page.content()).includes(CONTROL_KEY) && !page.url().includes(CONTROL_KEY));
      // inline confirm for run (cancel only: a real run would spawn the runner)
      await runBtn().first().focus(); await page.keyboard.press('Enter'); await page.waitForTimeout(200);
      const okBtn = page.getByTestId('confirm-button');
      R.check('control: run asks for inline confirmation (confirm + cancel buttons)', (await okBtn.count()) === 1 && (await page.getByTestId('cancel-button').count()) === 1);
      R.check('control: focus moves to the confirm button', await page.evaluate(() => document.activeElement.dataset.testid === 'confirm-button'));
      await settle(page); await settle(page);
      R.check('control: pending confirmation survives the 3 s refresh', (await okBtn.count()) === 1 && await page.evaluate(() => document.activeElement.dataset.testid === 'confirm-button'));
      await page.getByTestId('cancel-button').click(); await page.waitForTimeout(200);
      R.check('control: cancel restores the run button without sending anything', (await okBtn.count()) === 0 && (await runBtn().count()) >= 1);
      R.check('control: cancel returns focus to the run button', await page.evaluate(() => document.activeElement.dataset.testid === 'plan-run'));
      // stop a fake process inside a registered project
      await openTab(page, 'agents'); await settle(page);
      R.check('control: stop button exists for the fake agent inside a registered project', (await stopBtn().count()) === 1, `pid=${inside.pid}`);
      R.check('control: only registered-project processes are listed in alpha (outside process absent)', (await page.getByTestId('process-row').filter({ hasText: String(outside.pid) }).count()) === 0);
      await stopBtn().first().click(); await page.waitForTimeout(200);
      R.check('control: process is still alive after the first click (confirm step)', inside.alive());
      await page.getByTestId('confirm-button').click();
      await page.waitForTimeout(1500);
      R.check('control: confirmed stop terminates the fake process', !inside.alive());
      // chat composer against the real control actions (fake desktop_jobs DB in the seeded XDG_STATE_HOME)
      await openTab(page, 'chat'); await page.waitForTimeout(800);
      const draft = '초안 ' + Date.now();
      await page.getByTestId('composer').locator('textarea').fill(draft);
      await settle(page); await settle(page); await settle(page);
      R.check('chat: composer draft survives 3 refresh cycles', (await page.getByTestId('composer').locator('textarea').inputValue()) === draft);
      await page.getByTestId('composer').locator('textarea').press('Enter'); await page.waitForTimeout(1500);
      R.check('chat: Enter sends the message (appears in the transcript, composer cleared)', (await text(page)).includes(draft) && (await page.getByTestId('composer').locator('textarea').inputValue()) === '');
      await page.getByTestId('composer').locator('input[type=file]').setInputFiles([{ name: 'note.txt', mimeType: 'text/plain', buffer: Buffer.from('hello') }]);
      await page.getByTestId('send-button').click(); await page.waitForTimeout(1500);
      R.check('chat: a message with only an attachment is accepted', (await text(page)).includes('note.txt'));
      await selectProject(page, 'beta'); await openTab(page, 'chat'); await page.waitForTimeout(800);
      R.check('chat: beta transcript does not contain alpha messages', !(await text(page)).includes(draft));

      // M2: control on -> off -> on -> off keeps the stop button and the read-only label in sync
      const inside2 = fakeAgentProcess(manifest, manifest.alpha); cleanup.push(() => inside2.kill());
      await selectProject(page, 'alpha'); await openTab(page, 'agents'); await page.waitForTimeout(1500);
      const procState = async () => page.getByTestId('process-row').filter({ hasText: String(inside2.pid) }).evaluate(row => ({
        stop: [...row.querySelectorAll('button')].filter(b => /중지/.test(b.textContent)).length,
        label: [...row.querySelectorAll('.ro-note')].filter(n => !n.hidden && n.getBoundingClientRect().width > 0).length }));
      const clearKey = async () => { await page.getByTestId('control-mode').click(); await page.getByRole('button', { name: '제어 키 지우기' }).click(); await page.waitForTimeout(500); };
      let st = await procState();
      R.check('M2: control on -> stop button, no read-only label', st.stop === 1 && st.label === 0, JSON.stringify(st));
      await clearKey(); st = await procState();
      R.check('M2: control off -> no stop button, read-only label shown', st.stop === 0 && st.label === 1, JSON.stringify(st));
      await enterKey(CONTROL_KEY); await page.waitForTimeout(500); st = await procState();
      R.check('M2: control on again -> stop button back, label gone', st.stop === 1 && st.label === 0, JSON.stringify(st));
      await clearKey(); st = await procState();
      R.check('M2: control off again -> read-only label, no button', st.stop === 0 && st.label === 1, JSON.stringify(st));
      await enterKey(CONTROL_KEY); await page.waitForTimeout(400);

      // L2: log drawer is tied to the project
      await selectProject(page, 'alpha'); await openTab(page, 'plan'); await page.waitForTimeout(600);
      await page.getByTestId('plan-log').first().click(); await page.waitForTimeout(800);
      R.check('L2: 로그 보기 opens the drawer with the log text', await page.locator('#logdrawer').isVisible() && /seed log line ALPHA/.test(await page.locator('#logdrawer-text').innerText()));
      await selectProject(page, 'beta'); await page.waitForTimeout(500);
      R.check('L2: switching project closes the drawer (no alpha log under beta)', !(await page.locator('#logdrawer').isVisible()) && !(await text(page)).includes('seed log line ALPHA'));

      // L5: a finishing send in one project must not re-enable the other project's button
      let creates = 0;
      await page.route('**/api/control', async route => {
        let body = {}; try { body = route.request().postDataJSON() || {}; } catch { /* none */ }
        if (body.action === 'create') { creates += 1; await new Promise(r => setTimeout(r, creates === 1 ? 1500 : 6000)); }
        route.continue();
      });
      await selectProject(page, 'alpha'); await openTab(page, 'chat'); await page.waitForTimeout(500);
      await page.getByTestId('composer').locator('textarea').fill('L5 alpha');
      await page.getByTestId('send-button').click();
      await selectProject(page, 'beta'); await openTab(page, 'chat'); await page.waitForTimeout(300);
      await page.getByTestId('composer').locator('textarea').fill('L5 beta');
      await page.getByTestId('send-button').click(); await page.waitForTimeout(2600);   // alpha's send has finished by now, beta's has not
      R.check('L5: beta\'s send button stays disabled ("전송 중…") after alpha\'s send finished', await page.getByTestId('send-button').isDisabled() && /전송 중/.test(await page.getByTestId('send-button').innerText()));
      await page.waitForTimeout(6000);
      R.check('L5: beta\'s button is enabled again once its own send finished', !(await page.getByTestId('send-button').isDisabled()));
      await page.unroute('**/api/control');

      // #control= set after load is consumed and stripped
      const p2 = await newPage(browser, VIEWPORTS.desktop);
      await p2.page.goto(ctl.url + '/'); await settle(p2.page); await p2.page.waitForTimeout(600);
      R.check('control hash: starts read-only', /읽기 전용/.test(await p2.page.getByTestId('control-mode').innerText()));
      await p2.page.evaluate(k => { location.hash = '#control=' + k; }, CONTROL_KEY); await p2.page.waitForTimeout(1500);
      R.check('control hash: a #control= set after load is consumed (조작 가능) and stripped from the URL', /조작 가능/.test(await p2.page.getByTestId('control-mode').innerText()) && !p2.page.url().includes(CONTROL_KEY) && !p2.page.url().includes('control='), p2.page.url());
      R.check('control hash: no console problems', p2.problems.length === 0, p2.problems.join(' | '));
      await p2.context.close();
      await shot(page, 'control-1440');
      R.check('control: the wrong key produced exactly one 403 on /api/control (validated by a real call, not trusted)', expected403.length === 1, `403s=${expected403.length}`);
      R.check('control: no other console problems', problems.length === 0, problems.join(' | '));
      await context.close();
    });
  }
} catch (e) {
  R.check('harness (no fatal error)', false, String(e.stack || e));
} finally {
  for (const fn of cleanup.reverse()) { try { await fn(); } catch { /* best effort */ } }
}
const failed = R.failed;
console.log(`\n${R.rows.filter(r => !r.note).length - failed.length} passed, ${failed.length} failed, ${R.rows.filter(r => r.note).length} notes. Screenshots: ${OUT}${manifest ? '\nSeed dir (delete manually when done): ' + manifest.root : ''}`);
process.exit(failed.length ? 1 : 0);
