// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
//
// What the Virtual BMS badge says (ui/js/app-vbms.js _vbmsState, CX-CAN-03), with no browser:
// "transmitting" only when the frames go out; a failing send is said first, also in the hold.
//
//   node tools/e2e/vbms_badge_model_test.mjs
import { readFileSync } from 'fs';
const js = readFileSync(new URL('../../ui/js/app-vbms.js', import.meta.url), 'utf8');
const from = js.indexOf('_vbmsState(s) {'), to = js.indexOf('\n    },', from);
const page = eval(`({ ${js.slice(from, to)}\n } })`);
const EN = JSON.parse(readFileSync(new URL('../../ui/languages/en.json', import.meta.url)));
const RO = JSON.parse(readFileSync(new URL('../../ui/languages/ro.json', import.meta.url)));
page.t = (k, d, p) => (EN[k] || d).replace(/\{(\w+)\}/g, (m, x) => (p && x in p ? p[x] : m));
let failed = 0;
const check = (name, ok, got) => { if (!ok) failed++; console.log(`${ok ? 'PASS' : 'FAIL'} ${name}${ok ? '' : ' — ' + JSON.stringify(got)}`); };
const run = { armed: true, running: true, data_state: 'ok', last_error: null, limits_missing: {}, transmitting: true };
const says = (name, over, pill, words) => { const b = page._vbmsState({ ...run, ...over }); check(name, b.pill === pill && (b.text + ' ' + b.tip).includes(words), b); };
says('healthy', {}, 'ok', 'transmitting');
says('an older gateway without the new fields', { limits_missing: undefined, transmitting: undefined }, 'ok', 'transmitting');
says('every send fails', { last_error: 'send: OSError: Network is down' }, 'bad', 'Network is down');
says('every send fails during the hold', { data_state: 'hold', last_error: 'send: x' }, 'bad', 'sending fails');
says('hold', { data_state: 'hold' }, 'warn', 'zero limits');
says('silent', { data_state: 'silent' }, 'warn', 'silent');
says('a pack gives no limit', { limits_missing: { charge_current_limit: ['p1'], discharge_current_limit: ['p1'] } }, 'warn', 'sent as 0: charge: p1; discharge: p1');
says('a pack that is not counted says 0 A', { limits_vetoed: { charge_current_limit: ['p1'] } }, 'warn', 'still says 0 A, so that limit is sent as 0: charge: p1');
says('just armed, or the loop hangs', { transmitting: false }, 'warn', 'nothing sent yet');
says('armed, not running', { running: false, transmitting: false, last_error: 'the CAN transmitter would not open' }, 'warn', 'would not open');
says('configured but refused', { armed: false, not_built: 'field_map: x is not a bank field' }, 'bad', 'not a bank field');
says('disarmed', { armed: false }, 'off', 'Disarmed');
for (const k of ['armedFailing', 'armedNoLimit', 'armedNoLimitTip']) check(`${k} is in both languages`, EN['vbms.status.' + k] && RO['vbms.status.' + k]);
process.exit(failed ? 1 : 0);
