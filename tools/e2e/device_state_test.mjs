// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
//
// One device state (ui/js/device-state.js, ADR-0054), with no browser.
//
//   node tools/e2e/device_state_test.mjs
import { createRequire } from 'module';
const require = createRequire(import.meta.url);
const S = require('../../ui/js/device-state.js');

let failed = 0, n = 0;
const check = (name, cond, extra = '') => {
  n++; if (!cond) failed++;
  console.log(`${cond ? 'PASS' : 'FAIL'} ${name}${!cond && extra !== '' ? ' — ' + JSON.stringify(extra) : ''}`);
};

// the state from any feed
const cases = [
  [{ health: 'down' }, {}, 'down'],
  [{ data_health: 'down' }, {}, 'down'],
  [{ health: 'degraded', health_cause: 'partial' }, {}, 'partial'],
  [{ health: 'degraded', health_cause: 'slow' }, {}, 'slow'],
  [{ health: 'degraded', health_cause: 'reconnecting' }, {}, 'reconnecting'],
  [{ health: 'degraded' }, {}, 'degraded'],                       // an older gateway: no cause
  [{ health: 'degraded', health_cause: 'bogus' }, {}, 'degraded'],
  [{ health: 'stale' }, {}, 'stale'],
  [{ health: 'ok' }, {}, 'ok'],
  [{ health: 'ok', health_cause: 'waiting' }, { slow: true }, 'waiting'],       // connected, and no reading yet
  [{ health: 'ok' }, { slow: true }, 'slow'],                     // the Status page's latency streak
  [{ health: 'down', asleep: true }, {}, 'asleep'],
  [{ health: 'down' }, { standby: true }, 'standby'],
  [{ health: 'down', enabled: false, asleep: true }, {}, 'disabled'],
  [{ health: 'idle' }, {}, 'idle'],
  [{}, {}, 'idle'],
  [{ health: 'weird' }, {}, 'idle'],
  // health (gated) wins over the raw data_health
  [{ health: 'degraded', health_cause: 'reconnecting', data_health: 'ok' }, {}, 'reconnecting'],
];
cases.forEach(([d, o, want]) => check(`of(${JSON.stringify(d)}${o.slow || o.standby ? ' ' + JSON.stringify(o) : ''}) = ${want}`, S.of(d, o) === want, S.of(d, o)));

// levels and shapes
check('down is the only critical state', Object.keys(S.STATES).filter(k => S.level(k) === 'critical').join() === 'down');
check('critical is an octagon', S.icon('down') === 'bi-x-octagon-fill');
check('asleep is neutral, never a problem', S.level('asleep') === 'neutral');
check('every state has a distinct (level, icon, word)', new Set(Object.keys(S.STATES).map(k => S.level(k) + S.icon(k) + S.word(k))).size === Object.keys(S.STATES).length);
check('worst of a list', S.worst(['ok', 'slow', 'asleep', 'down', 'partial']) === 'down' && S.worst(['asleep', 'slow']) === 'slow' && S.worst([]) === 'ok');
check('worst: a neutral state never hides a unit that reads', S.worst(['asleep', 'ok']) === 'ok' && S.worst(['asleep', 'asleep']) === 'asleep');
check('dot decorative: hidden, no role, no label', /aria-hidden="true"/.test(S.dot('down', null, { decorative: true })) && !/role=/.test(S.dot('down', null, { decorative: true })));

// words through the page's translator, under state.*
const asked = [];
const t = (k, d) => { asked.push(k); return k === 'state.down' ? 'Nu răspunde' : d; };
check('word asks state.<key>', S.word('down', t) === 'Nu răspunde' && asked.includes('state.down'));
check('word without a translator is English', S.word('stale') === 'Stale data');

// what is painted carries the word for assistive tech, and escapes it
const chip = S.chip('down', t, { extra: 'last read 09:27' });
check('chip: level class + icon + word', /st-lv-critical/.test(chip) && /bi-x-octagon-fill/.test(chip) && chip.includes('>Nu răspunde<'), chip);
check('chip: icon hidden from assistive tech', /<i class="bi bi-x-octagon-fill" aria-hidden="true">/.test(chip));
check('chip: tooltip carries the extra', chip.includes('title="Nu răspunde · last read 09:27"'));
const dot = S.dot('reconnecting');
check('dot: role img + aria-label = the word', /role="img"/.test(dot) && /aria-label="Reconnecting"/.test(dot), dot);
check('label override (a device measured by meters)', S.chip('down', null, { label: 'Its meters <x>' }).includes('Its meters &lt;x&gt;'));
check('unknown key paints idle', /data-state="idle"/.test(S.dot('nope')));

// one count for every page, and what the others are
{
  const n = S.count([{ health: 'ok' }, { health: 'degraded', health_cause: 'slow' }, { asleep: true, health: 'down' }, { health: 'down' },
                     { health: 'stale' }, { health: 'idle' }, { enabled: false, health: 'ok' }]);
  check('count: online of the enabled, the others named', n.online === 3 && n.total === 6 && n.offline === 1 && n.listening === 1
    && n.waiting === 1 && n.disabled === 1, n);
  const w = S.count([{ health: 'ok', last_seen: null }, { health: 'degraded', staleness_age_s: null }, { asleep: true, last_seen: null },
                     { health: 'ok', last_seen: '2026-12-25T10:00:00' }, { health: 'degraded', staleness_age_s: 9 }]);
  check('count: a device never read waits for its first value', w.waiting === 2 && w.online === 3, w);
  check('count: a standby polls nothing on purpose', S.count([{ health: 'down' }], { standby: true }).online === 1);
  const t = (k, d, p) => (k === 'why.refused' ? `refuzat: ${p.where}` : d);
  check('why: said in the page language', S.why({ health_reason: 'connection refused', health_why: { code: 'refused', where: 'a:1' } }, t) === 'refuzat: a:1');
  check('why: the source of several is named', S.why({ health_reason: 'x', health_why: { code: 'refused', where: 'a:1', source: 'http' } }, t) === 'http: refuzat: a:1');
  check('why: a text without a code stays', S.why({ health_reason: 'odd' }, t) === 'odd' && S.why({}, t) === '');
}
console.log(`\n${n - failed}/${n} passed`);
process.exit(failed ? 1 : 0);
