// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
/*
 * The installation check (ADR-0094): what each meter's own values say about its wiring and settings, and whether
 * solar, grid, battery and consumption fit together. The gateway finds (commissioning/install_check.py), the
 * words are here: what was seen, and what it usually is.
 */
Object.assign(JanitzaMonitor.prototype, {

    async renderInstallCheckPage() { await this.loadInstallCheck(); },

    async loadInstallCheck() {
        const el = document.getElementById('installCheckContent');
        if (!el) return;
        const run = this._icRun = (this._icRun || 0) + 1;
        if (!this._icData) el.innerHTML = `<p class="field-hint">${this._esc(this.t('common.loading', 'Loading…'))}</p>`;
        let got;
        try { got = await this._getJson('/api/install-check', 30000); }
        catch (e) {
            if (run !== this._icRun) return;
            el.innerHTML = this._loadFailed(this.t('icheck.loadFailed', 'The installation could not be checked'), e,
                `<button type="button" class="btn btn-ghost btn-sm" ${this._act('loadInstallCheck', [])}>${this._esc(this.t('common.retry', 'Try again'))}</button>`);
            return;
        }
        if (run !== this._icRun || this.currentPage !== 'check') return;
        this._icData = got;
        this._icOpen = new Map();
        // the history one device at a time: the page fills in as it is answered, and asks no more once it is left
        const todo = got.devices.filter(d => d.counters);
        todo.forEach(d => { d.waiting = true; });
        this._paintInstallCheck();
        for (const [i, d] of todo.entries()) {
            this._icSay(this.t('icheck.reading', 'Comparing the energy counters with the power of the last day: {n} of {all}', { n: i + 1, all: todo.length }));
            let f;
            try { f = await this._getJson('/api/install-check/counters?device=' + encodeURIComponent(d.id), 60000); }
            catch (e) { f = { code: 'counters_failed', level: 'info' }; }
            if (run !== this._icRun || this.currentPage !== 'check') return;
            d.waiting = false;
            d.found.push(f);
            this._paintInstallCheck();
        }
        this._icSay('');
    },

    _icSay(text) { const e = document.getElementById('installCheckNow'); if (e) e.textContent = text; },

    _icLevel(d) {
        const has = l => d.found.some(f => f.level === l);
        return d.state === 'failed' ? 'look' : has('wrong') ? 'wrong' : has('look') ? 'look' : has('ok') ? 'ok' : 'info';
    },

    _paintInstallCheck() {
        const el = document.getElementById('installCheckContent'), data = this._icData;
        if (!el || !data) return;
        const t = (k, d, p) => this._esc(this.t(k, d, p)), RANK = ['wrong', 'look', 'ok', 'info'];
        const devs = data.devices.map(d => ({ d, level: this._icLevel(d) }))
            .sort((a, b) => RANK.indexOf(a.level) - RANK.indexOf(b.level) || a.d.name.localeCompare(b.d.name));
        const focus = document.activeElement && document.activeElement.closest('#installCheckContent details[data-dev]');
        const kept = focus && focus.dataset.dev;
        const n = l => devs.filter(x => x.level === l).length + (data.place.some(f => f.level === l) ? 1 : 0);
        const sum = [n('wrong') && t('icheck.nWrong', 'Wrong: {n}', { n: n('wrong') }), n('look') && t('icheck.nLook', 'To look at: {n}', { n: n('look') }),
            n('ok') && t('icheck.nOk', 'Fits: {n}', { n: n('ok') })].filter(Boolean).join(' · ');
        el.innerHTML = `<div class="points-head"><p class="field-hint" role="status">${sum || t('icheck.nothing', 'Nothing could be judged yet')} · ${this._esc(this._pointWhen(data.ts))}</p></div>
            <section class="settings-card ic-place" aria-labelledby="icPlace"><h3 id="icPlace">${t('icheck.place', 'The place as a whole')}</h3>${this._icList(data.place)}
                ${data.place.some(f => ['place_unset', 'place_unsaid'].includes(f.code)) ? `<a class="btn btn-ghost btn-sm" href="#/dashboard">${t('icheck.toDashboard', 'Open the dashboard')}</a>` : ''}</section>
            ${devs.length ? devs.map(({ d, level }) => `<details class="dev-section points-dev" data-dev="${this._esc(d.id)}"${(this._icOpen.get(d.id) ?? ['wrong', 'look'].includes(level)) ? ' open' : ''}>
                <summary><i aria-hidden="true" class="bi bi-chevron-right"></i> <span class="points-name">${this._esc(d.name)}</span> ${this._icBadge(level, d)}</summary>
                <div class="points-rows">${this._icState(d)}${this._icList(d.found)}${d.waiting ? `<p class="field-hint">${t('icheck.waiting', 'The energy counters: being compared…')}</p>` : ''}
                    <p><a href="#/devices/${encodeURIComponent(d.id)}">${t('icheck.open', 'Open the device')}</a></p></div></details>`).join('')
              : this._emptyState({ icon: 'bi-clipboard-check', title: this.t('icheck.none', 'Nothing to check'), body: this.t('icheck.noneBody', 'No device reads the voltage, the current or the power of an AC circuit.') })}`;
        el.querySelectorAll('details[data-dev]').forEach(x => x.addEventListener('toggle', () => this._icOpen.set(x.dataset.dev, x.open)));
        if (kept) { const x = [...el.querySelectorAll('details[data-dev]')].find(y => y.dataset.dev === kept); if (x) x.querySelector('summary').focus({ preventScroll: true }); }
    },

    _icBadge(level, d) {
        const [cls, icon, txt] = { wrong: ['error', 'x-lg', this.t('icheck.wrong', 'something is wrong')], look: ['warn', 'question-diamond', this.t('icheck.look', 'to look at')],
            ok: ['ok', 'check-lg', this.t('icheck.ok', 'fits')], info: ['info', 'dash', this.t('icheck.info', 'not judged')] }[level];
        if (d && d.state === 'failed') return `<span class="st-badge st-warn">${this._esc(this.t('icheck.failed', 'could not be checked'))}</span>`;
        return `<span class="st-badge st-${cls}"><i aria-hidden="true" class="bi bi-${icon}"></i> ${this._esc(txt)}</span>`;
    },

    _icState(d) {
        const txt = { asleep: this.t('icheck.asleep', 'It is asleep: the sun is down. Check again by day.'), silent: this.t('icheck.silent', 'No recent value: it does not answer now, or it is just starting.'),
            failed: this.t('icheck.failedBody', 'Its list of measurements could not be read. The log of the gateway says why.') }[d.state];
        return txt ? `<p class="field-hint">${this._esc(txt)}</p>` : !d.found.length && !d.waiting ? `<p class="field-hint">${this._esc(this.t('icheck.idle', 'Too little runs through it now to judge the wiring. Check again under load.'))}</p>` : '';
    },

    _icList(found) {
        const RANK = ['wrong', 'look', 'ok', 'info'];
        return found.length ? `<ul class="ic-list">${[...found].sort((a, b) => RANK.indexOf(a.level) - RANK.indexOf(b.level)).map(f => {
            const [what, why] = this._icWords(f);
            return `<li>${this._icBadge(f.level) } <div><b>${this._esc(what)}</b>${why ? `<p>${this._esc(why)}</p>` : ''}</div></li>`;
        }).join('')}</ul>` : '';
    },

    // what was seen, and what it usually is
    _icWords(f) {
        const t = (k, d, p) => this.t('icheck.' + k, d, p), num = x => Number(x).toLocaleString(this._loc(), { maximumFractionDigits: 2 });
        const list = x => (x || []).join(', '), role = r => ({ solar: this.t('icheck.solar', 'solar'), grid: this.t('icheck.grid', 'grid'), battery: this.t('icheck.battery', 'battery') }[r] || r);
        const kwh = { counted: num(f.counted), power: num(f.power), hours: num(f.hours) };
        const W = {
            no_voltage: () => [t('noVoltage', 'No phase has voltage'), t('noVoltageWhy', 'The circuit is switched off, the meter\'s voltage inputs are not connected, or their fuse is out.')],
            phase_missing: () => [t('phaseMissing', '{phase} has no voltage: {v} V', { phase: f.phase, v: num(f.v) }), t('phaseMissingWhy', 'A fuse of that voltage input, a loose wire, or a phase that is really gone. On a single-phase circuit, remove the measurements of the other phases.')],
            one_phase: () => [t('onePhase', 'Only {phase} has voltage', { phase: f.phase }), t('onePhaseWhy', 'Right for a three-phase meter on a single-phase circuit. On a three-phase one, two fuses of the voltage inputs are out or two wires are loose.')],
            voltage_unusual: () => [t('voltageUnusual', '{phase}: an unusual voltage, {v} V', { phase: f.phase, v: num(f.v) }), t('voltageUnusualWhy', 'Not 120, 230 or 277 V. When the phases differ much, the neutral is loose. When all say about 400 V, the device gives the voltage between phases under this name. Behind voltage transformers, their ratio has to be set in the meter.')],
            same_phase: () => [t('samePhase', 'Two voltage inputs on one phase: {pair} is {v} V', { pair: f.pair, v: num(f.v) }), t('samePhaseWhy', 'Between two phases there must be about 1.73 times the phase voltage. The two inputs are connected to the same wire: power and energy of that phase are wrong.')],
            line_voltage: () => [t('lineVoltage', '{pair} is {v} V, about {expected} V would fit', { pair: f.pair, v: num(f.v), expected: num(f.expected) }), t('lineVoltageWhy', 'The neutral of the meter is loose or on a phase, or the network is not three-phase.')],
            voltages_fit: () => [f.lines ? t('voltagesFitLines', 'The voltages fit, also between phases') : t('voltagesFit', 'The voltages fit'), ''],
            power_above_apparent: () => [t('powerAbove', '{phases}: more power than voltage × current can give ({w} W against {va} VA)', { phases: list(f.phases), w: num(f.w), va: num(f.va) }),
                t('powerAboveWhy', 'Physically not possible: the current or the power has a wrong scale. Usually the ratio of the current transformers was set in one place only, or a measurement has the wrong scale in its template.')],
            low_factor: () => [t('lowFactor', '{phases}: little power for so much current (factor {factor})', { phases: list(f.phases), factor: num(f.factor) }),
                t('lowFactorWhy', 'Usually a current clamp on another phase than its voltage: compare the clamps with the voltage inputs, one by one. It is right for motors running empty, for inverters and chargers at rest, and for a transformer without load. It is also right at the grid connection while a battery holds the exchange near zero.')],
            powers_fit: () => [t('powersFit', '{phases}: the power fits the voltage and the current', { phases: list(f.phases) }), ''],
            mixed_signs: () => [t('mixedSigns', 'Export on {out}, import on {into}', { out: list(f.out), into: list(f.into) }),
                t('mixedSignsWhy', 'Usually a current clamp put on the wrong way round. It is right where a single-phase inverter feeds that phase: then it is so only while the inverter works.')],
            sum_differs: () => [t('sumDiffers', 'The total is {total} W, the phases together {phases} W', { total: num(f.total), phases: num(f.phases) }),
                t('sumDiffersWhy', 'The three are not read at the same moment, so look twice. If it stays: a wrong scale or a wrong register for one of them.')],
            sum_fits: () => [t('sumFits', 'The total is the sum of the phases'), ''],
            frequency_unusual: () => [t('frequency', 'An unusual frequency: {hz} Hz', { hz: num(f.hz) }), t('frequencyWhy', 'Look at the type and the scale of this measurement.')],
            counters_fit: () => [t('countersFit', 'The energy counters follow the power: {counted} kWh counted, {power} kWh from the power, in {hours} h', kwh), ''],
            counters_turned: () => [t('countersTurned', 'The energy counters run the other way: {counted} kWh counted, {power} kWh from the power, in {hours} h', kwh),
                t('countersTurnedWhy', 'Import and export are changed over, or this meter shows export as positive. The second is right if the sign is set so on the dashboard. Look at which of the two the meter\'s own display shows as import.')],
            counters_stand: () => [t('countersStand', 'The energy counter stands still: {counted} kWh counted, {power} kWh from the power, in {hours} h', kwh),
                t('countersStandWhy', 'A wrong register, a counter of another tariff, or a scale that is far too small.')],
            counters_scale: () => [f.times ? t('countersTimes', 'The energy counters and the power differ {times} times: {counted} kWh counted, {power} kWh from the power, in {hours} h', { ...kwh, times: num(f.times) })
                : t('countersScale', 'The energy counters and the power do not fit: {counted} kWh counted, {power} kWh from the power, in {hours} h', kwh),
                t('countersScaleWhy', 'The unit or the scale of one of them is wrong (Wh or kWh), or the ratio of the current transformers is applied to one and not to the other. Compare both with the meter\'s display.')],
            counters_wait: () => [t('countersWait', 'The energy counters could not be judged'), t('countersWaitWhy', 'It needs three hours of history and enough energy in one direction: half a kilowatt-hour, more for a counter that shows whole kilowatt-hours. Check again tomorrow.')],
            counters_failed: () => [t('countersFailed', 'The history could not be read'), t('countersFailedWhy', 'InfluxDB did not answer. Check again later.')],
            solar_negative: () => [t('solarNegative', 'Solar takes {w} W instead of giving', { w: num(Math.abs(f.w)) }), t('solarNegativeWhy', 'The sign of the solar source is set the other way on the dashboard, or its clamp is turned round.')],
            load_negative: () => [t('loadNegative', 'The consumption comes out below zero: {w} W', { w: num(f.w) }),
                f.would && f.would.length ? t('loadNegativeWould', 'It would make sense with the sign of one of these turned round: {roles}. Look first at the meter you trust least, then at its sign in the dashboard\'s settings.', { roles: f.would.map(role).join(', ') })
                    : t('loadNegativeWhy', 'Solar + grid − battery cannot be below zero. A meter is missing, is counted twice, or sits in another place than was set.')],
            load_fits: () => [t('loadFits', 'Nothing speaks against the signs of solar, grid and battery: {w} W used now', { w: num(f.w) }), t('loadFitsWhy', 'Compare this consumption with what you know is running: one that is far too high also means a wrong sign. Check again at noon and in the evening.')],
            balance_fits: () => [t('balanceFits', 'What comes in is what is used'), ''],
            balance_differs: () => [t('balanceDiffers', 'What comes in and what is used differ by {w} W', { w: num(f.w) }), t('balanceDiffersWhy', 'Something is not measured, is counted twice, or a sign is wrong.')],
            place_unset: () => [t('placeUnset', 'Not set yet which device measures the grid, the solar and the battery'), t('placeUnsetWhy', 'Say it on the dashboard; then they can be held against each other here.')],
            place_unsaid: () => [t('placeUnsaid', 'Not said yet: {roles}', { roles: (f.roles || []).map(role).join(', ') }), t('placeUnsaidWhy', 'Set its source on the dashboard, or say there that there is none.')],
            place_wait: () => [t('placeWait', 'The place could not be judged now'), t('placeWaitWhy', 'One of the sources has no recent value, or almost nothing flows.')],
        };
        return W[f.code] ? W[f.code]() : [f.code, ''];                 // a word of a newer gateway: as it came
    },
});
