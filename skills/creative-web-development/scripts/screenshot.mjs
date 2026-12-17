#!/usr/bin/env node
// Screenshot a page on desktop and phone at three scroll positions and write report.json.
// Run from a project that has playwright installed. Exit 1: page errors or no window.__ready. Exit 2: tool error.
import { mkdirSync, writeFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { join, resolve } from 'node:path';
import { parseArgs } from 'node:util';

const READY_TIMEOUT = 15_000;
const USAGE = 'usage: screenshot.mjs <url> [--out dir] [--wait ms]';
const VIEWPORTS = {
  desktop: { viewport: { width: 1440, height: 900 } },
  phone: { viewport: { width: 390, height: 844 }, deviceScaleFactor: 3, isMobile: true, hasTouch: true },
};

const die = (message) => {
  console.error(message);
  process.exit(2);
};

let args;
try {
  args = parseArgs({ allowPositionals: true, options: { out: { type: 'string', default: 'shots' }, wait: { type: 'string', default: '500' } } });
} catch (error) {
  die(`${error.message}\n${USAGE}`);
}
const [url] = args.positionals;
const wait = Number(args.values.wait);
if (!url || !(wait >= 0)) die(USAGE);

let chromium;
try {
  ({ chromium } = createRequire(join(process.cwd(), 'package.json'))('playwright'));
} catch (error) {
  if (error.code !== 'MODULE_NOT_FOUND') throw error;
  die(`playwright is not installed in ${process.cwd()}.\nRun this from your project after: npm install -D playwright && npx playwright install chromium`);
}

async function capture(browser, name, options, out) {
  const context = await browser.newContext(options);
  const page = await context.newPage();
  const report = { ready: false, pageErrors: [], consoleErrors: [], failedRequests: [] };
  page.on('pageerror', (error) => report.pageErrors.push(String(error.stack ?? error)));
  page.on('console', (m) => m.type() === 'error' && report.consoleErrors.push(m.text()));
  page.on('requestfailed', (r) => report.failedRequests.push(`${r.failure()?.errorText} ${r.url()}`));
  page.on('response', (r) => r.status() >= 400 && report.failedRequests.push(`${r.status()} ${r.url()}`));

  try {
    await page.goto(url, { timeout: READY_TIMEOUT });
    report.ready = await page
      .waitForFunction(() => window.__ready === true, null, { timeout: READY_TIMEOUT })
      .then(() => true, () => false);

    for (const percent of [0, 50, 100]) {
      await page.evaluate((p) => window.scrollTo({ top: (document.documentElement.scrollHeight - innerHeight) * p, behavior: 'instant' }), percent / 100);
      await page.waitForTimeout(wait);
      await page.screenshot({ path: join(out, `${name}-${percent}.png`) });
    }

    Object.assign(report, await page.evaluate(async (width) => {
      const gl = document.createElement('canvas').getContext('webgl2');
      const info = gl?.getExtension('WEBGL_debug_renderer_info');
      const renderer = gl ? String(gl.getParameter(info ? info.UNMASKED_RENDERER_WEBGL : gl.RENDERER)) : null;
      gl?.getExtension('WEBGL_lose_context')?.loseContext();
      const times = [];
      await new Promise((done) => {
        const frame = (t) => (times.push(t) > 30 ? done() : requestAnimationFrame(frame));
        requestAnimationFrame(frame);
        setTimeout(done, 5000);
      });
      return {
        renderer,
        softwareRenderer: renderer && /swiftshader|llvmpipe|softpipe|software|basic render/i.test(renderer),
        // Compared with the device width: a phone layout viewport grows with its overflow.
        horizontalOverflow: document.documentElement.scrollWidth > width,
        frameTimeMs: times.length > 1 ? (times.at(-1) - times[0]) / (times.length - 1) : null,
        stats: window.__stats?.() ?? null,
      };
    }, options.viewport.width));
  } catch (error) {
    report.pageErrors.push(error.message);
  }
  await context.close();
  return report;
}

const out = resolve(args.values.out);
mkdirSync(out, { recursive: true });
const browser = await chromium.launch().catch((error) => die(error.message));
const viewports = {};
try {
  for (const [name, options] of Object.entries(VIEWPORTS)) viewports[name] = await capture(browser, name, options, out);
} finally {
  await browser.close();
}
writeFileSync(join(out, 'report.json'), JSON.stringify({ url, viewports }, null, 2));

for (const [name, r] of Object.entries(viewports)) {
  console.log(`${name}: ready=${r.ready} pageErrors=${r.pageErrors.length} consoleErrors=${r.consoleErrors.length} failedRequests=${r.failedRequests.length} overflow=${r.horizontalOverflow} frame=${r.frameTimeMs?.toFixed(1)}ms`);
  for (const error of r.pageErrors) console.log(`  ${error.split('\n')[0]}`);
  console.log(`  renderer: ${r.renderer}${r.softwareRenderer ? ' (SOFTWARE: frame times do not reflect a real GPU)' : ''}`);
}
console.log(`report: ${join(out, 'report.json')}`);
process.exitCode = Object.values(viewports).every((r) => r.ready && !r.pageErrors.length) ? 0 : 1;
