// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
//
// ui/languages/terms/<code>.json: the rest of what the built-in templates, the standard fields and
// the calculated presets say, in one other language. It is GENERATED, never edited:
//   labels/<code>.json    what was translated by hand ("#" stands for a number, kept in its order)
//   labels/about/<code>.json  the sentences of the templates' descriptions, each once
//   labels/stats.mjs      the names of a power analyser's statistics, put together from their parts
//   node tools/e2e/template_labels.mjs --write
// GET /api/languages/<code>/terms sends it, after the words of the page (app-core.js _termsLate):
//   labels  {"Backup current L#": ["Curent backup L#", ["backup_current_l{0}", …]]}: the names that
//           carry the label; {0} its first number, {0-} that number less one, [*] any place of a list,
//           "*" alone any standard name
//   values  a word a device says, or the name of a bit       texts  a note, a hint, a group's description
//           (by textKey of its English). A template's description is put together from the sentences
//           of labels/about/<code>.json
import { readFileSync, readdirSync, existsSync } from 'fs';
import { compose } from './labels/stats.mjs';

const ROOT = new URL('../../', import.meta.url);
const json = p => JSON.parse(readFileSync(new URL(p, ROOT), 'utf8'));
export const termsFile = code => new URL(`ui/languages/terms/${code}.json`, ROOT);
export const templates = () => readdirSync(new URL('multibus/device_templates/', ROOT)).filter(f => f.endsWith('.json')).sort()
  .map(f => json('multibus/device_templates/' + f).device_template);
// a sentence goes by this number and not by its English words, which would be half the weight of the
// file (app-core.js _saidText has the same lines)
export const textKey = s => {
  let h = 0x811c9dc5;
  for (let i = 0; i < s.length; i++) h = Math.imul(h ^ s.charCodeAt(i), 0x01000193);
  return (h >>> 0).toString(36);
};
export const fold = s => s.replace(/\d+/g, '#');
const fill = (s, nums) => { let i = 0; return s.replace(/#/g, () => nums[i++] ?? '#'); };
const digits = s => s.match(/\d+/g) || [];
// a legend in a parameter's label becomes the choices, as the command form does it: only a list of
// values ("0 Auto, 1 Cool"), alone in its brackets or the whole label. "Current (under 6 A = pause)"
// is a name (UI-LEGEND-CUT-1); app-endpoints.js _legendCut has the same lines, known_ui_test compares them
const LIST = '\\d+\\s+[^\\d,()][^,()]*(?:,\\s*\\d+\\s+[^\\d,()][^,()]*)+';
const LEGEND = new RegExp(`\\(\\s*${LIST}\\)|^\\s*${LIST}$`);
export const bare = s => String(s || '').replace(LEGEND, '').trim();

// a measurement of a template is often read under a standard name (current_l1 for _ILN[0]) and keeps
// its label: ANY among the names of a label says that a measurement has it (app-core.js _labelStd)
export const ANY = '*';
export const isRow = o => !!o.name && ['address', 'register', 'data_type', 'topic', 'json_path'].some(k => k in o);

// {standard field: description} (multibus/catalog/canonical_fields.py)
export function canonical() {
  const src = readFileSync(new URL('multibus/catalog/canonical_fields.py', ROOT), 'utf8');
  return Object.fromEntries([...src.matchAll(/^    '(\w+)':\s*\('[^']*', '[^']*', '[^']*', '([^']*)'\)/gm)].map(m => [m[1], m[2]]));
}

// {label: Set(names)}: every name a person meets on a page (the description where no label is given)
export function shown() {
  const out = new Map();
  const add = (l, n) => { if (typeof l === 'string' && l) (out.get(l) || out.set(l, new Set()).get(l)).add(String(n)); };
  const walk = (o, key, param) => {
    if (Array.isArray(o)) return o.forEach(v => walk(v, ''));
    if (!o || typeof o !== 'object') return;
    const name = o.name || o.field || key || o.id || '';
    if (o.label) { add(o.label, name); if (param) add(bare(o.label), name); } else if (o.name && ('address' in o || 'register' in o || 'data_type' in o)) add(o.description, name);
    if (isRow(o)) add(o.label || o.description, ANY);
    for (const [k, v] of Object.entries(o)) if (key === 'params' || k !== 'notes') walk(v, k, key === 'params');
  };
  walk(json('config/selected_registers.example.json'), '');
  for (const t of templates()) walk(t, '');
  for (const [n, d] of Object.entries(canonical())) add(d, n);
  return out;
}

// the words of enums, the names of bits, and the sentences: what the templates hold of each
export function spoken() {
  const values = new Set(), texts = new Set();
  const walk = o => {
    if (Array.isArray(o)) return o.forEach(walk);
    if (!o || typeof o !== 'object') return;
    for (const [k, v] of Object.entries(o)) {
      if (k === 'enum' || k === 'bits') for (const x of Object.values(v || {})) values.add(typeof x === 'string' ? x : x?.label || x?.name || '');
      else if (k === 'poll_groups') for (const g of Object.values(v || {})) texts.add(g?.description || '');
      else if (k === 'notes' && Array.isArray(v)) for (const n of v) texts.add(n?.text || '');
      else if (k === 'hint' && typeof v === 'string') texts.add(v);
      else if (k === 'rules' && Array.isArray(v)) for (const r of v) texts.add(r?.description || '');
      else walk(v);
    }
  };
  for (const t of templates()) { walk(t); texts.add(t.description || ''); }
  const src = readFileSync(new URL('multibus/core/expressions.py', ROOT), 'utf8').split('PRESETS = [')[1].split('\n]')[0].replace(/"\s*\n\s*"/g, '');
  for (const m of src.matchAll(/"(?:label|hint)": "([^"]*)"/g)) texts.add(m[1]);
  for (const m of readFileSync(new URL('multibus/core/config/__init__.py', ROOT), 'utf8').matchAll(/PollGroup\(interval=\d+, description="([^"]*)"/g)) texts.add(m[1]);
  values.delete(''); texts.delete('');
  return { values, texts };
}

// a description, sentence by sentence; '' when one of them has no words yet
const SENTENCE = /(\n\n|(?<=\.) (?=[A-Z0-9`(]))/;
export const sentences = s => s.split(SENTENCE).filter((_, i) => i % 2 === 0);
const aboutSaid = (s, about) => {
  const parts = s.split(SENTENCE);
  return parts.every((x, i) => i % 2 || about[x]) ? parts.map((x, i) => (i % 2 ? x : about[x])).join('') : '';
};

export function build(code, known, knownValue) {
  const hand = json(`tools/e2e/labels/${code}.json`), at = `tools/e2e/labels/about/${code}.json`;
  const about = existsSync(new URL(at, ROOT)) ? json(at) : {};
  const groups = new Map(), left = [], used = new Set();
  const folded = new Map(Object.keys(hand.labels).filter(k => k.includes('#')).map(k => [fold(k), k]));
  const say = l => {
    const k = Object.hasOwn(hand.labels, l) ? l : folded.get(fold(l));
    if (k === undefined) return compose(l, code);
    used.add(k);
    return fill(k === l ? hand.labels[k] : fold(hand.labels[k]), digits(l));
  };
  const nameForm = (n, nums) => n.replace(/\[\d+\]/g, '[*]').replace(/\d+/g, d => { const i = nums.indexOf(d), j = nums.indexOf(String(+d + 1)); return i >= 0 ? `{${i}}` : j >= 0 ? `{${j}-}` : d; });
  const all = shown();
  for (const [l, names] of all) {
    if (known(l)) continue;
    const ro = say(l);
    if (!ro) { left.push(l); continue; }
    if (ro === l) continue;                          // the same in both languages
    const k = fold(l);
    (groups.get(k) || groups.set(k, []).get(k)).push([l, ro, names]);
  }
  const labels = {};
  for (const [k, rows] of groups) {
    const word = fold(rows[0][1]), one = rows.every(([l, ro]) => fill(word, digits(l)) === ro);
    for (const [l, ro, names] of rows) {
      const e = labels[one ? k : l] ||= [one ? word : ro, []];
      for (const n of names) { const f = nameForm(n, digits(l)); if (!e[1].includes(f)) e[1].push(f); }
    }
  }
  const { values, texts } = spoken(), out = { labels, values: {}, texts: {} }, leftValues = [], leftTexts = [];
  const low = new Map(Object.entries(hand.values).map(([a, b]) => [a.toLowerCase(), b]));
  for (const v of values) {
    if (knownValue(v)) continue;
    const ro = hand.values[v] ?? hand.values[fold(v)] ?? low.get(v.toLowerCase());
    if (!ro) leftValues.push(v); else { const w = fill(ro, digits(v)); if (w !== v) out.values[v] = w; }
  }
  for (const t of texts) {
    const ro = hand.texts[t] || aboutSaid(t, about);
    if (!ro) leftTexts.push(t); else if (ro !== t) out.texts[textKey(t)] = ro;
  }
  const sorted = o => Object.fromEntries(Object.entries(o).sort(([a], [b]) => (a < b ? -1 : 1)));
  for (const e of Object.values(labels)) e[1].sort();
  return { terms: { labels: sorted(labels), values: sorted(out.values), texts: sorted(out.texts) }, left, leftValues, leftTexts, all,
           spare: Object.keys(hand.labels).filter(k => !used.has(k)) };
}

// one entry on a line, so that a change is read in a diff
export const termsText = t => `{\n${Object.entries(t).map(([k, o]) => `${JSON.stringify(k)}:{\n${Object.entries(o).map(([a, b]) => `${JSON.stringify(a)}:${JSON.stringify(b)}`).join(',\n')}\n}`).join(',\n')}\n}\n`;
export const languages = () => readdirSync(new URL('tools/e2e/labels/', ROOT)).filter(f => f.endsWith('.json')).map(f => f.slice(0, -5)).filter(c => existsSync(new URL(`ui/languages/${c}.json`, ROOT)));
