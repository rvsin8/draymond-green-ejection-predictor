/**
 * Drives the built app against the real API, on desktop and phone sizes.
 *
 *   node verification/browser_smoke.cjs http://localhost:8000 path/to/screenshots
 *
 * Every percentage on a non-mock page must equal a number the API returned
 * while that page was open, formatted the way the app formats it. Every page
 * must carry its provenance badge. Needs `playwright` with Chromium.
 */
const { chromium, devices } = require('playwright');
const [base, shots] = process.argv.slice(2);

const percent = (p) => {
  const x = p * 100;
  if (x === 0) return '0%';
  if (x < 0.01) return '<0.01%';
  return `${x.toFixed(x < 1 ? 2 : x < 10 ? 1 : 0)}%`;
};
// Rule names such as "top 0.1%" are text the API sent, so strings count too.
const numbers = (v, out = []) => {
  if (typeof v === 'number' || typeof v === 'string') out.push(v);
  else if (v && typeof v === 'object') Object.values(v).forEach((x) => numbers(x, out));
  return out;
};

const problems = [];
let compared = 0;

async function visit(context, size, name, path, badge, steps) {
  const page = await context.newPage();
  page.setDefaultTimeout(8000);
  const say = (m) => problems.push(`${size}/${name}: ${m}`);
  const seen = [];
  page.on('pageerror', (e) => say(`page error ${e.message}`));
  page.on('console', (m) => m.type() === 'error' && say(`console ${m.text()}`));
  page.on('response', async (r) => {
    if (!r.url().includes('/api/')) return;
    if (!r.ok()) say(`${r.status()} from ${r.url()}`);
    else seen.push(...numbers(await r.json()));
  });
  await page.goto(`${base}/#${path}`);
  await page.waitForLoadState('networkidle');
  if (steps) await steps(page, say);
  await page.waitForLoadState('networkidle');
  await page.waitForTimeout(600);
  const text = await page.locator('main').innerText();
  if (badge && !badge.test(text)) say(`badge ${badge} missing`);
  if (/NaN|undefined|Infinity/.test(text)) say('broken number on page');
  const wide = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
  if (wide > 0) say(`scrolls sideways by ${wide}px`);

  if (name !== 'demo') {
    const allowed = new Set();
    for (const v of seen) {
      if (typeof v === 'string') (v.match(/\d[\d.]*%/g) ?? []).forEach((t) => allowed.add(t));
      else if (v >= 0) allowed.add(percent(v)).add(percent(Math.abs(1 - v)));
    }
    for (const label of ['95%']) allowed.add(label); // names of intervals
    // Skip chart axes: their round ticks are scale marks, not predictions.
    const shown = await page.evaluate(() => {
      const copy = document.querySelector('main').cloneNode(true);
      copy.querySelectorAll('svg, option, [data-axis]').forEach((e) => e.remove());
      const walk = document.createTreeWalker(copy, NodeFilter.SHOW_TEXT);
      let text = '';
      while (walk.nextNode()) text += ` ${walk.currentNode.data}`; // keep table cells apart
      return text.match(/<?\d[\d.]*%/g) ?? [];
    });
    compared += shown.length;
    const bad = [...new Set(shown.filter((t) => !allowed.has(t)))];
    if (bad.length) say(`percentages not from the API: ${bad.join(' ')}`);
  }
  if (shots) await page.screenshot({ path: `${shots}/${size}-${name}.png`, fullPage: true });
  await page.close();
}

const TARGETS = ['ejection', 'technical', 'flagrant', 'ejection_rest_of_game'];
const pages = [
  ['player', '/player/203110', /Backtest: past games/i],
  ['brooks', '/player/1628415', /Backtest: past games/i],
  ['doncic', '/player/1629029', /Backtest: past games/i],
  ['wallace', '/player/739', /Backtest: past games/i],
  ['unnamed', '/player/775', null],
  ['compare', '/compare', null],
  ['scenario', '/scenario', /hypothetical/i],
  ['scenario-ingame', '/scenario', /hypothetical/i, async (page) => {
    await page.getByRole('button', { name: 'During the game' }).click();
  }],
  ['search', '/player/203110', /Backtest: past games/i, async (page, say) => {
    await page.getByRole('combobox').first().fill('rasheed wall');
    await page.getByRole('listbox').getByRole('option').first().click();
    await page.getByRole('heading', { name: 'Rasheed Wallace' }).waitFor();
    if (!page.url().endsWith('/player/739')) say(`search led to ${page.url()}`);
  }],
  ...TARGETS.map((t) => [`backtest-${t}`, '/backtest', /Backtest: past games/i, async (page) => {
    await page.getByLabel('Prediction target').selectOption(t);
  }]),
  ['data', '/data', null],
  ['demo', '/demo', /mock/i, async (page, say) => {
    const text = await page.locator('main').innerText();
    if (!/made up/.test(text)) say('mock warning missing');
    await page.getByRole('button').filter({ hasText: '%' }).first().click();
    const sheet = await page.getByRole('dialog').innerText();
    if (!/mock/i.test(sheet)) say('mock label missing in the detail sheet');
  }],
];

(async () => {
  const browser = await chromium.launch();
  const phone = devices['iPhone 13'];
  delete phone.defaultBrowserType;
  phone.deviceScaleFactor = 1; // 3x full-page captures exhaust software rendering
  const sizes = { desktop: { viewport: { width: 1280, height: 900 }, deviceScaleFactor: 1 }, phone };
  for (const [size, options] of Object.entries(sizes)) {
    const context = await browser.newContext(options);
    await context.route(/^(?!http:\/\/(localhost|127))/, (r) => r.abort());
    for (let i = 0; i < pages.length; i += 4)
      await Promise.all(pages.slice(i, i + 4).map(([n, p, b, s]) =>
        visit(context, size, n, p, b, s).catch((e) => problems.push(`${size}/${n}: ${e.message.split('\n')[0]}`))));
    await context.close();
  }
  await browser.close();
  console.log(`${pages.length * 2} page views, ${compared} percentages checked against API responses`);
  problems.forEach((p) => console.log('FAIL', p));
  process.exit(problems.length ? 1 : 0);
})();
