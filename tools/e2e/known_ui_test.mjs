// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
//
// What a page must not leave to a guess, with no browser (the page's own scripts in a sandbox):
//   a command form chooses nothing by itself, says its values in words and what the device holds
//   now; a value that is not the present one is drawn as such, with its age, everywhere; the
//   names a template gives come in the page's language.
//
//   node tools/e2e/known_ui_test.mjs
import { readFileSync } from 'fs';
import vm from 'vm';
import { bundledLabels, tableText, TABLE } from './template_labels.mjs';
import { bare, build, fold, sentences, shown, spoken, templates, termsFile, termsText } from './label_terms.mjs';

const UI = new URL('../../ui/', import.meta.url);
const read = p => readFileSync(new URL(p, UI), 'utf8');
const TERMS = JSON.parse(readFileSync(termsFile('ro'), 'utf8')), HAND = JSON.parse(readFileSync(new URL('./labels/ro.json', import.meta.url), 'utf8'));
const DICT = { en: JSON.parse(read('languages/en.json')), ro: JSON.parse(read('languages/ro.json')) };
const strip = { innerHTML: '', style: {}, classList: { toggle() {}, add() {}, remove() {} } };
const ctx = {
  console, Intl, localStorage: { getItem: () => null, setItem() {} },
  document: { getElementById: () => null, body: { classList: { contains: () => false } }, documentElement: { setAttribute() {} } },
  getComputedStyle: () => ({ getPropertyValue: () => '' }),
};
ctx.window = ctx;
vm.createContext(ctx);
for (const f of ['device-state', 'template-labels', 'connform-model', 'device-view-model', 'status-model', 'app-core', 'app-dashboard', 'app-devices', 'app-fleet', 'app-dialogs', 'app-history', 'app-status', 'app-bridges', 'app-endpoints', 'app-registers', 'app-rules', 'app-settings', 'app-monitor', 'app-alarms', 'app-points', 'adddev-model', 'app-add-device'])
  vm.runInContext(read(`js/${f}.js`), ctx, { filename: f });
vm.runInContext('this.JM = JanitzaMonitor', ctx);
const app = lang => Object.assign(Object.create(ctx.JM.prototype), { _t: { ...DICT.en, ...DICT[lang], ...(lang === 'ro' ? { _terms: TERMS } : {}) }, _tEn: DICT.en, _lang: lang });

let failed = 0, n = 0;
const check = (name, got, want = true) => {
  const ok = JSON.stringify(got) === JSON.stringify(want);
  n++; if (!ok) failed++;
  console.log(`${ok ? 'PASS' : 'FAIL'} ${name}${ok ? '' : ' — ' + JSON.stringify(got)}`);
};
const guard = (name, fn) => { try { fn(); } catch (e) { check(`${name}: ${e}`, false); } };
const text = h => h.replace(/<[^>]*>/g, '').replace(/\s+/g, ' ').trim();

// a menu entry quoted at the end of a sentence: its own ellipsis and the full stop read as four dots
for (const l of ['en', 'ro']) check(`${l}: no text has an ellipsis and a full stop together`, Object.keys(DICT[l]).filter(k => String(DICT[l][k]).includes('….')), []);

const els = {};
ctx.document.getElementById = id => els[id] || null;

guard('commands', () => {
  const a = app('ro');
  const cmds = [
    { name: 'power', label: 'Heat pump on / off', params: { value: { label: 'Heat pump on / off', required: true, allowed: [0, 1] } }, writes: [{ register: 'pw', value: '${value}' }], verify: [{ read: 'pw', expect: '${value}' }] },
    { name: 'mode', label: 'Operation mode', params: { value: { label: 'Mode (0 Auto, 1 Cool, 4 Heat)', required: true, allowed: [0, 1, 4] } }, writes: [], verify: [] },
    { name: 'limit', label: 'Limit', params: { value: { label: 'Limit', required: true, min: 0, max: 100, default: 0, unit: '%' }, revert_s: { label: 'Revert', default: 600 } }, writes: [], verify: [{ read: 'lim_en', expect: 1 }] }];
  a._cmdExplain(cmds, [{ name: 'pw', enum: { 0: 'Off', 1: 'On' } }]);
  const [on, mode, lim] = cmds.map(c => a._cmdFormHtml(c, 'x'));
  const chosen = h => (h.match(/<option value="([^"]*)" selected/) || [])[1];
  check('an on/off command and a mode start with nothing chosen', [chosen(on), chosen(mode)], ['', '']);
  check('its values are words, the number beside them', [/Oprit \(0\)/.test(on), /Pornit \(1\)/.test(on), /Automat \(0\)/.test(mode), /Încălzire \(4\)/.test(mode)], [true, true, true, true]);
  check('the label no longer lists them', (mode.match(/<label[^>]*>([^<]*)/) || [])[1], 'Mod *');
  check('a required number is not filled in with its default; an optional one is', [/id="x_value"[^>]*value=""/.test(lim), /id="x_revert_s"[^>]*value="600"/.test(lim)], [true, true]);
  els.x_value = { value: '' };
  check('Run waits for the value', [a._cmdReady(cmds[0], 'x'), (els.x_value.value = '0', a._cmdReady(cmds[0], 'x'))], [false, true]);
  a._cmdUnchoose(cmds[0], 'x');
  check('what was run is not left chosen', els.x_value.value, '');
  check('the confirmation says it in words', a._cmdSaid(cmds[0], { value: 0 }), 'Pompă de căldură pornită / oprită = Oprit (0)');
  const at = { dataset: { cmdNow: 'pw' }, innerHTML: '' }, box = { querySelectorAll: () => [at] };
  a._cmdNowPaint(box, [{ vals: { pw: { value: 'On', unit: '' } }, held: null }]);
  const now = text(at.innerHTML);
  a._cmdNowPaint(box, [{ vals: { pw: { value: 'On', unit: '' } }, held: { state: 'down', text: 'ultima valoare acum 5 min' } }]);
  const old = text(at.innerHTML);
  a._cmdNowPaint(box, [{ vals: {}, held: null }]);
  check('the present state is said, an old one with its age, none as not read', [now, old, text(at.innerHTML)],
    ['Stare actuală: Pornit', 'Stare actuală: Pornit ultima valoare acum 5 min', 'Stare actuală: necitită']);
  check('where nothing says what the numbers mean, off / on', app('en')._cmdExplain([{ name: 'r', params: { v: { required: true, allowed: [0, 1] } } }], [])[0].params.v.words, { 0: 'Off', 1: 'On' });
});
guard('names', () => {
  const ro = app('ro'), en = app('en');
  check('the common names of a template come in the page\'s language, the phase or number kept',
    [['Voltage L1', 'voltage_l1_n'], ['L1 active power', 'power_active_l1'], ['Relay 2', 'relay_2'], ['State of charge', 'soc']].map(x => ro._labelWord(...x)),
    ['Tensiune L1', 'Putere activă L1', 'Releu 2', 'Nivel de încărcare (SOC)']);
  check('a label that somebody typed is shown as typed, also when the dictionary has the word', [ro._labelWord('Battery', 'temp_3'), ro._labelWord('Relay 2', 'pompa'), ro._labelWord('Relay 2'), ro._catName('mine', 'Battery'), ro._catName('battery', 'Battery')],
    ['Battery', 'Relay 2', 'Relay 2', 'Battery', 'Baterie']);
  check('nor is the name of a rule\'s state', /_valueWord/.test(read('js/app-rules.js')), false);
  check('a name nobody translated, and English, stay as given', [ro._labelWord('Pompa mea 3', 'x'), ro._labelWord('Janitza L1 L2', 'x'), en._labelWord('Pack Voltage', 'pack_voltage'), en._valueWord('OFF')], ['Pompa mea 3', 'Janitza L1 L2', 'Pack Voltage', 'OFF']);
  check('a word a device says is translated, a text is not', [ro._valueWord('Heat'), ro._valueWord('SN-123')], ['Încălzire', 'SN-123']);
});
guard('labels', () => {
  const ro = app('ro'), all = bundledLabels();
  // every label of every built-in template, whether or not the table holds it: what a
  // translation may never change is the sign, the number, the phase, the unit, the direction
  const minus = s => s.replace(/[−–—]/g, '-');
  const signs = s => (minus(s).match(/(?<=^|[\s(])[+-](?=[\s\p{L}\d])/gu) || []).join('');
  const nums = s => (s.match(/\d+(?:[.,]\d+)?/g) || []).sort().join(' ');
  const phases = s => (minus(s).match(/\bL[123](?:-?N|-L[123])?\b/g) || []).join(' ');
  const units = s => (s.match(/%|°C|\b(?:[kM]?Wh|[kM]?W|k?VA(?:rh?|h)?|k?varh?|Hz|m?V|m?A|Ah|rpm|ms|min|s)\b(?![.)]\w)/g) || []).filter(u => !/^(min|s)$/.test(u)).sort().join(' ');
  const has = (en, roRe) => [en, roRe];
  const WORDS = [has(/\bimport/i, /import/i), has(/\bexport/i, /export/i), has(/\bdischarg(?!e temperature)/i, /descărc/i), has(/\bcharg(?!er)/i, /(^|[^s])înc[ăa]rc(?!ăt)/i),
    has(/\bmin(imum)?\b|\blow/i, /minim|joas|slab|reci/i), has(/\bmax(imum)?\b|\bhigh/i, /maxim|înalt|cald|încărcate/i),
    has(/\bL-N\b|phase-to-neutral/i, /de fază/i), has(/\bL-L\b|line-to-line/i, /de linie/i), has(/\breactive\b/i, /reactiv/i), has(/\bapparent\b/i, /aparent/i)];
  const wrong = [];
  let said = 0;
  ctx.TEMPLATE_LABELS = all;
  for (const [l, names] of Object.entries(all)) {
    const w = ro._labelWord(l, names[0]);
    if (w === l) continue;
    said++;
    if ([signs, nums, phases, units].some(f => f(l) !== f(w)) || WORDS.some(([e, r]) => e.test(minus(l)) && !r.test(w))) wrong.push([l, w]);
  }
  vm.runInContext(read('js/template-labels.js'), ctx);
  check(`no translated label of a built-in template changes a sign, a number, a phase or a unit (${said} of ${Object.keys(all).length} are translated)`, wrong, []);
  check('the dictionary: its own two languages agree too', Object.keys(DICT.en).filter(k => k.startsWith('mw.') && [signs, nums, phases, units].some(f => f(DICT.en[k]) !== f(DICT.ro[k]))), []);
  check('the two signs of one name are two names', ['Power (+ charging)', 'Power (− charging)', 'Power (- charging)'].map(x => ro._termWord('mw.', x)), ['Putere (+ încărcare)', 'Putere (− încărcare)', 'Putere (− încărcare)']);
  check('another bracket, unit or sign than the dictionary\'s: the original', ['Power (+ export)', 'Power (kW)', 'Power %', '- Power', 'Power (+ charging, W)', 'Total power (+ charging)'].map(x => ro._termWord('mw.', x)), ['', '', '', '', '', '']);
  check('template-labels.js is current (node tools/e2e/template_labels.mjs --write)', tableText(l => ro._labelHas(l)) === readFileSync(TABLE, 'utf8'));
});
guard('what the templates say', () => {
  const ro = app('ro'), en = app('en'), all = shown();
  const minus = s => s.replace(/[−–—]/g, '-');
  const signs = s => (minus(s).match(/(?<=^|[\s(])[+-](?=[\s\p{L}\d])/gu) || []).join('');
  const nums = s => (s.match(/\d+/g) || []).join(' ');
  const phases = s => (minus(s).match(/\b(?:IL|UL|L)[1-4](?:-?N|-L[1-4])?\b/g) || []).join(' ');
  const WORDS = [[/\bimport/i, /import/i], [/\bexport(?!-)/i, /export/i], [/\bdischarg(?!e (?:gas|temperature|superheat|over|runs)|ed? so far)/i, /descărc|refular/i], [/\bcharg(?!er|ing point)/i, /înc[ăa]rc/i],
    [/\bmin(imum|\.)? (?!in)/i, /minim|min\b/i], [/\bmax(imum|\.)? /i, /maxim/i], [/\breactive\b|\breaktive\b/i, /reactiv/i], [/\bapparent\b/i, /aparent/i], [/\b(?:real|active) (?:power|energy)\b/i, /activ/i],
    [/\bvoltage\b/i, /tensi|volt/i], [/\bcurrent\b(?! (?:battery capacity|step|state|session|tariff|flicker))/i, /curen|momentan/i], [/\bnegative sequence\b/i, /inversă/], [/\bpositive sequence\b/i, /directă/], [/\bover difference\b/i, /supra/i], [/\bunder difference\b/i, /sub/i],
    [/\beven year\b/, /an par/], [/\buneven year\b/, /an impar/], [/\bfault(?! action)/i, /defect/i], [/\bwarning/i, /avertisment/i]];
  const wrong = [], typed = [], left = [];
  let said = 0;
  for (const [l, names] of all) for (const n of names) {
    const w = ro._labelWord(l, n);
    if (en._labelWord(l, n) !== l) wrong.push(['English changed', l]);
    if (w === l) { if (![l, fold(l)].some(x => Object.hasOwn(HAND.labels, x)) && !ro._labelHas(l) && !Object.values(ro._CATS_GIVEN).includes(l) && !/^_/.test(l)) left.push(l); continue; }
    said++;
    if (signs(l) !== signs(w) || nums(l) !== nums(w) || phases(l) !== phases(w) || WORDS.some(([e, r]) => e.test(l) && !r.test(w))) wrong.push([l, w]);
    if (ro._labelWord(l, 'my_' + n) !== l && !names.has('my_' + n)) typed.push(l);
  }
  check(`every name of a template keeps its signs, numbers, phases and meaning in Romanian (${said})`, wrong.slice(0, 40), []);
  check('the same words on a measurement that somebody named are left as typed', typed.slice(0, 5), []);
  check('and no name is left in English, but what the maker calls a register', left.slice(0, 20), []);
  check('only the letters of the language', [...new Set(JSON.stringify([HAND, TERMS]).match(/[^\x00-\x7FăâîșțĂÂÎȘȚ°φ·√×÷Δ→↔₂₄−–—…„”’²³µ§±]/gu) || [])], []);
  check('a name with its numbers', [['Backup current L2', 'backup_current_l2'], ['Max. value, crest factor, I L3', '_ILN_CF_MAX[2]'], ['Backup current L2', 'mine'], ['Backup current L2', 'backup_current_l3']].map(x => ro._labelWord(...x)),
    ['Curent backup L2', 'Valoare maximă, factor de creastă, curent L3', 'Backup current L2', 'Backup current L2']);
  check('a standard field says what it is', [ro._labelWord('L1–N RMS voltage', 'voltage_l1_n'), en._labelWord('L1–N RMS voltage', 'voltage_l1_n'), ro._labelWord('My COP', 'cop_mine')], ['Tensiune L1–N', 'L1–N RMS voltage', 'My COP']);
  check('bits that are set, each in words; one that nobody knows leaves the text as it came',
    [ro._valueWord('Grid overvoltage, Fan warning'), ro._valueWord('F12, Grid overvoltage'), ro._valueWord('Grid overvoltage, my pump'), ro._valueWord('a, b'), en._valueWord('Grid overvoltage, Fan warning')],
    ['Supratensiune în rețea, Avertisment: ventilator', 'F12, Supratensiune în rețea', 'Grid overvoltage, my pump', 'a, b', 'Grid overvoltage, Fan warning']);
  check('a sentence of a template is said, one that somebody wrote is not', [ro._saidText('Energy counters'), ro._saidText('My own note'), en._saidText('Energy counters'), ro._saidText(null)], ['Contoare de energie', 'My own note', 'Energy counters', '']);
  check('each translated sentence is found by its English', Object.entries(HAND.texts).filter(([a, b]) => ro._saidText(a) !== b).map(x => x[0]), []);
  const about = JSON.parse(readFileSync(new URL('./labels/about/ro.json', import.meta.url), 'utf8')), T = templates();
  check('the description of each template and of each rule example is said in Romanian, in English as written',
    [...T.map(t => t.description), ...T.flatMap(t => (t.rules || []).map(r => r.description))].filter(d => d && (ro._saidText(d) === d || en._saidText(d) !== d)).map(d => d.slice(0, 60)), []);
  const parts = new Set([...spoken().texts].flatMap(sentences));
  check('no sentence of a description is left over', Object.keys(about).filter(s => !parts.has(s)), []);
  check('the numbers of a description are the same', Object.entries(about).filter(([a, b]) => { const d = s => (s.match(/\d{2,}/g) || []).sort().join(); return d(a) !== d(b); }).map(x => x[0].slice(0, 80)), []);
  check('the name of a rule example', ro._labelWord('Stop charging at a SOC ceiling (MBG-controlled)', 'charge_soc_ceiling'), 'Oprește încărcarea la un SOC maxim (comandat de MBG)');
  check('the unit in an address, only the one the server added', [{ address: '192.0.2.1:502 · unit 3', unit: 3 }, { address: 'plant · unit 3' }].map(r => [ro._addrSaid(r), en._addrSaid(r)]),
    [['192.0.2.1:502 · unitatea 3', '192.0.2.1:502 · unit 3'], ['plant · unit 3', 'plant · unit 3']]);
  check('a sentence with its code; one without stays', ro._codedSaid(['the scan ran out of time — it stopped', 'x'], [{ code: 'scan_deadline' }, null]), [DICT.ro['why.scan_deadline'], 'x']);
  check('a sentence inside a sentence is said too', ro._codedSaid(['x'], [{ code: 'pv_skipped', n: 2, reasons: [{ text: 'a', code: 'pv_skip_bits' }, 'b'] }]), ['măsurători necitite la verificare: 2 (' + DICT.ro['why.pv_skip_bits'] + '; b)']);
  const toasts = []; ro.showToast = (...a) => toasts.push(a[2]);
  ro._toastReleasing({ id: 'r' }, [], 'a; b', false, [{ code: 'rel_left', device: 'u1', rule: 'x' }, { code: 'rel_override', device: 'u2', until: '10:00' }]);
  ro._toastReleasing({ id: 'r' }, [], 'as the API says it');
  check('what a rule left behind is said in the page\'s language', [/^u1 rămâne la regula x .*; u2 rămâne/.test(toasts[0]), toasts[1]], [true, 'as the API says it']);
  check('numbers: one decimal mark per language', [ro._fixed(1234.5, 1), en._fixed(1234.5, 1), ro._endpointValue(1534, 'W'), en._endpointValue(0.25, 'A')], ['1234,5', '1234.5', '1,53 kW', '0.25 A']);
  const files = ['status-model', ...['devices', 'diagnostics', 'endpoints', 'monitor', 'plant-wizard', 'powerquality', 'registers', 'settings', 'status'].map(x => 'app-' + x)];
  check('no number is written past it', files.flatMap(x => (read(`js/${x}.js`).match(/^.*toFixed\([1-9]\).*$/gm) || []).filter(l => !/one = v|points|pts|%"/.test(l)).map(l => x + ': ' + l.trim().slice(0, 80))), []);
  check('one word for a warning', Object.entries(DICT.ro).filter(([k, v]) => /avertiz[ăa]r/i.test(v) && k !== 'qa.f.iconWords').map(x => x[0]), []);
  const made = build('ro', l => ro._labelHas(l) || Object.values(ro._CATS_GIVEN).includes(l), v => ro._termWord('vw.', v));
  check('ui/languages/terms/ro.json is current (node tools/e2e/template_labels.mjs --write)', termsText(made.terms) === readFileSync(termsFile('ro'), 'utf8'));
  check('no hand line is left over', made.spare, []);
});
guard('legends', () => {
  const a = app('ro');
  const cut = { 'Mode (0 Auto, 1 Cool, 4 Heat)': 'Mode', '0 off, 1 on': '', '0 selling first, 1 zero export to load, 2 zero export to CT': '', 'Current (under 6 A = pause)': 'Current (under 6 A = pause)',
    'Limit (%, 0 = none)': 'Limit (%, 0 = none)', 'Frequency (0 = stop)': 'Frequency (0 = stop)', 'IGBT running hot (80 °C or more)': 'IGBT running hot (80 °C or more)', 'PV1 voltage': 'PV1 voltage', 'House load (1 h average)': 'House load (1 h average)' };
  check('only a list of values is cut from a label', Object.keys(cut).map(l => a._legendCut(l)), Object.values(cut));
  check('the page and the generator cut the same', [...shown().keys()].filter(l => a._legendCut(l) !== bare(l)), []);
  check('no name is half of another', Object.keys(TERMS.labels).filter(l => /\(under\)/.test(l)), []);
});
guard('categories', () => {
  const ro = app('ro'), en = app('en'), cats = templates().find(t => t.id === 'janitza_umg512_pro').categories;
  check('each label the template gives in Romanian is known', Object.entries(ro._CATS_GIVEN).filter(([k, l]) => cats[k]?.label !== l), []);
  check('a category in each language', ['current_phase', 'quality_crest_factor', 'power_active', 'voltage_line_neutral'].map(k => [ro._catName(k, cats[k].label), en._catName(k, cats[k].label)]),
    [['Pe fază', 'Per phase'], ['Factor de creastă', 'Crest factor'], ['Activă P (W)', 'Active P (W)'], ['Linie-Neutru (L-N)', 'Line–neutral (L-N)']]);
  check('no Romanian word is left on the English page', Object.entries(cats).map(([k, c]) => en._catName(k, c.label)).filter(l => /linie|faz|suma|secven|activa|aparen|distorsi|cresta|varf|valori|altele|simetrie|inter?armonice|transformator/i.test(l)), []);
  check('a label somebody gave stays', [en._catName('current_phase', 'Atelier'), ro._catName('mine', 'Per faza')], ['Atelier', 'Per faza']);
});
guard('rules', () => {
  const a = app('ro');
  check('what a rule decided is said in words; an unknown one as the API gives it', [a._ruleAct('idle'), a._ruleAct('mystery'), a._ruleWhy('PV — read-back already matches, nothing to send')],
    ['nimic de făcut', 'mystery', 'PV — dispozitivul ține deja valoarea, nimic de trimis']);
  check('a restore point names the page that was changed, not its address', [a._snapWhat('POST /api/config/ui-security'), a._snapWhat('POST /api/registers/selected'), a._snapWhat('PATCH /api/devices/em2')],
    ['Setări Autentificare și acces: modificat', 'Măsurători: modificat', 'Dispozitiv em2: modificat']);
});
guard('old values', () => {
  const a = app('ro');
  a._overviewPins = () => []; a.status = { devices: [] };
  const hero = [{ name: 'power', label: 'Power', value: 1200, unit: 'W' }];
  const d = x => ({ id: 'p', name: 'Pompa', enabled: true, health: 'ok', alarms: {}, hero, staleness_age_s: 3180, ...x });
  const row = x => a._fleetRow(d(x));
  const grey = h => /fleet-metrics--last-known/.test(h);
  check('live values are not grey; those of a device down, stale or asleep are',
    [{}, { health: 'down' }, { health: 'stale' }, { health: 'down', asleep: true }, { health: 'degraded', health_cause: 'reconnecting' }].map(x => grey(row(x))), [false, true, true, true, true]);
  check('one that reconnects says so at once, with the age', /ultima valoare acum 21 s/.test(text(row({ health: 'degraded', health_cause: 'reconnecting', staleness_age_s: 21 }))));
  check('the sleeping row says it sleeps and how old its values are', /Adormit.*ultima valoare acum 53 min/.test(text(row({ health: 'down', asleep: true }))));
  check('a device never read has no last value to grey', grey(row({ health: 'down', hero: [{ ...hero[0], value: null }], staleness_age_s: null })), false);
  a._regDeviceIdOrNull = () => 'p';
  a._regLive = { t: { value: 21.5, unit: '°C', ts: Date.now() / 1000 - 3180 } };
  a.status.devices = [d({})]; const live = a._regValueHtml('t');
  a.status.devices = [d({ health: 'down' })]; const old = a._regValueHtml('t');
  a._regLive = { t: { value: 'Off', ts: Date.now() / 1000 } };
  check('Measurements: a word is said in the page\'s language', /Oprit/.test(a._regValueHtml('t')));
  check('Measurements: grey with its age in words', [/held-value/.test(live), /held-value/.test(old), /53 min/.test(text(old))], [false, true, true]);
  a._devRowMenuHtml = () => ''; a._act = () => '';
  const units = a._endpointUnitRowsHtml({ units: [{ ...d({ health: 'down', asleep: true }), device_id: 'p', live: { power_active_total: 900 }, sources: {} }] });
  check('an installation\'s unit rows too', [/held-value/.test(units), /acum 53 min/.test(text(units))], [true, true]);
});
guard('alarms', () => {
  const a = app('ro');
  a._act = () => '';
  const fleet = { devices: [
    { id: 'em1', name: 'Contor', enabled: true, health: 'ok', alarms: { danger: 1, warning: 0, active: [{ field: 'f', label: 'Frequency', value: 51, limit: 50.5, unit: 'Hz', severity: 'danger' }] } },
    { id: 'inv', name: 'Invertor', enabled: true, health: 'down', alarms: {} },
    { id: 'ok', name: 'Bun', enabled: true, health: 'ok', alarms: {} }] };
  const list = (alarms, x = {}) => { const el = { innerHTML: '', querySelector: () => null, querySelectorAll: () => [] }; a._paintAlarms(el, { alarms, history: [], counts: {}, fleet, starting: false, ...x }); return el.innerHTML; };
  const none = list([], { fleet: { devices: [fleet.devices[2]] } });
  check('an empty list says all is well only when the Dashboard counts nothing', [text(none).includes(DICT.ro['alarms.noneBody']), text(list([])).includes(DICT.ro['alarms.noneBody']), text(list([], { fleet: null })).includes(DICT.ro['alarms.noneBody'])], [true, false, false]);
  check('just started: the check is still running', [text(list([], { fleet: { devices: [] }, starting: true })).includes(DICT.ro['alarms.checking']), text(list([], { fleet: { devices: [] }, starting: true })).includes(DICT.ro['alarms.noneBody'])], [true, false]);
  const ids = h => [...h.matchAll(/data-missing="([^"]+)"/g)].map(m => m[1]);
  const row = (device, key, message = 'x') => ({ id: key, key, device, message, severity: 'error', raised: 1, count: 1 });
  check('what the Dashboard counts and the list does not hold is named', ids(list([])), ['em1', 'inv']);
  check('what the list holds is not named again', ids(list([row('inv', 'dev:inv:down'), row('em1', 'thr:em1:7', 'Frequency = 51 Hz')])), []);
});
guard('alarm texts', () => {
  const a = app('ro');
  a._alarms = { fleet: { devices: [{ id: 'em1', alarms: { active: [{ field: 'frequency', label: 'Frequency' }] } }] } };
  a.status = { devices: [{ id: 'em1', health_reason: 'connection refused by 10.0.0.9: x', health_why: { code: 'refused', where: '10.0.0.9' } }] };
  const say = (key, message, x = {}) => a._alarmText({ key, message, ...x });
  check('a known alarm is said in the page\'s language', [say('alarm:s1:alarm_low_battery', 'Sensor battery low: Warning'), say('archive:janitza', 'janitza: 2 rows of the archive were refused by InfluxDB'),
    say('thr:em1:19000', 'Frequency = 51 Hz — above danger limit 50.5 Hz'), say('dev:em1:down', 'down — connection refused by 10.0.0.9: x', { device: 'em1' })],
    ['Bateria senzorului este slabă', 'janitza: InfluxDB a refuzat 2 rânduri din arhivă. Verificați arhiva.', 'Frecvență = 51 Hz, peste limita de 50,5 Hz', `nu răspunde — ${DICT.ro['why.refused'].replace('{where}', '10.0.0.9')}`]);
  check('one not known is shown as it came', [say('svc:x', 'whatever: Warning'), say('buffer', 'something new')], ['whatever: Warning', 'something new']);
  check('and in English it reads as English', app('en')._alarmText({ key: 'buffer', message: 'store-and-forward buffer 9 points exceeds 5' }), '9 points wait to be written, over the limit of 5');
});
guard('status', () => {
  const S = ctx.StatusModel, now = 10000;
  const base = { now, status: { devices: [{ id: 'gx', name: 'Senzor', enabled: true, health: 'ok' }] }, health: {}, fleet: { devices: [{ id: 'gx', alarms: { warning: 1, active: [{ label: 'x', field: 'f', severity: 'warning', value: 1 }] } }] } };
  const list = alarms => ({ alarms });
  const arch = { key: 'archive:janitza', severity: 'warn', source: 'InfluxDB', message: 'janitza: 2 rows of the archive were refused by InfluxDB', raised: 9000, about: { type: 'settings', id: 'influxdb' } };
  const m = S.assess({ ...base, alarmList: list([arch, { key: 'alarm:gx:f', severity: 'warn', raised: 7000, about: { type: 'device', id: 'gx' } }]) }, {});
  check('Status holds every active alarm of the Alarms page, once', m.issues.map(i => [i.key, i.kind, i.onset]), [['alarm:gx', 'device', 7000], ['list:archive:janitza', 'output', 9000]]);
  check('it leads there and marks its tab', [m.issues[1].open.args, m.pills.outputs.sev], [['alarms'], 'warn']);
  check('one that is over is not there; without the list "all is well" is not said', [S.assess({ ...base, fleet: { devices: [] }, alarmList: list([{ ...arch, cleared: 9500 }]) }, {}).issues.length, S.assess({ ...base, alarmListState: 'waiting' }, {}).alarmsKnown], [0, false]);
  const a = app('ro'); a._st = {}; a._act = () => '';
  const out = text(a._stAttention(m));
  check('its row says since when, or that the start is not known', [/activă din/.test(out), /debut necunoscut/.test(text(a._stAttention(S.assess(base, {}))))], [true, true]);
});
guard('after a status answer', () => {
  const a = app('ro'), said = [];
  a._paintDashSwitcher = () => said.push('picker'); a._syncDeviceStaleBadge = () => said.push('banner'); a.updateMonitorTableValues = () => said.push('monitor');
  let fleet = false, mon = true, dev = 'p';
  a._fleetVisible = () => fleet; a._monitorVisible = () => mon; a._viewDeviceId = () => dev; a._primaryDeviceId = () => 'p';
  a._paintDeviceStates(); const all = said.splice(0).join();
  fleet = true; mon = false; a._paintDeviceStates(); const few = said.splice(0).join();
  check('the banner, the device picker and Monitor follow the device\'s state, with no value arriving', [all, few], ['picker,banner,monitor', 'picker']);
  check('every status answer does it', /this\.status = status;\s+this\._paintDeviceStates\(\);/.test(ctx.JM.prototype._loadStatusNow.toString()));
  const S = ctx.StatusModel, about = { type: 'device', id: 'u1' };
  const m = S.assess({ now: 10000, health: {}, status: { devices: [{ id: 'u1', name: 'U1', enabled: true, health: 'down', endpoint_id: 'e' }, { id: 'u2', name: 'U2', enabled: true, health: 'down', endpoint_id: 'e' }],
    endpoints: [{ id: 'e', name: 'Sunfield', enabled: true, status: 'offline', units_online: 0, units_total: 2 }] }, fleet: { devices: [] },
    alarmList: { alarms: [{ key: 'dev:u1:down', severity: 'error', about }, { key: 'lat:u1', severity: 'warn', about }, { key: 'alarm:u1:fault', severity: 'error', about }, { key: 'thr:u1:7', severity: 'warn', about }] } }, {});
  check('a unit of an offline installation: its silence is said once, its own alarms are all there', m.issues.map(i => i.key).filter(k => /u1/.test(k)), ['list:alarm:u1:fault', 'list:thr:u1:7']);
});
guard('command dialogs', () => {
  const a = app('ro'), focus = [], el = (id, x = {}) => (els[id] = { focus: () => focus.push(id), ...x });
  const save = { disabled: true }, qs = ctx.document.querySelector;
  ctx.document.querySelector = s => (s.includes('data-endpoint-save') ? save : null);
  a.openModal = () => {}; a._openEndpointModal();
  check('the shared button of the installation dialogs is on again in the next one', save.disabled, false);
  check('every one of them opens that way', [(read('js/app-endpoints.js').match(/openModal\('endpointModal'\)/g) || []).length, (read('js/app-endpoints.js').match(/_openEndpointModal\(\);/g) || []).length], [1, 6]);
  ctx.document.querySelector = qs;
  const cmd = { name: 'c', params: { value: { required: true }, revert_s: {} } }, run = el('run'), test = el('test'), v = el('q_value', { value: '' }); el('q_revert_s', { value: '' });
  run.disabled = false; a._cmdRefocus(run, cmd, 'q', test);
  run.disabled = true; a._cmdRefocus(run, cmd, 'q', test);
  v.value = '1'; a._cmdRefocus(run, cmd, 'q', test);
  check('after a run the keyboard is on Run, on the value it waits for, or on Test', focus, ['run', 'q_value', 'test']);
  Object.assign(els, { cmdName: { value: '' }, cmdParams: { innerHTML: 'fields', querySelectorAll: () => [] }, cmdTopic: { textContent: 'x/cmd/power' }, cmdOut: { innerHTML: 'old' } });
  a._cmdCtx = { cmds: [cmd] }; a._cmdDialogSync = () => {}; a._cmdPick();
  check('"choose" again leaves no field of the command chosen before', [els.cmdParams.innerHTML, els.cmdTopic.textContent, els.cmdOut.innerHTML], ['', 'x/cmd/…', '']);
  for (const k of Object.keys(els)) delete els[k];
  let heard = 0;
  const view = { querySelectorAll: () => [], addEventListener: () => heard++ };
  a._ddvWatchTyped(view); a._ddvWatchTyped(view); a._ddvWatchTyped(view);
  check('a device page listens to its fields once, however often it is opened', heard, 3);
  const cmds = t => JSON.parse(readFileSync(new URL(`../multibus/device_templates/${t}.json`, UI), 'utf8')).device_template.commands;
  check('to give an inverter its full power back is asked about; to stop a motor is not', [cmds('fronius_sunspec_inverter').restore.confirm, cmds('delta_vfd_el').stop.confirm], [undefined, false]);
});
guard('point list', () => {
  const a = app('ro');
  const P = x => ({ device: 'd', device_name: 'D', tag: 't', name: 'n', label: 'L', address: 1, mqtt_topic: '', value: 5, unit: 'W', read_at: 10, device_state: 'reconnecting', ...x });
  a._points = { ts: 31, points: [P({ quality: 'good', tag: 'a' }), P({ quality: 'verify', verify: true, tag: 'b' }), P({ quality: 'held', verify: true, tag: 'c' }), P({ quality: 'old', tag: 'd' })] };
  check('a held value and an old one do not look like present ones', a._points.points.map(p => /held-value/.test(a._pointValue(p))), [false, false, true, true]);
  Object.assign(els, { pointsDevice: { value: '' }, pointsQuality: { value: 'verify' }, pointsSearch: { value: '' } });
  check('"check type and scale" finds every point that says it', a._pointsShown().map(p => p.tag), ['b', 'c']);
  for (const k of Object.keys(els)) delete els[k];
  check('a quality word this page does not know is shown as it came', text(a._pointQuality(P({ quality: 'frozen' }))), 'frozen');
});
guard('energy', () => {
  const a = app('ro');
  const d = { totals: [{ name: 'energy_active_import', label: 'Active energy import (total)' }], daily: [{ name: 'energy_active_import', label: 'Active energy import (total)', unit: 'kWh', days: [{ date: '2026-12-01', delta: 1 }] }, { name: 'energy_active_export', label: 'Atelierul', unit: 'kWh', days: [{ date: '2026-12-01', delta: 1 }] }] };
  check('the legends of the Energy page are in the page\'s language, a label somebody gave stays', a._energyPlots(d)[0].series.map(s => s.label), ['Energie activă importată (total)', 'Atelierul']);
});
guard('look', () => {
  check('the parts of the Measurements editor have no browser button border (REL-4)', /\.ddv-editparts \.seg-btn \{[^}]*border: 0/.test(read('css/config.css')));
  check('no output saves by itself any more: only the Edit window (L3.11b-F5)', /savePublishing|saveRestPush|_postOutputs|outputsHost/.test(read('js/app-outputs.js')), false);
});
guard('bridges', () => {
  const a = app('ro');
  check('a bus line kept as its parts is said in words', [a._bridgeSerial({ serial: { baudrate: 19200, parity: 'E', bytesize: 8, stopbits: 1 } }), a._bridgeSerial({ serial: '9600 8N1' }), a._bridgeSerial({})], ['19200 8E1', '9600 8N1', '']);
});
guard('monitor', () => {
  const a = app('ro'), t0 = Date.now();
  let at = t0, ts = 0;
  vm.runInContext('this.RealNow = Date.now', ctx);
  ctx.__now = () => at; vm.runInContext('Date.now = () => __now()', ctx);
  a.monitorPaused = false; a.monitorMaxPoints = 120; a.monitorData = { x: { data: [], min: null, max: null } };
  a._monValMap = () => ({ x: { value: 1, ts } });
  for (let i = 0; i < 400; i++) { at = t0 + i * 500; ts = i; a.updateMonitorData(); a.updateMonitorData(); }
  vm.runInContext('Date.now = RealNow', ctx);
  const d = a.monitorData.x.data;
  check('Monitor keeps two minutes of a value read twice a second, a reading once', [d.length, (d.at(-1).time - d[0].time) / 1000], [241, 120]);
});
guard('add device', () => {
  const M = ctx.AddDevModel, a = app('ro');
  a._devices = [];
  a._adTpl = () => ({ id: 'eastron_sdm630', model: 'SDM630-Modbus V2', name: 'Eastron SDM630' });
  a._ad = { s: { conn: { M: { mode: 'tcp', unit_id: 6 } } } };
  check('the id proposed comes from the template\'s id', a._adDefaultId(), 'eastron-sdm630-6');
  const conn = { protocol: 'rtu-tcp', host: '10.0.0.9', port: 4196, unit_id: 2, timeout: 3 };
  const holder = x => [{ id: 'em1', enabled: true, running: true, connected: true, connection: { ...conn, unit_id: 1, timeout: 1 }, ...x }];
  check('the check takes the timeout of the device that reads the bus before it asks', M.knownLine(conn, holder({})), { holder: 'em1', line: { timeout: 1 } });
  check('nothing to take: same values, another bus, a device not connected', [M.knownLine({ ...conn, timeout: 1 }, holder({})), M.knownLine({ ...conn, port: 4197 }, holder({})), M.knownLine(conn, holder({ connected: false }))], [null, null, null]);
});
// the words of the templates come after the first numbers (app-core.js _termsLate)
for (const [name, answer, want] of [
  ['they come: the page is drawn once more', { ok: true, json: async () => TERMS }, [1, 'Curent backup L2']],
  ['they do not come: nothing is drawn, the names stay English', { ok: false }, [0, 'Backup current L2']],
  ['the gateway does not answer: the same', null, [0, 'Backup current L2']]]) {
  const a = app('ro'); let drawn = 0;
  a._t = { ...DICT.en, ...DICT.ro, _hasTerms: true }; a._langSeq = 1; a._stSave = () => {};
  Object.assign(ctx.document, { querySelector: () => null, addEventListener() {}, removeEventListener() {} });
  a._fetchT = async url => { if (!answer) throw new Error('away'); if (url !== '/api/languages/ro/terms') throw new Error(url); return answer; };
  a._namesAgain = async () => { drawn++; }; a._onPage = w => w.includes('Backup current L2');
  a._termsWatch();
  a._labelWord('Backup current L2', 'backup_current_l2');
  await a._termsLate(); await a._termsLate();
  check(`the template words: ${name}`, [drawn, a._labelWord('Backup current L2', 'backup_current_l2')], want);
}
{
  const a = app('ro'); let drawn = 0;
  a._t = { ...DICT.en, ...DICT.ro, _hasTerms: true }; a._langSeq = 1; a._stSave = () => {};
  a._fetchT = async () => ({ ok: true, json: async () => TERMS }); a._namesAgain = async () => { drawn++; }; a._onPage = w => w.includes('Backup current L2');
  a._termsWatch(); a._labelWord('My pump', 'x');
  await a._termsLate();
  check('the template words: nothing on screen changes with them, nothing is drawn', drawn, 0);
}
console.log(`${n - failed}/${n}`);
process.exit(failed ? 1 : 0);
