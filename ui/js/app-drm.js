// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
/*
 * DRM (ADR-0099): what each input of the grid operator's equipment means, the export limit that comes out, and
 * what was asked until now. The page writes to no device; the rules named on it do.
 */
Object.assign(JanitzaMonitor.prototype, {

    async renderDrmPage() {
        const el = document.getElementById('drmContent');
        if (!el) return;
        if (!this._drmTimer) this._drmTimer = setInterval(() => {
            if (this.currentPage === 'drm' && document.visibilityState === 'visible') this._drmLive();
        }, 2000);
        if (this._drmDirty) { this._drmLive(); return; }            // what was typed and not saved stays
        await this.loadDrm();
    },

    async loadDrm() {
        const el = document.getElementById('drmContent');
        try { this._drm = await this._getJson('/api/drm?boards=true', 10000); this._drmBoards = this._drm.boards || []; }
        catch (e) {
            el.innerHTML = this._loadFailed(this.t('drm.loadFailed', 'The order could not be read'), e,
                `<button type="button" class="btn btn-ghost btn-sm" ${this._act('loadDrm', [])}>${this._esc(this.t('common.retry', 'Try again'))}</button>`);
            return;
        }
        this._drmRows = this._drm.inputs.map(r => ({ device: r.device, field: r.field, label: r.label || '', active: r.active, mode: r.mode, percent: r.percent ?? '' }));
        this._drmMeter = this._drm.configured_meter;
        this._drmDirty = false;
        if (this._drmBoards.length || this._drmRows.length || this._drm.stop) await this._drmPaint();
        else await this._drmNoBoard();
    },

    // nothing here works without a board that reads the contacts: only which one to add, and how
    async _drmNoBoard() {
        const admin = this._isAdminView(), t = (k, d) => this._esc(this.t(k, d));
        let nodes = '';
        if (admin) try { nodes = (await this._getJson('/api/auth/status', 8000)).nodes_url || ''; } catch (e) { /* only the button is missing */ }
        if (this.currentPage !== 'drm') return;
        document.getElementById('drmContent').innerHTML = `<section class="settings-card drm-need" aria-labelledby="drmNeedH"><div class="settings-card-header"><h3 id="drmNeedH"><i aria-hidden="true" class="bi bi-cpu"></i> ${t('drm.need', 'Add a board for DRM first')}</h3></div>
            <div class="settings-card-body"><p>${t('drm.needWhy', "The grid operator's contacts come in through a board with optically isolated inputs, one for each contact. None is read here yet.")}</p>
              <dl><dt>${t('drm.needEsp', 'KinCony KC868 (ESP32)')}</dt><dd>${t('drm.needEspHow', 'A4: 4 inputs, A6: 6, A16: 16. It is flashed from the ESP nodes page, over USB, then found under Devices.')}${nodes || !admin ? '' : ' ' + t('drm.needNodes', 'The ESP nodes service is not set up here: Settings, Security.')}</dd>
                <dt>${t('drm.needWs', 'Waveshare Modbus RTU Relay (D)')}</dt><dd>${t('drm.needWsHow', '8 inputs, over RS485. Nothing to flash: add it as a device, with its template.')}</dd></dl></div>
            ${admin ? `<div class="settings-card-footer"><a class="btn btn-${nodes ? 'ghost' : 'primary'} btn-sm" href="#/devices">${t('drm.toDevices', 'Devices')}</a>${nodes ? `<a class="btn btn-primary btn-sm" href="${this._esc(nodes)}">${t('drm.toNodes', 'Flash an ESP32 board')}</a>` : ''}</div>` : ''}</section>`;
    },

    async _drmLive() {
        try { this._drm = await this._getJson('/api/drm', 8000); this._drmLost = false; } catch (e) { this._drmLost = true; }
        if (this.currentPage === 'drm') this._drmPaintNow();
    },

    _drmKw(w) { return w === null || w === undefined ? '–' : `${(w / 1000).toLocaleString(this._loc(), { maximumFractionDigits: 2 })} kW`; },
    _drmMode(m) {
        return { reduce: this.t('drm.m.reduce', 'Reduce the export by'), maximum: this.t('drm.m.maximum', 'Export at most'),
                 stop: this.t('drm.m.stop', 'Stop the plant'), disconnect: this.t('drm.m.disconnect', 'Leave the grid') }[m] || m;
    },
    _drmStops(m) { return m === 'stop' || m === 'disconnect'; },

    async _drmPaint() {
        const el = document.getElementById('drmContent'), admin = this._isAdminView(), t = (k, d, p) => this._esc(this.t(k, d, p));
        const data = await this._pickDevicesData();
        if (this.currentPage !== 'drm') return;
        const dis = admin ? '' : 'disabled', opt = (v, txt, on) => `<option value="${this._esc(String(v))}"${on ? ' selected' : ''}>${this._esc(txt)}</option>`;
        const points = this._drm.points || [];
        const row = (r, i) => `<div class="drm-row" data-i="${i}" role="group" aria-label="${t('drm.input', 'Input {n}', { n: i + 1 })}">
            <span class="drm-live" data-live-of="${i}"></span>
            <label class="drm-f"><span>${t('drm.f.device', 'Board')}</span><select class="input" data-k="device" ${dis}>${opt('', '…', !r.device)}${
                [...this._drmBoards, ...(r.device && !this._drmBoards.some(b => b.device === r.device) ? [{ device: r.device, name: data.byId.get(r.device)?.name || r.device }] : [])].map(b => opt(b.device, b.name, b.device === r.device)).join('')}</select></label>
            <label class="drm-f"><span>${t('drm.f.field', 'Input')}</span><select class="input" data-k="field" ${dis}>${opt(r.field, r.field || '…', true)}</select></label>
            <label class="drm-f"><span>${t('drm.f.label', 'Name')}</span><input class="input" data-k="label" maxlength="40" value="${this._esc(r.label)}" placeholder="${this._esc(r.field)}" ${dis}></label>
            <label class="drm-f"><span>${t('drm.f.active', 'Asked when it is')}</span><select class="input" data-k="active" ${dis}>${opt(1, this.t('drm.on1', '1 (closed)'), r.active !== 0)}${opt(0, this.t('drm.on0', '0 (open)'), r.active === 0)}</select></label>
            <label class="drm-f drm-mode"><span>${t('drm.f.mode', 'What it asks')}</span><select class="input" data-k="mode" ${dis}>${['reduce', 'maximum', 'stop', 'disconnect'].map(m => opt(m, this._drmMode(m), m === r.mode)).join('')}</select></label>
            <label class="drm-f drm-pct" ${this._drmStops(r.mode) ? 'hidden' : ''}><span>%</span><input class="input" type="number" min="0" max="100" step="any" data-k="percent" value="${this._esc(String(r.percent))}" ${dis}></label>
            <span class="drm-gives" data-gives="${i}"></span>
            ${admin ? `<button type="button" class="btn btn-ghost btn-sm" ${this._act('drmRemove', [i])} aria-label="${t('drm.remove', 'Remove input {n}', { n: i + 1 })}"><i aria-hidden="true" class="bi bi-trash"></i></button>` : ''}
        </div>`;
        el.innerHTML = `<div id="drmNow"></div>
            <section class="settings-card" aria-labelledby="drmInputsH"><div class="settings-card-header"><h3 id="drmInputsH"><i aria-hidden="true" class="bi bi-toggles"></i> ${t('drm.inputs', 'What each input asks')}</h3></div>
              <div class="settings-card-body">
                <p class="field-hint">${t('drm.inputsHint', 'As many as you need, from one board or several. The percent is always of the connection limit. When several are active, the smallest limit holds.')}</p>
                ${points.length > 1 || this._drmMeter ? `<label class="drm-f drm-meter"><span>${t('drm.f.meter', 'Meter at the grid connection')}</span><select class="input" id="drmMeter" ${dis}>${opt('', '…', !this._drmMeter)}${points.map(p => opt(p.device, data.byId.get(p.device)?.name || p.device, p.device === this._drmMeter)).join('')}</select></label>` : ''}
                <div id="drmRows">${this._drmRows.map(row).join('') || `<p class="field-hint">${t('drm.none', 'No input yet. Without one, the connection limit holds.')}</p>`}</div>
              </div>
              ${admin ? `<div class="settings-card-footer"><span class="save-feedback" id="drmSay" role="alert"></span>
                <button type="button" class="btn btn-ghost btn-sm" ${this._act('drmAdd', [])} ${this._drmBoards.length ? '' : 'disabled'}><i aria-hidden="true" class="bi bi-plus-lg"></i> ${t('drm.add', 'Add input')}</button>
                <button type="button" class="btn btn-primary btn-sm" id="drmSave" ${this._act('saveDrm', [])} ${this._drmDirty ? '' : 'disabled'}><i aria-hidden="true" class="bi bi-check-lg"></i> ${t('common.save', 'Save')}</button></div>` : ''}</section>
            <div id="drmRules"></div><div id="drmLog"></div>`;
        const rows = document.getElementById('drmRows');
        const changed = ev => {
            const box = ev.target.closest('.drm-row'), k = ev.target.dataset.k;
            if (!box || !k) return;
            const r = this._drmRows[Number(box.dataset.i)];
            r[k] = k === 'active' ? Number(ev.target.value) : ev.target.value;
            this._drmTouched();
            if (ev.type !== 'change') return;
            if (k === 'device') { r.field = ''; this._drmFields(box, r); }
            if (k === 'mode') box.querySelector('.drm-pct').hidden = this._drmStops(r.mode);
        };
        rows.addEventListener('input', changed);
        rows.addEventListener('change', changed);
        document.getElementById('drmMeter')?.addEventListener('change', ev => { this._drmMeter = ev.target.value; this._drmTouched(); });
        rows.querySelectorAll('.drm-row').forEach(box => this._drmFields(box, this._drmRows[Number(box.dataset.i)]));
        this._drmPaintNow();
    },

    _drmTouched() {
        this._drmDirty = true;
        const b = document.getElementById('drmSave');
        if (b) b.disabled = false;
        this._drmSay('');
        this._drmPaintNow();
    },
    _drmSay(text) { const e = document.getElementById('drmSay'); if (e) { e.textContent = text; e.className = 'save-feedback' + (text ? ' error' : ''); } },

    // only the digital inputs of the board, by the words its template gives them
    _drmFields(box, r) {
        const all = [...(this._drmBoards.find(b => b.device === r.device)?.inputs || [])];
        if (r.field && !all.some(x => x.field === r.field)) all.unshift({ field: r.field, label: r.field });
        box.querySelector('[data-k="field"]').innerHTML = `<option value="">…</option>` + all.map(x =>
            `<option value="${this._esc(x.field)}"${x.field === r.field ? ' selected' : ''}>${this._esc(x.label === x.field ? x.field : `${x.label} · ${x.field}`)}</option>`).join('');
    },

    _drmLimitOf(r) {
        const all = this._drm?.connection_limit_w, p = Number(r.percent);
        if (all === null || all === undefined || r.percent === '' || !(p >= 0 && p <= 100)) return null;
        return all * (r.mode === 'reduce' ? 100 - p : p) / 100;
    },

    // what changes by itself; the form is not touched
    _drmPaintNow() {
        const d = this._drm, t = (k, df, p) => this._esc(this.t(k, df, p)), now = document.getElementById('drmNow');
        if (!d || !now) return;
        const problem = { no_meter: this.t('drm.p.noMeter', 'No meter is marked as the grid connection. Open the meter, Attributes, Grid connection, and set the role and the largest export allowed.'),
            many_meters: this.t('drm.p.many', 'More than one meter is marked as the grid connection: choose one below.'),
            no_limit: this.t('drm.p.noLimit', 'The meter at the grid connection has no largest export allowed. Set it in its attributes, Grid connection.') }[d.missing];
        const halt = d.stop ? `<div class="drm-halt" role="alert"><i aria-hidden="true" class="bi bi-stop-circle"></i><div><b>${d.disconnect ? t('drm.halt.disconnect', 'The plant is to stop and leave the grid') : t('drm.halt.stop', 'The plant is to stop')}</b>
            <p>${t('drm.halt.why', 'Asked by: {by}. It stays so until it is ended here, also after the contact is released.', { by: Object.values(d.latched).map(x => x.by).join(', ') })}</p></div>
            <button type="button" class="btn btn-danger btn-sm" data-live ${this._act('drmReset', [])}>${t('drm.reset', 'End the stop')}</button></div>` : '';
        const over = d.export_w !== null && d.export_limit_w !== null && d.export_w > d.export_limit_w * 1.02 + 200;
        const html = `${this._drmLost ? `<p class="field-hint">${t('drm.lost', 'The gateway does not answer; this is what it said last.')}</p>` : ''}${halt}
            ${problem ? `<p class="drm-problem"><i aria-hidden="true" class="bi bi-exclamation-triangle"></i> ${this._esc(problem)}${d.meter ? ` <a href="#/devices/${encodeURIComponent(d.meter)}/attributes">${t('drm.openMeter', 'Open the meter')}</a>` : ''}</p>` : ''}
            ${d.error ? `<p class="drm-problem"><i aria-hidden="true" class="bi bi-exclamation-triangle"></i> ${this._esc(d.error)}</p>` : ''}
            <dl class="drm-sum"><div><dt>${t('drm.limitNow', 'Export allowed now')}</dt><dd class="drm-big">${this._drmKw(d.export_limit_w)}</dd></div>
                <div><dt>${t('drm.connection', 'Connection limit')}</dt><dd>${this._drmKw(d.connection_limit_w)}</dd></div>
                <div><dt>${t('drm.exportNow', 'Exported now')}</dt><dd class="${over ? 'drm-over' : ''}">${this._drmKw(d.export_w)}${over ? ` <small>${t('drm.over', 'over the limit')}</small>` : ''}</dd></div>
                <div><dt>${t('drm.order', 'Order')}</dt><dd>${d.order_active ? t('drm.orderPct', 'at most {n} %', { n: d.order_pct }) : t('drm.noOrder', 'none')}</dd></div></dl>`;
        if (now._was !== html) { now.innerHTML = html; now._was = html; }
        const byKey = new Map(d.inputs.map(r => [r.device + '.' + r.field, r]));
        (this._drmRows || []).forEach((r, i) => {
            const live = document.querySelector(`[data-live-of="${i}"]`), gives = document.querySelector(`[data-gives="${i}"]`), x = byKey.get(r.device + '.' + r.field);
            const lvl = x && x.level !== null && x.level !== undefined ? x.level : null, asks = lvl !== null && lvl === r.active;
            if (live) {
                live.className = 'drm-live' + (asks ? ' on' : '') + (x?.problem ? ' bad' : '');
                live.textContent = lvl === null ? '?' : String(lvl);
                live.title = x?.problem || (lvl === null ? this.t('drm.l.unknown', 'not read yet') : asks ? this.t('drm.l.asks', 'active now') : this.t('drm.l.quiet', 'not active'));
                live.setAttribute('aria-label', live.title);
                live.setAttribute('role', 'img');
            }
            if (gives) gives.textContent = this._drmStops(r.mode) ? this.t('drm.stays', 'stays until ended here') : '→ ' + this._drmKw(this._drmLimitOf(r));
        });
        this._drmPaintRules();
        this._drmPaintLog();
    },

    _drmPaintRules() {
        const box = document.getElementById('drmRules'), d = this._drm, t = (k, df, p) => this._esc(this.t(k, df, p));
        const rules = d.rules || [], limit = rules.some(r => r.reads.includes('export_limit_w'));
        const html = `<section class="settings-card" aria-labelledby="drmRulesH"><div class="settings-card-header"><h3 id="drmRulesH"><i aria-hidden="true" class="bi bi-sliders2"></i> ${t('drm.rules', 'The rules that carry it out')}</h3></div><div class="settings-card-body">
            ${rules.length ? `<ul class="drm-rules">${rules.map(r => `<li><a href="#/rules/${encodeURIComponent(r.id)}">${this._esc(r.label)}</a> <span class="st-badge st-${r.armed ? 'ok' : 'info'}">${r.armed ? t('rules.armed', 'Armed') : t('rules.shadow', 'Shadow')}</span></li>`).join('')}</ul>` : ''}
            ${rules.some(r => r.meter && d.meter && r.meter !== d.meter && r.reads.includes('export_limit_w')) ? `<p class="drm-problem"><i aria-hidden="true" class="bi bi-exclamation-triangle"></i> ${t('drm.otherMeter', 'The export rule reads another meter than the one at the grid connection.')}</p>` : ''}
            ${limit ? '' : `<p class="field-hint">${t('drm.noRule', 'No rule follows this limit yet: an order would change nothing.')}</p>${this._isAdminView() ? `<button type="button" class="btn btn-ghost btn-sm" ${this._act('drmMakeRule', [])} ${d.missing ? 'disabled' : ''}><i aria-hidden="true" class="bi bi-plus-lg"></i> ${t('drm.makeRule', 'Create the export rule, in shadow')}</button>` : ''}`}
            </div></section>`;
        if (box && box._was !== html) { box.innerHTML = html; box._was = html; }
    },

    _drmPaintLog() {
        const box = document.getElementById('drmLog'), d = this._drm, t = (k, df, p) => this._esc(this.t(k, df, p));
        const what = x => x.halt === 'disconnect' ? t('drm.m.disconnect', 'Leave the grid') : x.halt ? t('drm.m.stop', 'Stop the plant') : x.pct < 100 ? t('drm.orderPct', 'at most {n} %', { n: x.pct }) : t('drm.ended', 'order ended');
        const html = !d.log.length ? '' : `<section class="settings-card" aria-labelledby="drmLogH"><div class="settings-card-header"><h3 id="drmLogH"><i aria-hidden="true" class="bi bi-journal-text"></i> ${t('drm.log', 'What was asked')}</h3></div><div class="settings-card-body drm-scroll">
            <table class="drm-table"><thead><tr><th>${t('drm.l.when', 'When')}</th><th>${t('drm.l.what', 'What')}</th><th>${t('drm.l.limit', 'Limit')}</th><th>${t('drm.l.export', 'Exported then')}</th><th>${t('drm.l.met', 'Under the limit after')}</th></tr></thead><tbody>
            ${d.log.map(x => `<tr><td>${this._esc(this._pointWhen(x.at))}</td><td>${what(x)}${x.by.length ? `<br><small>${this._esc(x.by.join(', '))}</small>` : ''}</td><td>${this._drmKw(x.limit_w)}</td><td>${this._drmKw(x.export_w)}</td>
                <td>${x.halt || x.pct >= 100 ? '' : x.met_s === null ? t('drm.l.notYet', 'not seen') : t('drm.l.seconds', '{n} s', { n: Math.round(x.met_s) })}</td></tr>`).join('')}</tbody></table></div></section>`;
        if (box && box._was !== html) { box.innerHTML = html; box._was = html; }
    },

    async drmAdd() {
        const last = this._drmRows[this._drmRows.length - 1];
        this._drmRows.push({ device: last ? last.device : '', field: '', label: '', active: last ? last.active : 1, mode: 'maximum', percent: '' });
        this._drmDirty = true;
        await this._drmPaint();
        document.querySelector('#drmRows .drm-row:last-child [data-k="' + (last ? 'field' : 'device') + '"]')?.focus();
    },

    async drmRemove(i) {
        this._drmRows.splice(i, 1);
        this._drmDirty = true;
        await this._drmPaint();
        document.getElementById('drmSave')?.focus();
    },

    async saveDrm() {
        for (const [i, r] of this._drmRows.entries()) {
            const k = !r.device ? 'device' : !r.field ? 'field' : !this._drmStops(r.mode) && (r.percent === '' || !(Number(r.percent) >= 0 && Number(r.percent) <= 100)) ? 'percent' : null;
            if (k) {
                this._drmSay(this.t('drm.incomplete', 'Input {n}: choose the board and the input, and a percent from 0 to 100.', { n: i + 1 }));
                document.querySelector(`.drm-row[data-i="${i}"] [data-k="${k}"]`)?.focus();
                return;
            }
        }
        const body = { meter: this._drmMeter || '', inputs: this._drmRows.map(r => ({ device: r.device, field: r.field, ...(r.label.trim() ? { label: r.label.trim() } : {}), active: r.active, mode: r.mode,
            ...(this._drmStops(r.mode) ? {} : { percent: Number(r.percent) }) })) };
        if ((this._drm.order_active || this._drm.stop) && !await this.confirmAction({ title: this.t('drm.duringQ', 'Change the inputs now?'), confirmLabel: this.t('common.save', 'Save'),
            message: this.t('drm.during', 'An order stands at this moment. What you save changes it at once.') })) return;
        const btn = document.getElementById('drmSave'), form = [...document.querySelectorAll('#drmRows :is(input, select, button), #drmMeter, [data-action="drmAdd"]')];
        [btn, ...form].forEach(x => { x.disabled = true; });
        try {
            await this._ruleOp('/api/drm', body, 'PUT');
            this.showToast('success', 'DRM', this.t('common.saved', 'Saved'));
            await this.loadDrm();
        } catch (e) { [btn, ...form].forEach(x => { x.disabled = false; }); this._drmSay(e.message); }
    },

    async drmReset() {
        if (!await this.confirmAction({ title: this.t('drm.resetQ', 'End the stop?'), danger: true, confirmLabel: this.t('drm.reset', 'End the stop'),
            message: this.t('drm.resetMsg', 'The inverters may start again. Make sure that nobody works on the plant. The contactor is closed by hand, not by this.') })) return;
        try { await this._ruleOp('/api/drm/reset', {}, 'POST'); } catch (e) { this.showToast('error', 'DRM', e.message); }
        this._drmLive();
    },

    // the recipe of the manual (rules.md §3.16), for the inverters chosen here
    async drmMakeRule() {
        let places;
        try { places = await this._getJson('/api/quick-actions/targets', 10000); } catch (e) { this.showToast('error', 'DRM', e.message); return; }
        const has = x => x.commands.some(c => c.name === 'power_limit');
        const inGroups = new Set(places.groups.filter(has).map(g => g.first));
        const found = [...places.groups.filter(has).map(g => ({ name: g.name, target: { endpoint: g.endpoint, group: g.group, command: 'power_limit' } })),
            ...places.devices.filter(x => has(x) && !inGroups.has(x.device)).map(x => ({ name: x.name, target: { device: x.device, command: 'power_limit' } }))];
        if (!found.length) { this.showToast('error', 'DRM', this.t('drm.noInverter', 'No inverter offers the command power_limit. Enable it on the device, Commands.')); return; }
        const d = this._drm, one = found[0];
        if (!await this.confirmAction({ title: this.t('drm.makeRule', 'Create the export rule, in shadow'), confirmLabel: this.t('drm.create', 'Create'),
            message: this.t('drm.makeRuleMsg', 'For {name}. In shadow it only shows what it would do; you arm it on its page after you watched it.', { name: one.name }) })) return;
        try {
            await this._ruleOp('/api/rules', { id: 'export-limit', label: this.t('drm.ruleName', "Export limit, with the grid operator's order"), layer: 'safety', mode: 'shadow', target: one.target, kind: 'trim',
                signal: `floor(100 * (drm.export_limit_w ${d.positive_is === 'export' ? '-' : '+'} ${d.meter}.power_active_total) / max(drm.connection_limit_w, 1000))`, signal_unit: '%', below: 0, above: 7, step: 10, gain: 0.6, min: 0, max: 100,
                params: { revert_s: 0 }, safe_params: { value: 100, revert_s: 0 }, timing: { every_s: 5, debounce: 2, min_interval_s: 15, reassert_s: 120 }, stale_after_s: 30, on_stale: 'hold', on_disable: 'safe' }, 'POST');
            location.hash = '#/rules/export-limit';
        } catch (e) { this.showToast('error', 'DRM', e.message); }
    },
});
