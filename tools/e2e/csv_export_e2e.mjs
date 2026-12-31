/* Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
 * Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
 */
// History and energy saved as a file (ADR-0091): the dialogs, what they ask the server, what is said
// when it refuses. The answers are given to the page (the fixture has no InfluxDB).
//   tools/e2e/fixture_up.sh plant 18085 && MBG_URL=http://127.0.0.1:18085 node tools/e2e/csv_export_e2e.mjs
import { chromium } from 'playwright';
import { readFileSync } from 'node:fs';
const BASE = process.env.MBG_URL || 'http://127.0.0.1:18085', SHOTS = process.env.SHOTS_DIR || '';
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || undefined });
const results = [];
const check = (name, ok, got) => { results.push(!!ok); console.log(`${ok ? 'PASS' : 'FAIL'} ${name}${ok ? '' : ' — ' + JSON.stringify(got)}`); };
const REGS = [{ name: 'p1', label: 'Power one', unit: 'W' }, { name: 'p2', label: 'Power two', unit: 'W' }];
const errors = [];
const start = async (lang, viewport = { width: 1366, height: 850 }) => {
  const ctx = await browser.newContext({ viewport, acceptDownloads: true });
  const page = await ctx.newPage(); page.setDefaultTimeout(10000);
  page.on('pageerror', e => errors.push(String(e)));
  page.asked = []; page.answer = null;
  await page.addInitScript(l => localStorage.setItem('mbg-lang', l), lang);
  await page.route(u => u.pathname === '/api/history/registers', r => r.fulfill({ json: { registers: REGS, influx_enabled: true } }));
  await page.route(u => u.pathname === '/api/history', r => r.fulfill({ json: { series_mean: [{ t: '2026-12-30T10:00:00Z', v: 1 }, { t: '2026-12-30T10:05:00Z', v: 2 }] } }));
  await page.route('**/api/energy/monthly*', r => r.fulfill({ json: { totals: [], daily: [] } }));
  await page.route(u => /\/api\/(history|energy)\.csv/.test(u.href), r => {
    page.asked.push(new URL(r.request().url()));
    return page.answer ? r.fulfill(page.answer) : r.fulfill({ body: 'a,b\n1,2\n', headers: { 'Content-Type': 'text/csv', 'Content-Disposition': 'attachment; filename="history_x.csv"' } });
  });
  await page.goto(BASE + '/#/history'); await page.waitForLoadState('networkidle');
  const later = page.locator('button:has-text("Later"), button:has-text("Mai târziu")'); if (await later.count()) await later.first().click().catch(() => {});
  return page;
};
const field = (page, n) => page.locator(`#appDialogFields [data-field="${n}"]`);
try {
  let page = await start('en');
  await page.waitForSelector('.hist-item');
  await page.click('.hist-item[data-name="p2"]');
  await page.click('#histCsv');
  await page.waitForSelector('#appDialog.active');
  check('it names what is saved', /Power one, Power two/.test(await page.textContent('#appDialogMsg')));
  check('the step is the one on the chart', await field(page, 'every').inputValue() === '5m');
  check('in English a decimal point is offered first', await field(page, 'format').inputValue() === 'excel', await field(page, 'format').inputValue());
  if (SHOTS) await page.screenshot({ path: SHOTS + '/csv-en.png' });
  let [file] = await Promise.all([page.waitForEvent('download'), page.click('#appDialogOk')]);
  let q = page.asked[0].searchParams;
  check('asks for both, over the period on the chart', q.getAll('name').join() === 'p1,p2' && q.get('start') === '-6h' && !q.get('stop') && q.get('fn') === 'mean' && q.get('every') === '5m', [...q]);
  check('the file has its name and is whole', file.suggestedFilename() === 'history_x.csv' && readFileSync(await file.path(), 'utf8') === 'a,b\n1,2\n', file.suggestedFilename());
  await page.waitForSelector('#appDialog:not(.active)', { state: 'attached' });

  await page.click('#histCsv');
  await field(page, 'to').fill('2026-12-05'); await page.click('#appDialogOk');
  check('a last day alone is refused in the dialog', /first day too/.test(await page.textContent('#appDialogFields')) && page.asked.length === 1);
  await field(page, 'from').fill('2026-12-06'); await page.click('#appDialogOk');
  check('days the wrong way round too', /before the first day/.test(await page.textContent('#appDialogFields')) && page.asked.length === 1);
  await field(page, 'from').fill('2026-12-01'); await field(page, 'fn').selectOption('all'); await field(page, 'format').selectOption('csv');
  page.answer = { status: 422, json: { detail: { errors: ['x'], code: 'too_many', rows: 1576800, limit: 1000000 } } };
  await page.click('#appDialogOk'); await page.waitForSelector('#appDialogErr:not([hidden])');
  q = page.asked[1].searchParams;
  check('the days as dates', q.get('start') === '2026-12-01' && q.get('stop') === '2026-12-05' && q.get('fn') === 'all' && q.get('format') === 'csv', [...q]);
  check('a refusal is said in the dialog, with its numbers', /1,576,800 rows are too many/.test(await page.textContent('#appDialogErr')), await page.textContent('#appDialogErr'));
  page.answer = { status: 502, json: { detail: { error: 'raw', why: { code: 'timed_out', target: 'db' } } } };
  await page.click('#appDialogOk'); await page.waitForFunction(() => !/too many/.test(document.getElementById('appDialogErr').textContent) && !document.getElementById('appDialogErr').hidden);
  check('a silent database is said', (await page.textContent('#appDialogErr')).length > 5);
  await page.unroute(u => 0).catch(() => {});
  await page.route(u => /history\.csv/.test(u.href), r => r.abort('connectionreset'));
  await page.click('#appDialogOk'); await page.waitForFunction(() => /not arrive whole/.test(document.getElementById('appDialogErr').textContent));
  check('a file that broke off is not saved, and that is said', true);
  let held; await page.route(u => /history\.csv/.test(u.href), r => { held = r; });
  await page.click('#appDialogOk'); await page.waitForFunction(() => document.getElementById('appDialogOk').disabled);
  await page.click('#appDialogCancel'); await page.waitForFunction(() => /Stopped/.test(document.getElementById('appDialogErr').textContent));
  check('a long one can be stopped, and the dialog stays', held && await page.locator('#appDialog.active').count() === 1 && await page.locator('#appDialogOk').isEnabled());
  await page.click('#appDialogCancel');
  await page.click('#histClear'); await page.click('#histCsv');
  check('nothing chosen: says what to do, no dialog', !(await page.locator('#appDialog.active').count()));

  page = await start('ro', { width: 390, height: 844 });
  await page.waitForSelector('#histCsv'); await page.click('#histCsv'); await page.waitForSelector('#appDialog.active');
  check('in Romanian the decimal comma is first', await field(page, 'format').inputValue() === 'excel_comma');
  check('the dialog fits a phone', await page.evaluate(() => { const b = document.querySelector('#appDialog .modal-content').getBoundingClientRect(); return b.left >= 0 && b.right <= innerWidth && document.documentElement.scrollWidth <= innerWidth; }));
  if (SHOTS) await page.screenshot({ path: SHOTS + '/csv-ro-phone.png' });
  await page.click('#appDialogCancel');
  await page.goto(BASE + '/#/energy'); await page.waitForSelector('#energyCsv:visible');
  await page.fill('#energyMonth', '2026-11'); await page.click('#energyCsv'); await page.waitForSelector('#appDialog.active');
  const opts = await field(page, 'what').locator('option').allTextContents();
  check('a month or the year, in words', opts.length === 3 && /noiembrie 2026, zi cu zi/.test(opts[0]) && opts[2] === '2026, lună cu lună', opts);
  await field(page, 'what').selectOption({ index: 2 });
  if (SHOTS) await page.screenshot({ path: SHOTS + '/csv-energy.png' });
  await Promise.all([page.waitForEvent('download'), page.click('#appDialogOk')]);
  q = page.asked.at(-1).searchParams;
  check('asks for the year by month', page.asked.at(-1).pathname === '/api/energy.csv' && q.get('year') === '2026' && q.get('by') === 'month' && !q.get('month') && q.get('format') === 'excel_comma', [...q]);
  check('no page error', !errors.length, errors);
} catch (e) { check('ran to the end', false, String(e)); }
await browser.close();
console.log(`${results.filter(Boolean).length}/${results.length}`);
process.exit(results.every(Boolean) ? 0 : 1);
