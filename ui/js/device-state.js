/* Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
 * Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>
 * SPDX-License-Identifier: AGPL-3.0-or-later
 */
// One device state — its level, its shape and its word — for every page
// (ADR-0054). Pure: no DOM, no fetch; the pages paint what it returns and
// Node tests it directly. Nothing else in ui/js maps a health word to a
// colour. Plurals stay with the caller (no tn here).
(function (root) {
    'use strict';

    // level: critical | warning | neutral | ok. The icon is the shape: the
    // state reads without colour (a colour-blind eye, a print, grey scale).
    const STATES = {
        down:         { level: 'critical', icon: 'bi-x-octagon-fill',             en: 'Not responding' },
        partial:      { level: 'warning',  icon: 'bi-exclamation-triangle-fill',  en: 'Partly answering' },
        slow:         { level: 'warning',  icon: 'bi-exclamation-triangle-fill',  en: 'Slow' },
        reconnecting: { level: 'warning',  icon: 'bi-arrow-repeat',               en: 'Reconnecting' },
        stale:        { level: 'warning',  icon: 'bi-hourglass-bottom',           en: 'Stale data' },
        degraded:     { level: 'warning',  icon: 'bi-exclamation-triangle-fill',  en: 'Degraded' },
        asleep:       { level: 'neutral',  icon: 'bi-moon-fill',                  en: 'Asleep' },
        standby:      { level: 'neutral',  icon: 'bi-pause-circle',               en: 'Standby' },
        disabled:     { level: 'neutral',  icon: 'bi-dash-circle',                en: 'Disabled' },
        idle:         { level: 'neutral',  icon: 'bi-circle',                     en: 'Nothing to read' },
        ok:           { level: 'ok',       icon: 'bi-check-circle-fill',          en: 'Reading' },
    };
    const LEVEL_RANK = { critical: 3, warning: 2, neutral: 1, ok: 0 };
    const CAUSES = ['partial', 'slow', 'reconnecting'];

    const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g,
        c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

    /**
     * The state of a device row from any feed (/api/status, /api/devices,
     * /api/fleet): enabled, asleep, the standby role, the health word
     * (`health` before `data_health`: the gated one) and its cause.
     * opts: {standby, slow} — slow: the Status page's latency streak.
     */
    function of(d, opts) {
        d = d || {};
        opts = opts || {};
        if (d.enabled === false) return 'disabled';
        if (d.asleep) return 'asleep';
        if (opts.standby) return 'standby';
        const h = String(d.health || d.data_health || 'idle');
        if (h === 'degraded') return CAUSES.includes(d.health_cause) ? d.health_cause : 'degraded';
        if (h === 'ok') return opts.slow ? 'slow' : 'ok';
        return STATES[h] ? h : 'idle';
    }

    // Do a device's value alarms count? One rule for the dashboard and Status.
    // Not for one that is not read on purpose: an inverter whose last value of
    // the day crossed a limit is no alarm all night. A device that is down
    // keeps its alarm beside its state (two facts, ADR-0054).
    const alarmsCount = (d, opts) => !['disabled', 'asleep', 'standby'].includes(of(d, opts));

    const get = key => STATES[key] || STATES.idle;
    const level = key => get(key).level;
    const icon = key => get(key).icon;
    const rank = key => LEVEL_RANK[level(key)];
    // t(key, default) — the page's translator; without one, the English word
    const word = (key, t) => {
        const k = STATES[key] ? key : 'idle';
        return t ? t('state.' + k, STATES[k].en) : STATES[k].en;
    };
    // the worst of several states (an installation's units): a problem first;
    // a neutral state (asleep, disabled) never hides a unit that reads — it
    // only speaks when nothing else does
    const WORST = { critical: 3, warning: 2, ok: 1, neutral: 0 };
    const worst = keys => (keys || []).reduce((a, b) => (a == null || WORST[level(b)] > WORST[level(a)] ? b : a), null) || 'ok';

    /** A chip: shape + word, for lists and headers. opts.label replaces the
     *  word (a device measured by meters: "Its meters are not reporting");
     *  opts.extra is appended to the tooltip. */
    function chip(key, t, opts) {
        opts = opts || {};
        const k = STATES[key] ? key : 'idle';
        const w = opts.label || word(k, t);
        const tip = opts.extra ? `${w} · ${opts.extra}` : w;
        return `<span class="state-chip st-lv-${level(k)}" data-state="${k}" title="${esc(tip)}">`
            + `<i class="bi ${icon(k)}" aria-hidden="true"></i><span class="state-chip-w">${esc(w)}</span></span>`;
    }

    /** A dot for dense rows: the shape alone, coloured; its word is the
     *  accessible name and the tooltip. opts.decorative: the word is shown
     *  beside it — hidden from assistive tech, so it is not said twice. */
    function dot(key, t, opts) {
        opts = opts || {};
        const k = STATES[key] ? key : 'idle';
        const w = opts.label || word(k, t);
        const tip = opts.extra ? `${w} · ${opts.extra}` : w;
        const a11y = opts.decorative ? ' aria-hidden="true"' : ` role="img" aria-label="${esc(w)}"`;
        return `<i class="state-dot bi ${icon(k)} st-lv-${level(k)}" data-state="${k}"${a11y} title="${esc(tip)}"></i>`;
    }

    const api = { STATES, LEVEL_RANK, of, alarmsCount, level, icon, rank, word, worst, chip, dot };
    if (typeof module !== 'undefined' && module.exports) module.exports = api;
    else root.DeviceState = api;
})(typeof window !== 'undefined' ? window : globalThis);
