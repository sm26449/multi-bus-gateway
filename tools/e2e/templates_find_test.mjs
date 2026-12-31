// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
//
// Templates are found by what is inside them too, with no browser: every word the name does not
// have must be in one measurement; the result says which.
//
//   node tools/e2e/templates_find_test.mjs
import { readFileSync } from 'fs';
import vm from 'vm';

const UI = new URL('../../ui/', import.meta.url);
const read = p => readFileSync(new URL(p, UI), 'utf8');
const DICT = { en: JSON.parse(read('languages/en.json')), ro: JSON.parse(read('languages/ro.json')) };
const ctx = { console, Intl, localStorage: { getItem: () => null, setItem() {} },
  document: { getElementById: () => null, body: { classList: { contains: () => false } }, documentElement: { setAttribute() {} } } };
ctx.window = ctx;
vm.createContext(ctx);
for (const f of ['template-labels', 'app-core', 'app-find', 'app-templates']) vm.runInContext(read(`js/${f}.js`), ctx, { filename: f });
vm.runInContext('this.JM = JanitzaMonitor', ctx);

let failed = 0, n = 0;
const check = (name, got, want = true) => {
  const ok = JSON.stringify(got) === JSON.stringify(want);
  n++; if (!ok) failed++;
  console.log(`${ok ? 'PASS' : 'FAIL'} ${name}${ok ? '' : ' — ' + JSON.stringify(got)}`);
};
const app = lang => {
  const a = Object.assign(Object.create(ctx.JM.prototype), { _t: { ...DICT.en, ...DICT[lang] }, _tEn: DICT.en, _lang: lang });
  a._findState('templates').contents = {
    pump: [['return_temp', 'Return water temperature', 0x5B14], ['power_active_total', 'Active power', 40], ['run', 'Start <b>', null]],
    meter: [['power_active_total', 'Active power', 40]], topic: [['soc', 'State of charge', 'bat/soc']] };
  a._tplFindIndex([{ id: 'pump', name: 'Samsung heat pump', vendor: 'Samsung', builtin: true }, { id: 'meter', name: 'ABB B21', vendor: 'ABB', builtin: true },
    { id: 'topic', name: 'Battery', builtin: true }]);
  return a;
};
const found = (q, a = app('en')) => { const st = a._findState('templates'); st.q = q; return [...a._findMatched(st, st.items)]; };

check('by name, as before', found('abb'), ['meter']);
check('by a measurement', found('return'), ['pump']);
check('by an address, hex or decimal', [found('0x5B14'), found('23316')], [['pump'], ['pump']]);
check('a number is whole: 40 is not 0x40 nor 140', found('33'), []);
check('by a topic', found('bat/soc'), ['topic']);
check('name and measurement together', found('samsung active power'), ['pump']);
check('words spread over two measurements find nothing', found('return active'), []);
check('a word or two letters do not search inside', found('so'), []);
check('in Romanian too, and in English while the page is Romanian', [found('putere activa', app('ro')), found('active power', app('ro'))], [['pump', 'meter'], ['pump', 'meter']]);
{
  const a = app('en'), st = a._findState('templates'), said = (q, id) => { st.q = q; return a._tplFoundHtml(st.items.find(x => x.id === id)); };
  check('the result says where', /Return water temperature <code>0x5B14<\/code>/.test(said('return', 'pump')));
  check('found by its name: nothing to explain', said('samsung', 'pump'), '');
  check('a label is text, not markup', said('start', 'pump').includes('Start &lt;b&gt;'));
  st.contents = undefined; a._tplDeepIndex(st);
  check('contents not read: the search goes by name', [found('samsung', a), found('return', a)], [['pump'], []]);
}
console.log(`\n${n - failed}/${n} passed`);
process.exit(failed ? 1 : 0);
