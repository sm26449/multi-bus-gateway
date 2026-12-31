// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
//
// The main navigation (nav UX-13): one row — Dashboard, Actions,
// Automations (the rules) and Status are top-level links; the other pages sit in task
// submenus built with the shared menu component (Analysis ▾, Assets ▾, System ▾); on a phone the whole
// row hides behind the "Navigation" disclosure. A page link inside a closed
// submenu is not clickable, so a script that clicks `[data-page="templates"]`
// directly times out (E2E-NAV-1). Open a page the way a user does — through
// this helper — so the next reorganisation changes this file only.
//
//   await openPage(page, 'templates');  // Assets ▾ → Templates
//   await openPage(page, 'rules');      // Automations, a top-level link: one click

// The app wires its menus and data-action buttons only after it has loaded the
// languages and checked the login (two requests after `load`). Under the load
// of a full run a click before that lands on a dead button: the submenu never
// opens and the link stays hidden (E2E-FLAKE-3). Wait for the app's marker.
// 60 s: a fixture that has just started may spend 30 s connecting to devices
// that are not there, and the page boots slowly meanwhile (bridges_p3_e2e).
export async function appReady(page, timeout = 60000) {
  try {
    await page.waitForFunction(() => document.documentElement.dataset.uiWired === 'true', null, { timeout });
  } catch (e) {
    const st = await page.evaluate(() => ({ app: !!window.app, ready: document.readyState, hash: location.hash }))
      .catch(() => ({}));
    throw new Error(`the app never wired its menus within ${timeout / 1000} s ${JSON.stringify(st)}`);
  }
}

// Click a submenu trigger until its menu is open: one dead click (a re-render,
// a slow frame) must not cost the whole script.
async function openSubmenu(page, menuId) {
  const trigger = page.locator(`#mainNav [aria-controls="${menuId}"]`);
  for (let i = 0; i < 3; i++) {
    if ((await trigger.getAttribute('aria-expanded')) !== 'true') await trigger.click();
    try {
      await page.waitForFunction(id => !document.getElementById(id)?.hidden, menuId, { timeout: 3000 });
      return;
    } catch { /* try once more */ }
  }
}

export async function openPage(page, name) {
  await appReady(page);
  const link = page.locator(`#mainNav [data-page="${name}"]`).first();
  if (!(await link.isVisible())) {
    const disclosure = page.locator('#navDisclosure');
    if (await disclosure.isVisible() && (await disclosure.getAttribute('aria-expanded')) !== 'true') {
      await disclosure.click();
    }
  }
  if (!(await link.isVisible())) {
    // its submenu: the trigger that controls the menu holding the link
    const menuId = await link.evaluate(a => a.closest('[role="menu"]')?.id || '');
    if (menuId) await openSubmenu(page, menuId);
  }
  await link.click();
  await page.waitForFunction(n => (location.hash || '').replace(/^#\/?/, '').split('/')[0] === n
    || document.querySelector(`#mainNav [data-page="${n}"]`)?.getAttribute('aria-current') === 'page',
  name, { timeout: 5000 });
}

// Open a page AND draw its data again. Clicking the link of the page already
// shown does nothing (app-router: the same hash is no move), so a script that
// "goes to Devices" while on Devices reads what was drawn earlier — a bridge's
// "0 frames", "checking…", a bus not measured yet (E2E-NAV-2). On the page
// already, reload it, as a user would to see it fresh.
export async function freshPage(page, name) {
  const here = await page.evaluate(n => (location.hash || '').replace(/^#\/?/, '').split(/[/?]/)[0] === n, name);
  if (here) {
    // a dialog closed just now gives its history entry back first, which would call the reload off
    await page.waitForFunction(() => !window.app?._dlgT && !window.app?._dlgGoing && (history.state?.dlg || 0) <= document.querySelectorAll('.modal.active').length);
    await page.reload();
    await page.waitForLoadState('networkidle');
  }
  await openPage(page, name);
}
