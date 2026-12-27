// 시안 확인용: node shot.mjs <html> <outDir>
import {createRequire} from 'node:module';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
import {mkdirSync} from 'node:fs';
import {fontEnv} from '../../agent-monitor/tests/ui/lib.mjs';
const {chromium} = createRequire(import.meta.url)(process.env.PLAYWRIGHT_CORE || '/home/pengejeen/.npm/_npx/a1722018f28f9df2/node_modules/playwright-core');
const [, , file, out] = process.argv;
mkdirSync(out, {recursive: true});
const browser = await chromium.launch({executablePath: process.env.CHROME_PATH, args: ['--no-sandbox'], env: {...process.env, ...fontEnv(path.resolve(out))}});
const shots = [['busy', 1440, 900, 'light'], ['one', 1440, 900, 'light'], ['idle', 1440, 900, 'light'], ['busy:shop', 1440, 900, 'light'], ['busy', 1440, 900, 'dark'], ['busy', 390, 844, 'light'], ['busy:shop', 390, 844, 'light']];
await Promise.all(shots.map(async ([hash, width, height, colorScheme]) => {
  const page = await (await browser.newContext({viewport: {width, height}, colorScheme, locale: 'ko-KR'})).newPage();
  const name = [hash.replace(':', '-'), width, colorScheme].join('-');
  let errors = 0;
  page.on('console', (m) => { if (m.type() === 'error') { errors += 1; console.log(name, m.text()); } });
  page.on('pageerror', (e) => { errors += 1; console.log(name, e.message); });
  await page.goto(pathToFileURL(path.resolve(file)).href + '#' + hash);
  await page.waitForTimeout(900);
  const over = await page.evaluate(() => [document.documentElement.scrollWidth - innerWidth, document.documentElement.scrollHeight - innerHeight]);
  await page.screenshot({path: path.join(out, name + '.png')});
  console.log(name, 'errors=' + errors, 'overflowX=' + Math.max(0, over[0]), 'overflowY=' + Math.max(0, over[1]));
}));
await browser.close();
