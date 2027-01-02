/* Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
 * Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>
 * SPDX-License-Identifier: AGPL-3.0-or-later
 */
// dashboard domain — augments JanitzaMonitor.prototype
Object.assign(JanitzaMonitor.prototype, {

    // ============ Value Color Coding ============

    /**
     * Detect measurement type from unit and name for template selection
     * Returns template key: voltage_ln, voltage_ll, frequency, power_factor, thd, current, power
     */
    detectMeasurementType(unit, name) {
        // These implicit threshold templates encode GRID assumptions (230 V
        // L-N, 50 Hz, breaker-sized currents), so they must fire only on the
        // canonical GRID register names — never on a bare unit or a loose
        // substring. The old heuristics painted a 51 V battery bank
        // danger-red, and /u[_]?l/ even matched the "ul" in energy_to_FULl
        // (audit 2026-10-03, seen live). A register that wants coloring
        // outside these shapes sets its own thresholds.
        const unitLower = (unit || '').toLowerCase();
        const nameLower = (name || '').toLowerCase();

        // Voltage — canonical grid names only, anchored at the start
        if (/^(voltage_l\d_?l\d|voltage_ll|u_?l\d_?l\d|ull)/.test(nameLower)) {
            return 'voltage_ll';
        }
        if (/^(voltage_l\d(_n)?($|_)|voltage_ln|u_?l\d|uln)/.test(nameLower)) {
            return 'voltage_ln';
        }
        // Frequency — the mains' own; a drive's or a compressor's runs anywhere
        if (/^((grid|mains|line|ac)_)?freq(uency)?(_(l\d|hz|grid|mains|line|ac))?$/.test(nameLower) && ['', 'hz'].includes(unitLower)) {
            return 'frequency';
        }
        // Power factor
        if (/^(power_factor|cos_?phi|pf)(_|$)/.test(nameLower)) {
            return 'power_factor';
        }
        // THD
        if (/^thd/.test(nameLower) || unitLower === '%thd' || unitLower === '% thd') {
            return 'thd';
        }
        // Current — per-phase grid names only
        if (/^(current_(l\d|n)($|_)|i_?l\d)/.test(nameLower)) {
            return 'current';
        }
        // Power — canonical grid power names only
        if (/^(power_(active|apparent|reactive)|p_?l\d|s_?l\d)/.test(nameLower)) {
            return 'power';
        }

        return null;
    },

    /**
     * Get threshold template for a measurement type
     */
    getThresholdTemplate(unit, name) {
        const type = this.detectMeasurementType(unit, name);
        if (type && this.thresholdTemplates[type]) {
            return { ...this.thresholdTemplates[type], templateType: type };
        }
        return null;
    },

    /**
     * Format value with automatic unit scaling (Wh→kWh, W→kW, VA→kVA, var→kvar)
     * Returns { value: number, unit: string, decimals: number }
     */
    formatValueWithUnit(value, unit) {
        if (typeof value !== 'number' || isNaN(value)) {
            return { value: value, unit: unit, decimals: 2 };
        }

        const absVal = Math.abs(value);

        // Energy: Wh → kWh → MWh
        if (unit === 'Wh') {
            if (absVal >= 1000000) return { value: value / 1000000, unit: 'MWh', decimals: 2 };
            if (absVal >= 1000) return { value: value / 1000, unit: 'kWh', decimals: 2 };
            return { value, unit, decimals: 1 };
        }
        if (unit === 'varh' || unit === 'VArh') {
            if (absVal >= 1000000) return { value: value / 1000000, unit: 'Mvarh', decimals: 2 };
            if (absVal >= 1000) return { value: value / 1000, unit: 'kvarh', decimals: 2 };
            return { value, unit, decimals: 1 };
        }
        if (unit === 'VAh') {
            if (absVal >= 1000000) return { value: value / 1000000, unit: 'MVAh', decimals: 2 };
            if (absVal >= 1000) return { value: value / 1000, unit: 'kVAh', decimals: 2 };
            return { value, unit, decimals: 1 };
        }

        // Power: W → kW → MW
        if (unit === 'W') {
            if (absVal >= 1000000) return { value: value / 1000000, unit: 'MW', decimals: 2 };
            if (absVal >= 10000) return { value: value / 1000, unit: 'kW', decimals: 2 };
            return { value, unit, decimals: 1 };
        }
        if (unit === 'VA') {
            if (absVal >= 1000000) return { value: value / 1000000, unit: 'MVA', decimals: 2 };
            if (absVal >= 10000) return { value: value / 1000, unit: 'kVA', decimals: 2 };
            return { value, unit, decimals: 1 };
        }
        if (unit === 'var' || unit === 'VAr') {
            if (absVal >= 1000000) return { value: value / 1000000, unit: 'Mvar', decimals: 2 };
            if (absVal >= 10000) return { value: value / 1000, unit: 'kvar', decimals: 2 };
            return { value, unit, decimals: 1 };
        }

        // a percentage and a temperature read best with one decimal
        if (unit === '%' || unit === '°C' || unit === '°F') return { value, unit, decimals: 1, keep: unit !== '%' };

        // keep: read on a scale with decimals, so a round reading still shows them
        return { value, unit, decimals: 2, keep: ['V', 'A', 'Hz', 'hPa'].includes(unit) };
    },

    /**
     * Get CSS class for value (or its entry in the store) based on register thresholds
     * Uses per-register thresholds if available, otherwise detects from type
     * Returns: 'value-normal', 'value-warning', 'value-danger', or 'value-success'
     */
    getValueColorClass(value, register) {
        value = this._liveNum(value);
        if (value === null) return 'value-normal';

        // switched off for this value: no limits, not the usual ones either
        if (register?.thresholds && register.thresholds.enabled === false) return 'value-normal';
        // Get thresholds - prefer per-register, fallback to template
        let thresholds = null;
        let measurementType = null;

        if (register && register.thresholds && register.thresholds.enabled) {
            thresholds = register.thresholds;
            measurementType = register.thresholds.templateType || this.detectMeasurementType(register.unit, register.name);
        } else if (register) {
            // Fallback to template-based detection
            const template = this.getThresholdTemplate(register.unit, register.name);
            if (template) {
                thresholds = template;
                measurementType = template.templateType;
            }
        }

        if (!thresholds) {
            return 'value-normal';
        }
        // `onlyWhen`: judged only while another field is above a value
        const gate = thresholds.onlyWhen;
        if (gate && gate.field) {
            const other = Object.values(this._dashStore() || {}).find(v => v && v.name === gate.field);
            const ov = this._liveNum(other);
            if (ov === null || (gate.above != null && !(ov > gate.above))) return 'value-normal';
        }

        // Check danger thresholds first (they take priority)
        if (thresholds.dangerLow !== null && thresholds.dangerLow !== undefined && value < thresholds.dangerLow) {
            return 'value-danger';
        }
        if (thresholds.dangerHigh !== null && thresholds.dangerHigh !== undefined && value > thresholds.dangerHigh) {
            return 'value-danger';
        }

        // Check warning thresholds
        if (thresholds.warningLow !== null && thresholds.warningLow !== undefined && value < thresholds.warningLow) {
            return 'value-warning';
        }
        if (thresholds.warningHigh !== null && thresholds.warningHigh !== undefined && value > thresholds.warningHigh) {
            return 'value-warning';
        }

        // For power factor, show success when good (>0.95)
        if (measurementType === 'power_factor' && value >= 0.95) {
            return 'value-success';
        }

        // For THD, show success when very low (<2%)
        if (measurementType === 'thd' && value < 2) {
            return 'value-success';
        }

        return 'value-normal';
    },

    /**
     * Auto-fill threshold fields in Add/Edit modal based on detected type
     * @param {string} prefix - 'add' or 'edit'
     * @param {string} unit - Register unit
     * @param {string} name - Register name
     * @param {object} existingThresholds - Existing thresholds to use (for edit mode)
     */
    autoFillThresholds(prefix, unit, name, existingThresholds = null) {
        const detectedDiv = document.getElementById(`${prefix}ThresholdDetected`);
        const enabledCheckbox = document.getElementById(`${prefix}ThresholdEnabled`);

        // Get template based on detection
        const template = this.getThresholdTemplate(unit, name);
        const typeNames = {
            voltage_ln: 'Voltage L-N',
            voltage_ll: 'Voltage L-L',
            frequency: 'Frequency',
            power_factor: 'Power Factor',
            thd: 'THD',
            current: 'Current',
            power: 'Power'
        };

        // Unit clarity: thresholds compare the RAW value in the register's own
        // unit, while cards may display auto-scaled units (kVA vs VA). Without
        // this line a user types "100" meaning 100 kVA and every reading above
        // 100 VA turns red (the false-alarm we shipped once ourselves).
        const live = Object.values(this._dashStore() || {})
            .find(v => v && v.name === name);
        const liveNum = this._liveNum(live);
        const liveTxt = liveNum !== null
            ? ` · ${this.t('thr.currentLive', 'current live value:')} <b>${this._fmtNum(liveNum, 2)} ${this._esc(unit || '')}</b>` : '';
        const unitLine = unit
            ? `<div>${this.t('thr.unitHint', 'Thresholds are compared against the RAW value in')} <b>${this._esc(unit)}</b>${liveTxt}</div>` : '';
        if (template) {
            const kind = this.t('thr.type.' + template.templateType, typeNames[template.templateType] || template.templateType);
            detectedDiv.innerHTML = `${this.t('thr.detected', 'Usual limits for this kind of value')}: <span class="detected-type">${this._esc(kind)}</span>${
                existingThresholds || prefix !== 'edit' ? '' : ' · ' + this.t('thr.tickToUse', 'they colour the value; tick the box to change them or to have alarms')}${unitLine}`;
            detectedDiv.classList.add('visible');
        } else {
            detectedDiv.innerHTML = unitLine;
            detectedDiv.classList.toggle('visible', !!unitLine);
        }

        // Use existing thresholds if provided, otherwise use template
        const thresholds = existingThresholds || template || {};

        // Enable checkbox
        // editing a label must not switch limits (and their alarms) on: the usual ones are offered, not ticked
        enabledCheckbox.checked = existingThresholds ? existingThresholds.enabled !== false : (!!template && prefix !== 'edit');

        if (!enabledCheckbox._wired) {
            enabledCheckbox._wired = true;
            enabledCheckbox.addEventListener('change', () => { this._thrTouched = true; });
        }

        // Fill the fields
        document.getElementById(`${prefix}ThreshDangerLow`).value = thresholds.dangerLow ?? '';
        document.getElementById(`${prefix}ThreshWarningLow`).value = thresholds.warningLow ?? '';
        document.getElementById(`${prefix}ThreshWarningHigh`).value = thresholds.warningHigh ?? '';
        document.getElementById(`${prefix}ThreshDangerHigh`).value = thresholds.dangerHigh ?? '';
        const gate = (existingThresholds || {}).onlyWhen || {};
        const gf = document.getElementById(`${prefix}ThreshGateField`);
        const ga = document.getElementById(`${prefix}ThreshGateAbove`);
        if (gf) gf.value = gate.field || '';
        if (ga) ga.value = gate.above ?? '';
        // offer the device's own numeric fields as the condition
        const dl = document.getElementById(`${prefix}ThreshGateFields`);
        if (dl) {
            const names = [...new Set(Object.values(this._dashStore() || {})
                .filter(v => v && v.name && v.name !== name && this._liveNum(v) !== null)
                .map(v => v.name))].sort();
            dl.innerHTML = names.map(n => `<option value="${this._esc(n)}"></option>`).join('');
        }
        this._thrTouched = false;
        this._thrShown = JSON.stringify(this.readThresholdsFromForm(prefix));
    },

    /**
     * Read threshold values from modal form
     * @param {string} prefix - 'add' or 'edit'
     * @returns {object|null} Threshold object or null if disabled
     */
    readThresholdsFromForm(prefix) {
        const enabled = document.getElementById(`${prefix}ThresholdEnabled`).checked;

        const parseVal = (id) => {
            const val = document.getElementById(id).value;
            return val === '' ? null : parseFloat(val);
        };

        return {
            enabled,
            dangerLow: parseVal(`${prefix}ThreshDangerLow`),
            warningLow: parseVal(`${prefix}ThreshWarningLow`),
            warningHigh: parseVal(`${prefix}ThreshWarningHigh`),
            dangerHigh: parseVal(`${prefix}ThreshDangerHigh`),
            onlyWhen: (() => {
                const f = (document.getElementById(`${prefix}ThreshGateField`)?.value || '').trim();
                if (!f) return null;
                const a = document.getElementById(`${prefix}ThreshGateAbove`)?.value;
                return { field: f, above: a === '' || a == null ? null : parseFloat(a) };
            })()
        };
    },

    // ── Dashboard value → recent-history modal ─────────────────────────────
    _wireDashboardClicks() {
        const grid = document.getElementById('dashboardGrid');
        if (!grid || grid._histWired) return;
        grid._histWired = true;
        grid.addEventListener('click', (e) => {
            // Works for both card view (.widget-card) and table view (tr[data-address]).
            const el = e.target.closest('.widget-card, tr[data-address]');
            if (!el || el.dataset.address == null) return;
            this.openValueHistory(el.dataset.address);
        });
        grid.addEventListener('keydown', (e) => this._historyKey(e, '.widget-card, tr[data-address]'));
    },

    // Enter / Space on a focused card or row opens its history — the same
    // thing a click does, for keyboard and switch users.
    _historyKey(e, sel) {
        if (e.key !== 'Enter' && e.key !== ' ') return;
        const el = e.target.closest(sel);
        if (!el || el.dataset.address == null || e.target !== el) return;
        e.preventDefault();
        this.openValueHistory(el.dataset.address);
    },

    openValueHistory(address) {
        // the dashboard device's own list first — selectedRegisters belongs to
        // the Measurements page and misses non-primary devices entirely
        const reg = [...(this.dashRegisters || []), ...(this.selectedRegisters || [])]
            .find(r => String(this._rk(r)) === String(address));
        if (!reg || !reg.name) return;
        this._vhReg = reg;
        this._vhRange = this._vhRange || '-1h';
        const title = document.getElementById('valHistTitle');
        if (title) title.textContent = this._labelWord(reg.label || this._humanizeKey(reg.name), reg.name);
        const ranges = document.querySelectorAll('#valueHistoryModal .vh-range');
        if (!this._vhWired) {
            this._vhWired = true;
            ranges.forEach(b => b.addEventListener('click', () => {
                this._vhRange = b.dataset.range;
                ranges.forEach(x => x.classList.toggle('active', x === b));
                this.loadValueHistory();
            }));
        }
        ranges.forEach(x => x.classList.toggle('active', x.dataset.range === this._vhRange));
        this.openModal('valueHistoryModal');
        this.loadValueHistory();
    },

    // The socket badge says "nothing is arriving"; this one says "this DEVICE
    // has stopped" while everything else flows — its last values would
    // otherwise sit on the page looking live.
    _syncDeviceStaleBadge(grid) {
        const dev = this._dashDeviceId();
        const s = (this.status?.devices || []).find(d => d.id === dev) || {};
        // ADR-0054: the state every page shows; a sleeping one says so, calmly
        const state = window.DeviceState ? DeviceState.of(s) : (s.data_health || 'idle');
        let b = document.getElementById('devStaleBadge');
        const held = window.DeviceState && DeviceState.held(state);
        grid?.parentElement?.classList.toggle('dev-held', !!held);       // its values are drawn as past ones
        const show = held && !document.body.classList.contains('ws-stale');
        if (!show) { if (b) b.remove(); return; }
        const t = this.t.bind(this);
        if (!b) {
            b = document.createElement('div');
            b.id = 'devStaleBadge';
            b.className = 'stale-badge dev-state-banner';
            // the live part says who and what — once per change; the age sits
            // beside it, so a screen reader is not told every minute
            b.innerHTML = `<span class="dsb-live" role="status"></span><span class="dsb-age"></span>
                <button type="button" class="btn btn-ghost btn-sm dsb-open"></button>`;
            (grid?.parentElement || document.body).insertBefore(b, grid || null);
        }
        const name = s.name || dev;
        const live = b.querySelector('.dsb-live');
        const why = window.DeviceState ? DeviceState.why(s, t) : (s.health_reason || '');
        const key = `${this._lang}|${dev}|${state}|${why}`;
        if (live.dataset.key !== key) {
            live.dataset.key = key;
            live.innerHTML = `${window.DeviceState ? DeviceState.chip(state, t) : ''} <b>${this._esc(name)}</b>
                <span class="dsb-what">${this._esc(state === 'down'
                    ? t('dash.devDownBanner2', 'not responding — the values shown are the last received')
                    : state === 'asleep' ? t('dash.devAsleepBanner', 'asleep, as expected now — the values shown are the last received')
                    : state === 'reconnecting' ? t('dash.devReconnectBanner', 'its link is being restored — the values shown are the last received')
                    : t('dash.devStaleBanner2', 'its values are not updating — the values shown are the last received'))}${why ? ` · ${this._esc(why)}` : ''}</span>`;
            const open = b.querySelector('.dsb-open');
            // the visible text starts the accessible name (voice control: WCAG 2.5.3)
            open.innerHTML = `${this._esc(t('dash.openDevice', 'Open device'))}<span class="sr-only"> ${this._esc(name)}</span> <i class="bi bi-arrow-right" aria-hidden="true"></i>`;
            open.setAttribute('data-action', 'openDeviceDetail');
            open.setAttribute('data-args', JSON.stringify([dev]));
            b.classList.toggle('dsb-down', state === 'down');
            b.classList.toggle('dsb-asleep', state === 'asleep');
        }
        const age = typeof s.staleness_age_s === 'number' ? s.staleness_age_s : null;
        // and beside each value (dashboard.css), in few letters
        grid?.parentElement?.style.setProperty('--held-age', JSON.stringify(age == null ? '' : this._ago(age)));
        b.querySelector('.dsb-age').textContent = age == null ? ''
            : t('dash.forSinceRead', 'for {d} · last read {t}', { d: this._stDur(age), t: this._agoClock(age) });
    },

    async loadValueHistory() {
        const reg = this._vhReg;
        if (!reg) return;
        const canvas = document.getElementById('valHistCanvas');
        const info = document.getElementById('valHistInfo');
        const leg = document.getElementById('valHistLegend');
        const range = this._vhRange || '-1h';
        const every = range === '-1h' ? '1m' : (range === '-3h' ? '2m' : '5m');
        if (info) info.textContent = this.t('common.loading', 'Loading…');
        if (leg) leg.innerHTML = '';
        this._clearCanvas(canvas);
        this._chartBox(canvas, true);            // its place is kept while it loads
        // the device on screen, not the primary — a secondary's history lives
        // in its own bucket; and the last request wins over a slower one
        const devQs = this._dashIsPrimary() ? '' : `&device=${encodeURIComponent(this._dashDeviceId())}`;
        const seq = this._vhSeq = (this._vhSeq || 0) + 1;
        try {
            const r = await fetch(`/api/history?name=${encodeURIComponent(reg.name)}&start=${encodeURIComponent(range)}&every=${every}&fn=all${devQs}`);
            if (seq !== this._vhSeq) return;
            if (r.status === 503) {
                this._chartBox(canvas, false);
                if (info) info.innerHTML = this._esc(this.t('valhist.needInflux')) + this._dbSettingsBtn();
                return;
            }
            const d = await r.json().catch(() => ({}));
            if (seq !== this._vhSeq) return;
            if (!r.ok) throw new Error(this._respError(r, d));
            const mean = d.series_mean || [];
            if (!mean.length) { this._chartBox(canvas, false); if (info) info.textContent = this.t('valhist.noData'); return; }
            const series = [{
                name: reg.name, label: reg.label || reg.name, unit: reg.unit || '',
                color: (this._histColors && this._histColors()[0]) || '#2f81f7',
                mean, mins: d.series_min || mean, maxs: d.series_max || mean,
            }];
            if (info) info.textContent = '';
            // Render next frame so the now-visible canvas has a measured width.
            requestAnimationFrame(() => this._renderHistory(null, { canvas, series, legendId: 'valHistLegend' }));
        } catch (e) {
            if (seq !== this._vhSeq) return;
            this._chartBox(canvas, false);
            if (info) info.textContent = `${this.t('history.queryFailed', 'Query failed')}: ${this._loadWhy(e)}`;
        }
    },

    updateDashboard() {
        // fleet face active → the widget grid is hidden, don't paint it
        if (this._fleetVisible && this._fleetVisible()) return;
        const grid = document.getElementById('dashboardGrid');
        this._syncDeviceStaleBadge(grid);

        // Per-device empty state: distinguish "no widgets picked" from "source
        // is down" so the operator isn't guessing which problem they have.
        const dashRegs = this._dashRegs();
        if (!dashRegs.length && Array.isArray(this._devices) && !this._devices.length) {
            if (grid && !grid.querySelector('.dash-first')) grid.innerHTML = `
                <div class="empty-state dash-first">
                    <div class="empty-state-icon"><i class="bi bi-hdd-network" aria-hidden="true"></i></div>
                    <div class="empty-state-title">${this._esc(this.t('dash.noDevices', 'No devices yet'))}</div>
                    <div class="empty-state-desc">${this._esc(this.t('dash.noDevicesDesc', 'Add the first device, or let the gateway look for devices on the network.'))}</div>
                    <button data-admin class="btn btn-primary" ${this._act('dashFirstDevice', ['openDeviceWizard'])}><i class="bi bi-plus-lg" aria-hidden="true"></i> ${this._esc(this.t('devices.add', 'Add Device'))}</button>
                    <button data-live class="btn btn-ghost" ${this._act('dashFirstDevice', ['openDiscoverModal'])}><i class="bi bi-search" aria-hidden="true"></i> ${this._esc(this.t('devices.discover', 'Discover devices'))}</button>
                </div>`;
            const none = document.getElementById('deviceSections');
            if (none) { none.innerHTML = ''; this._sectionsKey = ''; }
            return;
        }
        grid?.querySelector('.dash-first')?.remove();
        if (!dashRegs.length && !this._dashIsPrimary()) {
            const dev = this._dashDeviceId();
            const h = DeviceState.of((this.status?.devices || []).find(d => d.id === dev));
            if (grid) grid.innerHTML = `
                <div class="empty-state">
                    <div class="empty-state-icon"><i class="bi ${h === 'down' ? 'bi-wifi-off' : 'bi-bar-chart'}" aria-hidden="true"></i></div>
                    <div class="empty-state-title">${h === 'down'
                        ? this.t('dash.deviceDown', 'Source is not responding')
                        : this.t('dash.noDeviceWidgets', 'No measurements on this dashboard yet')}</div>
                    <div class="empty-state-desc">${h === 'down'
                        ? this.t('dash.deviceDownDesc', 'The device is unreachable — check Status for details.')
                        : this.t('dash.noDeviceWidgetsDesc', 'Pick measurements for this device to see them here.')}</div>
                    <button class="empty-state-action" ${this._act('jumpToDeviceRegisters', [dev])}>
                        📋 ${this.t('dash.goMeasurements', 'Go to Measurements')}</button>
                </div>`;
            const sections = document.getElementById('deviceSections');
            if (sections) { sections.innerHTML = ''; this._sectionsKey = ''; }
            return;
        }

        // Get registers that should be on dashboard and sort by order
        const dashboardRegs = dashRegs
            .filter(r => r.ui_show_on_dashboard)
            .sort((a, b) => {
                const orderA = a.ui_config?.dashboard_order ?? 999;
                const orderB = b.ui_config?.dashboard_order ?? 999;
                return orderA - orderB;
            });

        // Hero strip + sections (the integrator pattern: SolarEdge/VRM put a
        // few curated KPIs up top, HA/GridVis put the volume in grouped dense
        // sections). A card is a spotlight, not an inventory — the legacy
        // defaults flag EVERYTHING on-dashboard (umg512: 39), so the strip
        // takes only the first HERO_CAP by dashboard_order and every value
        // still lives in the categorized table below.
        const heroRegs = dashboardRegs.slice(0, this.HERO_CAP);
        this.renderDeviceSections(dashRegs, heroRegs);
        // Get current widget addresses (data-address is on the wrapper div)
        const existingWidgets = new Map();
        grid.querySelectorAll('.widget-card[data-address]').forEach(el => {
            existingWidgets.set(parseInt(el.dataset.address), el);
        });

        // Track which addresses should exist
        const targetAddresses = new Set(heroRegs.map(r => this._rk(r)));

        // Remove widgets that shouldn't exist anymore
        existingWidgets.forEach((el, addr) => {
            if (!targetAddresses.has(addr)) {
                el.remove();
            }
        });

        // Remove empty state if it exists and we have registers
        const emptyState = grid.querySelector('.empty-state');
        if (emptyState && heroRegs.length > 0) {
            emptyState.remove();
        }

        // Dominant poll group of the set — cards badge only the exceptions.
        this._dashDominantGroup = this._dominantPollGroup(heroRegs);

        // Update or create widgets in correct order
        heroRegs.forEach((reg, index) => {
            const value = this._dashStore()[this._rk(reg)];
            const existingCard = existingWidgets.get(this._rk(reg));

            if (existingCard) {
                // Check if widget type changed - if so, recreate it
                const currentType = existingCard.classList.contains('widget-gauge') ? 'gauge'
                    : existingCard.classList.contains('widget-chart') ? 'chart' : 'value';
                const targetType = reg.ui_widget || 'value';

                if (currentType !== targetType || existingCard._sig !== this._cardSig(reg)) {
                    // Widget type changed - replace with new widget
                    const newCard = this.createWidgetCard(reg, value);
                    existingCard.replaceWith(newCard);
                } else {
                    // Widget exists - just update the value (incremental update)
                    this.updateWidgetValue(existingCard, reg, value);

                    // Check if order is correct
                    const currentIndex = [...grid.querySelectorAll('.widget-card')].indexOf(existingCard);
                    if (currentIndex !== index) {
                        // Move to correct position
                        const children = grid.querySelectorAll('.widget-card');
                        if (index < children.length) {
                            grid.insertBefore(existingCard, children[index]);
                        } else {
                            grid.appendChild(existingCard);
                        }
                    }
                }
            } else {
                // Create new widget
                const card = this.createWidgetCard(reg, value);
                const children = grid.querySelectorAll('.widget-card');
                if (index < children.length) {
                    grid.insertBefore(card, children[index]);
                } else {
                    grid.appendChild(card);
                }
            }
        });

        // Show empty state only when the device has NO registers at all —
        // zero heroes with a populated sections table below is a valid state.
        if (dashRegs.length === 0 && !grid.querySelector('.empty-state')) {
            grid.innerHTML = `
                <div class="empty-state">
                    <div class="empty-state-icon"><i class="bi bi-bar-chart" aria-hidden="true"></i></div>
                    <div class="empty-state-title">${this.t('msg.noWidgets', "No widgets on dashboard")}</div>
                    <div class="empty-state-desc">
                        ${this.t('dash.emptyDesc', 'Add measurements to your dashboard to monitor values in real-time.')}
                    </div>
                    <button class="empty-state-action" ${this._act('jumpToDeviceRegisters', [this._dashDeviceId()])}>
                        📋 ${this.t('dash.goMeasurements', 'Go to Measurements')}
                    </button>
                </div>
            `;
        }
    },

    // both dialogs live on the Devices page: what they make shows there
    dashFirstDevice(open) {
        this.navigateTo('devices');
        this[open]();
    },

    // The MODAL (most frequent) poll group of the dashboard set — used to
    // silence its badge: 15 identical REALTIME chips carry zero information
    // (data-ink); only the exceptions (slow/normal rows) stay labelled.
    _dominantPollGroup(registers) {
        const counts = {};
        (registers || []).forEach(r => { counts[r.poll_group] = (counts[r.poll_group] || 0) + 1; });
        return Object.entries(counts).sort((a, b) => b[1] - a[1])[0]?.[0];
    },

    // One display contract for cards, live updates and the table view:
    // a TEXT value (a decoded enum state like 'Standby', a string register)
    // renders as text — it used to fall through the numeric formatter as '--'.
    // Takes a value or its entry in the store.
    _displayValue(numValue, reg) {
        if (numValue && typeof numValue === 'object') numValue = numValue.value;
        if (typeof numValue === 'string' && numValue !== '') {
            return { text: this._valueWord(numValue), unit: '', isText: true };
        }
        const moment = this._fmtMoment(numValue, reg.unit);
        if (moment) return { ...moment, isText: true };
        const fmt = this.formatValueWithUnit(numValue, reg.unit);
        return { text: this._fmtNum(fmt.value, fmt.decimals, fmt.keep), unit: fmt.unit, isText: false };
    },

    // what a card shows besides its value: changed, the card is made again
    _cardSig(reg) {
        return JSON.stringify([reg.label, reg.name, reg.unit, reg.ui_config, reg.thresholds,
            reg.poll_group !== this._dashDominantGroup && reg.poll_group, this._lang]);
    },

    createWidgetCard(reg, value) {
        const disp = this._displayValue(value, reg);
        const displayValue = disp.text;

        // Widget card (CSS Grid handles responsive layout)
        const card = document.createElement('div');
        card.className = `widget-card widget-${reg.ui_widget || 'value'}`;
        if (reg.ui_config?.wide) card.classList.add('widget-wide');
        card.dataset.address = this._rk(reg);
        card._sig = this._cardSig(reg);
        card.tabIndex = 0;
        card.setAttribute('role', 'button');
        card.setAttribute('aria-label', `${this._labelWord(reg.label || reg.name, reg.name)} — ${this.t('valhist.open', 'show history')}`);

        // Poll-group badge only when this row DIFFERS from the dashboard's
        // dominant group — the majority chip is noise, the exception is signal.
        const dom = this._dashDominantGroup;
        const pollBadge = (reg.poll_group && reg.poll_group !== dom)
            ? `<span class="poll-hint" title="${this.t('dash.pollGroup', 'Poll group')}: ${this._esc(this.t('pg.' + reg.poll_group, reg.poll_group))}"><i aria-hidden="true" class="bi bi-clock"></i> ${this._esc(this.t('pg.' + reg.poll_group, reg.poll_group))}</span>`
            : '';

        // Header with edit button
        const header = `
            <div class="widget-header">
                <div class="widget-header-left">
                    <span class="widget-label" title="${this._esc(reg.name)}">${this._esc(this._labelWord(reg.label, reg.name))}</span>
                </div>
                <div class="widget-header-right">
                    ${pollBadge}
                    <button data-admin class="widget-edit-btn" title="${this._esc(this.t('dash.editWidget', 'Edit widget'))}" aria-label="${this._esc(this.t('dash.editWidget', 'Edit widget'))}">
                        <i aria-hidden="true" class="bi bi-pencil"></i>
                    </button>
                </div>
            </div>
        `;

        // Render based on widget type
        let content = '';
        switch (reg.ui_widget) {
            case 'gauge':
                content = this.renderGaugeWidget(reg, value);
                break;
            case 'chart':
                content = this.renderChartWidget(reg);
                break;
            default: // 'value'
                const colorClass = this.getValueColorClass(value, reg);
                content = `
                    <div class="widget-value">
                        <span class="value-number ${disp.isText ? 'value-text' : ''} ${colorClass}">${this._esc(displayValue)}</span><span class="widget-unit">${this._esc(disp.unit)}</span>
                    </div>
                `;
        }

        // No footer: the raw register name is a tooltip on the label — it
        // duplicated the label on every card and doubled the chrome-to-data ratio.
        card.innerHTML = header + content;

        // Add edit button click handler
        const editBtn = card.querySelector('.widget-edit-btn');
        if (editBtn) {
            editBtn.addEventListener('click', (e) => {
                e.stopPropagation();
                this.editRegister(reg, { dash: true });
            });
        }

        return card;
    },

    updateWidgetValue(card, reg, value) {
        const widgetType = reg.ui_widget || 'value';

        switch (widgetType) {
            case 'gauge':
                this.updateGaugeWidget(card, reg, value);
                break;
            case 'chart':
                this.updateChartWidget(card, reg);
                break;
            default: // 'value'
                const valueEl = card.querySelector('.value-number');
                if (valueEl) {
                    const disp = this._displayValue(value, reg);
                    if (valueEl.textContent !== disp.text) {
                        valueEl.textContent = disp.text;
                    }
                    valueEl.classList.toggle('value-text', disp.isText);
                    // Update unit display (may change with scaling)
                    const unitEl = card.querySelector('.widget-unit');
                    if (unitEl && unitEl.textContent !== disp.unit) {
                        unitEl.textContent = disp.unit;
                    }
                    // Update color class
                    const newColorClass = this.getValueColorClass(value, reg);
                    valueEl.classList.remove('value-normal', 'value-warning', 'value-danger', 'value-success');
                    valueEl.classList.add(newColorClass);
                }
        }
    },

    // ============ Device value sections (hero strip + grouped inventory) ============
    // The HA/GridVis pattern: a few spotlight cards on top, EVERY value in
    // dense collapsible sections grouped by what it measures. The group id
    // comes from the API's canonical `category`, refined client-side for BMS
    // vocabularies (cells, alarms) the canonical dictionary doesn't cover.

    HERO_CAP: 12,

    _sectionCat(reg) {
        // the template's own filing wins (it knows its cells from its alarms);
        // the name heuristics stay for maps that declare no categories
        if (reg.category_label) return reg.category;
        const n = String(reg.name || '').toLowerCase();
        if (/(^|_)(alarm|protect|fault|warn)(_|$|s_|ing)/.test(n)) return 'alarms';
        if (/^cell_?\d|^balancing/.test(n)) return 'cells';
        return reg.category || 'other';
    },

    // display order + labels; sections absent from a device simply don't render
    _sectionMeta() {
        return [
            ['power', this.t('sec.power', 'Power')],
            ['voltage', this.t('sec.voltage', 'Voltage')],
            ['current', this.t('sec.current', 'Current')],
            ['energy', this.t('sec.energy', 'Energy')],
            ['frequency', this.t('sec.frequency', 'Frequency')],
            ['dc', this.t('sec.dc', 'DC')],
            ['temperature', this.t('sec.temperature', 'Temperature')],
            ['cells', this.t('sec.cells', 'Cells')],
            ['quality', this.t('sec.quality', 'Power quality')],
            ['site', this.t('sec.site', 'Site')],
            ['controls', this.t('sec.controls', 'Controls')],
            ['status', this.t('sec.status', 'Status')],
            ['alarms', this.t('sec.alarms', 'Alarms')],
            ['other', this.t('sec.other', 'Other')],
        ];
    },

    // noise-prone groups fold by default (HA folds Diagnostics the same way);
    // the operator's toggles stick per device+section
    _secOpen(dev, sec) {
        const def = !(sec === 'alarms' || sec === 'status' || sec === 'other' || sec === 'diagnostics');
        try {
            const v = localStorage.getItem(`mbg-sec-${dev}-${sec}`);
            return v == null ? def : v === '1';
        } catch (e) { return def; }
    },

    renderDeviceSections(allRegs, heroRegs) {
        const box = document.getElementById('deviceSections');
        if (!box) return;
        const dev = this._dashDeviceId();
        const heroSet = new Set(heroRegs.map(r => this._rk(r)));
        const rest = allRegs.filter(r => !heroSet.has(this._rk(r)));
        // what the sections are built from: the rows (with the labels and
        // categories an Update from template may change) and the display block
        const key = this._lang + '|' + dev + '|' + rest.map(r => `${this._rk(r)}:${r.label || ''}:${r.category || ''}`).join(',')
            + '|' + JSON.stringify(this.dashDisplay || {});

        if (this._sectionsKey !== key) {
            this._sectionsKey = key;
            this._sectionCells = {};
            if (!rest.length) { box.innerHTML = ''; return; }
            const groups = new Map();
            rest.forEach(r => {
                const c = this._sectionCat(r);
                if (!groups.has(c)) groups.set(c, []);
                groups.get(c).push(r);
            });
            // categories the dashboard does not know by name come from the
            // template, labelled as it labels them, before "Other"
            const known = this._sectionMeta();
            const knownIds = new Set(known.map(([id]) => id));
            const extra = [...groups.keys()].filter(id => !knownIds.has(id)).map(id => {
                const r = groups.get(id).find(x => x.category_label) || {};
                return [id, this._catName(id, r.category_label)];
            });
            const ordered = known.filter(([id]) => id !== 'other').concat(extra, known.filter(([id]) => id === 'other'));
            const html = ordered
                .filter(([id]) => groups.has(id))
                .map(([id, label]) => {
                    const regs = groups.get(id);
                    const secCfg = ((this.dashDisplay || {}).sections || {})[id] || {};
                    const widget = secCfg.widget || '';
                    const rowHtml = r => `
                        <tr data-address="${this._rk(r)}" tabindex="0">
                            <td class="ds-label" title="${this._esc(r.name)}">${this._esc(this._labelWord(r.label || this._humanizeKey(r.name), r.name))}</td>
                            <td class="ds-value"><span class="table-value value-normal">--</span></td>
                            <td class="ds-unit"></td>
                        </tr>`;
                    let body;
                    const fine = new Set();
                    if (widget === 'grid') {
                        // the template asks for a grid (a pack's cells): the
                        // fields its `tiles` pattern names — else those sharing
                        // the section's main unit — become tiles; the rest (a
                        // summary, a mask, a count) stay as rows below
                        let pick;
                        try { pick = secCfg.tiles ? new RegExp(secCfg.tiles) : null; } catch { pick = null; }
                        const units = {};
                        regs.forEach(r => { units[r.unit || ''] = (units[r.unit || ''] || 0) + 1; });
                        const main = Object.entries(units).sort((a, b) => b[1] - a[1])[0]?.[0];
                        const tiles = regs.filter(r => pick ? pick.test(r.name) : ((r.unit || '') === main && main));
                        const others = regs.filter(r => !tiles.includes(r));
                        // a summary in the tiles' unit (the pack's average,
                        // max, min cell) reads as finely as the tiles do
                        const tileUnits = new Set(tiles.map(r => r.unit || '').filter(Boolean));
                        others.forEach(r => { if (tileUnits.has(r.unit || '')) fine.add(String(this._rk(r))); });
                        body = `<div class="cell-grid">${tiles.map(r => `
                            <div class="cell-tile" data-address="${this._rk(r)}" data-grid="${this._esc(id)}" data-fine="1" tabindex="0" role="button" title="${this._esc(r.name)}">
                                <div class="ct-label" title="${this._esc(r.name)}">${this._esc(this._labelWord(r.label || this._humanizeKey(r.name), r.name))}</div>
                                <div class="ct-val"><span class="table-value value-normal">--</span> <span class="ds-unit"></span></div>
                            </div>`).join('')}</div>`
                            + (others.length ? `<table class="dev-sec-table"><tbody>${others.map(rowHtml).join('')}</tbody></table>` : '');
                    } else {
                        body = `<table class="dev-sec-table"><tbody>${regs.map(rowHtml).join('')}
                            ${widget === 'active_only' ? `<tr class="ds-none" hidden><td colspan="3">${this._esc(this.t('dash.noActive', 'Nothing active'))}</td></tr>` : ''}</tbody></table>`;
                    }
                    // rows that read at the grid's resolution, marked for the value pass
                    body = body.replace(/<tr data-address="([^"]+)"/g,
                        (m, a) => fine.has(a) ? `${m} data-fine="1"` : m);
                    return `
                    <details class="dev-section" data-sec="${this._esc(id)}" data-widget="${widget}" data-decimals="${Number.isInteger(secCfg.decimals) ? secCfg.decimals : ''}" ${this._secOpen(dev, id) ? 'open' : ''}>
                        <summary><i aria-hidden="true" class="bi bi-chevron-right"></i>
                            ${this._esc(label)} <span class="dev-sec-count">${regs.length}</span></summary>
                        ${body}
                    </details>`;
                }).join('');
            box.innerHTML = html;
            // cache the live cells once — the per-tick update touches text only
            box.querySelectorAll('tr[data-address], .cell-tile[data-address]').forEach(el => {
                const sec = el.closest('details.dev-section');
                this._sectionCells[el.dataset.address] = {
                    val: el.querySelector('.table-value'),
                    unit: el.querySelector('.ds-unit'),
                    el, grid: el.classList.contains('cell-tile'),
                    activeOnly: sec?.dataset.widget === 'active_only', sec,
                    decimals: el.dataset.fine && sec?.dataset.decimals !== '' ? Number(sec.dataset.decimals) : null,
                };
            });
            this._wireDeviceSections(box, dev);
        }

        // value pass (every tick, in place)
        const store = this._dashStore();
        const bitmasks = (this.dashDisplay || {}).bitmasks || {};
        const gridVals = new Map();         // grid section → [[tile, value]]
        const active = new Map();           // active-only section → active rows
        rest.forEach(r => {
            const cell = this._sectionCells[String(this._rk(r))];
            if (!cell || !cell.val) return;
            const entry = store[this._rk(r)], numValue = entry?.value;
            let disp = this._displayValue(numValue, r);
            if (bitmasks[r.name] && typeof numValue === 'number') {
                disp = { text: this._bitList(numValue, bitmasks[r.name]), unit: '' };
            } else if (cell.decimals !== null && typeof numValue === 'number') {
                // the grid (and its summaries) read at the resolution the template asked for
                disp = { text: this._fmtNum(numValue, cell.decimals, true), unit: r.unit || '' };
            }
            if (cell.val.textContent !== disp.text) cell.val.textContent = disp.text;
            const cls = 'table-value ' + (this.getValueColorClass(entry, r) || 'value-normal');
            if (cell.val.className !== cls) cell.val.className = cls;
            if (cell.unit.textContent !== disp.unit) cell.unit.textContent = disp.unit;
            // an unused slot (0 V) or a missing reading is not the weak cell
            if (cell.grid && typeof numValue === 'number' && Number.isFinite(numValue) && numValue > 0) {
                const k = cell.sec; if (!gridVals.has(k)) gridVals.set(k, []);
                gridVals.get(k).push([cell.el, numValue]);
            } else if (cell.grid) {
                cell.el.classList.remove('ct-min', 'ct-max');
            }
            if (cell.activeOnly) {
                const on = this._isActiveValue(this._liveNum(entry) ?? numValue);
                if (cell.el.hidden === on) cell.el.hidden = !on;
                active.set(cell.sec, (active.get(cell.sec) || 0) + (on ? 1 : 0));
            }
        });
        // a grid marks its lowest and highest (the weak and the full cell)
        gridVals.forEach(list => {
            const vs = list.map(x => x[1]);
            const lo = Math.min(...vs), hi = Math.max(...vs), spread = hi > lo;
            const loTxt = this.t('dash.lowest', 'lowest'), hiTxt = this.t('dash.highest', 'highest');
            list.forEach(([el, v]) => {
                const isLo = spread && v === lo, isHi = spread && v === hi;
                el.classList.toggle('ct-min', isLo);
                el.classList.toggle('ct-max', isHi);
                // colour alone does not say it — the tile's name does
                const base = el.querySelector('.ct-label')?.textContent || '';
                const name = isLo ? `${base} (${loTxt})` : isHi ? `${base} (${hiTxt})` : base;
                if (el.getAttribute('aria-label') !== name) el.setAttribute('aria-label', name);
            });
        });
        // an active-only section shows what is active, or says nothing is
        active.forEach((n, sec) => {
            const none = sec.querySelector('.ds-none');
            if (none) none.hidden = n > 0;
            const cnt = sec.querySelector('.dev-sec-count');
            if (cnt && cnt.textContent !== String(n)) cnt.textContent = String(n);
            sec.classList.toggle('sec-alert', n > 0);
        });
    },

    // a bitmask as the list of what is set: 9 → "Cell 1, Cell 4"; 0 → "—"
    _bitList(v, pattern) {
        let n = Math.trunc(v);
        if (!Number.isFinite(n) || !n) return '—';
        // a signed register read as negative is the same bits, unsigned
        if (n < 0) n = n >= -0x8000 ? n + 0x10000 : n >= -0x80000000 ? n + 0x100000000 : -n;
        const out = [];
        for (let i = 0; n >= 1 && i < 53; i++, n = Math.floor(n / 2)) {
            if (n % 2) out.push(String(pattern).replace('{n}', i + 1));
        }
        return out.join(', ');
    },

    _isActiveValue(v) {
        if (v == null || typeof v === 'boolean') return !!v;
        if (typeof v === 'number') return v !== 0;
        return !['', '0', 'off', 'none', 'normal', 'ok', 'false', '—'].includes(String(v).trim().toLowerCase());
    },

    _wireDeviceSections(box, dev) {
        if (!box._secWired) {
            box._secWired = true;
            box.addEventListener('click', (e) => {
                const tr = e.target.closest('tr[data-address], .cell-tile[data-address]');
                if (tr) this.openValueHistory(tr.dataset.address);
            });
            box.addEventListener('keydown', (e) => this._historyKey(e, 'tr[data-address], .cell-tile[data-address]'));
        }
        // 'toggle' does not bubble — capture it; persist per device+section
        if (!box._secToggleWired) {
            box._secToggleWired = true;
            box.addEventListener('toggle', (e) => {
                const d = e.target;
                if (!d.matches || !d.matches('.dev-section')) return;
                const sec = d.dataset.sec;
                const devNow = this._dashDeviceId();
                try { localStorage.setItem(`mbg-sec-${devNow}-${sec}`, d.open ? '1' : '0'); }
                catch (err) { /* private mode */ }
            }, true);
        }
    },

    // what a gauge says: a time as it is written, a number in its best unit
    _gaugeText(entry, reg) {
        const value = entry && typeof entry === 'object' ? entry.value : entry;
        if (typeof value === 'string' && value !== '') return this._displayValue(value, reg);
        const f = this.formatValueWithUnit(value, reg.unit);
        return { text: this._fmtNum(f.value, f.decimals, f.keep), unit: f.unit };
    },

    updateGaugeWidget(card, reg, entry) {
        const value = this._liveNum(entry);
        const { min, max } = this.getGaugeRange(reg, value);
        const color = this.getGaugeColor(value, reg);

        // Update gauge arc
        let percent = 0;
        if (typeof value === 'number' && max > min) {
            percent = Math.max(0, Math.min(100, ((value - min) / (max - min)) * 100));
        }

        const radius = 45;
        const circumference = Math.PI * radius;
        const offset = circumference - (percent / 100) * circumference;

        const valuePath = card.querySelector('.gauge-value');
        if (valuePath) {
            valuePath.style.strokeDashoffset = offset;
            valuePath.style.stroke = color;
        }

        // Update number and unit display
        const numberEl = card.querySelector('.gauge-number');
        const unitEl = card.querySelector('.gauge-unit');
        if (numberEl) {
            const said = this._gaugeText(entry, reg);
            if (numberEl.textContent !== said.text) {
                numberEl.textContent = said.text;
            }
            if (unitEl && unitEl.textContent !== said.unit) {
                unitEl.textContent = said.unit;
            }
        }
    },

    // Shared sparkline geometry (dashboard SVG widgets). Returns the SVG path
    // string + the value range used for the min/max labels; `word(v)`: the text
    // a value came with (a time of day), if any.
    _sparkPath(history, width = 200, height = 60) {
        const values = history.map(h => h.value);
        const minVal = Math.min(...values);
        const maxVal = Math.max(...values);
        const range = maxVal - minVal || 1;
        const pathD = 'M ' + history.map((h, i) =>
            `${(i / (history.length - 1)) * width},${height - ((h.value - minVal) / range) * height}`
        ).join(' L ');
        return { pathD, minVal, maxVal, word: v => history.find(h => h.value === v)?.text };
    },

    updateChartWidget(card, reg) {
        const history = this.valueHistory[String(this._rk(reg))] || [];

        // Check if we need to replace placeholder with actual chart
        const placeholder = card.querySelector('.chart-placeholder');
        if (placeholder && history.length >= 2) {
            // Replace entire widget content with chart
            const chartContainer = card.querySelector('.widget-chart');
            if (chartContainer) {
                chartContainer.innerHTML = this.getChartContent(reg, history);
            }
            return;
        }

        if (history.length < 2) {
            return; // Not enough data yet
        }

        const { pathD, minVal, maxVal, word } = this._sparkPath(history);

        // Update path
        const pathEl = card.querySelector('.chart-line');
        if (pathEl) {
            pathEl.setAttribute('d', pathD);
        }

        // Update current value
        const currentEl = card.querySelector('.chart-current');
        if (currentEl) {
            const last = history[history.length - 1];
            currentEl.innerHTML = `${this._esc(last.text ?? this._fmtNum(last.value, 2))} <span>${this._esc(reg.unit)}</span>`;
        }

        // Update range
        const rangeEl = card.querySelector('.chart-range');
        if (rangeEl) {
            rangeEl.innerHTML = [minVal, maxVal].map(v => `<span>${this._esc(word(v) ?? this._fmtNum(v, 2))}</span>`).join(' ');
        }
    },

    getChartContent(reg, history) {
        const { pathD, minVal, maxVal, word } = this._sparkPath(history);

        const last = history[history.length - 1];
        const displayValue = this._esc(last.text ?? this._fmtNum(last.value, 2));

        return `
            <div class="chart-current">${displayValue} <span>${this._esc(reg.unit)}</span></div>
            <svg viewBox="0 0 200 60" class="chart-svg" preserveAspectRatio="none">
                <path class="chart-line" d="${pathD}" />
            </svg>
            <div class="chart-range">
                <span>${this._esc(word(minVal) ?? this._fmtNum(minVal, 2))}</span>
                <span>${this._esc(word(maxVal) ?? this._fmtNum(maxVal, 2))}</span>
            </div>
        `;
    },

    getGaugeRange(reg, value) {
        // Derive min/max from thresholds if not set in ui_config
        let min = reg.ui_config?.min;
        let max = reg.ui_config?.max;

        const usual = reg.thresholds ? (reg.thresholds.enabled ? reg.thresholds : null) : this.getThresholdTemplate(reg.unit, reg.name);
        if ((min == null || max == null) && usual) {
            const t = usual;
            const vals = [t.dangerLow, t.warningLow, t.warningHigh, t.dangerHigh].filter(v => v != null);
            if (vals.length > 0) {
                const tMin = Math.min(...vals);
                const tMax = Math.max(...vals);
                const margin = (tMax - tMin) * 0.15;
                if (min == null) min = Math.floor(tMin - margin);
                if (max == null) max = Math.ceil(tMax + margin);
            }
        }

        // nothing says its scale: 0 to 100, widened to a round number the value fits in
        if (max == null) {
            max = 100;
            if (typeof value === 'number' && value > max) {
                const p = 10 ** Math.floor(Math.log10(value));
                max = [2, 5, 10, 20].map(k => k * p).find(m => m >= value * 1.1);
            }
        }
        if (min == null) {
            min = 0;
            if (typeof value === 'number' && value < 0 && reg.ui_config?.max == null) {
                const p = 10 ** Math.floor(Math.log10(-value));
                min = -[2, 5, 10, 20].map(k => k * p).find(m => m >= -value * 1.1);
                if (!usual) max = Math.max(max, -min);
            }
        }
        return { min, max };
    },

    getGaugeColor(value, reg) {
        // Use thresholds for color if available
        if (typeof value === 'number' && reg.thresholds && reg.thresholds.enabled) {
            const colorClass = this.getValueColorClass(value, reg);
            const colorMap = {
                'value-danger': 'var(--danger-text)',
                'value-warning': 'var(--warning-text)',
                'value-success': 'var(--success-text)',
                'value-normal': reg.ui_config?.color || 'var(--accent)',
            };
            return colorMap[colorClass] || colorMap['value-normal'];
        }
        return reg.ui_config?.color || 'var(--accent)';
    },

    renderGaugeWidget(reg, entry) {
        const value = this._liveNum(entry);
        const { min, max } = this.getGaugeRange(reg, value);
        const color = this.getGaugeColor(value, reg);

        // Calculate percentage (0-100) using raw value against raw range
        let percent = 0;
        if (typeof value === 'number' && max > min) {
            percent = Math.max(0, Math.min(100, ((value - min) / (max - min)) * 100));
        }

        // SVG arc parameters
        const radius = 45;
        const circumference = Math.PI * radius; // Semi-circle
        const offset = circumference - (percent / 100) * circumference;

        // Format display value with unit scaling
        const { text: displayValue, unit: displayUnit } = this._gaugeText(entry, reg);

        return `
            <div class="widget-gauge">
                <svg viewBox="0 0 100 60" class="gauge-svg">
                    <!-- Background arc -->
                    <path class="gauge-bg" d="M 5 55 A 45 45 0 0 1 95 55" />
                    <!-- Value arc -->
                    <path class="gauge-value" d="M 5 55 A 45 45 0 0 1 95 55"
                          style="stroke: ${this._esc(color)}; stroke-dasharray: ${circumference}; stroke-dashoffset: ${offset};" />
                </svg>
                <div class="gauge-reading">
                    <span class="gauge-number">${this._esc(displayValue)}</span>
                    <span class="gauge-unit">${this._esc(displayUnit)}</span>
                </div>
                <div class="gauge-range">
                    <span>${this._esc(String(min))}</span>
                    <span>${this._esc(String(max))}</span>
                </div>
            </div>
        `;
    },

    renderChartWidget(reg) {
        const history = this.valueHistory[String(this._rk(reg))] || [];
        const canvasId = `chart-${this._rk(reg)}`;

        if (history.length < 2) {
            return `
                <div class="widget-chart">
                    <div class="chart-placeholder">${this.t('msg.collecting', "Collecting data...")}</div>
                </div>
            `;
        }

        const { pathD, minVal, maxVal, word } = this._sparkPath(history);

        const last = history[history.length - 1];
        const fmt = this.formatValueWithUnit(last.value, reg.unit);
        const displayValue = this._esc(last.text ?? this._fmtNum(fmt.value, fmt.decimals, fmt.keep));
        const fmtMin = this.formatValueWithUnit(minVal, reg.unit);
        const fmtMax = this.formatValueWithUnit(maxVal, reg.unit);

        return `
            <div class="widget-chart">
                <div class="chart-current">${displayValue} <span>${this._esc(fmt.unit)}</span></div>
                <svg viewBox="0 0 200 60" class="chart-svg" preserveAspectRatio="none">
                    <path class="chart-line" d="${pathD}" />
                </svg>
                <div class="chart-range">
                    <span>${word(minVal) != null ? this._esc(word(minVal)) : typeof fmtMin.value === 'number' ? this._fmtNum(fmtMin.value, fmtMin.decimals, fmtMin.keep) : this._fmtNum(minVal, 2)} ${fmtMin.unit !== reg.unit ? fmtMin.unit : ''}</span>
                    <span>${word(maxVal) != null ? this._esc(word(maxVal)) : typeof fmtMax.value === 'number' ? this._fmtNum(fmtMax.value, fmtMax.decimals, fmtMax.keep) : this._fmtNum(maxVal, 2)} ${fmtMax.unit !== reg.unit ? fmtMax.unit : ''}</span>
                </div>
            </div>
        `;
    },

    // ============ Customize Dashboard ============

    // Overwrite every dashboard widget's color with the convention default —
    // the explicit, user-triggered path (defaults otherwise apply only to NEW
    // widgets). Uses the same save pipeline as Customize.
    async reapplyDefaultColors(btn) {
        if (!await this.confirmAction({
            title: this.t('dash.reapplyColors', 'Reapply default colors'),
            message: this.t('dash.reapplyConfirm',
                'Overwrite ALL dashboard widget colors with the defaults from Settings → General?'),
            confirmLabel: this.t('dash.reapplyGo', 'Overwrite'), danger: true,
        })) return;
        if (btn) btn.disabled = true;
        try {
            const rows = this._dashCopy();
            rows.forEach(reg => {
                if (!reg.ui_show_on_dashboard) return;
                reg.ui_config = reg.ui_config || {};
                reg.ui_config.color = this._defaultColorFor(reg);
            });
            await this._saveDashRegisters(rows);
            this.updateDashboard(true);
            this.showToast('success', this.t('dash.reapplyColors', 'Reapply default colors'),
                           this.t('toast.done', 'done'));
        } catch (e) {
            this.showToast('error', this.t('toast.saveFailed', 'Save Failed'), this._errMsg(e));
        } finally { if (btn) btn.disabled = false; }
    },

    // ── Device switcher: a button naming the current device, a searchable
    // panel to jump to another (the VRM installation-switcher pattern). The
    // old chips row stopped scaling past a handful of devices.
    async renderDashDeviceChips() {
        const wrap = document.getElementById('deviceSwitcherWrap');
        if (!wrap) return;
        let devices = [];
        try { devices = (await this._fetchDevices(true)) || []; } catch (e) {}
        this._dashDevList = devices;
        if (devices.length < 2) { wrap.hidden = true; return; }   // one device → no switcher
        this._wireDeviceSwitcher(wrap);
        this._paintDashSwitcher();
    },

    // the switcher from what is known now: also after every status answer,
    // so it says "not responding" when no value arrives any more
    _paintDashSwitcher() {
        const devices = this._dashDevList || [];
        if (devices.length < 2) return;
        // button face: where am I, and is it healthy
        // ADR-0054: each device's one state, as every page says it
        const health = {};
        (this.status?.devices || []).forEach(d => { health[d.id] = DeviceState.of(d); });
        const active = this._dashDeviceId();
        const cur = devices.find(d => d.id === active);
        const dot = document.getElementById('deviceSwitcherDot');
        const name = document.getElementById('deviceSwitcherName');
        if (dot) {
            const h = health[active] || 'idle';
            dot.className = `state-dot bi ${DeviceState.icon(h)} st-lv-${DeviceState.level(h)}`;
            dot.title = DeviceState.word(h, this.t.bind(this));
        }
        if (name) name.textContent = (cur && (cur.name || cur.id)) || active;
        // the open list is somebody's: their search and place in it stay, it is drawn again when it opens
        if (document.getElementById('deviceSwitchPanel')?.hidden !== false) this._renderDeviceSwitchList(devices, health, active);
    },

    _renderDeviceSwitchList(devices, health, active) {
        const list = document.getElementById('deviceSwitchList');
        if (!list) return;
        const epName = id => (devices.find(d => d.endpoint_id === id && d.endpoint_name) || {}).endpoint_name || id;
        // found the way the Devices page finds them: name, id, kind (either
        // language), installation; case and diacritics never matter
        const words = d => this._fold([d.name, d.id, d.template, this._kindLabel(d.kind),
            (this._KIND_WORDS || {})[d.kind], d.endpoint_id ? epName(d.endpoint_id) : ''].filter(Boolean).join(' '));
        // a disabled device is there to be found, not to be opened: nothing
        // of it is live
        const row = (d, label, depth = 0) => {
            const off = d.enabled === false;
            const h = off ? '' : health[d.id];
            return `
            <button type="button" class="dsw-row ${d.id === active ? 'active' : ''}${off ? ' dsw-off' : ''}${depth ? ' dsw-sub' : ''}"
                    role="option" aria-selected="${d.id === active}" data-id="${this._esc(d.id)}"${off ? ` aria-disabled="true" title="${this._esc(this.t('pick.disabledNothing', 'Disabled — nothing live to show'))}"` : ''}
                   ${depth > 1 ? ` style="padding-left:${12 + depth * 14}px"` : ''}
                    data-search="${this._esc(words(d))}">
                ${DeviceState.dot(off ? 'disabled' : (h || 'idle'), this.t.bind(this), { decorative: off || (!!h && h !== 'ok') })}
                ${this._kindIconHtml(d.type || d.kind)}<span class="dsw-name">${this._esc(label)}</span>
                ${off ? `<span class="dsw-health">${this._esc(this.t('pick.disabled', 'disabled'))}</span>`
                    : (h && h !== 'ok') ? `<span class="dsw-health st-lv-${DeviceState.level(h)}">${this._esc(DeviceState.word(h, this.t.bind(this)))}</span>` : ''}
            </button>`;
        };
        // a device's parts under it; disabled ones there too, greyed
        const kids = new Map();
        devices.filter(d => d.component_of).forEach(d => {
            if (!kids.has(d.component_of)) kids.set(d.component_of, []);
            kids.get(d.component_of).push(d);
        });
        const withKids = (d, depth = 0, seen = new Set()) => {
            if (seen.has(d.id)) return '';
            seen.add(d.id);
            return row(d, d.name || d.id, depth) + (kids.get(d.id) || []).map(k => withKids(k, depth + 1, seen)).join('');
        };
        // a part whose device is not listed is still listed, on its own
        const ids = new Set(devices.map(d => d.id));
        const standalone = devices.filter(d => !d.endpoint_id && (!d.component_of || !ids.has(d.component_of)));
        const byEp = new Map();
        devices.filter(d => d.endpoint_id).forEach(d => {
            if (!byEp.has(d.endpoint_id)) byEp.set(d.endpoint_id, []);
            byEp.get(d.endpoint_id).push(d);
        });
        list.innerHTML = standalone.map(d => withKids(d)).join('')
            + [...byEp.entries()].map(([pid, units]) => `<div class="dsw-group" data-group role="group" aria-label="${this._esc(epName(pid))}">
                    <div class="dsw-group-name" aria-hidden="true"><i class="bi bi-diagram-3"></i> ${this._esc(epName(pid))}</div>
                    ${units.map(d => withKids(d)).join('')}</div>`).join('');
    },

    _deviceSwitchOpen(open) {
        const panel = document.getElementById('deviceSwitchPanel');
        const btn = document.getElementById('deviceSwitcherBtn');
        if (!panel || !btn) return;
        if (open && panel.hidden) this._paintDashSwitcher();
        panel.hidden = !open;
        btn.setAttribute('aria-expanded', String(open));
        if (open) {
            const s = document.getElementById('deviceSwitchSearch');
            if (s) { s.value = ''; this._filterDeviceSwitch(''); s.focus(); }
        }
    },

    _filterDeviceSwitch(q) {
        const list = document.getElementById('deviceSwitchList');
        if (!list) return;
        const ws = this._findWords(q);
        list.querySelectorAll('.dsw-row').forEach(r => {
            r.hidden = !ws.every(w => this._findWordHit(r.dataset.search || '', w));
        });
        // a group header with every unit filtered out disappears with them
        list.querySelectorAll('[data-group]').forEach(g => {
            g.hidden = ![...g.querySelectorAll('.dsw-row')].some(r => !r.hidden);
        });
    },

    _wireDeviceSwitcher(wrap) {
        if (wrap._dswWired) return;
        wrap._dswWired = true;
        const btn = document.getElementById('deviceSwitcherBtn');
        const panel = document.getElementById('deviceSwitchPanel');
        const search = document.getElementById('deviceSwitchSearch');
        if (btn) btn.addEventListener('click', () =>
            this._deviceSwitchOpen(panel ? panel.hidden : true));
        if (search) search.addEventListener('input', () =>
            this._filterDeviceSwitch(search.value));
        if (panel) panel.addEventListener('click', (e) => {
            const r = e.target.closest('.dsw-row');
            if (!r || r.getAttribute('aria-disabled') === 'true') return;
            this._deviceSwitchOpen(false);
            // the way a row of the overview opens it: the address names the
            // device, so Back, a reload and a shared link keep it
            this.openFleetDevice(r.dataset.id);
        });
        document.addEventListener('click', (e) => {
            if (panel && !panel.hidden && !wrap.contains(e.target)) this._deviceSwitchOpen(false);
        });
        wrap.addEventListener('keydown', (e) => {
            if (e.key === 'Escape' && panel && !panel.hidden) {
                this._deviceSwitchOpen(false);
                if (btn) btn.focus();
                return;
            }
            // arrows walk the rows shown (from the search box too), Home/End
            // jump; Enter on a row is its own button
            if (!panel || panel.hidden || !['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(e.key)) return;
            const rows = [...panel.querySelectorAll('.dsw-row')].filter(r => !r.hidden && !r.closest('[hidden]'));
            if (!rows.length) return;
            const i = rows.indexOf(document.activeElement);
            if ((e.key === 'Home' || e.key === 'End') && i < 0) return;      // the caret's, in the search box
            e.preventDefault();
            const next = e.key === 'Home' ? 0 : e.key === 'End' ? rows.length - 1
                : e.key === 'ArrowDown' ? Math.min(rows.length - 1, i + 1) : i <= 0 ? -1 : i - 1;
            if (next < 0) { search?.focus(); return; }
            rows[next].focus();
        });
    },

    async switchDashDevice(id) {
        // the same device, its rows read: before the device list was known the
        // first device was "" and its rows an empty list (H4)
        if (id === this._dashDeviceId() && this._dashRegsFor === id) return;
        await this._setDashDevice(id);
        // rebuild the grid from scratch — widgets belong to another device now
        const grid = document.getElementById('dashboardGrid');
        if (grid) grid.innerHTML = '';
        this.updateDashboard();
        this.renderDashDeviceChips();
    },

    // Persist the DASHBOARD device's register list (?device= for non-primary).
    // `rows`: a changed copy — it becomes what the dashboard shows only once
    // the gateway has taken it, so a refused save leaves the screen as it was
    async _saveDashRegisters(rows = this._dashRegs()) {
        const qs = this._dashIsPrimary() ? '' : ('?device=' + encodeURIComponent(this._dashDeviceId()));
        const r = await this._selSave(this._dashSel, qs, rows);
        if (!r.ok) throw new Error(this._respError(r, await r.json().catch(() => ({}))));
        // the Measurements page may hold the same list (the primary's)
        if (this.selectedRegisters === this.dashRegisters) this.selectedRegisters = rows;
        this.dashRegisters = rows;
    },
    _dashCopy() { return JSON.parse(JSON.stringify(this._dashRegs())); },

    openCustomizeDashModal() {
        const modal = document.getElementById('customizeDashModal');
        const list = document.getElementById('customizeList');

        // Sort by dashboard_order if exists
        const sortedRegs = [...this._dashRegs()].sort((a, b) => {
            const orderA = a.ui_config?.dashboard_order ?? 999;
            const orderB = b.ui_config?.dashboard_order ?? 999;
            return orderA - orderB;
        });

        // Build list of all selected registers
        let html = '';
        sortedRegs.forEach((reg, index) => {
            const checked = reg.ui_show_on_dashboard ? 'checked' : '';
            const widgetType = reg.ui_widget || 'value';
            const isWide = reg.ui_config?.wide ? 'active' : '';

            html += `
                <div class="customize-item" data-address="${this._rk(reg)}" draggable="true">
                    <i aria-hidden="true" class="bi bi-grip-vertical customize-drag-handle"></i>
                    <input type="checkbox" data-address="${this._rk(reg)}" ${checked} aria-label="${this._esc(reg.label || reg.name)}">
                    <div class="customize-item-info">
                        <div class="customize-item-label">${this._esc(this._labelWord(reg.label || reg.name, reg.name))}</div>
                        <div class="customize-item-details">${this._esc(reg.name)} · ${this._esc(reg.unit || 'N/A')}<span class="customize-over-note"> · ${this._esc(this.t('dash.overCap', 'only in the list under the cards'))}</span></div>
                    </div>
                    <div class="customize-item-controls">
                        <select class="customize-select" data-address="${this._rk(reg)}" data-field="widget" aria-label="${this._esc(this.t('dash.widgetType', 'Widget type'))} — ${this._esc(reg.label || reg.name)}">
                            <option value="value" ${widgetType === 'value' ? 'selected' : ''}>${this.t('lbl.value', "Value")}</option>
                            <option value="gauge" ${widgetType === 'gauge' ? 'selected' : ''}>${this.t('lbl.gauge', "Gauge")}</option>
                            <option value="chart" ${widgetType === 'chart' ? 'selected' : ''}>${this.t('lbl.chart', "Chart")}</option>
                        </select>
                        <button class="customize-size-toggle ${isWide}" data-address="${this._rk(reg)}" title="${this._esc(this.t('dash.wideWidget', 'Wide widget'))}" aria-pressed="${isWide ? 'true' : 'false'}">
                            <i aria-hidden="true" class="bi bi-arrows-expand"></i> ${this._esc(this.t('dash.wide', 'Wide'))}
                        </button>
                        <button class="btn-action customize-move" data-dir="-1" title="${this._esc(this.t('dash.moveUp', 'Move up'))}" aria-label="${this._esc(this.t('dash.moveUp', 'Move up'))} — ${this._esc(reg.label || reg.name)}"><i aria-hidden="true" class="bi bi-chevron-up"></i></button>
                        <button class="btn-action customize-move" data-dir="1" title="${this._esc(this.t('dash.moveDown', 'Move down'))}" aria-label="${this._esc(this.t('dash.moveDown', 'Move down'))} — ${this._esc(reg.label || reg.name)}"><i aria-hidden="true" class="bi bi-chevron-down"></i></button>
                    </div>
                </div>
            `;
        });

        if (this._dashRegs().length === 0) {
            html = this._stateBlock({ kind: 'empty', live: true, reason: this.t('msg.noMonitoredAdd', 'No measurements monitored. Add measurements first.') });
        }

        list.innerHTML = html;

        // Setup drag-drop
        this.setupCustomizeDragDrop(list);

        // Setup size toggle buttons
        list.querySelectorAll('.customize-size-toggle').forEach(btn => {
            btn.addEventListener('click', () => {
                btn.setAttribute('aria-pressed', String(btn.classList.toggle('active')));
            });
        });

        // keyboard alternative to the drag reorder (the drag was the ONLY way
        // to reorder — unusable without a pointer)
        list.querySelectorAll('.customize-move').forEach(btn => {
            btn.addEventListener('click', () => {
                const item = btn.closest('.customize-item');
                const sib = +btn.dataset.dir < 0 ? item.previousElementSibling : item.nextElementSibling;
                if (!sib || !sib.classList.contains('customize-item')) return;
                if (+btn.dataset.dir < 0) sib.before(item); else sib.after(item);
                btn.focus();
                this._customizeCount();
            });
        });
        list.querySelectorAll('.customize-item > input[type="checkbox"]').forEach(c =>
            c.addEventListener('change', () => this._customizeCount()));
        this._customizeCount();

        // the order, the ticks, the kinds and the widths, not only what was typed
        const now = () => JSON.stringify([...list.querySelectorAll('.customize-item')].map(i => [i.dataset.address,
            i.querySelector('input[type="checkbox"]').checked, i.querySelector('.customize-select').value,
            i.querySelector('.customize-size-toggle').classList.contains('active')]));
        const was = now();
        modal._dirty = () => now() !== was;

        this.openModal('customizeDashModal');
    },

    // the dashboard shows the first HERO_CAP ticked as cards: where the line
    // falls is said here, not found out after saving
    _customizeCount() {
        const list = document.getElementById('customizeList'), cap = this.HERO_CAP;
        const on = [...list.querySelectorAll('.customize-item')].filter(i => {
            i.classList.remove('customize-over', 'customize-cap');
            return i.querySelector('input[type="checkbox"]').checked;
        });
        on.slice(cap).forEach(i => i.classList.add('customize-over'));
        if (on.length > cap) on[cap - 1].classList.add('customize-cap');
        const el = document.getElementById('customizeCount');
        const text = on.length > cap
            ? this.t('dash.cardsOver', '{n} ticked: the first {cap} are cards, the other {m} appear only in the list under the cards.', { n: on.length, cap, m: on.length - cap })
            : this.t('dash.cardsOf', '{n} of {cap} cards', { n: on.length, cap });
        if (el && el.textContent !== text) el.textContent = text;
    },

    setupCustomizeDragDrop(list) {
        let draggedItem = null;

        list.querySelectorAll('.customize-item').forEach(item => {
            item.addEventListener('dragstart', (e) => {
                draggedItem = item;
                item.classList.add('dragging');
                e.dataTransfer.effectAllowed = 'move';
            });

            item.addEventListener('dragend', () => {
                item.classList.remove('dragging');
                list.querySelectorAll('.customize-item').forEach(i => i.classList.remove('drag-over'));
                draggedItem = null;
            });

            item.addEventListener('dragover', (e) => {
                e.preventDefault();
                e.dataTransfer.dropEffect = 'move';
                if (item !== draggedItem) {
                    item.classList.add('drag-over');
                }
            });

            item.addEventListener('dragleave', () => {
                item.classList.remove('drag-over');
            });

            item.addEventListener('drop', (e) => {
                e.preventDefault();
                item.classList.remove('drag-over');
                if (draggedItem && draggedItem !== item) {
                    const allItems = [...list.querySelectorAll('.customize-item')];
                    const draggedIdx = allItems.indexOf(draggedItem);
                    const targetIdx = allItems.indexOf(item);

                    if (draggedIdx < targetIdx) {
                        item.parentNode.insertBefore(draggedItem, item.nextSibling);
                    } else {
                        item.parentNode.insertBefore(draggedItem, item);
                    }
                    this._customizeCount();
                }
            });
        });
    },

    closeCustomizeDashModal() {
        this.closeModal('customizeDashModal');
    },

    async saveCustomizeDash() {
        const list = document.getElementById('customizeList');
        const items = list.querySelectorAll('.customize-item');
        const btn = document.getElementById('customizeDashSave');

        // a copy: a refused save must not leave the change on the screen
        const rows = this._dashCopy();
        items.forEach((item, index) => {
            const address = parseInt(item.dataset.address);       // the register's key (_rk)
            const reg = rows.find(r => this._rk(r) === address);
            if (reg) {
                // Visibility
                const checkbox = item.querySelector('input[type="checkbox"]');
                reg.ui_show_on_dashboard = checkbox?.checked ?? false;

                // Widget type
                const widgetSelect = item.querySelector('.customize-select');
                if (widgetSelect) {
                    reg.ui_widget = widgetSelect.value;
                }

                // Size (wide)
                const sizeToggle = item.querySelector('.customize-size-toggle');
                if (!reg.ui_config) reg.ui_config = {};
                reg.ui_config.wide = sizeToggle?.classList.contains('active') ?? false;

                // Order
                reg.ui_config.dashboard_order = index;
            }
        });

        this.setButtonLoading(btn, true);

        // Save to server
        try {
            await this._saveDashRegisters(rows);
            this.closeCustomizeDashModal();
            this.showToast('success', this.t('toast.dashboardUpdated', 'Dashboard Updated'), this.t('toast.layoutSaved', 'Layout and settings saved'));

            // Refresh dashboard - clear and recreate
            document.getElementById('dashboardGrid').innerHTML = '';
            this.updateDashboard();

        } catch (error) {
            this.showToast('error', this.t('toast.saveFailed', 'Save Failed'), error.message);
        } finally {
            this.setButtonLoading(btn, false);
        }
    }
});
