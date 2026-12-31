// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
//
// The rules are a list; what is done to one is on its page, #/rules/<id>[/<tab>]
// (ADR-0088). Both carry [data-rule="<id>"]; only one of them is on screen.
//
//   const list = await openRulesList(page);            // the list, every group unfolded
//   const r = await openRule(page, 'ov-inv1');           // its page, tab Now
//   const r = await openRule(page, 'ov-inv1', 'logic');  // history | logic | versions
//   await ruleText(page, 'ov-inv1', 'now', 'logic');     // the words of those tabs
//   await ruleAction(page, 'ov-inv1', 'deleteRule');     // a button of its page, or an item of its menu
//   await ruleOverride(page, 'week-pump', 'force');    // Force…; 'clamp' → Clamp…, 'pause' → Pause…
//
// A menu item inside a closed menu is not clickable (E2E-NAV-2): these open it
// the way a user does, so the next reorganisation changes this file only.

export async function openRule(page, ruleId, tab = '') {
  await page.evaluate(([id, tb]) => window.app.openRulePage(id, tb), [ruleId, tab]);
  const box = page.locator(`#rulePage [data-rule="${ruleId}"]`);
  await box.waitFor();
  await page.evaluate(() => window.app._loadRules());
  return box;
}

export async function openRulesList(page) {
  await page.evaluate(async () => {
    window.app.showAutomations('rules');
    await window.app._loadRules();
    window.app._rulesOpen = new Set((window.app._rules || []).map(r => window.app._ruleTargetText(r)));
    window.app._drawRules();
  });
  return page.locator('#rulesContent');
}

export async function ruleText(page, ruleId, ...tabs) {
  const out = [];
  for (const tab of tabs.length ? tabs : ['now']) out.push(await (await openRule(page, ruleId, tab)).innerText());
  return out.join('\n');
}

// Opens the rule's page when it is not the one on screen, then clicks.
export async function ruleAction(page, ruleId, action) {
  const box = page.locator(`#rulePage [data-rule="${ruleId}"]`);
  if (!(await box.isVisible())) await openRule(page, ruleId);
  const button = box.locator(`.header-actions > [data-action="${action}"]`);
  if (await button.count()) return button.click();
  const item = box.locator(`#rpMenu [data-action="${action}"]`);
  if (!(await item.count())) throw new Error(`ruleAction: no "${action}" on the page of rule "${ruleId}"`);
  if (!(await item.isVisible())) await box.locator('[aria-controls="rpMenu"]').click();
  return item.click();
}

const ACTIONS = { clamp: 'openRuleClamp', pause: 'openRuleOverride', force: 'openRuleForce' };

export async function ruleOverride(page, ruleId, what) {
  if (!ACTIONS[what]) throw new Error(`ruleOverride: unknown override "${what}"`);
  return ruleAction(page, ruleId, ACTIONS[what]);
}
