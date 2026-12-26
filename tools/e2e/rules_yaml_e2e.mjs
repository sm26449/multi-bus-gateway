// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
/* The rule editor's two views (ADR-0051): Form and YAML (advanced), one save
 * path. An armed rule edited as YAML keeps its mode and every key it holds;
 * Check is the save's own dry run plus the live preview; a YAML that would
 * arm/disarm, rename, or that does not parse is refused where it was typed;
 * Form ↔ YAML is lossless; formulas are shown whole; the tabs work from the
 * keyboard; a touched-nothing round trip is no change.
 *
 *   tools/e2e/fixture_up.sh drive 18190 --writes --login e2e-pass
 *   MBG_URL=http://127.0.0.1:18190 MBG_PASS=e2e-pass CHROMIUM_PATH=<chrome> node tools/e2e/rules_yaml_e2e.mjs
 *
 * The drive fixture: `vfd1` (delta_vfd_el) with its run_at command, on a host
 * that refuses — an armed rule's writes fail there, nothing real is reached.
 */
import { chromium } from 'playwright';
import { watchDialogs } from './lib/dialogs.mjs';
import { openPage } from './lib/nav.mjs';
const BASE = process.env.MBG_URL || 'http://127.0.0.1:18190';
const PASS = process.env.MBG_PASS || 'e2e-pass';
const RULE = 'e2e-yaml';
const results = [];
const check = (name, cond, extra = '') => { results.push({ name, ok: !!cond }); console.log(`${cond ? 'PASS' : 'FAIL'} ${name}${extra ? ' — ' + extra : ''}`); };
const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});
const ctx = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
const page = await ctx.newPage();
page.setDefaultTimeout(20000);
const dlg = await watchDialogs(page);
const errs = [];
page.on('console', m => { if (m.type() === 'error' && !/40[139]|422/.test(m.text())) errs.push(m.text()); });
page.on('pageerror', e => errs.push(String(e)));
const api = page.request;
const getRule = async () => { const r = await (await api.get(`${BASE}/api/rules/${RULE}`)).json(); return r.rule || r; };
const rawOf = async () => { const d = await getRule(); return d.raw || d; };

try {
  const lr = await api.post(`${BASE}/api/auth/login`, { data: { username: 'admin', password: PASS } });
  check('logged in', lr.ok(), String(lr.status()));
  await api.delete(`${BASE}/api/rules/${RULE}`).catch(() => {});
  const made = await api.post(`${BASE}/api/rules`, { data: {
    id: RULE, label: 'YAML editor e2e', kind: 'condition', target: { device: 'vfd1', command: 'run_at' },
    when: 'between("00:00", "24:00")', then: { params: { value: 20 } }, else: { params: { value: 0 } },
    timing: { every_s: 2, debounce: 1, min_interval_s: 0, reassert_s: 0 },
    description: 'a key the form does not show' } });
  check('rule created', made.ok(), await made.text());
  const armed = await api.post(`${BASE}/api/rules/${RULE}/mode`, { data: { mode: 'armed' } });
  check('rule armed', armed.ok(), (await armed.text()).slice(0, 200));

  await page.goto(BASE + '/'); await page.waitForLoadState('networkidle');
  await page.evaluate(() => { try { localStorage.removeItem('mbg.rules.view'); } catch (e) {} });
  const later = page.locator('button:has-text("Later")'); if (await later.count()) await later.first().click().catch(() => {});
  await openPage(page, 'rules'); await page.waitForTimeout(800);
  const content = page.locator('#rulesContent');
  const m = page.locator('#ruleModal');
  const openEditor = async () => {
    await page.click('#rulesRefreshBtn').catch(() => {}); await page.waitForTimeout(600);
    await content.locator(`[data-rule="${RULE}"] button[data-action="openRuleModal"]`).click(); await page.waitForTimeout(800);
  };

  // ── untouched round trip: Form → YAML → Form is no change ──
  await openEditor();
  check('two views, the form first', await m.locator('#rlViews [role="tab"]').count() === 2
        && await m.locator('#rlViewForm').getAttribute('aria-selected') === 'true' && await m.locator('#rlYamlPane').isHidden());
  const canon0 = await page.evaluate(() => app._ruleCanon(app._ruleFromForm()));
  await m.locator('#rlViewYaml').click(); await page.waitForTimeout(600);
  const y0 = await m.locator('#rlYaml').inputValue();
  check('the YAML holds every key, the ones the form does not show too', /description: a key the form does not show/.test(y0)
        && /when: between\("00:00", "24:00"\)/.test(y0), y0.slice(0, 300));
  check('the YAML never carries mode or enabled', !/^mode:/m.test(y0) && !/^enabled:/m.test(y0));
  check('it says how the rule is armed, and where to change that', /armed/i.test(await m.locator('[data-rl-yaml-mode]').innerText()));
  await m.locator('#rlViewForm').click(); await page.waitForTimeout(600);
  check('YAML → Form, nothing touched: the same rule', await page.evaluate(() => app._ruleCanon(app._ruleFromForm())) === canon0);
  check('…and not "unsaved"', await page.evaluate(() => document.getElementById('ruleModal')._dirty()) === false);

  // ── keyboard: the tabs ──
  await m.locator('#rlViewForm').focus(); await page.keyboard.press('ArrowRight');
  check('→ moves to the YAML tab', await page.evaluate(() => document.activeElement?.id) === 'rlViewYaml');

  // ── a long formula is shown whole ──
  const longF = 'vfd1.frequency > 10 and vfd1.frequency < 45 and vfd1.current < 12 and between("06:00", "22:00") and weekday() < 6 and vfd1.frequency != 33';
  await m.locator('#rlUntil').fill(longF); await page.waitForTimeout(200);
  const fit = await m.locator('#rlUntil').evaluate(el => ({ s: el.scrollHeight, c: el.clientHeight, v: el.value }));
  check('a long "Until" formula is visible whole (no hidden overflow)', fit.s <= fit.c + 2 && fit.v === longF, JSON.stringify(fit).slice(0, 120));
  await m.locator('#rlUntil').fill(''); await page.waitForTimeout(100);
  await m.locator('#rlUntil').press('Enter');
  check('Enter adds no line break to a formula', !(await m.locator('#rlUntil').inputValue()).includes('\n'));
  await m.locator('.modal-close').click(); await page.waitForTimeout(400);
  if (await m.isVisible()) { await page.locator('#appDialog button:has-text("Discard"), #appDialog [data-dialog-confirm]').first().click().catch(() => {}); await page.waitForTimeout(300); }

  // ── an armed rule edited as YAML: Check, then Save with the armed confirmation ──
  await openEditor();
  await m.locator('#rlViewYaml').click(); await page.waitForTimeout(600);
  let y = await m.locator('#rlYaml').inputValue();
  await m.locator('#rlYaml').fill(y.replace(/value: 20/, 'value: 25'));
  await m.locator('[data-rl-yaml-check]').click(); await page.waitForTimeout(1500);
  const chk = await m.locator('#rlYamlCheck').innerText();
  check('Check: valid, and Save would change the rule', /Save will change the rule/.test(chk), chk.slice(0, 200));
  check('Check stored nothing', (await rawOf()).then?.params?.value === 20);
  dlg.answers.push(true);
  await m.locator('[data-rule-save]').click(); await page.waitForTimeout(1500);
  check('an armed rule\'s save asked first', dlg.seen.some(s => /armed/i.test(`${s.title} ${s.message}`)), JSON.stringify(dlg.seen.slice(-1)).slice(0, 200));
  let raw = await rawOf();
  check('saved from YAML: the new value, still armed, the unshown key kept',
        raw.then?.params?.value === 25 && raw.mode === 'armed' && raw.description === 'a key the form does not show', JSON.stringify(raw).slice(0, 300));

  // ── refusals, said where they were typed, nothing saved ──
  await openEditor();
  await m.locator('#rlViewYaml').click(); await page.waitForTimeout(600);
  y = await m.locator('#rlYaml').inputValue();
  await m.locator('#rlYaml').fill('mode: shadow\n' + y);
  await m.locator('[data-rl-yaml-check]').click(); await page.waitForTimeout(800);
  check('a YAML that would disarm is refused: arming lives on the rule card', /rule card/.test(await m.locator('#rlYamlCheck').innerText()));
  await m.locator('[data-rule-save]').click(); await page.waitForTimeout(800);
  check('…and Save sends nothing', (await rawOf()).mode === 'armed' && await m.isVisible());
  await m.locator('#rlYaml').fill(y.replace(/^id: .*$/m, 'id: other-name'));
  await m.locator('[data-rl-yaml-check]').click(); await page.waitForTimeout(800);
  check('a rename is refused', /id cannot change/.test(await m.locator('#rlYamlCheck').innerText()));
  await m.locator('#rlYaml').fill(y.replace(/^kind: condition$/m, 'kind: schedule\nschedule:\n- {days: all, at: 22:00, value: 0}')
                                   .replace(/^when: .*$/m, ''));
  await m.locator('[data-rl-yaml-check]').click(); await page.waitForTimeout(1200);
  check('Check is the save itself: an armed rule\'s kind cannot change', /armed/.test(await m.locator('#rlYamlCheck').innerText()),
        (await m.locator('#rlYamlCheck').innerText()).slice(0, 200));
  await m.locator('#rlYaml').fill(y + '\nthen: [\n');
  await m.locator('[data-rl-yaml-check]').click(); await page.waitForTimeout(800);
  check('a syntax error names its line', /line \d+/.test(await m.locator('#rlYamlCheck').innerText()));
  await m.locator('#rlViewForm').click(); await page.waitForTimeout(600);
  check('…and the form is not shown over a YAML that does not parse', await m.locator('#rlYamlPane').isVisible() && await m.locator('#rlFormPane').isHidden());

  // ── YAML → Form keeps what the form does not show, the form saves it ──
  await m.locator('#rlYaml').fill(y.replace(/description: .*/, 'description: changed in YAML'));
  await m.locator('#rlViewForm').click(); await page.waitForTimeout(800);
  check('YAML → Form: the form shows the YAML\'s rule', await m.locator('#rlFormPane').isVisible() && await m.locator('#rlThen').inputValue() === 'value=25');
  await m.locator('#rlLabel').fill('YAML editor e2e (renamed in the form)');
  dlg.answers.push(true);
  await m.locator('[data-rule-save]').click(); await page.waitForTimeout(1500);
  raw = await rawOf();
  check('the form saved the YAML\'s unshown key with its own change',
        raw.description === 'changed in YAML' && raw.label === 'YAML editor e2e (renamed in the form)' && raw.mode === 'armed', JSON.stringify(raw).slice(0, 300));

  // ── a description-only change is stored (the runtime does not read it) ──
  await openEditor();
  await m.locator('#rlViewYaml').click(); await page.waitForTimeout(600);
  y = await m.locator('#rlYaml').inputValue();
  await m.locator('#rlYaml').fill(y.replace(/description: .*/, 'description: only this'));
  await m.locator('[data-rl-yaml-check]').click(); await page.waitForTimeout(1200);
  check('Check of a description-only change: Save will change the rule', /Save will change the rule/.test(await m.locator('#rlYamlCheck').innerText()));
  dlg.answers.push(true);
  await m.locator('[data-rule-save]').click(); await page.waitForTimeout(1500);
  check('a description-only change is stored', (await rawOf()).description === 'only this');

  // ── what a YAML holds is text in the form, never markup; a form that would drop a key is not shown ──
  await openEditor();                                                   // opens on YAML (the view used last)
  y = await m.locator('#rlYaml').inputValue();
  await m.locator('#rlYaml').fill(y + `priority: '"><img id="e2exss" src="x" onerror="window.__e2eXss=1">'\n`);
  await m.locator('#rlViewForm').click(); await page.waitForTimeout(800);
  check('a value from YAML is never markup in the form', await page.evaluate(() => !document.getElementById('e2exss') && !window.__e2eXss));
  check('…and a form that cannot show it is refused', await m.locator('#rlYamlPane').isVisible());
  await m.locator('#rlYaml').fill(y + 'signal_unit: W\n');
  await m.locator('#rlViewForm').click(); await page.waitForTimeout(800);
  check('a key the form would drop keeps the YAML view, and says which', await m.locator('#rlYamlPane').isVisible()
        && /signal_unit/.test(await m.locator('#rlYamlCheck').innerText()), await m.locator('#rlYamlCheck').innerText());
  await m.locator('#rlYaml').fill(y);
  await m.locator('#rlViewYaml').click().catch(() => {});
  await m.locator('.modal-close').click(); await page.waitForTimeout(400);

  // ── the last view is remembered ──
  await openEditor();
  check('the editor reopens on the view used last (YAML)', await m.locator('#rlYamlPane').isVisible());
  await m.locator('#rlViewForm').click(); await page.waitForTimeout(400);
  await m.locator('.modal-close').click(); await page.waitForTimeout(300);

  // ── Romanian ──
  await page.evaluate(() => { try { localStorage.setItem('mbg-lang', 'ro'); } catch (e) {} });
  await page.reload(); await page.waitForLoadState('networkidle');
  await openPage(page, 'rules'); await page.waitForTimeout(1000);
  await openEditor();
  const rot = await m.innerText();
  check('in Romanian: the views and the sections', /Formular/.test(rot) && /YAML \(avansat\)/.test(rot) && /Ce decide/i.test(rot) && !/rules\.(sec|view|yaml)/.test(rot));
  await m.locator('.modal-close').click(); await page.waitForTimeout(300);
  await page.evaluate(() => { try { localStorage.setItem('mbg-lang', 'en'); localStorage.removeItem('mbg.rules.view'); } catch (e) {} });

  await api.post(`${BASE}/api/rules/${RULE}/mode`, { data: { mode: 'shadow' } });
  const del = await api.delete(`${BASE}/api/rules/${RULE}`);
  check('cleaned up', del.ok());
  check('no page errors', errs.length === 0, errs.slice(0, 2).join(' | '));
} catch (e) { check('script ran to the end', false, String(e).slice(0, 300)); }
finally { await browser.close(); const f = results.filter(r => !r.ok).length; console.log(`\n${results.length - f}/${results.length} passed`); process.exit(f ? 1 : 0); }
