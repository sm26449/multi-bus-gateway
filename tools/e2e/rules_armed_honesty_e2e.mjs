// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
/* UX-02: an "Armed" badge is a configured mode, not proof that protection is
 * operating. app._rulePill (the list's rows and the rule's page) must never show a
 * reassuring green "Armed" when an armed device-reading rule cannot act: "Armed, no
 * input" (amber) when its signal is null, "cannot run" when it is broken, "inputs
 * unknown" when its device is absent, each among "To check" (ui/js/app-rules.js). A
 * rule with a live signal keeps a green "Armed".
 *
 *   tools/e2e/fixture_up.sh drive 18098
 *   MBG_URL=http://127.0.0.1:18098 CHROMIUM_PATH=<chrome> node rules_armed_honesty_e2e.mjs
 */
import { chromium } from 'playwright';
const BASE = process.env.MBG_URL || 'http://127.0.0.1:18098';
const results = [];
const check = (name, cond, extra = '') => { results.push({ name, ok: !!cond }); console.log(`${cond ? 'PASS' : 'FAIL'} ${name}${extra ? ' — ' + JSON.stringify(extra) : ''}`); };
const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});

try {
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 950 } });
  const page = await ctx.newPage();
  page.setDefaultTimeout(20000);
  await page.goto(BASE + '/'); await page.waitForLoadState('networkidle');
  const later = page.locator('button:has-text("Later")'); if (await later.count()) await later.first().click().catch(() => {});

  const pill = r => page.evaluate(rule => {
    const one = html => { const e = Object.assign(document.createElement('div'), { innerHTML: html }).querySelector('.sink-pill');
      return e && { cls: e.className, text: e.textContent.trim(), tip: e.title }; };
    const p = one(app._rulePill(rule)), row = one(app._ruleRowHtml(rule));
    return { ...p, sameInRow: JSON.stringify(p) === JSON.stringify(row), check: app._ruleIn(rule, 'check') };
  }, r);
  const base = { id: 'ov-inv1', label: 'Over-voltage u1', kind: 'steps', enabled: true,
                 target: { device: 'pv-u1', command: 'power_limit' },
                 signal: 'max(pv-u1.voltage_l1_n)', signal_unit: 'V', inputs: [], reads: ['pv-u1'],
                 steps: [{ label: 'trim', at: 253, value: 80 }], release_below: 250, normal: { value: 100 } };

  // armed + a live signal → green "Armed"
  let p = await pill({ ...base, mode: 'armed', live: { signal: 246.2, state: 'normal', units: {} } });
  check('armed with a live signal shows green "Armed"', /\bok\b/.test(p.cls) && /^Armed$/.test(p.text) && p.sameInRow && !p.check, p);

  // armed + signal null → amber "Armed, no input", with why
  p = await pill({ ...base, mode: 'armed', live: { signal: null, state: 'normal', units: {} } });
  check('armed with no signal shows amber "Armed, no input"',
        /warn/.test(p.cls) && !/\bok\b/.test(p.cls) && /^Armed, no input$/.test(p.text) && /no current input value.*: \S/.test(p.tip) && p.sameInRow && p.check, p);

  // armed + cannot run (lv.error) → red "cannot run", with the error
  p = await pill({ ...base, mode: 'armed', live: { signal: null, error: 'bad expression', units: {} } });
  check('armed that cannot run shows red "cannot run"',
        /bad/.test(p.cls) && !/\bok\b/.test(p.cls) && /cannot run/.test(p.text) && /bad expression/.test(p.tip) && p.sameInRow && p.check, p);

  // armed + the input device is absent (no_device) → red "Armed, inputs unknown"
  p = await pill({ ...base, mode: 'armed', inputs: [{ problem: 'no_device', ref: 'pv-u1' }],
                   live: { signal: null, units: {} } });
  check('armed reading an absent device shows red "Armed, inputs unknown"',
        /bad/.test(p.cls) && !/\bok\b/.test(p.cls) && /inputs unknown/.test(p.text) && /pv-u1/.test(p.tip) && p.sameInRow && p.check, p);

  // shadow → "Shadow" (unchanged)
  p = await pill({ ...base, mode: 'shadow', live: { signal: null, units: {} } });
  check('a shadow rule still shows "Shadow"', /^Shadow$/.test(p.text) && p.sameInRow, p);

  await ctx.close();
} catch (e) { check('script ran to the end', false, String(e).slice(0, 300)); }
finally {
  await browser.close();
  const n = results.filter(r => !r.ok).length; console.log(`\n${results.length - n}/${results.length} passed`); process.exit(n ? 1 : 0);
}
