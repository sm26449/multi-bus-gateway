// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
//
// A power analyser names over two thousand registers by putting a few parts together:
// "Max. values of mean val., crest factor, U L1-N". Here the same parts are put together in
// Romanian. A name with a part that is not known gives '', and stays as it is.
const MONTHS = { jan: 'ianuarie', feb: 'februarie', mar: 'martie', apr: 'aprilie', may: 'mai', jun: 'iunie', jul: 'iulie', aug: 'august', sep: 'septembrie', oct: 'octombrie', nov: 'noiembrie', dec: 'decembrie' };
const month = (m, even) => MONTHS[m.slice(0, 3).toLowerCase()] && [MONTHS[m.slice(0, 3).toLowerCase()], even.toLowerCase() === 'even' ? 'an par' : 'an impar'];
const UI = { u: 'tensiune', i: 'curent' };
const PHASE = String.raw`L\d(?:-(?:N|L\d)|\.\.L\d)?`;
const cap = s => s && s[0].toUpperCase() + s.slice(1);

// what is measured; the ones in BOTH exist for voltage and for current
const ONE = {
  voltage: 'tensiune', 'k-factor': 'factor K', 'distortion power factor': 'factor de putere de distorsiune',
  'positive sequence': 'componenta directă', 'negative sequence': 'componenta inversă', 'zero sequence': 'componenta homopolară',
  'positive sequence current': 'componenta directă, curent', 'negative sequence current': 'componenta inversă, curent', 'zero sequence current': 'componenta homopolară, curent',
  'power factor': 'factor de putere', 'reactive power': 'putere reactivă', 'real power': 'putere activă', 'apparent power': 'putere aparentă', 'apparent current': 'curent aparent',
  'unsymmetrical current': 'dezechilibru de curent', 'unsymmetrical voltage': 'dezechilibru de tensiune', 'phase conductor voltage': 'tensiune de linie',
  'phase conductor voltage real part': 'tensiune de linie, partea reală', 'phase conductor voltage imaginary part': 'tensiune de linie, partea imaginară',
  'current real part': 'curent, partea reală', 'current imaginary part': 'curent, partea imaginară', 'voltage real part': 'tensiune, partea reală', 'voltage imaginary part': 'tensiune, partea imaginară',
  'total demand distortion': 'TDD (distorsiune totală raportată la cerere)', 'measured frequency': 'frecvență măsurată', 'nominal frequency': 'frecvență nominală', 'internal temperature': 'temperatură internă',
};
const BOTH = {
  '': '', voltage: '', 'crest factor of the voltage': 'factor de creastă, ', 'crest factor': 'factor de creastă, ', harmonic: 'armonică, ', interharmonic: 'interarmonică, ', interharmonics: 'interarmonice, ', thd: 'THD ', zhd: 'interarmonice ZHD, ',
  'over difference': 'supradeviație, ', 'under difference': 'subdeviație, ', 'peak value negative': 'valoare de vârf negativă, ', 'peak value positive': 'valoare de vârf pozitivă, ',
  'peak-peak value': 'valoare vârf la vârf, ', 'ripple control signal': 'semnal de telecomandă centralizată, ',
};
const TAIL = [[/\s*Mean values \(float type\)$/, ' (valori medii, float)'], [/\s*Minimum values time stamp \(uint type\)$/, ' (valori minime, uint)'],
  [/\s*Measured values \(200ms measuring window\)$/, ' (fereastră de măsurare de 200ms)'], [/,?\s*\(61000-4-30\)?$/, ' (61000-4-30)'], [/\s*\(fundamental comp\.\)$/, ', fundamentală']];

function quantity(s) {
  let tail = '';
  for (const [re, ro] of TAIL) if (re.test(s)) { s = s.replace(re, ''); tail = ro + tail; }
  let m = s.match(/^(mains frequency reactive power )?(vector )?sum\b([;,]?)\s*(.+)$/i);
  if (m) return (m[1] ? 'suma puterii reactive pe fundamentală; ' : m[2] ? 'suma vectorială; ' : 'suma; ') + m[4] + tail;
  if ((m = s.match(/^input (\d+), (.+)$/i))) { const q = /^measured value$/i.test(m[2]) ? 'valoare măsurată' : quantity(m[2]); return q && `intrarea ${m[1]}, ${q}${tail}`; }
  if ((m = s.match(new RegExp(`^current flicker (Pf\\d+), (${PHASE})$`, 'i')))) return `flicker momentan ${m[1]}, ${m[2]}${tail}`;
  m = s.match(new RegExp(`^(.*?)[\\s,;.]*(?:(?<![A-Za-z])([UI])[\\s,]+)?(${PHASE})?$`, 'i'));
  if (!m) return '';
  const what = m[1].toLowerCase().replace(/[\s,;.]+/g, ' ').trim().replace(/^peak val\b/, 'peak value').replace(/\bneg$/, 'negative').replace(/\bpos$/, 'positive')
    .replace(/^(?:inter)?harmonics? (thd|zhd)$/, '$1');
  const word = m[2] ? what in BOTH && BOTH[what] + UI[m[2].toLowerCase()] : ONE[what];
  return word ? word + (m[3] ? ' ' + m[3] : '') + tail : '';
}

const PREFIX = [
  [/^Averaging time, /, 'Timp de mediere, '], [/^Mean value, /, 'Valoare medie, '], [/^Max\. values of mean val\.,? /, 'Maximul valorilor medii, '],
  [/^Max\. value,? /, 'Valoare maximă, '], [/^Min\. value,? /, 'Valoare minimă, '], [/^Time of max\. val\. of mean val\., /, 'Ora maximului valorilor medii, '],
  [/^Time of max\. val\. \(UTC\), /, 'Ora maximului (UTC), '], [/^Time of min\. val\. \(UTC\), /, 'Ora minimului (UTC), '],
];
const ENERGY = { real: 'activă', reactive: 'reactivă', reaktive: 'reactivă', apparent: 'aparentă' };
const WAY = { consumed: 'consumată', delivered: 'livrată', inductive: 'inductivă', capacitive: 'capacitivă' };
const NET = 'netă (cu semn: scade când energia curge înapoi)';

function romanian(l) {
  for (const [re, ro] of PREFIX) if (re.test(l)) { const q = quantity(l.replace(re, '')); return q && ro + q; }
  let m, d;
  if ((m = l.match(/^(?:Varh )?(Real|Reactive|Apparent) energy, month high, (\w+)\.?, (even|uneven) year$/)) && (d = month(m[2], m[3]))) return `Energie ${ENERGY[m[1].toLowerCase()]}, maximul lunii ${d.join(', ')}`;
  if ((m = l.match(/^EMAX, (\d+)minutes month (\d)(?:st|nd|rd) high, (\w+)\.?, (even|uneven) year$/)) && (d = month(m[3], m[4]))) return `EMAX, ${m[1]} min, maximul ${m[2]} al lunii ${d.join(', ')}`;
  if ((m = l.match(/^Time of (\d+)min\. month (\d)(?:st|nd|rd) high \(UTC\), (\w+)\.?, (even|uneven) year$/)) && (d = month(m[3], m[4]))) return `Ora pe ${m[1]} min, maximul ${m[2]} al lunii ${d[0]} (UTC), ${d[1]}`;
  if ((m = l.match(/^Year, real energy, bar graph, (\w+)\.?, (even|uneven) year$/)) && (d = month(m[1], m[2]))) return `Energie activă pe an, grafic cu bare, ${d.join(', ')}`;
  if ((m = l.match(new RegExp(`^(\\d+)\\. Harmonic U (${PHASE})$`)))) return `Armonica ${m[1]}, tensiune ${m[2]}`;
  if ((m = l.match(new RegExp(`^Harmonic ([PQ]) (${PHASE})$`)))) return `Armonică, putere ${m[1] === 'P' ? 'activă' : 'reactivă'} ${m[2]}`;
  if ((m = l.match(/^TDD, total demand distortion, (IL\d)$/))) return `TDD, distorsiune totală raportată la cerere, ${m[1]}`;
  if ((m = l.match(new RegExp(`^(Real|Rea[ck]tive|Apparent) energy (${PHASE})( \\(fundamental comp\\.\\))?(?:, (consumed|delivered|inductive|capacitive|net \\(signed: falls when energy flows back\\))(?:, rate (\\d+))?)?$`, 'i'))))
    return `Energie ${ENERGY[m[1].toLowerCase()]} ${m[2]}${m[3] ? ', fundamentală' : ''}${m[4] ? ', ' + (WAY[m[4]] || NET) : ''}${m[5] ? ', tarif ' + m[5] : ''}`;
  if ((m = l.match(new RegExp(`^(Real|Reactive) energy, (inductive|capacitive), (${PHASE}) \\(fundamental comp\\.\\)$`)))) return `Energie ${ENERGY[m[1].toLowerCase()]} ${WAY[m[2]]}, ${m[3]}, fundamentală`;
  return cap(quantity(l));
}

const LANGUAGES = { ro: romanian };
export const compose = (label, code) => (LANGUAGES[code] ? LANGUAGES[code](label) : '');
