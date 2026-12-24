// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
//
// When a silent socket is called lost (ui/js/live-watch.js), with no browser.
//
//   node tools/e2e/live_watch_model_test.mjs
import { createRequire } from 'module';
const require = createRequire(import.meta.url);
const W = require('../../ui/js/live-watch.js');

let failed = 0, n = 0;
const check = (name, cond, extra = '') => {
  n++; if (!cond) failed++;
  console.log(`${cond ? 'PASS' : 'FAIL'} ${name}${!cond ? ' — ' + JSON.stringify(extra) : ''}`);
};
// ticks every 2 s from t0 to t1; what came back other than 'ok', with its time
const walk = (w, t0, t1, on = () => {}) => {
  const out = [];
  for (let t = t0; t <= t1; t += 2) { const a = W.tick(w, t); if (a !== 'ok') { out.push([t, a]); on(t, a, w); } if (a === 'lost') break; }
  return out;
};

{ // frames keep coming: nothing is asked
  const w = W.start(0); W.opened(w, 1);
  let odd = 0;
  for (let t = 2; t < 120; t += 2) { W.heard(w, t - 1); if (W.tick(w, t) !== 'ok') odd++; }
  check('a busy socket is never probed', odd === 0, odd);
}
{ // frozen: one probe, then lost, within 25 s of the last frame
  const w = W.start(0); W.opened(w, 0);
  const seq = walk(w, 2, 60);
  check('silence: probed once, then lost', seq.map(x => x[1]).join() === 'probe,lost', seq);
  check('lost within 25 s of the last frame', seq.at(-1)[0] <= 25, seq);
}
{ // a quiet gateway that answers the probe is alive
  const w = W.start(0); W.opened(w, 0);
  const seq = walk(w, 2, 300, (t, a, x) => { if (a === 'probe') W.heard(x, t + 0.1); });
  check('a quiet gateway that answers stays connected', seq.length > 5 && seq.every(x => x[1] === 'probe'), seq);
}
{ // the lid was closed for an hour: probe first, never lost from a stopped clock
  const w = W.start(0); W.opened(w, 0); W.tick(w, 2);
  check('after sleep: probed, not lost', W.tick(w, 3600) === 'probe');
  W.heard(w, 3600.2);
  check('…and alive when it answers', W.tick(w, 3602) === 'ok');
}
{ // a probe was out when the page slept: asked again
  const w = W.start(0); W.opened(w, 0);
  walk(w, 2, 12);
  check('a probe older than the sleep is asked again', W.tick(w, 900) === 'probe');
  check('…and an unanswered one is lost', walk(w, 902, 960).map(x => x[1]).join() === 'lost');
}
{ // background tab: one tick a minute, frames arriving between
  const w = W.start(0); W.opened(w, 0);
  let lost = 0;
  for (let t = 60; t < 1200; t += 60) { const a = W.tick(w, t); if (a === 'lost') lost++; if (a === 'probe') W.heard(w, t + 0.2); }
  check('a throttled background tab is not lost', lost === 0, lost);
}
{ // a handshake nobody answers
  const w = W.start(0);
  check('still connecting after 10 s is lost', walk(w, 2, 60).map(x => x[1]).join() === 'lost');
}
console.log(`\n${n - failed}/${n} passed`);
process.exit(failed ? 1 : 0);
