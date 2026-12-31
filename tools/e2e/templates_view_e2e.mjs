// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
//
// Templates, found by what is inside them, and their view, on a desktop and a
// phone (TPL-FIND-1, TPL-VIEW-3, TPL-VIEW-4). Reads only.
//   MBG_URL=http://127.0.0.1:18087 node tools/e2e/templates_view_e2e.mjs
import { chromium } from 'playwright';
const BASE = process.env.MBG_URL || 'http://127.0.0.1:18087';
const results = [];
const check = (name, cond, extra = '') => { results.push(!!cond); console.log(`${cond ? 'PASS' : 'FAIL'} ${name}${cond || !extra ? '' : ' — ' + JSON.stringify(extra)}`); };
const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});
try {
  for (const [k, width, height] of [['desktop', 1360, 900], ['phone', 390, 844]]) {
    const page = await browser.newPage({ viewport: { width, height } }), errs = [];
    page.on('pageerror', e => errs.push(String(e)));
    page.setDefaultTimeout(15000);
    await page.addInitScript(() => localStorage.setItem('mbg-lang', 'ro'));
    await page.goto(BASE + '/#/templates');
    await page.waitForSelector('.tm-cards [data-f]');
    const found = () => page.evaluate(() => [...document.querySelectorAll('.tm-cards [data-f]')].filter(e => !e.hidden)
      .map(e => ({ id: e.dataset.f, said: e.querySelector('[data-found]')?.innerText || '' })));
    const search = async (q, id) => {
      await page.fill('#tplFindQ', q);
      await page.waitForFunction(x => [...document.querySelectorAll('.tm-cards [data-f]')].some(e => !e.hidden && e.dataset.f === x
        && e.querySelector('[data-found]')?.innerText.trim()), id).catch(() => {});
      return found();
    };
    let f = await search('0x5B14', 'abb_b21');
    check(`${k}: an address finds the templates that read it, and says it`, f.length && f.every(x => /0x5B14/.test(x.said)), f);
    f = await search('compresor', 'samsung_mim_b19n');
    check(`${k}: a measurement is found by its Romanian name`, f.length && f.length < 12 && f.every(x => /ompres/.test(x.said)) && f.some(x => x.id === 'samsung_mim_b19n' && /Compresor/.test(x.said)), f);

    await page.click('[data-tm-view="samsung_mim_b19n"]');
    await page.waitForSelector('#tmUsedBy.ub-bare');
    check(`${k}: the view opens on what was searched`, await page.inputValue('#tmViewQ') === 'compresor');
    const v = await page.evaluate(() => {
      const box = document.getElementById('tmViewBody'), rows = [...box.querySelectorAll('tr[data-q]')], q = document.getElementById('tmViewQ').getBoundingClientRect(), b = box.getBoundingClientRect();
      return { all: rows.length, shown: rows.filter(r => !r.hidden).length, wide: box.scrollWidth - box.clientWidth, seen: q.top >= b.top - 1 && q.bottom <= b.bottom,
        also: [...box.querySelectorAll('[data-also]')].map(d => [d.open, [...d.querySelectorAll('li')].filter(x => !x.hidden).length]) };
    });
    check(`${k}: only the measurements that match`, v.shown > 0 && v.shown < v.all, v);
    check(`${k}: nothing runs out sideways`, v.wide <= 1, v);
    check(`${k}: the search is in sight`, v.seen, v);
    check(`${k}: a command and a calculated value that match are unfolded`, v.also.filter(([open, n]) => open && n).length >= 2, v.also);
    await page.fill('#tmViewQ', '');
    check(`${k}: emptied, all are back`, await page.evaluate(() => ![...document.querySelectorAll('#tmViewBody [data-q]')].some(r => r.hidden)));
    check(`${k}: no page errors`, !errs.length, errs);
    await page.close();
  }
} catch (e) { check('ran to the end', false, String(e)); }
await browser.close();
console.log(`\n${results.filter(Boolean).length}/${results.length} passed`);
process.exit(results.every(Boolean) ? 0 : 1);
