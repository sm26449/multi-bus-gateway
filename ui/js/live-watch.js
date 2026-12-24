/* Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
 * Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>
 * SPDX-License-Identifier: AGPL-3.0-or-later
 */
// Is the live socket still answering? (ADR-0061) Pure: no DOM, no socket, no
// clock of its own — the page ticks it every TICK_S and does what it answers;
// Node tests it directly. A frozen gateway or a dead path never closes the
// socket, so silence is judged here: quiet for QUIET_S → ask; nothing within
// ANSWER_S of the question → lost. Times are in seconds.
(function (root) {
    'use strict';

    const TICK_S = 2;
    const CONNECT_S = 10;       // a handshake nobody answers
    const QUIET_S = 10;         // no frame for this long: ask
    const ANSWER_S = 10;        // …and this long for any frame back
    const GAP_S = 6;            // the page's own timer slept (tab, lid)

    const start = now => ({ open: false, since: now, heard: now, asked: null, tick: now });
    const opened = (w, now) => { w.open = true; heard(w, now); };
    const heard = (w, now) => { w.heard = now; w.asked = null; };

    /** 'ok' | 'probe' (send a ping now) | 'lost' */
    function tick(w, now) {
        const slept = now - w.tick > GAP_S;
        w.tick = now;
        if (!w.open) {
            // a clock that did not run proves nothing: the wait starts again
            if (slept) { w.since = now; return 'ok'; }
            return now - w.since >= CONNECT_S ? 'lost' : 'ok';
        }
        if (now - w.heard < QUIET_S) return 'ok';
        if (w.asked === null || slept) { w.asked = now; return 'probe'; }
        return now - w.asked >= ANSWER_S ? 'lost' : 'ok';
    }

    const api = { TICK_S, start, opened, heard, tick };
    if (typeof module !== 'undefined' && module.exports) module.exports = api;
    else root.LiveWatch = api;
})(typeof window !== 'undefined' ? window : globalThis);
