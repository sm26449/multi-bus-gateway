// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
/* The Rules page: the empty state, the editor built from parts with a live
 * preview, a new rule saved in shadow, its row and its page in words (state,
 * want, last decision), the arming confirmation that names the target, decisions, and
 * deletion. On the safety fixture the signal cannot be read (hosts refuse),
 * so the honest picture is "stale" — which must be said, never hidden.
 *
 *   MBG_URL=http://localhost:18087 CHROMIUM_PATH=<chrome> node rules_e2e.mjs
 */
import { chromium } from 'playwright';
import { watchDialogs } from './lib/dialogs.mjs';
import { openPage } from './lib/nav.mjs';
import { openRule, openRulesList, ruleAction, ruleText } from './lib/rules.mjs';
const BASE = process.env.MBG_URL || 'http://localhost:18087';
const results = [];
const check = (name, cond, extra = '') => { results.push({ name, ok: !!cond }); console.log(`${cond ? 'PASS' : 'FAIL'} ${name}${extra ? ' — ' + extra : ''}`); };
const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});
const page = await browser.newPage({ viewport: { width: 1500, height: 1000 } });
page.setDefaultTimeout(20000);
const dlg = await watchDialogs(page);
const errs = []; // a fixture without InfluxDB: a rule's history answers 503, and the page falls back on what is remembered
const noDb = m => /503/.test(m.text()) && /\/api\/rules\/[^/]+\/history/.test(m.location().url);
page.on('console', m => { if (m.type() === 'error' && !/40[39]|422/.test(m.text()) && !noDb(m)) errs.push(m.text()); }); page.on('pageerror', e => errs.push(String(e)));
try {
  await page.goto(BASE + '/'); await page.waitForLoadState('networkidle');
  const later = page.locator('button:has-text("Later")'); if (await later.count()) await later.first().click().catch(() => {});
  check('Rules is in the main navigation', await page.locator('#mainNav [data-page="rules"]').count() === 1);
  await openPage(page, 'rules'); await page.waitForTimeout(800);
  const content = page.locator('#rulesContent');
  check('the empty state says what a rule is', /shadow/i.test(await content.innerText()));
  // the editor
  await page.click('#rulesAddBtn'); await page.waitForTimeout(800);
  const m = page.locator('#ruleModal');
  check('the editor opens with a target that offers a command', (await m.locator('#rlTarget option').count()) >= 1
        && (await m.locator('#rlCommand option').allInnerTexts()).includes('power_limit'));
  check('every field is labelled', (await m.locator('label[for="rlId"], label[for="rlSignal"], label[for="rlRelease"], label[for="rlDebounce"]').count()) === 4);
  await m.locator('#rlTarget').selectOption('d:sunfield-u1'); await page.waitForTimeout(200);
  check('picking a unit target offers its commands', (await m.locator('#rlCommand option').allInnerTexts()).includes('power_limit'));
  await m.locator('#rlId').fill('ov-test');
  await m.locator('#rlLabel').fill('OV test');
  await m.locator('#rlSignal').fill('max(sunfield-u1.voltage_l1_n, sunfield-u1.voltage_l2_n)');
  await m.locator('#rlRelease').fill('248');
  await m.locator('#rlParams').fill('revert_s=0, ramp_s=10');
  // the preview: on refusing hosts there is no signal, and it says so
  await m.locator('button:has-text("Preview")').click(); await page.waitForTimeout(1500);
  check('the preview says there is no signal yet', /no signal|stale/i.test(await m.locator('#rlPreview').innerText()), await m.locator('#rlPreview').innerText());
  // a bad release threshold is refused in words
  await m.locator('#rlRelease').fill('260');
  await m.locator('[data-rule-save]').click(); await page.waitForTimeout(800);
  // said with the form's own label, not the key (release_below)
  const refusal = await m.locator('#ruleFeedback').innerText();
  check('a wrong release threshold is refused in words', /^Normal again under:/m.test(refusal) && !/release_below/.test(refusal), refusal);
  await m.locator('#rlRelease').fill('248');
  await m.locator('[data-rule-save]').click(); await page.waitForTimeout(1500);
  const row = content.locator('[data-rule="ov-test"]');
  // shadow rules are folded under their target: the one just made is shown
  check('the rule is saved and listed in shadow, in sight', await row.count() === 1 && await row.isVisible() && /shadow/i.test(await row.innerText()));
  const dev = (await (await page.request.get(BASE + '/api/devices')).json()).devices.find(d => d.id === 'sunfield-u1');
  const group = await content.locator('.rl-group').innerText();
  check('the list groups it under the device it drives', group.includes(dev.name), group.slice(0, 200));
  await page.waitForTimeout(6000);   // a few ticks: the signal cannot be read → stale, said in words
  await openRulesList(page);
  check('with no readable signal the row says so, in words', /no fresh input/i.test(await row.innerText()), (await row.innerText()).slice(0, 200));
  await row.click();
  const card = page.locator('#rulePage [data-rule="ov-test"]');
  await card.waitFor();
  check('its row opens its page, with an address', (await page.evaluate(() => location.hash)) === '#/rules/ov-test');
  const words = await ruleText(page, 'ov-test', 'logic');
  check('the page names the target and the steps', words.includes(dev.name) && /Warning/.test(words), words.slice(0, 400));
  await openRule(page, 'ov-test');
  // no login and no key on this gateway: nothing could be armed, and the page says so beside the button
  const armBtn = card.locator('.header-actions > button:has-text("Arm")');
  check('without a login or a key Arm is off, with the reason', await armBtn.isDisabled()
        && /cannot be armed now.*login or an API key/i.test(await card.locator('.rp-shut').innerText()));
  // from here as somebody who has one: the server still decides
  await page.evaluate(() => { app._cmdNoCredential = () => ''; });
  await openRulesList(page); await openRule(page, 'ov-test');
  // arming asks for a confirmation that names the target
  dlg.answers.push(false);
  await card.locator('.header-actions > button:has-text("Arm")').click(); await page.waitForTimeout(500);
  const dialogText = dlg.seen.map(d => `${d.title} ${d.message}`).join(' | ');
  check('arming asks a confirmation that names the target', /sunfield-u1 · power_limit/.test(dialogText), dialogText);
  check('dismissed: still shadow', /shadow/i.test(await card.locator('.rp-head .sink-pill').innerText()));
  // accepted — but on this fixture writes are off, so arming is refused in words
  // and the way to turn them on is offered in the same place (declined here)
  dlg.answers.push(true, false);
  const n0 = dlg.seen.length;
  await card.locator('.header-actions > button:has-text("Arm")').click(); await page.waitForTimeout(2500);
  const said = dlg.seen.slice(n0).map(d => `${d.title} ${d.message}`).concat(await page.locator('.toast').allInnerTexts()).join(' | ');
  check('with writes off, arming is refused in words', /writes? .*(off|disabled)|(off|disabled).*writes?|Enable Modbus writes\?/i.test(said), said.slice(0, 260));
  check('still shadow after the refusal', /shadow/i.test(await card.locator('.rp-head .sink-pill').innerText()));
  // decisions in words: the last ones on Now, all of them in History
  const last = await card.locator('.rp-panel', { hasText: 'Last decisions' }).innerText();
  check('the last decisions say why', /no fresh input: it keeps its last value/i.test(last), last.slice(0, 160));
  await card.locator('#rpTab-history').click();
  await card.locator('table.rp-dec').waitFor();
  const dec = await card.locator('table.rp-dec').innerText();
  check('the decision log says why', /no fresh input: it keeps its last value/i.test(dec), dec.slice(0, 160));
  // edit keeps the id disabled
  await ruleAction(page, 'ov-test', 'openRuleModal'); await page.waitForTimeout(800);
  check('editing keeps the id and the steps', await m.locator('#rlId').isDisabled() && (await m.locator('#rlSteps tbody tr').count()) === 1);
  await m.locator('.modal-close').click(); await page.waitForTimeout(300);
  // delete
  await ruleAction(page, 'ov-test', 'deleteRule'); await page.waitForTimeout(1500);
  check('deleted: the list is back, with its empty state', await page.locator('[data-rule="ov-test"]').count() === 0
        && await content.isVisible() && /No rules yet/.test(await content.innerText()) && (await page.evaluate(() => location.hash)) === '#/rules');
  check('no page errors', errs.length === 0, errs.slice(0, 2).join(' | '));
  check('no native dialog', dlg.native === 0);
} catch (e) { check('script ran to the end', false, String(e).slice(0, 300)); }
finally { await browser.close(); const f = results.filter(r => !r.ok).length; console.log(`\n${results.length - f}/${results.length} passed`); process.exit(f ? 1 : 0); }
