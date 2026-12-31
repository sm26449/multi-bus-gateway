// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
/* MF-13, MF-14, MF-18: Back closes the open dialog and nothing else, and leaves no history entry
 * that makes Back do nothing; Cancel asks about what was typed, as the cross does; the keyboard
 * starts on the title by finger, in the first field on a computer, never on the cross.
 *
 *   tools/e2e/fixture_up.sh plant 18095 --writes
 *   MBG_URL=http://127.0.0.1:18095 node tools/e2e/dialog_back_e2e.mjs
 */
import { chromium } from 'playwright';
import { appReady } from './lib/nav.mjs';

const BASE = process.env.MBG_URL || 'http://127.0.0.1:18095';
const results = [];
const check = (name, cond, extra = '') => {
  results.push(!!cond);
  console.log(`${cond ? 'PASS' : 'FAIL'} ${name}${extra !== '' ? ' — ' + extra : ''}`);
};
const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});
const PHONE = { viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true };
const fresh = async (opts, hash = '#/dashboard') => {
  const ctx = await browser.newContext(opts);
  await ctx.addInitScript(() => localStorage.setItem('mbg-lang', 'en'));
  const page = await ctx.newPage();
  page.setDefaultTimeout(15000);
  await page.goto(BASE + '/' + hash);
  await appReady(page);
  await page.waitForFunction(() => window.app?._routeReady);
  // the offer to set up a first device comes by itself when nothing answers: not what is tested here
  await page.evaluate(() => { window.app._firstRunShown = true; window.app._closeFirstRun(); });
  await page.waitForTimeout(400);
  return page;
};
const settle = page => page.waitForTimeout(500);
const at = page => page.evaluate(() => ({ hash: location.hash.split('?')[0], open: [...document.querySelectorAll('.modal.active')].map(m => m.id).join(), dlg: history.state?.dlg || 0 }));
const is = async (page, hash, open = '') => { const s = await at(page); return { ok: s.hash === hash && s.open === open, s: JSON.stringify(s) }; };
const back = async page => { await page.evaluate(() => history.back()); await settle(page); };
const go = async (page, hash) => { await page.evaluate(h => { const a = document.createElement('a'); a.href = h; document.querySelector('.page.active').append(a); a.click(); a.remove(); }, hash); await settle(page); };
const rule = async page => { await page.evaluate(() => window.app.openRuleModal('')); await page.waitForSelector('#ruleModal.active #rlLabel'); await settle(page); };
const says = (name, r) => check(name, r.ok, r.s);
try {
  // dashboard → rules, then a dialog on top
  let page = await fresh(PHONE);
  await go(page, '#/rules');
  await rule(page);
  await back(page);
  says('Back closes the dialog and stays on the page', await is(page, '#/rules'));
  await back(page);
  says('…the next Back leaves the page: no press does nothing', await is(page, '#/dashboard'));

  await go(page, '#/rules');
  for (const [how, close] of [['the cross', '#ruleModal .modal-close'], ['Cancel', '#ruleModal .modal-footer .btn-secondary']]) {
    await rule(page);
    await page.click(close);
    await settle(page);
    says(`${how} with nothing typed closes at once`, await is(page, '#/rules'));
  }
  await back(page);
  says('…and leaves nothing for Back to undo', await is(page, '#/dashboard'));

  // typed
  await go(page, '#/rules');
  await rule(page);
  await page.fill('#rlLabel', 'typed');
  await back(page);
  says('Back asks about what was typed', await is(page, '#/rules', 'appDialog,ruleModal'));
  await page.click('#appDialogCancel');
  await settle(page);
  says('…Keep editing keeps it', await is(page, '#/rules', 'ruleModal'));
  check('…as typed', await page.inputValue('#rlLabel') === 'typed');
  await back(page);
  await back(page);
  says('…Back on the question is Keep editing', await is(page, '#/rules', 'ruleModal'));
  await page.click('#ruleModal .modal-footer .btn-secondary');
  await settle(page);
  says('Cancel asks too', await is(page, '#/rules', 'appDialog,ruleModal'));
  await page.click('#appDialogCancel');
  await settle(page);
  await back(page);
  await page.click('#appDialogOk');
  await settle(page);
  says('…Discard closes the dialog, not the page', await is(page, '#/rules'));
  await back(page);
  says('…one Back to the page before', await is(page, '#/dashboard'));

  // one dialog over another
  await go(page, '#/rules');
  await rule(page);
  await page.evaluate(() => window.app.openModal('enumBuilderModal'));
  await settle(page);
  await back(page);
  says('two dialogs: Back closes the one on top', await is(page, '#/rules', 'ruleModal'));
  await page.evaluate(() => window.app.openModal('enumBuilderModal'));
  await settle(page);
  await page.click('#enumBuilderModal .modal-close');
  await settle(page);
  await back(page);
  says('…its cross, then Back: the other one', await is(page, '#/rules'));
  await back(page);
  says('…then the page before', await is(page, '#/dashboard'));

  // Forward
  await go(page, '#/rules');
  await rule(page);
  await back(page);
  await page.evaluate(() => history.forward());
  await settle(page);
  says('Forward to a closed dialog: the page as it is', await is(page, '#/rules'));
  await back(page);
  says('…and Back still goes to the page before', await is(page, '#/dashboard'));
  await page.evaluate(() => history.forward());
  await settle(page);
  says('Forward to a page works as ever', await is(page, '#/rules'));

  // a dialog that goes somewhere: by a link in it, by its button
  await rule(page);
  await page.evaluate(() => { const a = document.createElement('a'); a.href = '#/status'; a.textContent = 'x'; document.querySelector('#ruleModal .modal-body').append(a); a.click(); a.remove(); });
  await settle(page);
  check('a link in a dialog leaves it', (await at(page)).hash.startsWith('#/status') && !(await at(page)).open);
  await back(page);
  says('…Back: the page it was opened on', await is(page, '#/rules'));
  await rule(page);
  await page.evaluate(() => { window.app.closeModal('ruleModal'); window.app.navigateTo('history'); });
  await settle(page);
  says('a button that closes and goes', await is(page, '#/history'));
  await back(page);
  says('…Back: the page it was opened on', await is(page, '#/rules'));
  await rule(page);
  await page.evaluate(() => { window.app.closeModal('ruleModal'); window.app.openModal('enumBuilderModal'); });
  await settle(page);
  await back(page);
  says('one dialog after another: Back closes the second', await is(page, '#/rules'));
  await back(page);
  says('…and one more leaves the page', await is(page, '#/dashboard'));

  // a reload with a dialog open: its entry is not left behind
  await go(page, '#/rules');
  await rule(page);
  await page.reload();
  await appReady(page);
  await page.waitForFunction(() => window.app?._routeReady);
  await page.evaluate(() => { window.app._firstRunShown = true; window.app._closeFirstRun(); });
  await settle(page);
  await back(page);
  says('after a reload over a dialog, Back goes to the page before', await is(page, '#/dashboard'));
  await page.context().close();

  // reloaded by the interface itself, right as a dialog closes (a log-out that warned)
  page = await fresh(PHONE, '#/rules');
  await rule(page);
  await settle(page);
  await page.evaluate(() => { window.__before = true; window.app.closeModal('ruleModal'); window.app._reload(); });
  check('a reload right after a dialog closed happens', await page.waitForFunction(() => !window.__before && window.app?._routeReady, null, { timeout: 15000 }).then(() => true, () => false));
  check('…and leaves no entry of the dialog', await page.evaluate(() => !history.state?.dlg));
  await page.context().close();

  // the first page of the tab
  page = await fresh(PHONE, '#/rules');
  await rule(page);
  await page.goBack().catch(() => {});
  await settle(page);
  says('opened from a link: Back closes the dialog and stays in the interface', await is(page, '#/rules'));
  await page.evaluate(() => { location.hash = '#/devices'; });
  await settle(page);
  await page.evaluate(() => { window.app._firstRunShown = false; window.app._closeFirstRun(); window.app.openModal('firstRunModal'); });
  await settle(page);
  await back(page);
  says('a dialog that came by itself too', await is(page, '#/devices'));
  await page.context().close();

  // where the keyboard starts
  const focus = page => page.evaluate(() => { const e = document.activeElement; return `${e.tagName}${e.id ? '#' + e.id : ''}${e.classList.contains('modal-close') ? ' CROSS' : ''}`; });
  for (const [who, opts] of [['a finger', PHONE], ['a computer', { viewport: { width: 1440, height: 900 } }]]) {
    page = await fresh(opts, '#/rules');
    await rule(page);
    const f = await focus(page);
    check(`${who}: a form starts ${who === 'a finger' ? 'on its title' : 'in its first field'}`, who === 'a finger' ? /^H3/.test(f) : /^(INPUT|SELECT|TEXTAREA)/.test(f), f);
    await page.keyboard.press('Shift+Tab');
    check(`${who}: Shift+Tab stays in it`, await page.evaluate(() => document.getElementById('ruleModal').contains(document.activeElement)));
    await page.evaluate(() => window.app.closeModal('ruleModal'));
    const cross = [];
    for (const id of await page.$$eval('.modal[id]', l => l.map(m => m.id))) {
      if (['appDialog', 'appKeyDialog', 'devEditModal', 'addDeviceModal'].includes(id)) continue;      // drawn by their own opener
      await page.evaluate(m => window.app.openModal(m), id);
      await page.waitForTimeout(60);
      if (/CROSS|BODY/.test(await focus(page))) cross.push(id);
      await page.evaluate(m => window.app.closeModal(m), id);
    }
    check(`${who}: no dialog starts on its cross`, !cross.length, cross.join());
    await page.evaluate(() => { window.app.askValue({ title: 'How much', label: 'kW' }); });
    await settle(page);
    check(`${who}: a question for a value`, who === 'a finger' ? /^H3/.test(await focus(page)) : /appDialogF0/.test(await focus(page)), await focus(page));
    await page.click('#appDialogCancel');
    await page.context().close();
  }
} catch (e) { check('ran to its end', false, e.stack); } finally { await browser.close(); }
console.log(`${results.filter(Boolean).length}/${results.length} passed`);
process.exit(results.every(Boolean) ? 0 : 1);
