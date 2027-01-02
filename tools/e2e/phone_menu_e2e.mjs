// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
/* The menu on a phone: one row above, and a sheet with what is opened most often first, the other pages under the
 * title of their group, then the language, the theme and the sign-out. What is seen, read and tabbed through is one order.
 *   tools/e2e/fixture_up.sh plant 18095 --writes
 *   MBG_URL=http://127.0.0.1:18095 node tools/e2e/phone_menu_e2e.mjs
 * SHOT=<prefix> also saves pictures.
 */
import { chromium } from 'playwright';

const BASE = process.env.MBG_URL || 'http://localhost:8080';
let bad = 0;
const check = (name, ok, extra = '') => { if (!ok) bad++; console.log(`${ok ? 'PASS' : 'FAIL'} ${name}${ok || !extra ? '' : ' — ' + extra}`); };
const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});
const errors = [];
const ORDER = 'dashboard,actions,alarms,rules,status,energy,history,devices,vmeters,vbms,drm,points,check,templates,diagnostics,config,help';

async function open({ w, h = 800, lang = 'en', theme = 'dark', reducedMotion = 'no-preference', at = '#/dashboard', login = false }) {
  const ctx = await browser.newContext({ viewport: { width: w, height: h }, reducedMotion, hasTouch: w <= 768, bypassCSP: true });
  await ctx.addInitScript(([l, t]) => { if (!localStorage.getItem('mbg-lang')) { localStorage.setItem('mbg-lang', l); localStorage.setItem('mbg-theme', t); } }, [lang, theme]);
  const page = await ctx.newPage();
  page.setDefaultTimeout(15000);
  page.on('pageerror', e => errors.push(e.message));
  await page.goto(BASE + '/' + at);
  await page.waitForFunction(() => document.documentElement.dataset.uiWired === 'true');
  if (login) await page.evaluate(() => document.getElementById('logoutBtn').classList.add('visible'));      // as with an account
  return page;
}
const pages = page => page.$$eval('#mainNav .nav-tab[href]', l => l.filter(a => a.offsetParent).map(a => a.dataset.page).join());
const isOpen = page => page.evaluate(() => document.getElementById('navDisclosure').getAttribute('aria-expanded') === 'true' && getComputedStyle(document.getElementById('mainNav')).display !== 'none');
const focused = page => page.evaluate(() => document.activeElement?.dataset?.page || document.activeElement?.id || document.activeElement?.tagName);

try {
  for (const o of [{ w: 320, h: 568 }, { w: 390, h: 844, lang: 'ro', theme: 'light' }, { w: 390, h: 500, reducedMotion: 'reduce' }, { w: 600, h: 900, lang: 'ro', reducedMotion: 'reduce' }, { w: 768, h: 900, theme: 'light' }]) {
    const page = await open({ ...o, login: true }), n = `${o.w}x${o.h} ${o.lang || 'en'}${o.reducedMotion ? ' no motion' : ''}`;
    const bar = await page.evaluate(() => ({ h: document.querySelector('.titlebar').offsetHeight, seen: [...document.querySelectorAll('.titlebar :is(.logo, .lang-select, .theme-toggle, .logout-btn, .nav-disclosure, .status-sign)')].filter(e => e.offsetParent).map(e => e.id).join(),
      wide: document.querySelector('.titlebar').scrollWidth - innerWidth }));
    check(`${n}: one row with the menu and the sign`, bar.h === 56 && bar.seen === 'navDisclosure,statusAll' && bar.wide <= 0, JSON.stringify(bar));
    await page.click('#navDisclosure');                 // while the page is still starting: it stays open
    await page.waitForFunction(() => document.querySelector('#mainNav .nav-tab[data-page="dashboard"]').getAttribute('aria-current') === 'page');
    check(`${n}: it opens`, await isOpen(page));
    check(`${n}: the order on the screen`, await pages(page) === ORDER, await pages(page));
    const g = await page.evaluate(() => {
      const nav = document.getElementById('mainNav'), els = [...nav.querySelectorAll('.nav-tab[href], .nav-title, .lang-select, .theme-toggle, .logout-btn')].filter(e => e.offsetParent);
      const r = nav.getBoundingClientRect(), st = document.querySelector('.statusbar').getBoundingClientRect();
      const top = els.map(e => e.getBoundingClientRect().top), low = els.filter(e => !e.matches('.nav-title') && e.getBoundingClientRect().height < (e.matches('.nav-tab') ? 48 : 44)).map(e => e.id || e.dataset.page);
      nav.scrollTop = nav.scrollHeight;
      const last = document.getElementById('logoutBtn').getBoundingClientRect(), hit = document.elementFromPoint(last.x + 20, last.y + last.height / 2);
      const bar = document.elementFromPoint(st.x + 20, st.y + st.height / 2), gap = last.top - document.getElementById('themeToggle').getBoundingClientRect().bottom;
      nav.scrollTop = 0;
      return { sorted: top.every((t, i) => !i || t > top[i - 1]), low, sheet: [r.left, r.top, Math.round(r.right), Math.round(r.bottom - st.top)].join(), last: !!hit?.closest('#logoutBtn') && last.bottom <= st.top, bar: !!bar?.closest('.statusbar'), gap,
        wide: nav.scrollWidth - nav.clientWidth, titles: [...nav.querySelectorAll('.nav-title')].filter(e => e.offsetParent).length };
    });
    check(`${n}: what is read in turn is drawn in turn`, g.sorted);
    check(`${n}: big enough for a finger`, !g.low.length, g.low.join());
    check(`${n}: the sheet fills the screen down to the status line`, g.sheet === `0,56,${o.w},0`, g.sheet);
    check(`${n}: the last entry can be reached, the connection is still seen`, g.last && g.bar, JSON.stringify(g));
    check(`${n}: the sign-out stands apart from the theme`, g.gap >= 30, String(g.gap));
    check(`${n}: nothing sideways, three titles`, g.wide <= 0 && g.titles === 3, JSON.stringify(g));
    if (process.env.SHOT) { await page.screenshot({ path: `${process.env.SHOT}-${o.w}x${o.h}.png` }); await page.evaluate(() => { const m = document.getElementById('mainNav'); m.scrollTop = m.scrollHeight; }); await page.screenshot({ path: `${process.env.SHOT}-${o.w}x${o.h}-end.png` }); }
    await page.click('#navDisclosure');
    check(`${n}: a second tap closes it, the focus is on its button`, !await isOpen(page) && await focused(page) === 'navDisclosure', await focused(page));
    await page.context().close();
  }

  // what a screen reader is told
  let page = await open({ w: 390, h: 844, at: '#/check' });
  await page.waitForFunction(() => document.querySelector('.nav-tab[data-page="check"]').getAttribute('aria-current') === 'page');
  await page.click('#navDisclosure');
  const tree = await page.evaluate(() => {
    const nav = document.getElementById('mainNav'), here = [...nav.querySelectorAll('[aria-current="page"]')].filter(e => e.offsetParent);
    return { twice: [...document.querySelectorAll('a.nav-tab[data-page]')].map(a => a.dataset.page).filter((p, i, l) => l.indexOf(p) !== i), roles: [...nav.querySelectorAll('[role="menu"], [role="menuitem"]')].length,
      groups: [...nav.querySelectorAll('.nav-submenu')].map(m => m.getAttribute('role') + ':' + document.getElementById(m.getAttribute('aria-labelledby')).textContent).join(), here: here.map(e => e.dataset.page).join(),
      inView: here[0] && here[0].getBoundingClientRect().bottom <= nav.getBoundingClientRect().bottom && here[0].getBoundingClientRect().top >= nav.getBoundingClientRect().top };
  });
  check('each page once', !tree.twice.length, tree.twice.join());
  check('links in groups with titles, not a menu of menus', tree.roles === 0 && tree.groups === 'group:Analysis,group:Assets,group:System', JSON.stringify(tree));
  check('this page is marked, in view and has the focus', tree.here === 'check' && tree.inView && await focused(page) === 'check', JSON.stringify(tree));
  const walked = [];
  await page.focus('#mainNav .nav-tab[data-page="dashboard"]');
  for (let i = 0; i < 19; i++) { walked.push(await focused(page)); await page.keyboard.press('Tab'); }
  check('Tab goes through it as it is drawn', walked.join() === ORDER + ',langSelect,themeToggle', walked.join());
  check('past the end it closes: no focus under the sheet', !await isOpen(page));
  await page.click('#navDisclosure');
  await page.focus('#mainNav .nav-tab[data-page="dashboard"]');
  const back = [];
  for (let i = 0; i < 6 && await isOpen(page); i++) { await page.keyboard.press('Shift+Tab'); back.push(await focused(page)); }
  check('before its start it closes too: no focus under the sheet', !await isOpen(page) && back[0] === 'navDisclosure' && back.length === 2, back.join());
  await page.click('#navDisclosure');
  await page.keyboard.press('Escape');
  check('Escape closes it, the focus is on its button', !await isOpen(page) && await focused(page) === 'navDisclosure');

  // the language and the theme
  await page.click('#navDisclosure');
  const was = await page.evaluate(() => document.documentElement.dataset.theme);
  await page.click('#themeToggle');
  const th = await page.evaluate(() => [document.documentElement.dataset.theme, document.getElementById('themeWord').textContent, document.getElementById('themeToggle').getAttribute('aria-label')]);
  check('the theme changes, in words, with the menu open', th[0] !== was && th[1] === 'Theme: light' && th[2] === th[1] && await isOpen(page), th.join());
  await page.selectOption('#langSelect', 'ro');
  await page.waitForFunction(() => document.documentElement.lang === 'ro' && document.querySelector('#navAssetsTitle').textContent === 'Active');
  check('the language changes', /Verificarea/.test(await page.textContent('#navCurrentLabel')) && await page.evaluate(() => document.getElementById('themeToggle').getAttribute('aria-label')) === 'Temă: deschisă');
  await page.waitForTimeout(400);
  if (await isOpen(page)) await page.keyboard.press('Escape');
  await page.click('#navDisclosure');
  await page.click('#mainNav .nav-tab[data-page="alarms"]');
  await page.waitForFunction(() => location.hash === '#/alarms');
  check('a pick closes it and names the page', !await isOpen(page) && /Alarme/.test(await page.textContent('#navCurrentLabel')));

  // wider: everything back in its place
  await page.click('#navDisclosure');
  await page.setViewportSize({ width: 800, height: 900 });
  await page.waitForFunction(() => document.querySelector('#navDataMenu .nav-tab[data-page="alarms"]'));
  const mid = await page.evaluate(() => ({ seen: ['langSelect', 'themeToggle'].every(i => document.getElementById(i).offsetParent && document.getElementById(i).closest('.titlebar-right')), data: [...document.querySelectorAll('#navDataMenu .nav-tab')].map(a => a.dataset.page + ':' + a.getAttribute('role')).join(),
    top: [...document.querySelectorAll('#mainNav > .nav-tab')].map(a => a.dataset.page).join(), lit: document.getElementById('navData').classList.contains('active'), word: document.getElementById('themeWord').offsetParent, label: document.getElementById('themeToggle').getAttribute('aria-label') }));
  check('just above the phone: as before', mid.seen && mid.data === 'energy:menuitem,history:menuitem,alarms:menuitem' && mid.top === 'dashboard,actions,rules,status,help' && mid.lit && !mid.word && mid.label === 'Schimbă tema' && !await isOpen(page), JSON.stringify(mid));
  await page.click('#navDisclosure');
  check('and its folded list keeps its order', await pages(page) === 'dashboard,actions,energy,history,alarms,devices,vmeters,vbms,drm,points,check,templates,rules,diagnostics,config,status,help', await pages(page));
  await page.keyboard.press('Escape');
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.click('#navData');
  check('a menu of the wide bar still opens', await page.locator('#navDataMenu .nav-tab[data-page="alarms"]').isVisible() && !await page.locator('#navDataTitle').isVisible());
  await page.keyboard.press('Escape');
  await page.setViewportSize({ width: 390, height: 844 });
  await page.waitForFunction(() => document.querySelector('#mainNav > .nav-tab[data-page="alarms"]'));
  await page.click('#navDisclosure');
  check('and narrow again', await pages(page) === ORDER, await pages(page));
  const kept = await page.evaluate(() => [...document.querySelectorAll('#navDataMenu .nav-tab')].map(a => a.getBoundingClientRect()).every(r => r.left >= 0 && r.top > document.getElementById('navDataTitle').getBoundingClientRect().top && r.right <= innerWidth));
  check('a menu opened on the wide bar is in the sheet too, under its title', kept);
  check('no error in the page', !errors.length, errors.join(' | '));
} catch (e) { bad++; console.log('FAIL', e.message); }
await browser.close();
process.exit(bad ? 1 : 0);
