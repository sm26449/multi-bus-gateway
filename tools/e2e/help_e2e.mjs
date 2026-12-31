// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
//
// The Help page, the "?" of every page and "Show me where" (ADR-0090), on a
// desktop and a phone, in both languages. Reads only.
//   MBG_URL=http://127.0.0.1:18087 node tools/e2e/help_e2e.mjs
import { chromium } from 'playwright';
import { appReady, openPage } from './lib/nav.mjs';
const BASE = process.env.MBG_URL || 'http://127.0.0.1:18087', SHOTS = process.env.SHOTS_DIR || '';
const results = [];
const check = (name, cond, extra = '') => { results.push(!!cond); console.log(`${cond ? 'PASS' : 'FAIL'} ${name}${cond || !extra ? '' : ' — ' + JSON.stringify(extra).slice(0, 600)}`); };
const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});
try {
  for (const [k, width, height, lang] of [['desktop ro', 1360, 900, 'ro'], ['phone ro', 390, 844, 'ro'], ['desktop en', 1280, 800, 'en']]) {
    const page = await browser.newPage({ viewport: { width, height } }), errs = [], phone = width < 500;
    page.on('pageerror', e => errs.push(String(e)));
    page.setDefaultTimeout(15000);
    const shot = async n => { if (SHOTS) await page.screenshot({ path: `${SHOTS}/help-${k.replace(' ', '-')}-${n}.png` }); };
    const go = async h => { await page.evaluate(x => { location.hash = x; }, h); };
    const wide = () => page.evaluate(() => { const c = document.getElementById('mainContent'); return Math.max(c.scrollWidth - c.clientWidth, document.documentElement.scrollWidth - innerWidth); });
    await page.addInitScript(l => localStorage.setItem('mbg-lang', l), lang);
    await page.goto(BASE);
    await openPage(page, 'help');
    await page.waitForSelector('#helpQ');
    await shot('home');
    check(`${k}: the start fits the window`, await wide() <= 1, await wide());

    // search
    const top = async q => { await page.fill('#helpQ', q); await page.waitForSelector('#helpFound:not([hidden])'); return page.$$eval('#helpFound [data-help-hit]', a => a.map(x => x.getAttribute('href').slice(7))); };
    let r = await top('line errors');
    check(`${k}: an alarm pasted is found first`, r[0] === 'a2-p1', r);
    await shot('search');
    r = await top(lang === 'ro' ? 'cum fac o regula' : 'make a rule');
    check(`${k}: a question finds its guide, without diacritics`, r[0] === 'guide-rule', r);
    r = await top('zzzz');
    check(`${k}: nothing found is said`, !r.length && /zzzz/.test(await page.innerText('#helpFound')));
    await page.fill('#helpQ', '');
    check(`${k}: emptied, the start is back`, await page.isVisible('#helpRest'));
    await page.fill('#helpQ', '403');
    await page.press('#helpQ', 'ArrowDown');
    check(`${k}: the arrow puts the focus on the first result`, await page.evaluate(() => document.activeElement === document.querySelector('[data-help-hit]')));
    await page.keyboard.press('Enter');
    await page.waitForFunction(() => /^#\/help\/.+/.test(location.hash));
    await page.goBack();
    await page.waitForFunction(() => location.hash === '#/help');
    check(`${k}: Back returns to the start`, true);

    // a guide: a step stays ticked, "Show me where" rings the real button and comes back
    await go('#/help/guide-device');
    await page.waitForSelector('.help-steps');
    await page.click('#helpStep-0');
    await page.waitForSelector('.help-steps li.done');
    check(`${k}: the tick keeps the focus`, await page.evaluate(() => document.activeElement?.id === 'helpStep-0'));
    await page.reload(); await appReady(page); await page.waitForSelector('.help-steps');
    check(`${k}: a ticked step is remembered`, await page.isChecked('#helpStep-0'));
    await shot('guide');
    await page.click('#helpStep-0');
    const rung = async (guide, what, sel) => {
      await go('#/help/' + guide);
      await page.click(`[data-args*='"${what}"']`);
      const ok = await page.waitForSelector('#helpRing', { timeout: 9000 }).then(() => true, () => false);
      if (!ok) return 'no ring';
      const at = () => page.evaluate(s => { const a = document.getElementById('helpRing').getBoundingClientRect(), e = [...document.querySelectorAll(s)].find(x => x.getClientRects().length)?.getBoundingClientRect();
        const say = document.getElementById('helpSay').getBoundingClientRect();
        return !e ? 'no button' : Math.abs(a.left - e.left) > 1 || Math.abs(a.top - e.top) > 1 ? 'elsewhere' : say.left < 0 || say.right > innerWidth || say.bottom > innerHeight ? 'words outside' : 'ok'; }, sel);
      let was = '';
      for (let i = 0; i < 15; i++) { was = await at(); if (was === 'ok') break; await page.waitForTimeout(200); }   // it follows a page still being drawn
      return was;
    };
    r = await rung('guide-device', 'devices:add', '#devicesListView [data-action="openDeviceWizard"]');
    check(`${k}: Show me where rings the button`, r === 'ok', r);
    await shot('ring');
    await page.click('#helpSay [data-action=helpBack]');
    await page.waitForFunction(() => location.hash === '#/help/guide-device');
    check(`${k}: and back to the guide`, await page.waitForSelector('.help-steps').then(() => true));
    for (const [g, w, s] of [['guide-command', 'devices:menu', '#devicesListView [data-dev-menu]'], ['guide-rule', 'rules:new', '#rulesAddBtn'], ['guide-replace', 'rules:list', '#rulesContent'], ['guide-meter', 'vmeters:add', '#vmAddInstanceBtn'],
      ['guide-ha', 'status:outputs', '#stTab-outputs'], ['guide-ha', 'settings:mqtt', '[data-cfgtab="mqtt"]'], ['guide-backup', 'settings:backup', '[data-cfgtab="backup"]'], ['guide-command', 'settings:security', '[data-cfgtab="security"]'], ['guide-alert', 'settings:alerts', '[data-cfgtab="alerts"]']]) {
      r = await rung(g, w, s);
      check(`${k}: ${w}`, r === 'ok', r);
    }
    await page.keyboard.press('Escape');
    check(`${k}: Esc leaves the way back`, await page.isVisible('#helpPill') && !(await page.$('#helpRing')));
    await page.click('#helpPill [data-action=helpPillClose]');

    // the "?" of every page
    const pages = ['dashboard', 'actions', 'history', 'energy', 'alarms', 'devices', 'templates', 'vmeters', 'vbms', 'drm', 'points', 'check', 'rules', 'status', 'diagnostics', 'config', 'config/influxdb', 'config/backup', 'config/security', 'config/alerts', 'config/general', 'config/can', 'config/opcua', 'config/modbus', 'config/plant'];
    const none = [], out = [];
    for (const p of pages) {
      await go('#/' + p);
      await page.waitForFunction(() => !app._routeApplying && !app._routePending);
      await page.waitForTimeout(150);                       // the router gives the focus to the title last
      const q = page.locator('.page.active .help-q:visible').first();
      if (!(await q.waitFor({ timeout: 6000 }).then(() => true, () => false))) { none.push(p); continue; }
      await q.click();
      await page.waitForSelector('#helpPanel');
      const w = await page.evaluate(() => { const e = document.getElementById('helpPanel'); return [e.scrollWidth - e.clientWidth, document.getElementById('helpPanelTitle').innerText, e.contains(document.activeElement)]; });
      if (w[0] > 1 || !w[1] || !w[2] || /undefined/.test(await page.innerText('#helpPanel'))) out.push([p, w]);
      if (p === 'devices') { await page.waitForTimeout(300); await shot('panel'); }
      await page.keyboard.press('Escape');
      if (await page.$('#helpPanel')) out.push([p, 'stays open']);
    }
    check(`${k}: every page has its ?`, !none.length, none);
    check(`${k}: every panel fits, takes the focus and closes`, !out.length, out);

    // a chapter inside the panel; the page behind stays
    await go('#/devices');
    await page.locator('#devicesListView .help-q').click();
    await page.click('#helpPanel a[href="#/help/s5-2"]');
    await page.waitForSelector('#helpPanel .help-text');
    check(`${k}: a chapter opens in the panel, the page stays`, (await page.evaluate(() => location.hash)) === '#/devices');
    await page.click('#helpPanel [data-action=helpPanelBack]');
    await page.waitForSelector('#helpPanel a[href="#/help/guide-device"]');
    await page.click('#helpPanel a[href="#/help/guide-device"]');
    await page.click('#helpPanel #helpStep-1');
    check(`${k}: a step is ticked in the panel`, await page.waitForSelector('#helpPanel li.done').then(() => true));
    await page.click('#helpPanel #helpStep-1');
    await page.click('#helpPanel [data-action=helpShow]');
    await page.waitForSelector('#helpRing');
    await page.click('#helpSay [data-action=helpBack]');
    check(`${k}: back from the ring to the panel`, await page.waitForSelector('#helpPanel .help-steps').then(() => true));
    await page.click('#helpPanel [data-full]');
    await page.waitForFunction(() => location.hash === '#/help/guide-device');
    check(`${k}: the panel opens as the page`, !(await page.$('#helpPanel')));

    // the panel belongs to its page
    await go('#/devices');
    await page.locator('#devicesListView .help-q').click();
    await page.waitForSelector('#helpPanel');
    await go('#/points');
    await page.waitForFunction(() => app.currentPage === 'points');
    check(`${k}: another page closes the panel`, !(await page.$('#helpPanel')));

    // one "show me" at a time
    await go('#/help/guide-device');
    await page.waitForSelector('.help-steps');
    await page.evaluate(() => { app._HELP_SHOW['test:none'] = ['#/devices', '#not-there']; app.helpShow('test:none', 'guide-device'); });
    await page.waitForTimeout(600);
    await page.evaluate(() => app.helpShow('devices:add', 'guide-device'));
    await page.waitForSelector('#helpRing');
    await page.waitForTimeout(4500);
    check(`${k}: a second "show me" ends the first`, await page.evaluate(() => document.querySelectorAll('#helpRing').length === 1 && !document.getElementById('helpPill')));
    check(`${k}: its words are there`, (await page.innerText('#helpSay p')).length > 5);
    await page.click('#helpSay [data-action=helpBack]');

    // the address it is at already; Back to where it was read
    await go('#/help/s5-2');
    await page.waitForFunction(() => app._helpId === 's5-2' && document.querySelector('.help-text'));
    const title = await page.innerText('#helpMain h2');
    await page.fill('#helpQ', title);
    await page.click('#helpMain [data-help-hit][href="#/help/s5-2"]');
    check(`${k}: a result that is the open chapter opens it`, await page.waitForSelector('#helpMain .help-text', { timeout: 3000 }).then(() => true, () => false));
    await page.evaluate(() => app._scrollTo(700));
    const y0 = await page.evaluate(() => app._scrollTop());
    await page.evaluate(() => document.querySelector('#helpMain .help-text a[href^="#/help/"]:not([href*="s5-2"])').click());
    await page.waitForFunction(() => app._helpId !== 's5-2');
    await page.goBack();
    await page.waitForFunction(() => app._helpId === 's5-2' && document.querySelector('.help-text'));
    await page.waitForTimeout(200);
    const y1 = await page.evaluate(() => app._scrollTop());
    check(`${k}: Back returns to the paragraph`, y0 > 300 && Math.abs(y1 - y0) < 5, [y0, y1]);
    await go('#/help/constructor');
    await page.waitForFunction(() => location.hash === '#/help');
    await page.fill('#helpQ', 'constructor');
    check(`${k}: any word can be searched`, await page.isVisible('#helpFound [data-help-n]'));
    await page.fill('#helpQ', '');

    // settings not saved: Leave draws the help
    await go('#/config/mqtt');
    await page.waitForSelector('#cfgMqttHost:visible, [data-cfgpanel=mqtt] input:visible');
    await page.waitForTimeout(500);
    await page.locator('[data-cfgpanel=mqtt] input[type=text]:visible').first().fill('changed.example');
    if (phone) await page.evaluate(() => document.querySelector('.nav-tab[data-page=help]').click()); else await page.click('.nav-tab[data-page=help]');
    const leave = page.locator('#appDialogOk');
    if (await leave.waitFor({ timeout: 5000 }).then(() => true, () => false)) {
      await leave.click();
      check(`${k}: leaving unsaved settings opens the help`, await page.waitForSelector('#helpQ', { timeout: 5000 }).then(() => true, () => false));
    } else check(`${k}: leaving unsaved settings asks`, false, await page.evaluate(() => document.querySelector('.modal.active')?.outerHTML));

    // every chapter, guide and list: its links lead somewhere, nothing runs out sideways
    const D = await page.evaluate(async () => { const d = await app._helpLoad(); return { all: ['guides', 'problems', ...d.guides.map(g => g.id), ...d.secs.map(s => s.id)], keys: [...Object.keys(d.by), ...Object.keys(d.guide), ...Object.keys(d.problem), 'guides', 'problems'] }; });
    const dead = [], over = [], raw = [];
    for (const id of D.all) {
      await go('#/help/' + id);
      await page.waitForFunction(x => app._helpId === x && document.querySelector('#helpBox h2'), id);
      const s = await page.evaluate(() => ({ to: [...document.querySelectorAll('#helpBox a[href^="#/help/"]')].map(a => a.getAttribute('href').slice(7)), text: document.getElementById('helpMain').innerText,
        ids: [...document.querySelectorAll('#helpBox [id]')].map(e => e.id) }));
      dead.push(...s.to.filter(x => !D.keys.includes(x) && !s.ids.includes(x)).map(x => [id, x]));
      if (/undefined|⟦|\*\*/.test(s.text)) raw.push(id);
      const w = await wide(); if (w > 1) over.push([id, w]);
      if (['s5-2', 's14c-3', 'problems'].includes(id)) await shot(id);
    }
    check(`${k}: ${D.all.length} places, no dead link`, !dead.length, dead);
    check(`${k}: no raw markup`, !raw.length, raw);
    check(`${k}: none wider than the window`, !over.length, over);
    await go('#/help/s5-2--3');
    await page.waitForSelector('.help-here');
    await page.waitForTimeout(200);
    check(`${k}: an address opens at its place`, await page.evaluate(() => { const y = document.querySelector('.help-here').getBoundingClientRect().top; return y > 0 && y < innerHeight; }));
    await go('#/help/s19-p2');
    await page.waitForSelector('.help-prob.help-here[open]');
    check(`${k}: a problem has an address`, true);
    await go('#/help/nothing-here');
    await page.waitForFunction(() => location.hash === '#/help');
    check(`${k}: an unknown chapter opens the start`, true);
    if (!phone && lang === 'ro') {
      await go('#/help/g4');
      await page.waitForSelector('.help-text');
      await page.selectOption('#langSelect', 'en');
      check(`${k}: another language, the same chapter`, await page.waitForFunction(() => location.hash === '#/help/g4' && document.querySelector('#helpBox h2')?.innerText.trim() === 'Devices', null, { timeout: 5000 }).then(() => true, () => false));
      // a language whose text has not that chapter
      await page.selectOption('#langSelect', 'ro');
      await page.waitForFunction(() => document.querySelector('#helpBox h2')?.innerText.trim() === 'Dispozitive');
      await page.route('**/help/en.json*', async r => {
        const d = await (await r.fetch()).json();
        d.secs = d.secs.filter(s => s.id !== 'g4');
        d.areas.forEach(a => { a.s = a.s.filter(s => s !== 'g4'); });
        await r.fulfill({ json: d });
      });
      await page.evaluate(() => app._helpAll.delete('en'));
      await page.selectOption('#langSelect', 'en');
      await page.waitForFunction(() => /What do you need/.test(document.querySelector('#helpBox h2')?.innerText || ''));
      check(`${k}: another language, a chapter it has not`, await page.waitForFunction(() => location.hash === '#/help', null, { timeout: 3000 }).then(() => true, () => false));
      // there and back before the answer: the page follows the language
      await page.evaluate(() => app._helpAll.delete('ro'));
      await page.route('**/help/ro.json*', async r => { await new Promise(z => setTimeout(z, 700)); await r.continue(); });
      await page.evaluate(() => { app.setLanguage('ro'); setTimeout(() => app.setLanguage('en'), 150); });
      await page.waitForTimeout(1800);
      check(`${k}: the text is in the language chosen last`, /What do you need/.test(await page.innerText('#helpBox h2')));
    }
    check(`${k}: no page errors`, !errs.length, errs);
    await page.close();
  }
} catch (e) { check('ran to the end', false, String(e)); }
await browser.close();
console.log(`\n${results.filter(Boolean).length}/${results.length} passed`);
process.exit(results.every(Boolean) ? 0 : 1);
