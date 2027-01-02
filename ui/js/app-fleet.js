/* Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
 * Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>
 * SPDX-License-Identifier: AGPL-3.0-or-later
 */
// Fleet overview — the dashboard's default face when several devices exist.
// One row per device (health, alarms, hero metrics), grouped by endpoint and
// sorted by severity: problems surface, browsing is optional. Clicking a row
// opens the per-device widget view (the old dashboard), Back returns here.
Object.assign(JanitzaMonitor.prototype, {

    // fleet is only meaningful with 2+ devices; single-device installs keep
    // the classic per-device dashboard with zero fleet chrome
    _fleetCapable() {
        return ((this.fleetData && this.fleetData.devices) || []).length >= 2;
    },

    _fleetVisible() {
        return this.currentPage === 'dashboard' && this._fleetCapable()
            && (this._dashMode || 'fleet') === 'fleet';
    },

    async initFleet() {
        // fleet is the dashboard's DEFAULT face: every page load lands here
        // (drill-in is session state, deliberately not persisted)
        this._dashMode = 'fleet';
        this._fleetQuery = '';
        this._fleetProblems = false;
        this._wireFleetControls();
        await this.refreshFleet();
        this._applyDashMode();
        // alarm counts + health are server-side judgements → refetch; hero
        // values additionally stream in live over the websocket (_fleetIngest)
        this._fleetTimer = setInterval(() => {
            // …and a fleet that never loaded is asked again, or one refusal at
            // boot would leave the single-device face until a reload
            const due = this._fleetVisible() || (this.currentPage === 'dashboard' && !this.fleetData);
            if (due && document.visibilityState === 'visible') {
                this.refreshFleet();
            }
        }, 5000);
    },

    _wireFleetControls() {
        const search = document.getElementById('fleetSearch');
        if (search) search.addEventListener('input', () => {
            this._fleetQuery = search.value.trim().toLowerCase();
            this.renderFleet();
        });
        const probs = document.getElementById('fleetProblemsBtn');
        if (probs) probs.addEventListener('click', () => {
            this._fleetProblems = !this._fleetProblems;
            probs.setAttribute('aria-pressed', String(this._fleetProblems));
            probs.classList.toggle('active', this._fleetProblems);
            this.renderFleet();
        });
        const back = document.getElementById('fleetBackBtn');
        if (back) back.addEventListener('click', () => this.showFleetView());
        const view = document.getElementById('fleetView');
        if (view) view.addEventListener('click', (e) => {
            const pin = e.target.closest('.fleet-pin');
            if (pin) { e.stopPropagation(); this._toggleOverviewPin(pin.dataset.pin); return; }
            const attn = e.target.closest('.fleet-attn-item');   // UX-04: the attention strip shortcuts
            if (attn && attn.dataset.id) { this.openFleetDevice(attn.dataset.id); return; }
            const row = e.target.closest('.fleet-row');
            if (row && row.dataset.id) this.openFleetDevice(row.dataset.id);
        });
    },

    // show/hide the two dashboard faces; the widget toolbar belongs to the
    // per-device face only
    _applyDashMode() {
        const fleet = this._fleetVisible() || (this._fleetCapable()
            && (this._dashMode || 'fleet') === 'fleet');
        const set = (id, hidden) => {
            const el = document.getElementById(id);
            if (el) el.hidden = hidden;
        };
        set('fleetControls', !fleet);
        set('fleetView', !fleet);
        set('siteStrip', !fleet);      // renderSiteStrip re-hides it when empty
        // the banner of ONE device belongs to that device's face: drawn before
        // the fleet had answered, it stayed alone under the whole list
        if (fleet) document.getElementById('devStaleBadge')?.remove();
        set('dashboardGrid', fleet);
        set('deviceSections', fleet);
        set('deviceSwitcherWrap', fleet);
        set('dashboardDensityToggle', fleet);
        set('customizeDashBtn', fleet);
        set('fleetBackBtn', fleet || !this._fleetCapable());
        this._paintStale();            // each face has its own feed
        this.renderOverview();
        this.renderQuick();
    },

    async refreshFleet() {
        if (this._fleetBusy) return;             // a slow answer is not asked for twice
        this._fleetBusy = true;
        try {
            this.fleetData = await this._getJson('/api/fleet', 8000);
            this._fleetAt = Date.now();
            this._fleetLost = false;
        } catch (e) { this._fleetLost = true; this._paintStale(); return; }
        finally { this._fleetBusy = false; }
        this._applyDashMode();
        await this._refreshPinValues();
        if (this._fleetVisible()) this.renderFleet();
    },

    showFleetView() {
        this._dashMode = 'fleet';
        this._applyDashMode();
        this.renderFleet();
        this.refreshFleet();
    },

    async openFleetDevice(id) {
        // record which overview row we drilled from, so Back focuses it (the router
        // already captured the overview's scroll into _routeLeave before this ran)
        this._routeLeave = { ...(this._routeLeave || {}), opened: id };
        this._dashMode = 'device';
        this._applyDashMode();
        await this.switchDashDevice(id);
        this.updateDashboard();
        this.renderDashDeviceChips();
    },

    // live hero values: the websocket already broadcasts every device's
    // updates — harvest the addresses the fleet rows show, re-render at 1Hz
    _fleetIngest(msg) {
        if (!this._fleetVisible() || !this.fleetData || !msg.values) return;
        const devId = msg.device || this._primaryDeviceId();
        const dev = (this.fleetData.devices || []).find(d => d.id === devId);
        if (!dev) return;
        let touched = false;
        // personalized site cards stream too
        this._overviewPins().forEach(p => {
            if (p.id !== devId || p.address == null) return;
            const item = msg.values[String(p.address)];
            if (item) {
                this._pinValues = this._pinValues || {};
                const at = Date.now() - (msg.ts && item.ts ? Math.max(0, msg.ts - item.ts) * 1000 : 0), had = this._pinValues[devId] || {};
                this._pinValues[devId] = { ...had, [String(p.address)]: { ...had[String(p.address)], ...item, at } };
                touched = true;
            }
        });
        (dev.hero || []).forEach(m => {
            const item = msg.values[String(m.key ?? m.address)];      // the store key (address in its table)
            if (item && item.value !== m.value) { m.value = item.value; touched = true; }
        });
        if (!touched) return;
        const now = Date.now();
        if (now - (this._fleetLastRender || 0) >= 1000) {
            this._fleetLastRender = now;
            this.renderFleet();
        }
    },

    // ── Site strip: the energy story above the fleet ──────────────────────
    // One card per installation (live aggregate power, units online) plus the
    // devices the operator PINNED to the overview (their first hero metric).
    // Pins are a per-browser view preference, like density and collapse state.
    // pins v2: {id, address?, name?, label?, unit?, title?} — address picks
    // WHICH metric the card shows (default: the device's first hero metric),
    // title overrides the label. v1 stored bare id strings; normalize them.
    _overviewPins() {
        try {
            const raw = JSON.parse(localStorage.getItem('mbg-overview-pins') || '[]');
            return raw.map(p => (typeof p === 'string' ? { id: p } : p))
                      .filter(p => p && p.id);
        } catch (e) { return []; }
    },

    _savePins(pins) {
        try { localStorage.setItem('mbg-overview-pins', JSON.stringify(pins)); }
        catch (e) { /* private mode */ }
    },

    _toggleOverviewPin(id) {
        const pins = this._overviewPins();
        const i = pins.findIndex(p => p.id === id);
        if (i >= 0) pins.splice(i, 1); else pins.push({ id });
        this._savePins(pins);
        this._refreshPinValues();
        this.renderFleet();
    },

    // the device view drawn again from nothing (another language)
    redrawDashDevice() {
        const grid = document.getElementById('dashboardGrid');
        if (grid) grid.innerHTML = '';
        this._sectionsKey = '';
        this.updateDashboard();
        this.renderDashDeviceChips();
        this.renderOverview();
        this.renderQuick();
    },

    // live values for pins on a CUSTOM metric (the default metric rides in
    // the fleet hero payload; a chosen address needs the device's own store)
    async _refreshPinValues() {
        if (!this._fleetVisible()) return;
        const custom = this._overviewPins().filter(p => p.address != null);
        const devs = [...new Set(custom.map(p => p.id))];
        this._pinValues = this._pinValues || {};
        await Promise.all(devs.map(async id => {
            try {
                const d = await this._getJson('/api/values?device=' + encodeURIComponent(id));
                const vals = {};
                Object.entries(d.values || {}).forEach(([a, v]) => { vals[a] = { ...v, at: this._readAt(d, v) }; });
                this._pinValues[id] = vals;
                (this._pinOld = this._pinOld || {})[id] = false;
            } catch (e) { (this._pinOld = this._pinOld || {})[id] = true; /* keep last, marked */ }
        }));
    },

    _powerText(w) {
        if (typeof w !== 'number' || !isFinite(w)) return null;
        const fmt = this.formatValueWithUnit(w, 'W');
        return { v: this._fmtNum(fmt.value, fmt.decimals, fmt.keep), u: fmt.unit };
    },

    renderSiteStrip() {
        const strip = document.getElementById('siteStrip');
        if (!strip) return;
        if (!this._fleetVisible()) { strip.hidden = true; return; }
        const data = this.fleetData || {};
        const pins = this._overviewPins();
        const cards = [];
        (data.endpoints || []).forEach(p => {
            if (p.enabled === false) return;
            // the template's headline metric when the units declare one (a
            // battery bank's power), else the installation's AC power
            const c = p.card;
            let pw = null;
            if (c && typeof c.value === 'number') {
                const fmt = this.formatValueWithUnit(c.value, c.unit || '');
                pw = { v: this._fmtNum(fmt.value, fmt.decimals, fmt.keep), u: fmt.unit };
            } else if (c && c.value != null) {
                pw = { v: this._esc(String(c.value)), u: '' };
            } else {
                pw = this._powerText(p.power_active_total);
            }
            // the page's one count, as in the list below
            const units = (data.devices || []).filter(d => d.endpoint_id === p.id);
            const n = DeviceState.count(units, { standby: document.body.classList.contains('role-standby') });
            const ok = n.total > 0 && n.online === n.total;
            cards.push(`
                <div class="site-card-wrap" data-key="ep:${this._esc(p.id)}"><button type="button" class="site-card" data-endpoint="${this._esc(p.id)}">
                    <div class="site-card-label"><i aria-hidden="true" class="bi bi-diagram-3"></i> ${this._esc(p.name)}</div>
                    <div class="site-card-value" ${c && c.hint ? `title="${this._esc(this._labelWord(c.label, c.field))} · ${this._esc(this._saidText(c.hint))}"` : ''}>${pw ? `${pw.v}<span class="site-card-unit">${this._esc(pw.u)}</span>` : '--'}</div>
                    <div class="site-card-sub">${this._esc(c ? this._labelWord(c.label || '', c.field) : this.t('fleet.acSum', 'Inverters, AC power together'))}</div>
                    <div class="site-card-sub ${ok ? '' : 'site-card-warn'}">${this._onlineHtml(units)}</div>
                </button></div>`);
        });
        const byId = {};
        (data.devices || []).forEach(d => { byId[d.id] = d; });
        pins.forEach(pin => {
            const d = byId[pin.id];
            if (!d) return;                       // pinned device no longer exists
            let value, unit, metricLabel, other = false, age = null;
            if (pin.address != null) {            // personalized metric
                const e = (this._pinValues?.[pin.id] || {})[String(pin.address)];
                // the address may give another measurement by now: its number under the name that was
                // chosen would be false. The unit is the one the device says today (UI-05)
                other = !!(e && pin.name && e.name && e.name !== pin.name);
                value = other ? undefined : e?.value;
                unit = e?.unit ?? pin.unit ?? '';
                age = other ? null : this._oldFor(e?.at, e?.interval);
                metricLabel = this._labelWord(pin.label, pin.name) || pin.name || '';
            } else {                              // default: first hero metric
                const m = (d.hero || [])[0];
                value = m?.value;
                unit = m?.unit || '';
                metricLabel = this._fleetMetricLabel(m) || d.health || '';
            }
            const disp = this._displayValue(value, { unit });
            const st = DeviceState.of(d);               // the row's own state and words (ADR-0054)
            const held = this._heldOf(d);
            const old = held || age != null || (pin.address != null && (this._pinOld || {})[pin.id]);
            const why = other ? this.t('fleet.cardOther', 'This measurement changed on the device. Choose it again.')
                : held ? held.text : age != null ? this.t('held.last', 'last value {ago}', { ago: this._ago(age) }) : this.t('fleet.lastKnown', 'last known');
            const oldTxt = old || other ? `<div class="site-card-sub ${st === 'asleep' && !other ? '' : 'site-card-warn'}">${this._esc(why)}</div>` : '';
            cards.push(`
                <div class="site-card-wrap" data-key="pin:${this._esc(pin.id)}"><button type="button" class="site-card" data-device="${this._esc(pin.id)}">
                    <div class="site-card-label">${this._esc(pin.title || d.name || d.id)}</div>
                    <div class="site-card-value ${old ? 'held-value' : ''}">${this._esc(disp.text)}<span class="site-card-unit">${this._esc(disp.unit)}</span></div>
                    <div class="site-card-sub">${this._esc(pin.title ? (d.name || d.id) : metricLabel)}</div>
                    ${oldTxt}
                </button>
                <button type="button" class="site-card-edit" data-edit="${this._esc(pin.id)}"
                        ${this._ib(this.t('fleet.editCard', 'Customize card'), pin.title || d.name || d.id)}>
                    <i aria-hidden="true" class="bi bi-pencil"></i>
                </button></div>`);
        });
        strip.hidden = cards.length === 0;
        this._morph(strip, cards.join(''));      // in place: a focused card keeps the focus
        if (!strip._siteWired) {
            strip._siteWired = true;
            strip.addEventListener('click', (e) => {
                const edit = e.target.closest('.site-card-edit');
                if (edit) { e.stopPropagation(); this.openSiteCardModal(edit.dataset.edit); return; }
                const c = e.target.closest('.site-card');
                if (!c) return;
                if (c.dataset.device) this.openFleetDevice(c.dataset.device);
                else if (c.dataset.endpoint && this.openEndpointDetail) this.openEndpointDetail(c.dataset.endpoint);
            });
        }
    },

    // ── Site card personalization modal ────────────────────────────────────
    async openSiteCardModal(id) {
        const pins = this._overviewPins();
        const idx = pins.findIndex(p => p.id === id);
        if (idx < 0) return;
        const pin = pins[idx];
        const dev = ((this.fleetData || {}).devices || []).find(d => d.id === id);
        const title = document.getElementById('siteCardModalTitle');
        if (title) title.textContent = (dev && (dev.name || dev.id)) || id;
        // the device's full register list feeds the metric picker (for an
        // endpoint unit this is the union across its sources)
        let regs = [], why = '';
        try {
            regs = (await this._getJson('/api/registers/selected?device=' + encodeURIComponent(id))).registers || [];
            if (!regs.length) why = this.t('fleet.cardNoMetrics', 'This device has no selected measurements, so the card keeps what it shows.');
        } catch (e) { why = `${this.t('fleet.cardLoadFailed', 'The measurements could not be loaded, so nothing can be saved')}: ${this._loadWhy(e)}`; }
        // without the list a Save would put the card back on its default metric
        const say = document.getElementById('siteCardWhy');
        if (say) { say.textContent = why; say.hidden = !why; }
        ['siteCardSave', 'siteCardMetric'].forEach(x => { const el = document.getElementById(x); if (el) el.disabled = !regs.length; });
        this._siteCardRegs = regs;
        this._siteCardEditId = id;
        const sel = document.getElementById('siteCardMetric');
        if (sel) {
            // pin.address holds the register's store key (address in its table)
            const h0 = (dev?.hero || [])[0];
            const defAddr = pin.address != null ? pin.address : (h0 ? (h0.key ?? h0.address) : null);
            sel.innerHTML = regs.map(r => `
                <option value="${this._rk(r)}" ${String(this._rk(r)) === String(defAddr) ? 'selected' : ''}>
                    ${this._esc(r.label || r.name)}${r.unit ? ` (${this._esc(r.unit)})` : ''}
                </option>`).join('');
        }
        const lbl = document.getElementById('siteCardLabel');
        if (lbl) lbl.value = pin.title || '';
        this._wireSiteCardModal();
        this.openModal('siteCardModal');
    },

    closeSiteCardModal() { this.closeModal('siteCardModal'); },

    _wireSiteCardModal() {
        if (this._siteCardWired) return;
        this._siteCardWired = true;
        const save = document.getElementById('siteCardSave');
        if (save) save.addEventListener('click', () => {
            const pins = this._overviewPins();
            const idx = pins.findIndex(p => p.id === this._siteCardEditId);
            if (idx < 0) return this.closeSiteCardModal();
            const sel = document.getElementById('siteCardMetric');
            const reg = (this._siteCardRegs || []).find(r => String(this._rk(r)) === String(sel?.value));
            const titleTxt = (document.getElementById('siteCardLabel')?.value || '').trim();
            const pin = { id: this._siteCardEditId };
            if (reg) {
                pin.address = this._rk(reg);
                pin.name = reg.name;
                pin.label = reg.label || reg.name;
                pin.unit = reg.unit || '';
            }
            if (titleTxt) pin.title = titleTxt;
            pins[idx] = pin;
            this._savePins(pins);
            this.closeSiteCardModal();
            this._refreshPinValues().then(() => this.renderSiteStrip());
        });
        const remove = document.getElementById('siteCardRemove');
        if (remove) remove.addEventListener('click', () => {
            const pins = this._overviewPins();
            const idx = pins.findIndex(p => p.id === this._siteCardEditId);
            if (idx >= 0) { pins.splice(idx, 1); this._savePins(pins); }
            this.closeSiteCardModal();
            this.renderFleet();
        });
        const move = (dir) => () => {
            const pins = this._overviewPins();
            const idx = pins.findIndex(p => p.id === this._siteCardEditId);
            const j = idx + dir;
            if (idx < 0 || j < 0 || j >= pins.length) return;
            [pins[idx], pins[j]] = [pins[j], pins[idx]];
            this._savePins(pins);
            this.renderSiteStrip();
        };
        document.getElementById('siteCardMoveLeft')?.addEventListener('click', move(-1));
        document.getElementById('siteCardMoveRight')?.addEventListener('click', move(1));
    },

    // severity: down > danger alarms > no-data (stale/idle/degraded) >
    // warnings > ok; disabled devices sink to the bottom
    _fleetRank(d) {
        if (d.enabled === false) return 90;
        // ADR-0054: the state every page shows (an asleep unit is no problem)
        const lv = DeviceState.level(DeviceState.of(d));
        const al = this._fleetAlarms(d);
        if (lv === 'critical') return 0;
        if (al.danger > 0) return 1;
        if (lv === 'warning') return 2;
        if (al.warning > 0) return 3;
        return 50;
    },

    // its value alarms, when they count (the Status page's rule too)
    _fleetAlarms(d) {
        const standby = document.body.classList.contains('role-standby');
        return (DeviceState.alarmsCount(d, { standby }) && d.alarms) || {};
    },

    // what a value alarm is about, as the Alarms page says it: the measurement, its value, its limit
    _alarmSaid(a) {
        const num = v => { const n = Number(v); return v === '' || v == null || !isFinite(n) ? String(v ?? '') : this._fmtNum(n, Math.abs(n) < 10 ? 2 : 1); };
        const u = a.unit ? ' ' + a.unit : '', label = a.label === a.field ? this._humanizeKey(a.label) : a.label, what = this._labelWord(label, a.field);
        const p = { what, value: num(a.value) + u, limit: num(a.limit) + u };
        return a.side === 'above' ? this.t('alarms.aboveLimit', '{what} = {value}, above the limit of {limit}', p)
            : a.side === 'below' ? this.t('alarms.belowLimit', '{what} = {value}, below the limit of {limit}', p) : this._alarmWords(label, p.value, a.field);
    },
    // an alarm word of a device; "Warning" after its name adds nothing
    _alarmWords(label, value, field) {
        const what = this._labelWord(label, field);
        return /^(warning|alarm)$/i.test(String(value).trim()) ? what : `${what}: ${this._valueWord(value)}`;
    },
    _alarmsSaid(list, max = 2) {
        return (list || []).slice(0, max).map(a => this._alarmSaid(a)).join(' · ') + ((list || []).length > max ? ` · +${list.length - max}` : '');
    },

    // a device's value alarms, said apart from its communication state
    _fleetAlarmChips(d) {
        const al = this._fleetAlarms(d), out = [];
        const said = sev => this._alarmsSaid((al.active || []).filter(a => a.severity === sev), 9);
        if (al.danger > 0) out.push(`<span class="state-chip st-lv-critical fleet-alarm" title="${this._esc(said('danger') || this.t('fleet.dangerAlarms', 'Danger thresholds exceeded'))}"><i class="bi bi-bell-fill" aria-hidden="true"></i>${this._esc(this.tn('fleet.attnDanger', al.danger, '{n} alarm'))}</span>`);
        if (al.warning > 0) out.push(`<span class="state-chip st-lv-warning fleet-alarm" title="${this._esc(said('warning') || this.t('fleet.warningAlarms', 'Warning thresholds exceeded'))}"><i class="bi bi-bell" aria-hidden="true"></i>${this._esc(this.tn('fleet.attnWarning', al.warning, '{n} warning'))}</span>`);
        return out.join('');
    },

    // how long, beside a state: "Not responding for 53 min"
    _fleetForHtml(s) {
        const age = this._span(s);
        return age ? ` <span class="fleet-age">${this._esc(this.t('fleet.forAge', 'for {age}', { age }))}</span>` : '';
    },

    // a fleet metric's label: what a device's meters give it goes by the
    // words its own page uses (the full label, which meter, is the tooltip)
    _fleetMetricLabel(m) {
        const said = (m && m.meters && this._meterValueWord(m.name)) || (m && m.label) || '';
        return this._labelWord(said && said === m.name ? this._humanizeKey(said) : said, m && m.name);    // a bare name is no label
    },

    _fleetRow(d) {
        const rank = this._fleetRank(d);
        const sev = (rank <= 1) ? 'sev-danger' : (rank < 50 ? 'sev-warning' : '');
        const h = d.health || 'idle';
        const st = DeviceState.of(d);
        // UX-03: when acquisition has stopped (No answer / stale / asleep) the hero numbers
        // are the LAST-KNOWN readings, not a current measurement. Label them locally
        // and de-emphasise them (not colour alone), so a stale value is not mistaken
        // for a fresh one. The age is carried by the fleet-health flag below.
        const held = this._heldOf(d);
        const lastKnown = !!held && (d.hero || []).some(m => m.value != null);
        const lkWord = this.t('fleet.lastKnown', 'last known');
        const metrics = (d.hero || []).map(m => {
            const disp = this._displayValue(m.value, { unit: m.unit });
            const label = this._fleetMetricLabel(m);
            const tip = m.label && m.label !== m.name ? m.label : label;
            const sr = lastKnown ? `<span class="sr-only">${this._esc(lkWord)} </span>` : '';
            return `<span class="fleet-metric" title="${this._esc(lastKnown ? lkWord + ': ' + tip : tip)}">
                <span class="fm-l">${this._esc(label)}</span>
                ${sr}<span class="fm-v">${this._esc(disp.text)}</span><span class="fm-u">${this._esc(disp.unit)}</span>
            </span>`;
        }).join('');
        const flags = [];
        const al = this._fleetAlarms(d);
        if (al.danger) flags.push(`<span class="fleet-badge fb-danger" title="${this._esc(this.t('fleet.dangerAlarms', 'Danger thresholds exceeded'))}">${al.danger}</span>`);
        if (al.warning) flags.push(`<span class="fleet-badge fb-warning" title="${this._esc(this.t('fleet.warningAlarms', 'Warning thresholds exceeded'))}">${al.warning}</span>`);
        if (st !== 'ok') {
            // asleep is no fault to count the time of: it says how old its values are
            const age = st === 'down' || st === 'stale' ? this._fleetForHtml(d.staleness_age_s)
                : ['asleep', 'reconnecting'].includes(st) && lastKnown ? ` <span class="fleet-age">${this._esc(held.last)}</span>` : '';
            // the same state the device pages show (ADR-0054)
            flags.push(`<span class="fleet-health">${this._verdictChip(d, st)}${age}</span>`);
        }
        const pinned = this._overviewPins().some(p => p.id === d.id);
        return `<div class="fleet-row-wrap" data-key="row:${this._esc(d.id)}"><button type="button" class="fleet-row ${sev}" data-id="${this._esc(d.id)}"
                        ${d.enabled === false ? 'data-disabled="1"' : ''}>
            ${DeviceState.dot(st, this.t.bind(this), { decorative: st !== 'ok' })}
            <span class="fleet-name" title="${this._esc(d.name && d.name !== d.id ? `${d.name} · ${d.id}` : d.id)}">${this._esc(d.name || d.id)}</span>
            <span class="fleet-metrics${lastKnown ? ' fleet-metrics--last-known' : ''}">${lastKnown ? `<i class="bi bi-clock-history fleet-lk-icon" aria-hidden="true" title="${this._esc(lkWord)}"></i>` : ''}${metrics}</span>
            <span class="fleet-flags">${flags.join('')}</span>
            <i class="bi bi-chevron-right" aria-hidden="true"></i>
        </button>
        <button type="button" class="fleet-pin ${pinned ? 'active' : ''}" data-pin="${this._esc(d.id)}"
                ${this._ib(pinned ? this.t('fleet.unpinOverview', 'Unpin from overview')
                                  : this.t('fleet.pinOverview', 'Pin to overview'), d.name || d.id)}>
            <i aria-hidden="true" class="bi ${pinned ? 'bi-pin-fill' : 'bi-pin'}"></i>
        </button></div>`;
    },

    renderFleet() {
        this.renderSiteStrip();
        const view = document.getElementById('fleetView');
        if (!view || !this.fleetData) return;
        let devices = (this.fleetData.devices || []).slice();
        const total = devices.length;
        const problems = devices.filter(d => this._fleetRank(d) < 50 && d.enabled !== false).length;

        if (this._fleetQuery) {
            devices = devices.filter(d =>
                (d.name || '').toLowerCase().includes(this._fleetQuery)
                || (d.id || '').toLowerCase().includes(this._fleetQuery));
        }
        if (this._fleetProblems) {
            devices = devices.filter(d => this._fleetRank(d) < 50);
        }

        const summary = document.getElementById('fleetSummary');
        if (summary) {
            summary.textContent = problems
                ? this.tn('fleet.summaryProblems', total, '{n} devices · {p} need attention', { p: problems })
                : this.tn('fleet.summaryOk', total, '{n} devices · all OK');
        }

        if (!devices.length) {
            this._morph(view, this._stateBlock({ kind: 'search', live: true,
                title: this.t('fleet.noMatch', 'No devices match.'),
                reason: (this._fleetQuery || this._fleetProblems) ? this.t('fleet.noMatchHint', 'Clear the search or the filter to see every device.') : '' }));
            return;
        }

        const bySev = (a, b) => this._fleetRank(a) - this._fleetRank(b)
            || String(a.name || a.id).localeCompare(String(b.name || b.id));
        const epName = {};
        (this.fleetData.endpoints || []).forEach(p => { epName[p.id] = p.name; });

        const standalone = devices.filter(d => !d.endpoint_id).sort(bySev);
        const byEp = new Map();
        devices.filter(d => d.endpoint_id).forEach(d => {
            if (!byEp.has(d.endpoint_id)) byEp.set(d.endpoint_id, []);
            byEp.get(d.endpoint_id).push(d);
        });

        // UX-04: surface the unresolved incidents BEFORE the full census — an explicit
        // "Needs attention" strip of the problem devices, each a shortcut to the device.
        // Only when not filtering (a filtered view is already a focused subset).
        let html = '';
        if (!this._fleetQuery && !this._fleetProblems) {
            const attn = (this.fleetData.devices || []).filter(d => this._fleetRank(d) < 50 && d.enabled !== false).sort(bySev);
            const stop = ((this.status || {}).drm || {}).stop;        // it has no device: its page is DRM
            if (attn.length || stop) {
                const items = attn.slice(0, 6).map(d => {
                    // ADR-0054: the communication state and the value alarms are
                    // two facts — two chips; a device that reads fine but raises
                    // an alarm shows only the alarm (FLEET-ATTN-1)
                    const st = DeviceState.of(d);
                    const lv = DeviceState.level(st);
                    const comm = lv === 'critical' || lv === 'warning' ? this._verdictChip(d, st) : '';
                    const held = st === 'reconnecting' ? this._heldOf(d) : null;
                    const age = st === 'down' || st === 'stale' ? this._fleetForHtml(d.staleness_age_s)
                        : held ? ` <span class="fleet-age">${this._esc(held.last)}</span>` : '';
                    const rowLv = this._fleetRank(d) <= 1 ? 'critical' : 'warning';
                    return `<button type="button" class="fleet-attn-item st-lv-${rowLv}" data-id="${this._esc(d.id)}">
                        <span class="fleet-attn-name">${this._esc(d.name || d.id)}</span>
                        <span class="fleet-attn-what">${comm}${age} ${this._fleetAlarmChips(d)}${(this._fleetAlarms(d).active || []).length ? ` <span class="fleet-attn-why">${this._esc(this._alarmsSaid(d.alarms.active))}</span>` : ''}${comm && d.health_reason ? ` <span class="fleet-attn-why">${this._esc(DeviceState.why(d, this.t.bind(this)))}</span>` : ''}</span>
                        <i class="bi bi-chevron-right" aria-hidden="true"></i></button>`;
                }).join('');
                const halt = stop ? `<a class="fleet-attn-item st-lv-critical" data-key="_drm" href="#/drm"><span class="fleet-attn-name">DRM</span>
                        <span class="fleet-attn-what">${this._esc(this._drmHalt(stop.kind === 'disconnect'))}</span><i class="bi bi-chevron-right" aria-hidden="true"></i></a>` : '';
                const more = attn.length > 6 ? `<div class="fleet-attn-more field-hint">${this.tn('fleet.attnMore', attn.length - 6, '+{n} more below')}</div>` : '';
                html += `<div class="fleet-attn" data-key="_attn" role="region" aria-label="${this._esc(this.t('fleet.attention', 'Needs attention'))}">
                    <div class="fleet-attn-head">${this._esc(this.t('fleet.attention', 'Needs attention'))} · ${attn.length + (stop ? 1 : 0)}</div>
                    <div class="fleet-attn-list">${halt}${items}</div>${more}</div>`;
            }
        }
        if (standalone.length) {
            html += `<div class="fleet-group" data-key="grp:_standalone"><div class="fleet-rows">${standalone.map(d => this._fleetRow(d)).join('')}</div></div>`;
        }
        // endpoint groups: the group with the worst unit first
        const groups = [...byEp.entries()].map(([pid, units]) => {
            units.sort(bySev);
            return { pid, units, rank: this._fleetRank(units[0]) };
        }).sort((a, b) => a.rank - b.rank);
        groups.forEach(g => {
            html += `<div class="fleet-group" data-key="grp:${this._esc(g.pid)}">
                <div class="fleet-group-head"><i aria-hidden="true" class="bi bi-diagram-3"></i>
                    ${this._esc(epName[g.pid] || g.pid)}
                    <span class="fleet-group-count">${this._onlineHtml((this.fleetData.devices || []).filter(d => d.endpoint_id === g.pid))}</span>
                </div>
                <div class="fleet-rows">${g.units.map(d => this._fleetRow(d)).join('')}</div>
            </div>`;
        });
        // UX-10: patch the keyed groups/rows in place (focus preserved) instead of
        // replacing the whole subtree ~1/sec, which blurred a focused pin/row.
        this._morph(view, html);
    },
});
