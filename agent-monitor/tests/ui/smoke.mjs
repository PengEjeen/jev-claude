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
import { request as httpRequest } from 'node:http';
import { mkdirSync, renameSync, unlinkSync, writeFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { pathToFileURL } from 'node:url';
import { APP } from './lib.mjs';
import path from 'node:path';
import {
  CONTROL_KEY, Report, TAB_IDS, openTab, allTabsText, VIEWPORTS, alive, fakeAgentProcess, fontEnv, healthBanner, json, launch, layoutProbe, newPage,
  projectTabs, seedHome, selectProject, sessionToggles, startServer, text, tid, textHasNumber, usageBar,
  openMenu, closeMenu, panelText,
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
const ONLY = process.env.SECTIONS ? new RegExp(process.env.SECTIONS) : null;   // run a part; several parts can run at once on different PORT_BASEs
const section = async (name, fn) => { if (ONLY && !ONLY.test(name)) return; try { await fn(); } catch (e) { R.check(name + ' (no exception)', false, String(e.stack || e).split('\n').slice(0, 3).join(' | ')); } };
const settle = page => page.waitForResponse(r => r.url().includes('/api/status'), { timeout: 8000 }).catch(() => {});
const selectedTab = async page => (await page.getByRole('tab', { selected: true }).first().textContent().catch(() => '')).trim();
const focusedIsland = page => page.evaluate(() => document.activeElement?.dataset?.slug || '');
const panelOpen = page => page.locator('#view-project').isVisible();
async function alertsBanner(page) {   // the outage banner sits behind the warning mark
  if (await tid(page, 'alert-button').isVisible() && await page.locator('#alerts').isHidden()) await tid(page, 'alert-button').click();
  const banner = await healthBanner(page);
  return (await banner.count()) && await banner.first().isVisible() ? banner.first().innerText() : '';
}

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
      api.sessions.length >= 5 && api.plans.length === 13 && new Set(api.plans.map(p => p.status)).size === 7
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

  /* ---------- 2. islands and workspace tabs: keyboard, URL hash, open/close ---------- */
  await section('tabs', async () => {
    const { page, problems, context } = await newPage(browser, VIEWPORTS.desktop);
    await page.goto(DASH); await settle(page); await page.waitForTimeout(500);
    const islands = await projectTabs(page);
    const n = await islands.count();
    R.check('map: one island per project', n >= (EXTERNAL ? 0 : 4), `islands=${n}`);
    if (!n) { await context.close(); return; }
    R.check('map: every island is a focusable button with a descriptive name', await islands.evaluateAll(els => els.every(e => e.getAttribute('role') === 'button' && e.tabIndex === 0 && /, (작업 중|쉬는 중),.*ChatGPT/.test(e.getAttribute('aria-label')))));
    await islands.first().focus();
    const first = await focusedIsland(page);
    await page.keyboard.press('ArrowRight');
    R.check('map: ArrowRight moves focus to the next island without opening it', n < 2 || ((await focusedIsland(page)) !== first && !(await panelOpen(page))));
    await page.keyboard.press('End'); const last = await focusedIsland(page);
    await page.keyboard.press('Home');
    R.check('map: End/Home jump to last/first island', n < 2 || (last !== first && (await focusedIsland(page)) === first), `${first} .. ${last}`);
    await page.keyboard.press('Enter'); await page.waitForTimeout(700);
    const hash = await page.evaluate(() => location.hash);
    R.check('panel: Enter on an island opens its chat, reflected in the URL hash, with focus inside', (await panelOpen(page)) && hash === `#/${first}/chat` && await page.evaluate(() => !!document.activeElement.closest('#view-project')), hash);
    R.check('panel: the map stays visible next to it', await page.locator('#map').isVisible() && (await page.locator('#mapwrap').boundingBox()).width > 300);
    await page.keyboard.press('Escape'); await page.waitForTimeout(700);
    R.check('panel: Escape closes it and returns focus to the island', !(await panelOpen(page)) && (await focusedIsland(page)) === first, await focusedIsland(page));
    await islands.first().click(); await page.waitForTimeout(700);
    await tid(page, 'panel-close').click(); await page.waitForTimeout(700);
    R.check('panel: the close button does the same', !(await panelOpen(page)) && (await focusedIsland(page)) === first);

    await islands.first().click(); await page.waitForTimeout(700);
    R.check('tabs: hidden behind the small control while the chat is open', !(await tid(page, 'tab-plan').isVisible()));
    await tid(page, 'panel-more').click();
    R.check('tabs: roving tabindex (exactly one tab in the Tab order)', (await page.locator('#tabs [role=tab][tabindex="0"]').count()) === 1);
    await page.getByRole('tab', { selected: true }).focus();
    const before = await selectedTab(page);
    await page.keyboard.press('ArrowRight'); await page.waitForTimeout(300);
    const after = await selectedTab(page);
    R.check('tabs: ArrowRight selects the next tab and keeps focus on it', after !== before && await page.evaluate(() => document.activeElement.getAttribute('role') === 'tab' && document.activeElement.getAttribute('aria-selected') === 'true'), `${before} -> ${after}`);
    await page.reload(); await settle(page); await page.waitForTimeout(700);
    R.check('tabs: deep link (reload with hash) restores the same tab', (await panelOpen(page)) && (await selectedTab(page)) === after, `after reload: ${await selectedTab(page)}`);
    await page.getByRole('tab', { selected: true }).focus();
    await page.keyboard.press('End'); await page.waitForTimeout(250);
    const end = await selectedTab(page);
    await page.keyboard.press('Home'); await page.waitForTimeout(250);
    R.check('tabs: End/Home jump to last/first tab', end !== (await selectedTab(page)), `${end} .. ${await selectedTab(page)}`);
    await page.keyboard.press('Tab'); await page.waitForTimeout(100);
    R.check('tabs: Tab leaves the tablist (single tab stop)', await page.evaluate(() => !document.activeElement.closest('[role=tablist]')));
    R.check('tabs: no console problems', problems.length === 0, problems.join(' | '));
    await context.close();
  });

  /* ---------- 3. sessions: keyboard expand/collapse, aria-expanded, focus across refresh ---------- */
  await section('sessions', async () => {
    const { page, problems, context } = await newPage(browser, VIEWPORTS.desktop);
    await page.goto(DASH); await settle(page);
    if (!EXTERNAL) await selectProject(page, 'alpha');
    else { const t = await projectTabs(page); if (await t.count()) await t.first().click(); await page.waitForTimeout(700); }
    if (await panelOpen(page)) await openTab(page, 'agents');
    await page.waitForTimeout(800);
    // External mode: the ARIA fallback would also match chrome buttons (feed toggle, automation pill), so use the testid only.
    const toggles = EXTERNAL ? tid(page, 'session-toggle') : await sessionToggles(page);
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
      const bt = await alertsBanner(page);
      R.check('overview: outage banner names beta (3 fallback failures) and not alpha', /beta/.test(bt) && !/alpha/.test(bt), bt.slice(0, 120));

      for (const [me, other, mine, theirs] of [['alpha', 'beta', ['ALPHA-ONLY', 'alpha-planner', 'alpha-skill', 'alpha-mcp', '알파 전용'], ['BETA-ONLY', 'beta-reviewer', 'beta-skill', 'beta-mcp', '베타 전용']], ['beta', 'alpha', ['BETA-ONLY', 'beta-reviewer', 'beta-skill', 'beta-mcp'], ['ALPHA-ONLY', 'alpha-planner', 'alpha-skill', 'alpha-mcp']]]) {
        await selectProject(page, me); await page.waitForTimeout(1200); // config fetch
        const t = await allTabsText(page);
        R.check(`isolation: ${me} page shows its own data`, mine.every(m => t.includes(m)), 'missing: ' + mine.filter(m => !t.includes(m)).join(','));
        R.check(`isolation: ${me} page never shows ${other}'s data`, theirs.every(m => !t.includes(m)), 'leaked: ' + theirs.filter(m => t.includes(m)).join(','));
        const vis = !!(await alertsBanner(page));
        if (await page.locator('#alerts').isVisible()) await tid(page, 'alert-button').click();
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
      await selectProject(page, 'alpha'); await openMenu(page);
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
      const hrefs = await page.getByTestId('project-tab').evaluateAll(els => els.map(e => [e.getAttribute('aria-label'), '#/' + e.dataset.slug + '/plan']));
      const alphas = hrefs.filter(([txt]) => /^alpha \(/.test(txt));
      R.check('M1: two projects with the same folder name get different slugs', alphas.length === 2 && alphas[0][1] !== alphas[1][1] && alphas.every(([, h]) => /~[0-9a-f]{10}\//.test(h)), JSON.stringify(alphas));
      const dupHref = alphas.find(([txt]) => /zz\/alpha/.test(txt))[1];
      await page.goto(DASH + dupHref); await settle(page); await page.waitForTimeout(600);
      await page.reload(); await settle(page); await page.waitForTimeout(600);
      const sel = await page.locator('#ph-name').innerText();
      R.check('M1: the deep link to the second "alpha" survives a reload and is that project (not the other alpha)', /zz\/alpha/.test(sel), sel);
      R.check('M1: that project never shows the real alpha\'s data', !(await allTabsText(page)).includes('ALPHA-ONLY'));
      await page.goto(DASH + '#/%E0'); await settle(page); await page.waitForTimeout(500);
      R.check('M3: malformed hash #/%E0 falls back to the overview without errors', problems.length === 0 && !(await panelOpen(page)) && await page.locator('#map').isVisible(), problems.join(' | '));
      await page.goto(DASH + '#/alpha~x/plan'); await settle(page);
      R.check('M3: unknown project slug also falls back to the overview', !(await panelOpen(page)) && await page.locator('#map').isVisible());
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
      await selectProject(page, 'alpha'); await openTab(page, 'activity');
      R.check('L4: alpha activity filters start clean (beta\'s failure/source filters do not leak)', !(await page.locator('#f-fail').isChecked()) && (await page.locator('#f-source').inputValue()) === '');
      await selectProject(page, 'beta'); await openTab(page, 'activity');
      R.check('L4: beta\'s own filters come back when returning to it', (await page.locator('#f-fail').isChecked()) && (await page.locator('#f-source').inputValue()) === 'fallback');
      await selectProject(page, 'alpha'); await openTab(page, 'agents'); await page.waitForTimeout(1800);
      await page.getByTestId('agent-card').evaluateAll(els => els.forEach(e => { e.__mine = 1; }));
      await selectProject(page, 'beta'); await openTab(page, 'agents'); await page.waitForTimeout(1800);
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

    /* ---------- 4b. automation heartbeat, revision badges, server robustness ---------- */
    await section('automation', async () => {
      const hb = (over = {}) => ({ pid: process.pid, ts: Date.now() / 1000, started: 1.7e9, autorun: true, autorevise: true, projects: ['alpha', 'beta'],
        queue: { review_pending: 2, reviewed: 1, running: 1, needs_revision: 1, failed_last_24h: 0 }, last_error: null, version: 1, ...over });
      const put = (data, raw) => { const tmp = manifest.heartbeat + '.tmp'; writeFileSync(tmp, raw ?? JSON.stringify(data)); renameSync(tmp, manifest.heartbeat); };
      const absent = () => { try { unlinkSync(manifest.heartbeat); } catch { /* already gone */ } };
      const pillText = page => page.getByTestId('automation-pill').innerText();
      const waitPill = (page, re) => page.waitForFunction(r => new RegExp(r).test(document.querySelector('[data-testid=automation-pill]').innerText), re.source, { timeout: 9000 }).then(() => true, () => false);
      const api = async (headers = {}) => { const r = await fetch(plain.url + '/api/status', { headers }); return { r, body: r.status === 200 ? await r.json() : null }; };

      // --- API contract
      put(hb({ extra_secret: 'KEY-LEAK', last_error: 'x'.repeat(5000) }));
      let { r, body } = await api();
      R.check('automation api: fresh heartbeat -> running, age small, pid alive, only whitelisted fields, error clipped',
        body.automation.state === 'running' && body.automation.ageSeconds < 5 && body.automation.pidAlive === true && !('extra_secret' in body.automation) && !JSON.stringify(body.automation).includes('KEY-LEAK')
        && body.automation.last_error.length <= 300 && body.automation.queue.review_pending === 2, JSON.stringify(body.automation).slice(0, 200));
      put(hb());
      const etag1 = (await api()).r.headers.get('etag');
      await new Promise(res => setTimeout(res, 1800)); put(hb());
      const again = await api({ 'If-None-Match': etag1 });
      R.check('automation api: a newer heartbeat with unchanged data still answers 304 (clock fields are not in the ETag)', again.r.status === 304, `status ${again.r.status}`);
      put(hb({ ts: Date.now() / 1000 - 60 }));
      const stale = await api({ 'If-None-Match': etag1 });
      R.check('automation api: stale (60 s old) -> state stale, ETag changes (200, not 304)', stale.r.status === 200 && stale.body.automation.state === 'stale' && stale.body.automation.ageSeconds >= 59, `${stale.r.status} ${stale.body?.automation.state}`);
      put(hb({ pid: 2147483000 }));
      R.check('automation api: fresh timestamp but the process is gone -> stale (process-gone)', (await api()).body.automation.state === 'stale' && (await api()).body.automation.problem === 'process-gone');
      put(null, '{"pid": 12, "ts": 1');   // truncated
      const broken = (await api()).body.automation;
      R.check('automation api: truncated/malformed heartbeat -> stale with a problem, never running', broken.state === 'stale' && broken.problem === 'invalid', JSON.stringify(broken));
      for (const [label, raw] of [['array', '[1,2]'], ['strings', JSON.stringify({ pid: 'a', ts: 'now', queue: 5, projects: 'x', autorun: 'yes' })], ['nan', '{"ts": NaN, "pid": 1}'], ['huge', '{"ts":1,"p":"' + 'z'.repeat(200000) + '"}']]) {
        put(null, raw); const a = (await api()).body.automation;
        R.check(`automation api: ${label} heartbeat is tolerated (stale, no crash, no 500)`, a.state === 'stale', JSON.stringify(a).slice(0, 120));
      }
      absent();
      R.check('automation api: no heartbeat file -> missing', (await api()).body.automation.state === 'missing');
      const hz = await fetch(plain.url + '/healthz'); const hzb = await hz.json();
      R.check('healthz: ok, pid, uptime, time, db readable; Host check applies', hz.status === 200 && hzb.ok === true && typeof hzb.pid === 'number' && hzb.uptimeSeconds >= 0 && Math.abs(hzb.time - Date.now() / 1000) < 5 && hzb.db === 'ok'
        && Object.keys(hzb).sort().join() === 'db,ok,pid,time,uptimeSeconds', JSON.stringify(hzb));
      const foreign = await new Promise(res => { const q = httpRequest({ host: '127.0.0.1', port: new URL(plain.url).port, path: '/healthz', headers: { Host: 'evil.example:80' } }, x => { x.resume(); res(x.statusCode); }); q.on('error', () => res(0)); q.end(); });
      R.check('healthz: a foreign Host header is refused (403)', foreign === 403, String(foreign));
      const head = await fetch(plain.url + '/api/status', { method: 'HEAD' });
      R.check('HEAD /api/status and /healthz: 200 with headers and an empty body', head.status === 200 && (await head.text()) === '' && (await fetch(plain.url + '/healthz', { method: 'HEAD' })).status === 200);
      const big = await fetch(plain.url + '/api/status?' + 'a=b&'.repeat(30000));
      R.check('hostile: a 120 KB query string is refused cleanly (414), server stays up', big.status === 414 && (await fetch(plain.url + '/healthz')).status === 200, String(big.status));
      const t0 = Date.now(); const many = await Promise.all(Array.from({ length: 60 }, () => fetch(plain.url + '/api/status').then(x => x.status)));
      R.check('hostile: 60 parallel /api/status all answer 200, quickly (shared snapshot cache)', many.every(x => x === 200) && Date.now() - t0 < 3000, `${Date.now() - t0} ms`);
      for (const bad of ['/static/../server.py', '/static/%2e%2e/server.py', '/static/app.js%00', '/api/project?path=%00', '/api/project?path=/etc']) {
        R.check('hostile: ' + bad + ' -> 404', (await fetch(plain.url + bad)).status === 404);
      }

      // --- UI: pill in all three states (+ stale with an error), popover, per-project line
      const { page, problems, context } = await newPage(browser, VIEWPORTS.desktop);
      put(hb()); await page.goto(DASH); await settle(page); await openMenu(page);
      R.check('automation pill: running -> 자동화 동작 중', await waitPill(page, /자동화 동작 중/) && (await page.getByTestId('automation-pill').getAttribute('data-automation')) === 'running', await pillText(page));
      await page.getByTestId('automation-pill').click();
      const pop = page.getByTestId('automation-pop');
      const popText = await pop.innerText();
      R.check('automation popover: autorun/autorevise on, projects, global queue counts, started time, last error', /자동 실행\s*켜짐/.test(popText) && /자동 수정 요청\s*켜짐/.test(popText) && /alpha, beta/.test(popText)
        && /검토 대기 2/.test(popText) && /대기열 \(전체 합계\)/.test(popText) && /시작/.test(popText) && /마지막 오류\s*없음/.test(popText) && (await page.getByTestId('automation-pill').getAttribute('aria-expanded')) === 'true', popText.replace(/\s+/g, ' ').slice(0, 300));
      await shot(page, 'automation-running-1440');
      await page.keyboard.press('Escape');
      R.check('automation popover: Escape closes it and returns focus to the pill', await pop.isHidden() && await page.evaluate(() => document.activeElement.dataset.testid === 'automation-pill'));
      await selectProject(page, 'alpha'); await openTab(page, 'plan');
      let line = await page.getByTestId('project-automation').innerText();
      R.check('project header: watched project says so and labels the queue as a total over all projects', /감시 중/.test(line) && /전체 대기열\(모든 프로젝트 합계\)/.test(line), line);
      await selectProject(page, 'beta'); await openTab(page, 'plan'); put(hb({ projects: ['alpha'], autorun: false })); await waitPill(page, /자동 실행 꺼짐/);
      line = await page.getByTestId('project-automation').innerText();
      R.check('project header: a project the daemon does not watch is called out', /감시하지 않습니다/.test(line), line);
      await selectProject(page, 'alpha'); await openTab(page, 'plan');
      line = await page.getByTestId('project-automation').innerText();
      R.check('autorun off: pill and project header say approved plans wait for a human', /자동화 동작 중 · 자동 실행 꺼짐/.test(await pillText(page)) && /사람이 실행할 때까지 대기/.test(line), `${await pillText(page)} | ${line}`);
      await page.getByTestId('automation-pill').click();
      R.check('autorun off: the popover states it plainly', /사람이 직접 실행할 때까지 대기/.test(await page.getByTestId('autorun-off-note').innerText()));
      await page.keyboard.press('Escape');

      put(hb({ ts: Date.now() / 1000 - 45, last_error: 'planner crashed: KeyError', autorun: true }));
      R.check('automation pill: stale -> 자동화 응답 없음 · N초 전 (red state, not colour alone) with the last error', await waitPill(page, /자동화 응답 없음 · \d+초 전/) && /KeyError/.test(await pillText(page))
        && (await page.getByTestId('automation-pill').getAttribute('data-state')) === 'bad', await pillText(page));
      const age1 = Number((await pillText(page)).match(/(\d+)초 전/)[1]); await page.waitForTimeout(3500);
      const age2 = Number((await pillText(page)).match(/(\d+)초 전/)?.[1] ?? 0);
      R.check('automation pill: the stale age keeps counting between polls (answers are 304)', age2 >= age1 + 2, `${age1}s -> ${age2}s`);
      await page.getByTestId('automation-pill').click();
      R.check('automation popover (stale): alert with the reason and the last error', /멈췄을 수 있습니다/.test(await pop.innerText()) && /planner crashed: KeyError/.test(await page.getByTestId('automation-last-error').innerText()));
      await shot(page, 'automation-stale-1440');
      await page.keyboard.press('Escape');
      line = await page.getByTestId('project-automation').innerText();
      R.check('project header (stale): says new plans may not be processed', /자동화 응답 없음/.test(line), line);

      await tid(page, 'alert-button').click();
      R.check('alerts: the warning mark lists a stopped automation', /자동화 응답 없음/.test(await page.locator('#alerts').innerText()));
      await page.keyboard.press('Escape');
      R.check('alerts: Escape closes the list, not the panel', await page.locator('#alerts').isHidden() && await panelOpen(page));

      absent();
      R.check('automation pill: no heartbeat -> 자동화 꺼짐', await waitPill(page, /^\s*자동화 꺼짐\s*$/) && (await page.getByTestId('automation-pill').getAttribute('data-automation')) === 'missing', await pillText(page));
      await page.getByTestId('automation-pill').click();
      R.check('automation popover (missing): explains that nothing is processed automatically', /자동으로 검토·실행되지 않습니다/.test(await pop.innerText()));
      await page.keyboard.press('Escape');
      await shot(page, 'automation-missing-1440');
      put(hb()); R.check('automation pill: recovers to 동작 중 when the daemon comes back', await waitPill(page, /자동화 동작 중/));
      R.check('automation: no console problems', problems.length === 0, problems.join(' | '));
      await context.close();

      // --- 390px: pill visible, popover fits, no overflow
      const m = await newPage(browser, VIEWPORTS.phone, { hasTouch: true });
      put(hb({ ts: Date.now() / 1000 - 90, last_error: 'a very long error message that must not push the page wider than the phone screen at all' }));
      await m.page.goto(DASH); await settle(m.page); await openMenu(m.page); await waitPill(m.page, /응답 없음/);
      await m.page.getByTestId('automation-pill').click(); await m.page.waitForTimeout(300);
      const probe = await layoutProbe(m.page);
      const box = await m.page.getByTestId('automation-pop').boundingBox();
      R.check('automation @390px: pill + popover fit the screen, no horizontal scroll, targets >= 36px', probe.scrollW <= probe.vw && box.x >= 0 && box.x + box.width <= probe.vw + 1 && probe.small.length === 0 && probe.clipped.length === 0,
        `scrollW=${probe.scrollW} box=${JSON.stringify(box)} small=${probe.small} clipped=${probe.clipped}`);
      await shot(m.page, 'automation-stale-390');
      R.check('automation @390px: no console problems', m.problems.length === 0, m.problems.join(' | '));
      await m.context.close();
      put(hb());

      // --- plan board: revision rounds and the cap note
      const b = await newPage(browser, VIEWPORTS.desktop);
      await b.page.goto(DASH); await settle(b.page);
      await selectProject(b.page, 'alpha'); await openTab(b.page, 'plan'); await b.page.waitForTimeout(500);
      const cardOf = t => b.page.getByTestId('plan-card').filter({ hasText: t });
      const roundOf = async t => (await cardOf(t).innerText()).match(/수정 라운드 (\d)\/(\d)/)?.slice(1).join('/') ?? 'none';
      R.check('revision badge: original has none, then 1/3, 2/3, 3/3', (await roundOf('ALPHA-CHAIN orig')) === 'none' && (await roundOf('ALPHA-CHAIN r1')) === '1/3' && (await roundOf('ALPHA-CHAIN r2')) === '2/3' && (await roundOf('ALPHA-CHAIN r3')) === '3/3',
        [await roundOf('ALPHA-CHAIN orig'), await roundOf('ALPHA-CHAIN r1'), await roundOf('ALPHA-CHAIN r2'), await roundOf('ALPHA-CHAIN r3')].join(' '));
      R.check('revision badge: unrelated plans have no round badge', (await roundOf('ALPHA-ONLY 검토 완료 기획')) === 'none');
      R.check('capped note: shown only on the plan that hit the cap, visible without opening the review', await cardOf('ALPHA-CHAIN r3').getByTestId('plan-capped').isVisible() && /한도\(3회\)에 도달/.test(await cardOf('ALPHA-CHAIN r3').getByTestId('plan-capped').innerText())
        && (await b.page.locator('[data-testid=plan-capped]:visible').count()) === 1);
      await shot(b.page, 'plan-board-revisions-1440');
      R.check('plan board: no console problems', b.problems.length === 0, b.problems.join(' | '));
      await b.context.close();
      put(hb());
    });

    /* ---------- 4c. the map itself ---------- */
    await section('map', async () => {
      const { page, problems, context } = await newPage(browser, VIEWPORTS.desktop);
      await page.goto(DASH); await settle(page); await page.waitForTimeout(700);
      const alpha = page.locator('[data-testid=project-tab][aria-label^="alpha (projects"]');
      const label = await alpha.getAttribute('aria-label');
      R.check('map: a running project shows its task, the file being touched and the minutes', /작업 중/.test(label) && /결제 오류/.test(await alpha.textContent()) && /(Checkout|cart)/.test(await alpha.textContent()) && /\d+분/.test(await alpha.textContent()), label);
      R.check('map: the lead and its helper both have a face', (await alpha.locator('.body').count()) >= 2);
      const rest = page.locator('[data-testid=project-tab][data-state=idle]');
      R.check('map: resting projects stay visible, smaller than the working ones', (await rest.count()) >= 1 && await rest.first().isVisible()
        && (await rest.first().boundingBox()).width < (await alpha.boundingBox()).width);
      R.check('timeline: rows and bars for the last 3 hours, with the task as a title', (await tid(page, 'timeline-row').count()) >= 2 && (await tid(page, 'timeline-bar').count()) >= 2
        && (await tid(page, 'timeline-bar').evaluateAll(els => els.every(e => e.title && e.getBoundingClientRect().width >= 8))));
      R.check('chatgpt: without a control key the state is shown as unknown, with no bridge or boat', (await page.locator('#map .hub.unknown').count()) === 1 && (await page.locator('#map .gp, #map .ferry').count()) === 0 && /ChatGPT 상태 알 수 없음/.test(label));
      await alpha.focus();
      await alpha.evaluate(e => { e.__mine = 1; e.querySelector('.ground').__mine = 1; });
      const where = await alpha.evaluate(e => e.style.transform);
      await settle(page); await settle(page); await page.waitForTimeout(300);
      R.check('map: a refresh keeps the island element, its art, position and focus', await alpha.evaluate((e, t) => e.__mine === 1 && e.querySelector('.ground').__mine === 1 && e.style.transform === t && document.activeElement === e, where));
      R.check('map: no console or CSP problems', problems.length === 0, problems.join(' | '));
      await shot(page, 'map-1440');
      await context.close();
    });

    await section('panel: feed, Escape, tabs, reduced motion', async () => {
      const { context, page, problems } = await newPage(browser, { width: 1280, height: 800 });
      await page.addInitScript(() => { try { localStorage.setItem('jev.feed', 'open'); } catch { /* no storage */ } });
      await page.goto(base + '/'); await settle(page); await selectProject(page, 'alpha'); await page.waitForTimeout(300);
      const reachable = id => page.evaluate(i => { const b = document.getElementById(i), r = b.getBoundingClientRect(); return b.contains(document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2)); }, id);
      R.check('feed: an open live feed leaves the close, more and menu buttons reachable', await tid(page, 'live-feed').isVisible() && await reachable('panel-close') && await reachable('panel-more') && await reachable('menu-btn'));
      await page.locator('#feed-close').click();
      R.check('feed: its own button closes it', await tid(page, 'live-feed').isHidden());
      await openTab(page, 'plan'); await tid(page, 'tab-plan').focus(); await page.keyboard.press('Home'); await page.waitForTimeout(300);
      R.check('tabs: Home from another tab lands on Chat and keeps the focus there', await page.evaluate(() => document.activeElement?.id === 'tab-chat' && document.activeElement.getClientRects().length > 0));
      await openTab(page, 'plan'); await page.locator('#panel-more').click(); await page.waitForTimeout(300);
      R.check('panel: the more button on another tab returns to the plain chat', page.url().endsWith('/chat') && await page.locator('#tabs').isHidden());
      await openMenu(page); await page.locator('#panel-more').focus(); await page.keyboard.press('Escape'); await page.waitForTimeout(300);
      R.check('panel: Escape inside the panel closes the panel even while the menu is open', !(await panelOpen(page)));
      await selectProject(page, 'alpha'); await openMenu(page); await page.getByTestId('automation-pill').click(); await page.locator('#panel-more').focus(); await page.keyboard.press('Escape'); await page.waitForTimeout(300);
      R.check('panel: Escape inside the panel closes it, and every open popover, in one go', !(await panelOpen(page)) && await page.getByTestId('automation-popover').or(page.locator('#auto-pop')).first().isHidden() && (await focusedIsland(page)) !== '');
      await page.setViewportSize({ width: 800, height: 800 }); await selectProject(page, 'alpha'); await openTab(page, 'plan'); await openMenu(page); await page.locator('#feed-toggle').click(); await page.waitForTimeout(300);
      R.check('feed: at 800px it does not cover the workspace tabs', await tid(page, 'live-feed').isVisible() && await reachable('tab-chat') && await reachable('tab-plan'));
      await openMenu(page); await page.getByTestId('automation-pill').click(); await closeMenu(page);
      R.check('menu: closing it marks its popovers as collapsed', await page.getByTestId('automation-pill').getAttribute('aria-expanded') === 'false');
      await page.emulateMedia({ reducedMotion: 'reduce' }); await page.waitForTimeout(200);
      R.check('motion: turning reduced motion on stops the map at once', await page.evaluate(() => document.getElementById('map').animationsPaused()));
      R.check('panel: no console problems', problems.length === 0, problems.join(' | ')); await context.close();
    });

    await section('map: many projects, long names, missing work', async () => {
      const long = '아주긴프로젝트이름이계속이어지는저장소-with-an-equally-long-english-suffix';
      const now = () => Date.now() / 1000;
      const session = (i, over) => ({ id: 'fx' + i, engine: 'Claude', name: 'fx', model: '', status: 'complete', updated: now() - 600 - i, parent: null, project: '/var/tmp/fx/p' + i, ...over });
      const fixture = () => [
        ...Array.from({ length: 6 }, (_, i) => session(i, { status: 'running', updated: now(), project: `/var/tmp/fx/${i}-${long}`,
          work: { title: long, task: '아주 긴 작업 이름입니다 정말', request: long, since: now() - 900, steps: [{ tool: 'Edit', kind: 'edit', target: long + '.tsx', at: now() }],
            history: [{ from: now() - 3000, to: now() - 1000, task: '겹치는 첫 작업' }, { from: now() - 2000, to: now(), task: '겹치는 둘째 작업' }] } })),
        ...Array.from({ length: 14 }, (_, i) => session(i + 6, {})),   // resting, and without the work field at all
        session(30, { status: 'running', updated: now(), project: '/var/tmp/fx/bare' }),
      ];
      for (const [name, vp] of [['1440', VIEWPORTS.desktop], ['390', VIEWPORTS.phone]]) {
        const { page, problems, context } = await newPage(browser, vp, { hasTouch: vp.width < 600 });
        await page.route('**/api/status', async route => {
          const r = await route.fetch({ headers: {} });
          const j = await r.json(); j.sessions = fixture(); j.plans = []; j.events = []; j.processes = [];
          route.fulfill({ response: r, json: j });
        });
        await page.goto(DASH); await page.waitForTimeout(1500);
        const islands = page.getByTestId('project-tab');
        R.check(`${name}: 21 projects, 21 islands`, (await islands.count()) === 21, String(await islands.count()));
        const geo = await page.evaluate(() => {
          const boxes = [...document.querySelectorAll('#map [data-slug]')].map(g => ({ g, r: g.querySelector('.ground').getBoundingClientRect() }));
          const overlap = [], spill = [];
          boxes.forEach(({ r }, i) => boxes.slice(i + 1).forEach(({ r: o }) => { if (Math.min(r.right, o.right) - Math.max(r.left, o.left) > 2 && Math.min(r.bottom, o.bottom) - Math.max(r.top, o.top) > 2) overlap.push(i); }));
          for (const { g, r } of boxes) for (const t of g.querySelectorAll('text')) { const b = t.getBoundingClientRect(); if (b.left < r.left - 4 || b.right > r.right + 4) spill.push(t.textContent); }
          return { overlap: overlap.length, spill: spill.slice(0, 5), W: document.getElementById('mapwrap').scrollWidth - document.getElementById('mapwrap').clientWidth };
        });
        R.check(`${name}: islands do not overlap`, geo.overlap === 0, `overlaps=${geo.overlap}`);
        R.check(`${name}: long project, task and file names stay inside their island`, geo.spill.length === 0, geo.spill.join(' | '));
        const p = await layoutProbe(page);
        R.check(`${name}: no horizontal scroll, targets >= 36px`, p.scrollW <= p.vw && geo.W <= 0 && p.small.length === 0, `${p.scrollW}/${p.vw} ${p.small.join(';')}`);
        R.check(`${name}: the full long name is kept in the title and the accessible name`, await islands.evaluateAll((els, l) => els.some(e => e.getAttribute('aria-label').includes(l) && e.querySelector('title').textContent.includes(l)), long));
        const bare = page.locator('[data-testid=project-tab][aria-label^="bare"]');
        R.check(`${name}: a session without the work field still renders (작업 중)`, /작업 중/.test(await bare.getAttribute('aria-label')), await bare.getAttribute('aria-label'));
        await shot(page, 'many-' + name);
        await islands.last().click(); await page.waitForTimeout(700);
        R.check(`${name}: the last project is reachable and opens`, await panelOpen(page));
        R.check(`${name}: no console problems`, problems.length === 0, problems.join(' | '));
        await context.close();
      }
    });

    await section('map: timeline and colours (map-data.js, unit)', async () => {
      const { joinCrew, historyOf, mergeSlivers, assignColours, projectView } = await import(pathToFileURL(path.join(APP, 'static', 'map-data.js')).href);
      const now = 1_000_000, m = 60;
      const h = (from, to, task) => ({ from: now - from * m, to: now - to * m, task });
      const s = (status, history, over = {}) => ({ status, updated: now, work: { history, task: history.at(-1)?.task }, ...over });
      const waiting = historyOf([{ lead: s('running', [h(36, 35, '지도 만들기')]), workers: [s('complete', [h(34, 12, 'agent label')]), s('running', [h(11, 1, 'other label')])] }], now);
      R.check('timeline: sub-agents working keep the lead\'s bar going to now under the lead\'s task only', waiting.length === 1 && waiting[0].from === now - 36 * m && waiting[0].to === now && waiting[0].now && waiting[0].task === '지도 만들기', JSON.stringify(waiting));
      const joined = joinCrew([h(100, 90, 'first'), h(30, 29, 'second')], [h(89, 50, 'x'), h(28, 5, 'y')], 'second');
      R.check('timeline: each sub-agent joins the lead stretch that started it, not the gap or the next task', joined.map(x => [x.task, (now - x.from) / m, (now - x.to) / m].join()).join(';') === 'first,100,50;second,30,5', JSON.stringify(joined));
      const stale = historyOf([{ lead: s('running', [h(50, 40, 'solo')]) }], now);
      R.check('timeline: a running project reaches now', stale.at(-1).to === now, JSON.stringify(stale));
      const merged = mergeSlivers([h(60, 59, 'a'), h(58, 57, 'b'), h(56, 55, 'a'), h(30, 29, 'c'), h(20, 1, 'wide')], 5 * m, 3 * m);
      R.check('timeline: close slivers become one bar listing the task names', merged.length === 3 && merged[0].title === 'a · b' && merged[0].to === now - 55 * m && merged[1].title === 'c' && merged[2].title === 'wide', JSON.stringify(merged));
      const lead = (id, since, task, updated) => ({ id, engine: 'Claude', name: 'Claude Code', parent: null, project: '/p/x', status: 'running', updated, work: { task, title: task, request: task, since, steps: [], history: [] } });
      const headline = list => { const v = projectView({ path: '/p/x', slug: 'x', label: 'x', lanes: { running: [] }, data: { sessions: list, plans: [], events: [], processes: [] }, running: list }, now); return v.task + '@' + v.since; };
      const nameless = lead('n', now - 50, '', now), older = lead('a', now - 900, '지도 만들기', now - 5), newer = lead('b', now - 100, '로그 고치기', now - 1);
      R.check('map: the headline is the named session that has worked longest, whichever wrote last', headline([nameless, newer, older]) === '지도 만들기@' + (now - 900) && headline([nameless, older, { ...newer, updated: now }]) === '지도 만들기@' + (now - 900), headline([nameless, newer, older]));
      const keys = ['/p/c', '/p/a', '/p/b'], memo = assignColours(new Map(), keys, () => 2);
      R.check('colours: clashing working projects take the next free slot in path order', memo.get('/p/a') === 2 && memo.get('/p/b') === 3 && memo.get('/p/c') === 4, JSON.stringify([...memo]));
      assignColours(memo, ['/p/0', '/p/c'], () => 4);
      R.check('colours: a slot is kept for the life of the page; the newcomer moves', memo.get('/p/c') === 4 && memo.get('/p/0') === 5, JSON.stringify([...memo]));
    });

    await section('map: palette, island fill, trees, no projects', async () => {
      const { page, problems, context } = await newPage(browser, VIEWPORTS.desktop);
      await page.goto(DASH); await settle(page); await page.waitForTimeout(900);
      for (const scheme of ['light', 'dark']) {
        await page.emulateMedia({ colorScheme: scheme });
        const colours = await page.evaluate(() => Array.from({ length: 8 }, (_, i) => {
          const g = document.createElementNS('http://www.w3.org/2000/svg', 'g'), r = g.appendChild(document.createElementNS('http://www.w3.org/2000/svg', 'rect'));
          g.setAttribute('class', 'c' + i); r.setAttribute('class', 'ground'); document.getElementById('map').append(g);
          const rgb = getComputedStyle(r).fill.match(/\d+/g).map(Number); g.remove();
          const lum = rgb.map(v => v / 255).map(v => v <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4);
          return { rgb: rgb.join(), contrast: 1.05 / (.2126 * lum[0] + .7152 * lum[1] + .0722 * lum[2] + .05) };
        }));
        R.check(`colours (${scheme}): 8 distinct, white text at 4.5:1 or better`, new Set(colours.map(c => c.rgb)).size === 8 && colours.every(c => c.contrast >= 4.5), colours.map(c => c.contrast.toFixed(2)).join(' '));
      }
      const shares = await page.evaluate(() => [...document.querySelectorAll('#map .content')].map(c => c.getBoundingClientRect().height / c.closest('[data-slug]').querySelector('.ground').getBoundingClientRect().height));
      R.check('map: content fills a reasonable share of every large island', shares.length >= 1 && shares.every(v => v >= .5 && v <= .95), shares.map(v => v.toFixed(2)).join(' '));
      const trees = await page.evaluate(() => {
        const bad = [];
        let n = 0;
        for (const g of document.querySelectorAll('#map [data-slug]')) for (const t of g.querySelectorAll('.trees path')) {
          n++; const a = t.getBoundingClientRect();
          for (const o of g.querySelectorAll('text, .plate, .body')) { const b = o.getBoundingClientRect(); if (a.left < b.right && a.right > b.left && a.top < b.bottom && a.bottom > b.top) bad.push(o.textContent || o.getAttribute('class')); }
        }
        return { n, bad, hidden: [...document.querySelectorAll('#map .trees')].every(e => e.getAttribute('aria-hidden') === 'true') };
      });
      R.check('map: tree clusters are decoration that never covers text, chips or faces', !trees.bad.length && trees.hidden, `trees=${trees.n} ${trees.bad.slice(0, 4).join()}`);
      await page.route('**/api/status', async route => {   // fixed paths: the shapes are the same in every run
        const r = await route.fetch({ headers: {} }); const j = await r.json(), at = Date.now() / 1000 - 4000;
        Object.assign(j, { plans: [], events: [], processes: [], registered: [], sessions: ['one', 'two'].map(n => ({ id: n, engine: 'Claude', name: 'Claude Code', parent: null, project: '/var/tmp/fx/' + n, model: null, status: 'complete', updated: at })) });
        route.fulfill({ response: r, json: j });
      });
      await page.reload(); await page.waitForTimeout(1200);
      R.check('map: a resting island with room has trees', await page.locator('#map .trees path').count() >= 3, String(await page.locator('#map .trees path').count()));
      await page.unroute('**/api/status');
      await page.route('**/api/status', async route => {
        const r = await route.fetch({ headers: {} }); const j = await r.json();
        Object.assign(j, { sessions: [], plans: [], events: [], processes: [], registered: [] });
        route.fulfill({ response: r, json: j });
      });
      await page.reload(); await page.waitForTimeout(1500);
      R.check('map: with no project at all it says so, with no island and no timeline', await page.locator('#map-empty').isVisible() && (await page.getByTestId('project-tab').count()) === 0 && (await tid(page, 'timeline-row').count()) === 0 && await page.locator('#map .hub').count() === 1);
      await shot(page, 'empty-1440');
      R.check('map: palette, fill and empty checks have no console problems', problems.length === 0, problems.join(' | '));
      await context.close();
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
        await openMenu(page);
        await page.getByTestId('control-mode').click();
        const input = page.getByTestId('control-key-input');
        await input.fill(key); await input.press('Enter'); await page.waitForTimeout(800);
      };
      R.check('control: no run/stop buttons before a key is entered', (await runBtn().count()) === 0 && (await stopBtn().count()) === 0);
      R.check('control: mode indicator says read-only before the key', /읽기 전용/.test(await modeText()), await modeText());
      await openMenu(page); await page.getByTestId('control-mode').click();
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
      await context.grantPermissions(['clipboard-read', 'clipboard-write']);
      await page.evaluate(() => { window.opened = []; window.open = (url) => { window.opened.push(url); return {}; }; });
      const opened = () => page.evaluate(() => window.opened.join());
      const clip = () => page.evaluate(() => navigator.clipboard.readText());
      const sendLabel = () => page.getByTestId('send-button').innerText();
      R.check('chat: without the bridge the button opens ChatGPT and the app-only controls are gone', (await sendLabel()) === 'ChatGPT에서 열기' && !(await page.locator('.file-btn').isVisible()) && !(await page.locator('.bridge-line').isVisible()));
      await page.getByTestId('composer').locator('textarea').fill(draft);
      await settle(page); await settle(page); await settle(page);
      R.check('chat: composer draft survives 3 refresh cycles', (await page.getByTestId('composer').locator('textarea').inputValue()) === draft);
      await page.keyboard.press('Escape'); await page.waitForTimeout(700);
      await selectProject(page, 'alpha');
      R.check('chat: the draft survives closing and reopening the panel', (await page.getByTestId('composer').locator('textarea').inputValue()) === draft);
      await page.getByTestId('composer').locator('textarea').press('Enter'); await page.waitForTimeout(1500);
      R.check('chat: Enter sends the message (appears in the transcript, composer cleared)', (await page.getByTestId('transcript').innerText()).includes(draft) && (await page.getByTestId('composer').locator('textarea').inputValue()) === '');
      R.check('chat: the first message is copied and opens one new ChatGPT tab', (await clip()) === draft && (await opened()) === 'https://chatgpt.com/');
      await page.waitForTimeout(3200);
      R.check('chat: the message waits for a pasted answer', (await sendLabel()) === '메시지 복사' && (await panelText(page)).includes('답변 붙여넣기'));
      if (process.env.OUT_DIR) await page.screenshot({ path: process.env.OUT_DIR + '/chat-manual.png' });
      await page.getByTestId('composer').locator('textarea').fill('둘째 메시지');
      await page.getByTestId('send-button').click(); await page.waitForTimeout(1500);
      R.check('chat: a later message is only copied, no second tab', (await clip()) === '둘째 메시지' && (await opened()) === 'https://chatgpt.com/');
      await selectProject(page, 'beta'); await openTab(page, 'chat'); await page.waitForTimeout(800);
      R.check('chat: beta transcript does not contain alpha messages', !(await panelText(page)).includes(draft));
      // 새 채팅: a fresh conversation replaces the current one, which moves to the history
      R.check('chat: 새 채팅 is off while the conversation is still unused', await page.getByTestId('new-chat').isDisabled());
      const code = () => page.locator('.ch-pair code').innerText();
      const before = await code();
      await page.getByTestId('composer').locator('textarea').fill('옛 대화 메시지');
      await page.getByTestId('composer').locator('textarea').press('Enter'); await page.waitForTimeout(1500);
      await page.getByTestId('new-chat').click(); await page.waitForTimeout(200);
      R.check('chat: 새 채팅 asks first', (await code()) === before && (await page.getByTestId('confirm-button').count()) === 1);
      if (process.env.OUT_DIR) await page.screenshot({ path: process.env.OUT_DIR + '/new-chat.png' });
      await page.getByTestId('confirm-button').click(); await page.waitForTimeout(1500);
      R.check('chat: 새 채팅 connects a new conversation and empties the transcript', (await code()) !== before && !(await page.getByTestId('transcript').innerText()).includes('옛 대화 메시지'));
      R.check('chat: the old conversation stays in the history', (await page.locator('.history').textContent()).includes('옛 대화 메시지'));

      // M2: control on -> off -> on -> off keeps the stop button and the read-only label in sync
      const inside2 = fakeAgentProcess(manifest, manifest.alpha); cleanup.push(() => inside2.kill());
      await selectProject(page, 'alpha'); await openTab(page, 'agents'); await page.waitForTimeout(1500);
      const procState = async () => page.getByTestId('process-row').filter({ hasText: String(inside2.pid) }).evaluate(row => ({
        stop: [...row.querySelectorAll('button')].filter(b => /중지/.test(b.textContent)).length,
        label: [...row.querySelectorAll('.ro-note')].filter(n => !n.hidden && n.getBoundingClientRect().width > 0).length }));
      const clearKey = async () => { await openMenu(page); await page.getByTestId('control-mode').click(); await page.getByRole('button', { name: '제어 키 지우기' }).click(); await page.waitForTimeout(500); };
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
      await page.locator('#logdrawer-text').focus(); await page.keyboard.press('Escape'); await page.waitForTimeout(200);
      R.check('L2: Escape in the log closes the log and leaves the panel open', await page.locator('#logdrawer').isHidden() && await panelOpen(page));
      await page.getByTestId('plan-log').first().click(); await page.waitForTimeout(800);
      await selectProject(page, 'beta'); await page.waitForTimeout(500);
      R.check('L2: switching project closes the drawer (no alpha log under beta)', !(await page.locator('#logdrawer').isVisible()) && !(await panelText(page)).includes('seed log line ALPHA'));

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

      // ChatGPT state per project: bridge, boat or nothing (the control state is rewritten on the way to the page)
      await page.keyboard.press('Escape'); await closeMenu(page);
      let gpt = 'linked';
      await page.route('**/api/control', async route => {
        const body = route.request().postDataJSON() || {};
        if (body.action !== 'state') return route.continue();
        const r = await route.fetch(); const j = await r.json();
        const alphaSession = j.sessions.find(x => x.project === 'alpha');
        j.bridgeOnline = true; j.bridgeIssue = 'paired'; j.visibleChats = [];
        j.activeChat = gpt === 'none' ? '' : alphaSession.chat;
        j.jobs = gpt === 'waiting' ? [{ id: 'fx', session_id: alphaSession.id, status: 'sent', prompt: 'fx', reply: null, attachments: [] }] : [];
        route.fulfill({ response: r, json: j });
      });
      for (const [want, bridge, boat] of [['linked', 1, 0], ['waiting', 0, 1], ['none', 0, 0]]) {
        gpt = want; await settle(page); await settle(page); await page.waitForTimeout(700);
        const got = [await page.locator('#map .gp.deck').count(), await page.locator('#map .ferry').count()];
        const name = await page.locator('[data-slug=alpha]').getAttribute('aria-label');
        R.check(`chatgpt: ${want} -> ${bridge} bridge, ${boat} boat, hub known`, got[0] === bridge && got[1] === boat && (await page.locator('#map .hub.unknown').count()) === 0
          && name.includes({ linked: 'ChatGPT 연결됨', waiting: 'ChatGPT 답변 기다림', none: 'ChatGPT 연결 안 됨' }[want]), `${got} ${name}`);
        await shot(page, 'gpt-' + want + '-1440');
      }
      await page.unroute('**/api/control');

      // ChatGPT running hidden: no manual step, no attachments, and how to get the app back (state faked as above)
      let hidden = {};
      await page.route('**/api/control', async route => {
        const body = route.request().postDataJSON() || {};
        if (body.action !== 'state') return route.continue();
        const r = await route.fetch(); const j = await r.json();
        const session = j.sessions.find(x => x.project === 'alpha');
        Object.assign(j, { bridgeOnline: true, bridgeHidden: true, bridgeCanCreate: hidden.canCreate, bridgeIssue: hidden.linked ? 'paired' : 'chat-unidentified',
          activeChat: hidden.linked ? session.chat : '', visibleChats: hidden.linked ? [session.chat] : [],
          jobs: (hidden.jobs || []).map((job, i) => ({ id: 'h' + i, session_id: session.id, reply: null, attachments: [], ...job })) });
        route.fulfill({ response: r, json: j });
      });
      await selectProject(page, 'alpha'); await openTab(page, 'chat');
      const show = async (state) => { hidden = state; await settle(page); await settle(page); await page.waitForTimeout(700); return panelText(page); };
      let seen = await show({ canCreate: true });
      const manualBits = async () => [await page.locator('.file-btn').isVisible(), await page.getByRole('button', { name: '연결 이름 복사' }).isVisible()];
      R.check('hidden: a new conversation says the first message creates the chat, with no manual step', /첫 메시지를 보내면 ChatGPT에 새 대화를 만들어/.test(seen)
        && (await page.getByTestId('send-button').innerText()) === '전송' && (await manualBits()).every(v => !v), seen.slice(0, 300));
      R.check('hidden: the page says ChatGPT runs hidden and how to get it back', /화면에 띄우지 않고 실행 중/.test(seen) && /Ctrl\+C/.test(seen));
      R.check('hidden: the page says attachments are off', /파일을 첨부할 수 없습니다/.test(seen));
      if (process.env.OUT_DIR) await page.screenshot({ path: process.env.OUT_DIR + '/chat-hidden.png' });
      seen = await show({ canCreate: true, linked: true, jobs: [{ status: 'sent', prompt: '질문', reply: '자동 답변' }, { status: 'waiting', prompt: '다음', detail: '입력창에 초안이 있습니다.' }] });
      R.check('hidden: a connected chat shows the answer and why a message waits', /연결됨/.test(seen) && /자동 답변/.test(seen) && /입력창에 초안이 있습니다/.test(seen) && (await manualBits()).every(v => !v));
      seen = await show({ canCreate: true, jobs: [{ status: 'sent', prompt: '질문' }] });
      R.check('hidden: a chat that was lost offers its name again', /대화 연결 필요/.test(seen) && (await manualBits())[1]);
      await page.unroute('**/api/control');
      await page.keyboard.press('Escape'); await closeMenu(page);

      // the launcher's one-time link connects without the key ever being in the address
      const { ticket } = await (await post({ action: 'ticket' }, { 'X-JEV-Control': CONTROL_KEY })).json();
      const p3 = await newPage(browser, VIEWPORTS.desktop);
      const urls = []; p3.page.on('framenavigated', frame => urls.push(frame.url()));
      await p3.page.goto(ctl.url + '/open/' + ticket); await settle(p3.page); await p3.page.waitForTimeout(1500);
      R.check('ticket link: 조작 가능 without the key in any URL', /조작 가능/.test(await p3.page.getByTestId('control-mode').innerText()) && !urls.join().includes(CONTROL_KEY)
        && new URL(p3.page.url()).pathname === '/', p3.page.url());
      R.check('ticket link: no console problems', p3.problems.length === 0, p3.problems.join(' | '));
      await p3.context.close();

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
