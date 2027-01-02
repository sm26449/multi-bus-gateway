// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
//
// A rule in a person's words, and what they confirm (ADR-0087), with no browser:
//   an armed save names the DRAFT's target, what changes, who else is armed there and that the
//   rule starts over; arming shows what ends a condition; values carry their unit; the engine's
//   reasons come in the page's language; a forced value has its unit, bounds and target.
//
//   node tools/e2e/rules_words_test.mjs
import { readFileSync } from 'fs';
import vm from 'vm';

const UI = new URL('../../ui/', import.meta.url);
const read = p => readFileSync(new URL(p, UI), 'utf8');
const DICT = { en: JSON.parse(read('languages/en.json')), ro: JSON.parse(read('languages/ro.json')) };
const strip = { innerHTML: '', style: {}, classList: { toggle() {}, add() {}, remove() {} } };
const ctx = {
  console, Intl, performance, localStorage: { getItem: () => null, setItem() {} },
  document: { getElementById: () => null, body: { classList: { contains: () => false } }, documentElement: { setAttribute() {} } },
  getComputedStyle: () => ({ getPropertyValue: () => '' }),
};
ctx.window = ctx;
vm.createContext(ctx);
for (const f of ['device-state', 'template-labels', 'connform-model', 'device-view-model', 'status-model', 'app-core', 'app-dashboard', 'app-devices', 'app-fleet', 'app-dialogs', 'app-history', 'app-status', 'app-bridges', 'app-endpoints', 'app-registers', 'app-rules', 'app-rule-page', 'app-settings', 'app-monitor', 'app-alarms', 'app-points', 'adddev-model', 'app-add-device'])
  vm.runInContext(read(`js/${f}.js`), ctx, { filename: f });
vm.runInContext('this.JM = JanitzaMonitor', ctx);
const app = lang => Object.assign(Object.create(ctx.JM.prototype), { _t: { ...DICT.en, ...DICT[lang] }, _tEn: DICT.en, _lang: lang });

let failed = 0, n = 0;
const check = (name, got, want = true) => {
  const ok = JSON.stringify(got) === JSON.stringify(want);
  n++; if (!ok) failed++;
  console.log(`${ok ? 'PASS' : 'FAIL'} ${name}${ok ? '' : ' — ' + JSON.stringify(got)}`);
};
const guard = (name, fn) => { try { fn(); } catch (e) { check(`${name}: ${e}`, false); } };


const guardA = async (name, fn) => { try { await fn(); } catch (e) { check(`${name}: ${e}`, false); } };
const WATER = { command: 'Water temperature', param: 'value', label: 'Setpoint', unit: '°C', min: 20, max: 55 };
const rule = o => ({ id: 'heat', label: 'Heating', kind: 'condition', enabled: true, mode: 'armed', target: { device: 'pump', command: 'water' },
  when: 'tank.ret < 29', release: 'tank.ret > 34', then: { params: { value: 44 } }, else: { params: { value: 25 } }, timing: { every_s: 10 },
  asks: WATER, rivals: [], live: { state: 'true', signal: true, units: { pump: { state: 'true', want: { value: 44 }, actual: 25 } } }, ...o });

guard('words', () => {
  const a = app('en'), ro = app('ro'), r = rule();
  check('a condition says when, until and what each asks for, with the unit', a._ruleDoes(r).split('\n'), ['When tank.ret < 29: 44 °C', 'Until tank.ret > 34: then 25 °C']);
  check('without a release it is otherwise', a._ruleDoes(rule({ release: '' })).split('\n')[1], 'Otherwise: 25 °C');
  check('the wait of a stop is said', a._ruleDoes(rule({ keep_on_while: 'pump.defrost == 1', timing: { keep_on_max_s: 3600 } })).split('\n')[2], 'A stop waits while pump.defrost == 1, 3600 s at most');
  check('an on/off command says on and off', [0, 1, 2].map(v => a._ruleVal({ asks: { allowed: [0, 1] } }, v)), ['off', 'on', '2']);
  check('the other parameters stay beside the value', a._ruleAsks(r, { value: 44, revert_s: 60 }), '44 °C (device timer 1 min)');
  check('a timer or a ramp that is off is not said, one that is set is, in words',
    [{ value: 44, revert_s: 0, ramp_s: 0 }, { value: 44, ramp_s: 10 }, { revert_s: 0 }].map(w => a._ruleAsks(r, w)), ['44 °C', '44 °C (ramp 10 s)', 'device timer off']);
  check('the engine\'s list of what it asks is said the same way', ['false: want revert_s 0, ramp_s 0, value 25', 'would adjust — true: want revert_s 600, value 44', 'true: want ramp_s 10, value 44.5'].map(s => ro._ruleWhy(s, r)),
    ['în repaus: cere 25 °C', 'dacă ar fi armată: în acțiune: cere 44 °C (temporizator în dispozitiv 10 min)', 'în acțiune: cere 44.5 °C (rampă 10 s)']);
  check('a command that is not known shows what is sent', a._ruleAsks({}, { value: 44 }), 'value 44');
  const why = s => ro._ruleWhy(s, r);
  check('the engine\'s reasons in the page\'s language', [
    'false: want value 25', 'minimum run time — 300 s to go before stopping', 'water: read-back 45 ≠ want 44, watching',
    'for 60/120 s towards true — read-back matches', 'yields to other on water: value 25 is lower', 'would run — true: want value 44',
    'read-back missing or old — asking for a sweep'].map(why), [
    'în repaus: cere 25 °C', 'timp minim de funcționare: încă 300 s până poate opri', 'water: dispozitivul are 45, cerut 44: verifică din nou',
    'așteaptă înainte de trecerea la în acțiune: 60 din 120 s — dispozitivul are valoarea cerută', 'aici decide regula other: cere mai puțin, 25', 'dacă ar fi armată: în acțiune: cere 44 °C',
    'nu are o citire proaspătă de la dispozitiv: citește din nou']);
  check('the waits after a restart and after the longest run', ['after a restart: waiting up to 60 s for the read-back', 'resting after the maximum run time — 40 s to go', 'on for 3600 s — resting 900 s'].map(s => a._ruleWhy(s, r)),
    ['after a restart: waiting up to 60 s to read the device', 'resting after the longest run allowed: 40 s more', 'it ran for 3600 s, the longest allowed: resting 900 s']);
  check('held but not in force is not said as equal', a._ruleWhy('read-back 44, not in force ≠ want 44 for 120 s', r), 'the device holds 44 but not in force, asked 44, for 120 s');
  check('an unknown reason stays as written', why('something new 12'), 'something new 12');
  const now = Date.now() / 1000;
  check('a decision of another day carries its day', [/,/.test(ro._ruleAt(now)), ro._ruleAt(now - 3 * 86400).split(' ').length > 2], [false, true]);
  const quiet = rule({ mode: 'shadow' }), acts = a._rpActions(quiet), logic = a._rpLogic(quiet, {});
  check('no rule offers arming as its main button', !/btn-primary/.test(acts) && /setRuleMode/.test(acts));
  check('its page says what ends it, and values with units', /Ends when<\/dt><dd>tank\.ret &gt; 34<\/dd><dt>Then it asks for<\/dt><dd>25 °C</.test(logic));
  check('its row says what the device has, with the unit', />Device has<\/span> 25 °C/.test(a._ruleRowHtml(quiet)));
});

await guardA('arm', async () => {
  const a = app('en'); let asked;
  a._rules = [rule({ mode: 'shadow', rivals: [{ rule: 'cap', label: 'Night cap', priority: 50, units: ['pump'] }] })];
  a._ruleCommandOf = async () => null; a.confirmAction = async o => { asked = o; return false; };
  await a.setRuleMode('heat', 'armed');
  check('arming names the command, the end and the other armed rule', /pump · water \(Water temperature\)/.test(asked.message) && /Until tank\.ret > 34/.test(asked.message) && /Night cap \(cap, 50\)/.test(asked.message), true);
  check('Enter from nowhere does not arm', asked.careful, true);
});

await guardA('force', async () => {
  const a = app('en'); let asked, sent;
  a._rules = [rule({ live: { units: { u1: { actual: 25, actual_age_s: 120 }, u2: { actual: null } } } })];
  a.askValues = async o => { asked = o; await o.submit({ value: 40, minutes: 5 }); return null; };
  a._ruleOp = async (url, body) => { sent = body; };
  await a.openRuleForce('heat');
  const f = asked.fields[0];
  check('a forced value has its unit and bounds', [f.unit, f.min, f.max, f.required !== false], ['°C', 20, 55, true]);
  check('every unit it writes to is named with what it holds', asked.details.map(d => (typeof d === 'function' ? d() : d)), ['It writes to pump · water (Water temperature)', 'u1: last read 25 °C, 2 min ago', 'u2: what it holds is not known', 'No ceiling is set: the value goes out as typed.']);
  check('what is sent', sent, { value: 40, seconds: 300, ceiling: null });
});

await guardA('save', async () => {
  const a = app('en'); let asked, put = 0;
  const raw = o => { const { asks: _a, rivals: _r, live: _l, ...rest } = rule(o); return rest; };
  a._rules = [{ ...rule(), raw: raw() }]; a._ruleEdit = { id: 'heat', loaded: a._ruleCanon({ ...raw(), stale_after_s: 30 }) };
  a._ruleTuneErrors = () => {}; a.confirmAction = async o => { asked = o; return false; }; a._ruleArmOp = async () => { put++; };
  a._ruleBodyFromView = async () => ({ ...raw({ when: 'tank.ret < 30' }), stale_after_s: 30 });
  a._ruleOp = async () => ({ would: 'update', starts_over: true, asks: WATER, rivals: [{ rule: 'cap', label: 'Night cap', priority: 50, units: ['pump'] }] });
  await a.saveRule();
  check('an armed save lists what the person changed, not the form\'s defaults', asked.details, ['When: tank.ret < 29 → tank.ret < 30']);
  check('… says it starts over and who else is armed there', /starts over/.test(asked.message) && /Night cap/.test(asked.message), true);
  asked = null; let said;
  a._ruleFeedbackErrors = e => { said = e; };
  a._ruleBodyFromView = async () => raw({ target: { device: 'pump2', command: 'water' } });
  a._ruleOp = async () => { throw Object.assign(new Error('x'), { detail: { errors: ['target: disarm it first'] } }); };
  await a.saveRule();
  check('a draft the gateway refuses is refused before anything is asked', [asked, said, put], [null, ['target: disarm it first'], 0]);
});

guard('changes', () => {
  const a = app('en'), old = rule(), next = rule({ when: 'tank.ret < 30', target: { device: 'pump2', command: 'water' }, timing: { every_s: 20 } });
  check('a save lists what changes, old → new, and nothing else', a._ruleChanges(old, next), ['Target: pump · water → pump2 · water', 'When: tank.ret < 29 → tank.ret < 30', 'decides every (s): 10 → 20']);
  const st = o => ({ id: 'ov', kind: 'steps', target: { device: 'u1', command: 'limit' }, signal: 'u1.v', steps: [{ label: 'High', at: 253, value: 50, fast: true, note: 'a' }], release_below: 248, ...o });
  check('a step that is no longer fast is listed', a._ruleChanges(st(), { ...st({ steps: [{ label: 'High', at: 253, value: 50, note: 'a' }] }), asks: { param: 'value', unit: '%' } }), ['Steps: High ≥ 253: 50 % (fast) → High ≥ 253: 50 %']);
  check('a key the page does not know is listed too', a._ruleChanges(st(), st({ target: { device: 'u1', command: 'limit', param: 'pct' }, steps: [{ label: 'High', at: 253, value: 50, fast: true, note: 'b' }] })).length, 2);
  const sch = v => ({ kind: 'schedule', target: { device: 'p', command: 'w' }, schedule: [{ days: [1, 2, 3, 4, 5, 6, 7], at: '22:00', value: v }], asks: WATER });
  check('a schedule in words', a._ruleChanges(sch(40), sch(38)), ['Schedule: every day 22:00 → 40 °C → every day 22:00 → 38 °C']);
  check('nothing changed, nothing listed', a._ruleChanges(old, rule()), []);
});

console.log(`\n${n - failed}/${n} passed`);
process.exit(failed ? 1 : 0);
