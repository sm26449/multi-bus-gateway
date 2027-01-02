// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
//
// The words of the templates are an answer of their own, asked for after the first numbers
// (app-core.js _termsLate). Here that answer is held back, let go or broken:
//
//   A  the page is there without it, in the page's language, with the English names
//   B  it comes: the names change, the scroll, the focus and an opened "details" stay
//   C  something typed, or a dialog open: the page waits, then changes
//   D  it does not come: no error, the English names, the page works
//   E  the next load has it from the browser, and the English names are never drawn
//   F  English asks for nothing more; a switch of language brings the names too
//   G  the search of Templates, typed before it came, finds the Romanian names
//
//   MBG_FX_NAME=late-qa tools/e2e/fixture_up.sh qa 18461
//   CHROMIUM_PATH=… MBG_URL=http://127.0.0.1:18461 node tools/e2e/late_words_e2e.mjs
//   docker rm -f late-qa
import { chromium } from 'playwright';

const BASE = process.env.MBG_URL || 'http://127.0.0.1:18461';
const PAGE = '/#/devices/sunfield-u1/measurements', EN = 'Number of MPPT modules/strings', RO = 'Număr de module/stringuri MPPT';
let failed = 0;
const check = (name, ok, extra = '') => { if (!ok) failed++; console.log(`${ok ? 'PASS' : 'FAIL'} ${name}${!ok && extra !== '' ? ' — ' + JSON.stringify(extra).slice(0, 400) : ''}`); };
const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});

async function open(lang, how = 'hold', path = PAGE) {
  const ctx = await browser.newContext({ viewport: { width: 1360, height: 700 } });
  await ctx.addInitScript(l => { if (!localStorage.getItem('mbg-lang')) localStorage.setItem('mbg-lang', l); }, lang);
  const page = await ctx.newPage(), errors = [], asked = [];
  page.on('pageerror', e => errors.push(String(e)));
  page.on('request', r => /\/terms/.test(r.url()) && asked.push(r.url()));
  let go; const gate = new Promise(r => { go = r; });
  if (how !== 'free') await page.route('**/api/languages/*/terms**', async r => { await gate; await (how === 'fail' ? r.fulfill({ status: 500, body: 'x' }) : r.continue()); });
  await page.goto(BASE + path);
  await page.waitForFunction(() => document.documentElement.dataset.uiWired === 'true');
  const says = async (text, ms = 8000) => page.waitForFunction(t => document.querySelector('.page.active')?.innerText.includes(t), text, { timeout: ms }).then(() => true, () => false);
  return { ctx, page, errors, asked, go, says };
}
const at = page => page.evaluate(() => ({ y: app._scrollTop(), focus: document.activeElement?.tagName + [...document.querySelectorAll('.page.active .config-tab')].indexOf(document.activeElement), open: document.querySelectorAll('.page.active details[open]').length }));

{
  const { ctx, page, errors, go, says } = await open('ro');
  check('A the page is there in Romanian, its names still English', await says(EN) && await page.evaluate(() => document.querySelector('.nav-tab').innerText.includes('Tablou')));
  await page.evaluate(() => {
    const p = document.querySelector('.page.active'), d = [...p.querySelectorAll('details:not([open]) > summary')].filter(x => x.getClientRects().length)[0];
    if (d) d.parentElement.open = true;
    app._scrollTo(600);
    p.querySelectorAll('.config-tab')[2].focus({ preventScroll: true });       // a button with no id
  });
  await page.waitForTimeout(200);
  const was = await at(page);
  go();
  check('B the names change when it comes', await says(RO));
  await page.waitForTimeout(900);
  const is = await at(page);
  check('B the scroll stays', was.y > 300 && Math.abs(is.y - was.y) < 3, [was, is]);
  check('B the focus stays', was.focus === 'BUTTON2' && is.focus === was.focus, [was, is]);
  check('B what was opened stays open', is.open === was.open, [was, is]);
  check('B no error', !errors.length, errors);
  await ctx.close();
}
{
  const { ctx, page, go, says } = await open('ro');
  await says(EN);
  const q = page.locator('.page.active input[type=search]:visible, .page.active input[type=text]:visible').first();
  await q.click(); await q.pressSequentially('mppt');
  go(); await page.waitForTimeout(1500);
  check('C what is typed stays, with its focus', await q.inputValue() === 'mppt' && await q.evaluate(el => el === document.activeElement));
  await q.fill(''); await q.evaluate(el => el.blur());
  check('C once it is free, the names change', await says(RO));
  await ctx.close();
}
{
  const { ctx, page, go, says } = await open('ro');
  await says(EN);
  await page.evaluate(() => { const m = document.createElement('div'); m.className = 'modal active'; m.id = 'heldModal'; m.innerHTML = '<div class="modal-content"><input id="heldIn" value="x"></div>'; document.body.appendChild(m); });
  go(); await page.waitForTimeout(1500);
  check('C under a dialog nothing is drawn again', await says(EN, 500) && await page.evaluate(() => !!document.querySelector('#heldModal.active')));
  await page.evaluate(() => document.getElementById('heldModal').remove());
  check('C the dialog closed, the names change', await says(RO));
  await ctx.close();
}
{
  const { ctx, page, errors, go, says } = await open('ro', 'fail');
  await says(EN); go(); await page.waitForTimeout(1200);
  check('D it fails: the English names stay, no error', await says(EN, 500) && !errors.length, errors);
  await page.evaluate(() => app.navigateTo('templates'));
  check('D and the other pages open', await page.waitForFunction(() => document.getElementById('templatesPage').classList.contains('active')).then(() => true, () => false));
  await ctx.close();
}
{
  const { ctx, page, says } = await open('ro', 'free');
  await says(RO);
  await ctx.addInitScript(en => { window.__en = 0; new MutationObserver(() => { if (document.querySelector('.page.active')?.textContent.includes(en)) window.__en++; }).observe(document, { childList: true, subtree: true }); }, EN);
  await page.reload();
  check('E the next load says them at once', await says(RO) && await page.evaluate(() => window.__en) === 0, await page.evaluate(() => window.__en));
  await ctx.close();
}
{
  const { ctx, page, asked, says } = await open('en', 'free');
  await says(EN); await page.waitForTimeout(800);
  check('F English asks for nothing more', !asked.length, asked);
  await page.evaluate(() => app.setLanguage('ro'));
  check('F a switch to Romanian brings the names', await says(RO));
  await page.evaluate(() => app.setLanguage('en'));
  check('F and back to English', await says(EN));
  await ctx.close();
}
{
  const { ctx, page, go, says } = await open('ro', 'hold', '/#/templates');
  await page.waitForFunction(() => app._findState('templates').items?.some(x => x.deep?.length));
  const q = page.locator('.page.active input[type=search]:visible').first();
  await q.click(); await q.pressSequentially('refulare'); await page.waitForTimeout(600);
  const shown = () => page.evaluate(() => [...document.querySelectorAll('.page.active code')].filter(x => x.getClientRects().length).length);
  const was = await shown();
  go(); await page.waitForTimeout(1500);
  check('G a search typed before it came finds the Romanian names after', await shown() > was && await q.inputValue() === 'refulare', [was, await shown()]);
  await ctx.close();
}
await browser.close();
console.log(failed ? `${failed} FAILED` : 'ALL PASS');
process.exit(failed ? 1 : 0);
