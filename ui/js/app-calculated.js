/* Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
 * Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>
 * SPDX-License-Identifier: AGPL-3.0-or-later
 */
// calculated registers domain — augments JanitzaMonitor.prototype
// A "calculated register" is a formula-derived measurement (e.g. PF = P / S)
// that flows to every sink like a real one. The builder lets the user compose an
// expression from the device's own measurement fields + a whitelist of functions,
// with a live preview, plus one-click parameterized presets.
Object.assign(JanitzaMonitor.prototype, {

    async _initCalculated(deviceId) {
        // the full editor's other part shown and back: what it staged is kept
        if (this._calc && (this._calc.dirty || this._calc.editing) && this._calc.deviceId === deviceId && this._calcStaged()) { this._calcRender(); return; }
        this._calc = { deviceId, items: [], fields: [], presets: [], userTemplates: [],
                       functions: [], operators: [], editing: null, fieldFilter: '' };
        const host = document.querySelector('#deviceDetailView [data-dpanel="calculated"]');
        if (host) host.innerHTML = `<div class="calc-loading">${this.t('common.loading', 'Loading…')}</div>`;
        const mine = this._calc;
        try {
            const [calc, regs, presets, fns, tpls] = await Promise.all([
                this._getJson(`/api/devices/${encodeURIComponent(deviceId)}/calculated`),
                this._getJson(`/api/registers/selected?device=${encodeURIComponent(deviceId)}`),
                this._getJson('/api/calculated/presets'),
                this._getJson('/api/calculated/functions'),
                this._getJson('/api/calculated/templates'),
            ]);
            if (this._calc !== mine) return;                 // another device was opened meanwhile
            this._calc.items = calc.calculated || [];
            this._calc.userTemplates = tpls.templates || [];
            this._calc.fields = (regs.registers || []).map(r => ({
                name: r.name, label: r.label || r.description || r.name,
                unit: r.unit || '', poll_group: r.poll_group || 'normal',
            })).filter(f => f.name);
            this._calc.presets = presets.presets || [];
            this._calc.functions = fns.functions || [];
            this._calc.operators = fns.operators || [];
        } catch (e) {
            // a list that did not load is not an empty one: saving over it erased every formula (AUD-UI-11)
            if (this._calc !== mine) return;                 // an older load, of this device or another
            mine.failed = true;
            if (host) host.innerHTML = this._loadFailed(this.t('calc.title', 'Calculated measurements'), e,
                `<button type="button" class="btn btn-ghost btn-sm" ${this._act('_initCalculated', [deviceId])}>${this._esc(this.t('common.retry', 'Try again'))}</button>`);
            return;
        }
        this._calcRender();
    },

    _calcPollGroups() {
        const s = new Set(this._calc.fields.map(f => f.poll_group));
        ['normal', 'realtime', 'slow'].forEach(g => s.add(g));
        return [...s];
    },

    _calcFmt(v) {
        if (typeof v !== 'number') return String(v);
        return this._fmtNum(v, 3);
    },

    _calcRender() {
        const host = document.querySelector('#deviceDetailView [data-dpanel="calculated"]');
        if (!host || this._calc.failed) return;
        const t = this.t.bind(this);
        const builtinOpts = this._calc.presets.map(p =>
            `<option value="${this._esc(p.id)}">${this._esc(this._saidText(p.label))}</option>`).join('');
        const userOpts = this._calc.userTemplates.map(p =>
            `<option value="user:${this._esc(p.id)}">${this._esc(p.label || p.name)}</option>`).join('');
        const presetOpts = `<optgroup label="${t('calc.presets', 'Presets')}">${builtinOpts}</optgroup>`
            + (userOpts ? `<optgroup label="${t('calc.myTemplates', 'My templates')}">${userOpts}</optgroup>` : '');
        host.innerHTML = `
        <div class="settings-card">
            <div class="settings-card-header">
                <h3><i aria-hidden="true" class="bi bi-calculator"></i> ${t('calc.title', 'Calculated measurements')}</h3>
            </div>
            <div class="settings-card-body">
                <p class="field-hint" style="margin-top:0"><i aria-hidden="true" class="bi bi-info-circle"></i>
                    ${t('calc.help', 'Derive new measurements from existing ones with a formula (e.g. power factor = P / S). Calculated values flow to MQTT, InfluxDB and the JSON output like any real measurement.')}</p>
                ${this._calcUnitHint()}
                <div class="calc-toolbar">
                    <button data-admin class="btn btn-primary btn-sm" data-action="calcAdd"><i aria-hidden="true" class="bi bi-plus-lg"></i> ${t('calc.add', 'Add')}</button>
                    <div class="calc-preset ddv-edit-only">
                        <label class="form-label" style="margin:0" for="calcPresetSel">${t('calc.fromPreset', 'From preset')}</label>
                        <select id="calcPresetSel" class="input input-sm"><option value="">—</option>${presetOpts}</select>
                        <button data-admin class="btn btn-secondary btn-sm" ${this._act('_calcPresetSel', ['apply'])}>${t('calc.use', 'Use')}</button>
                        <button data-admin class="btn btn-ghost btn-sm" ${this._ib(t('calc.deletePreset', 'Delete selected preset'))} ${this._act('_calcPresetSel', ['delete'])}><i aria-hidden="true" class="bi bi-trash"></i></button>
                    </div>
                </div>
                ${this._calc.editing ? `<div class="ddv-edit-only">${this._calcEditorHtml()}</div>` : ''}
                <div class="calc-saved">
                    <div class="calc-saved-head">${t('calc.yourList', 'Your calculated measurements')} (${this._calc.items.length})</div>
                    ${this._calcListHtml()}
                    ${this._calc.items.length ? `<p class="field-hint" style="margin-top:10px;"><i aria-hidden="true" class="bi bi-broadcast"></i> ${t('calc.alsoIn', 'These also appear in Monitor, MQTT, InfluxDB and the JSON output — like any real measurement.')}</p>` : ''}
                </div>
            </div>
        </div>`;
        if (this._calc.editing) { this.calcPreview(); }
        // the presets searchable; the formula completes `device.field` (and
        // this device's own names) as typed
        this._pickPlain('calcPresetSel');
        if (this._calc.editing) this._pickFormula('calcExpr', { own: this._calc.deviceId });
        this._calcRefreshValues();
    },

    // on a unit of an installation, a value added here is that unit's alone:
    // say so, and where to put one that every unit (or the sum) should have
    _calcUnitHint() {
        const dd = this._devDetail || {};
        const eid = dd.endpoint_id;
        if (!eid) return '';
        const t = (k, d, p) => this.t(k, d, p);
        const siblings = (this._devices || []).filter(d => d.endpoint_id === eid).length;
        const tpl = (dd.data || {}).template || '';
        const inst = dd.endpoint_name || eid;
        return `<div class="field-hint" id="calcUnitHint" style="margin:-4px 0 12px;">
            <i aria-hidden="true" class="bi bi-diagram-3"></i>
            ${this._esc(t('calc.unitOnly', 'This unit belongs to the installation {inst}. A value added here is this unit\'s alone — the other {n} units do not get it.',
                { inst, n: Math.max(siblings - 1, 0) }))}
            ${this._esc(tpl
                ? t('calc.unitEveryTpl', 'For every unit, add it to the template {tpl}; for a sum over the units, use the installation\'s Totals.', { tpl })
                : t('calc.unitEvery', 'For a sum over the units, use the installation\'s Totals.'))}
            <div style="display:flex;gap:6px;margin-top:6px;flex-wrap:wrap;">
                ${tpl ? `<button type="button" class="btn btn-ghost btn-sm" ${this._act('viewTemplate', [tpl])}><i aria-hidden="true" class="bi bi-file-earmark-text"></i> ${this._esc(t('calc.openTemplate', 'Open template'))}</button>` : ''}
                <button type="button" class="btn btn-ghost btn-sm" ${this._act('openEndpointDetail', [eid])}><i aria-hidden="true" class="bi bi-diagram-3"></i> ${this._esc(t('calc.openInstallation', 'Open installation'))}</button>
            </div>
        </div>`;
    },

    _calcListHtml() {
        const t = this.t.bind(this);
        if (!this._calc.items.length) {
            // Empty state that TEACHES: the first three presets as clickable
            // cards (same flow as the dropdown's Use), not a bare line of text.
            const cards = (this._calc.presets || []).slice(0, 3).map(pr => `
                <button data-admin type="button" class="calc-preset-card" ${this._act('calcApplyPreset', [pr.id])}>
                    <span class="calc-preset-name">${this._esc(this._saidText(pr.label || pr.name))}</span>
                    <code class="calc-preset-expr">${this._esc(pr.template || pr.expr || '')}</code>
                    <span class="calc-preset-hint">${this._esc(this._saidText(pr.hint))}</span>
                </button>`).join('');
            return `<div class="calc-empty">
                <div class="calc-empty-title">${t('calc.emptyTitle', 'No calculated measurements yet')}</div>
                <div class="calc-empty-sub" data-admin>${t('calc.emptySub', 'Derive new values with a formula — start from a preset:')}</div>
                <div class="calc-preset-cards">${cards}</div>
                <div class="calc-empty-sub" data-admin style="margin-top:10px;">${t('calc.emptyOr', '…or + Add for a blank formula.')}</div>
            </div>`;
        }
        return `<div class="calc-list">` + this._calc.items.map((c, i) => `
            <div class="calc-row" data-i="${i}" data-name="${this._esc(c.name)}">
                <div class="calc-row-main">
                    <span class="reg-name-mono">${this._esc(c.name)}</span>
                    <span class="calc-row-val" id="calcVal${i}">—</span>
                    <span class="calc-unit">${this._esc(c.unit || '')}</span>
                    <span class="field-hint" id="calcAge${i}"></span>
                </div>
                <code class="calc-expr">${this._esc(c.expr)}</code>
                <div class="calc-row-actions">
                    <button data-admin class="btn-action edit" title="${t('common.edit', 'Edit')}" ${this._act('calcEditIdx', [i])}>&#9998;</button>
                    <button data-admin class="btn-action remove" title="${t('common.delete', 'Delete')}" ${this._act('calcDelete', [i])}>&#10005;</button>
                </div>
            </div>`).join('') + `</div>`;
    },

    // Each calc register's REAL running value from the live store (by name) — works for
    // stateful (prev/dt) formulas too, which a one-shot test can't. Asked again while the
    // tab is on screen: a number read once stood there as the present one (UI-03)
    async _calcRefreshValues() {
        const mine = this._calc;
        clearTimeout(this._calcTimer);
        if (!mine || !mine.items.length) return;
        if (!document.hidden && this._calcShown()) {
            try {
                const d = await this._getJson(`/api/values?device=${encodeURIComponent(mine.deviceId)}`, 8000);
                if (this._calc !== mine) return;             // another device was opened meanwhile
                mine.live = {};
                for (const v of Object.values(d.values || {})) if (v && v.name) mine.live[v.name] = { ...v, at: this._readAt(d, v) };
                mine.liveAt = Date.now();
            } catch (e) { if (this._calc !== mine) return; }
            this._calcPaintValues();
        }
        clearTimeout(this._calcTimer);
        if (document.getElementById('calcVal0')) this._calcTimer = setTimeout(() => this._calcRefreshValues(), 3000);
    },

    _calcShown() {
        const cell = document.getElementById('calcVal0');
        return !!cell && cell.offsetParent !== null;
    },

    _calcPaintValues() {
        const C = this._calc, lost = !!C.live && Date.now() - C.liveAt > 15000;
        C.items.forEach((c, i) => {
            const cell = document.getElementById('calcVal' + i), when = document.getElementById('calcAge' + i);
            if (!cell) return;
            const v = (C.live || {})[c.name], has = v != null && v.value !== null && v.value !== undefined && v.value !== '';
            const old = has ? this._oldFor(v.at, v.interval) : null, held = has && (old != null || lost);
            // the formula's own unit stays; a text (a state) is said in words (UI-14)
            cell.textContent = !has ? '—' : typeof v.value === 'number' ? '= ' + this._calcFmt(v.value) : this._displayValue(v.value, { unit: c.unit }).text;
            cell.className = 'calc-row-val' + (held ? ' held-value' : has ? ' ok' : '');
            if (when) when.textContent = old != null ? this.t('held.last', 'last value {ago}', { ago: this._ago(old) }) : held ? this.t('fleet.lastKnown', 'last known') : '';
        });
    },

    _calcEditorHtml() {
        const t = this.t.bind(this);
        const d = this._calc.editing.draft;
        const groups = this._calcPollGroups().map(g =>
            `<option value="${g}" ${g === d.poll_group ? 'selected' : ''}>${g}</option>`).join('');
        const flt = this._calc.fieldFilter.toLowerCase();
        const chips = this._calc.fields
            .filter(f => !flt || f.name.toLowerCase().includes(flt) || (f.label || '').toLowerCase().includes(flt))
            .slice(0, 200)
            .map(f => `<button class="calc-chip" title="${this._esc(f.label)}${f.unit ? ' · ' + this._esc(f.unit) : ''}" ${this._act('calcInsert', [f.name])}>${this._esc(f.name)}</button>`).join('');
        const fnChips = this._calc.functions.map(f =>
            `<button class="calc-chip fn" title="${this._esc(f.desc)}" ${this._act('calcInsert', [f.name + '()'])}>${this._esc(f.sig)}</button>`).join('');
        const opChips = this._calc.operators.map(o =>
            `<button class="calc-chip op" ${this._act('calcInsert', [' ' + o.replace(' ', '') + ' '])}>${this._esc(o)}</button>`).join('');
        const bind = this._calcBindHtml();
        return `
        <div class="calc-editor">
            <div class="calc-editor-head">${this._calc.editing.index == null ? t('calc.newTitle', 'New calculated measurement') : t('calc.editTitle', 'Edit calculated measurement')}</div>
            <div class="form-row">
                <div class="form-group"><label class="form-label" for="calcName">${t('calc.name', 'Name')}</label>
                    <input id="calcName" class="input" value="${this._esc(d.name)}" placeholder="PF_TOTAL" list="canonicalNamesList" ${this._act('_calcDraftSet', ['name'], {value: true, on: 'input'})}></div>
                <div class="form-group"><label class="form-label" for="calcLabel">${t('calc.label', 'Label')}</label>
                    <input id="calcLabel" class="input" value="${this._esc(d.label)}" ${this._act('_calcDraftSet', ['label'], {value: true, on: 'input'})}></div>
                <div class="form-group" style="max-width:90px"><label class="form-label" for="calcUnit">${t('calc.unit', 'Unit')}</label>
                    <input id="calcUnit" class="input" value="${this._esc(d.unit)}" ${this._act('_calcDraftSet', ['unit'], {value: true, on: 'input'})}></div>
                <div class="form-group" style="max-width:110px"><label class="form-label" for="calcPoll">${t('calc.pollGroup', 'Poll group')}</label>
                    <select id="calcPoll" class="input">${groups}</select></div>
                <div class="form-group" style="max-width:90px"><label class="form-label" for="calcDec">${t('calc.decimals', 'Decimals')}</label>
                    <input id="calcDec" class="input" type="number" min="0" max="6" value="${d.decimals ?? ''}"></div>
            </div>
            <fieldset class="form-row" style="border:0;padding:0;margin:0;align-items:flex-end;">
                <legend class="form-label">${this._esc(t('calc.publish', 'Where it goes'))}</legend>
                <div class="form-group"><label class="checkbox-label"><input type="checkbox" id="calcMqtt" ${d.mqtt === false ? '' : 'checked'} ${this._act('_calcDraftFlag', ['mqtt'], {el: true, on: 'change'})}> <span>${this._esc(t('calc.toMqtt', 'Publish on MQTT'))}</span></label>
                    <label class="checkbox-label"><input type="checkbox" id="calcInflux" ${d.influxdb === false ? '' : 'checked'} ${this._act('_calcDraftFlag', ['influxdb'], {el: true, on: 'change'})}> <span>${this._esc(t('calc.toInflux', 'Write to InfluxDB (history)'))}</span></label></div>
                <div class="form-group"><label class="form-label" for="calcTopic">${this._esc(t('calc.topic', 'MQTT topic (optional)'))}</label>
                    <input id="calcTopic" class="input" value="${this._esc(d.topic || '')}" placeholder="${this._esc(d.name || '')}" ${d.mqtt === false ? 'disabled' : ''} ${this._act('_calcDraftSet', ['topic'], {value: true, on: 'input'})}>
                    <div class="field-hint">${this._esc(t('calc.topicHint', "Under the device's own topic, e.g. status/text. Empty: the name."))}</div></div>
            </fieldset>
            ${bind}
            <div class="form-group">
                <label class="form-label" for="calcExpr">${t('calc.expr', 'Expression')}</label>
                <textarea id="calcExpr" class="input calc-expr-input" rows="2" spellcheck="false"
                    ${this._act('_calcDraftSet', ['expr'], {value: true, on: 'input'})}>${this._esc(d.expr)}</textarea>
                <div id="calcPreview" class="calc-preview"></div>
            </div>
            <div class="calc-palette">
                <div class="calc-palette-label">${t('calc.fields', 'Measurement fields')} <input class="input input-sm calc-fieldfilter" placeholder="${t('common.search', 'Search…')}" value="${this._esc(this._calc.fieldFilter)}" ${this._act('_calcFieldFilter', [], {value: true, on: 'input'})}></div>
                <div class="calc-chips" id="calcFieldChips">${chips || `<span class="calc-empty">${t('calc.noFields', 'No measurements selected on this device yet.')}</span>`}</div>
            </div>
            <div class="calc-palette">
                <div class="calc-palette-label">${t('calc.functions', 'Functions & operators')}</div>
                <div class="calc-chips">${fnChips} ${opChips}</div>
            </div>
            <div class="calc-editor-actions">
                <span class="save-feedback" id="calcFeedback"></span>
                <button data-admin class="btn btn-ghost btn-sm" data-action="calcSaveAsTemplate" title="${t('calc.saveAsPresetHint', 'Save this formula as a reusable preset')}"><i aria-hidden="true" class="bi bi-bookmark-plus"></i> ${t('calc.saveAsPreset', 'Save as preset')}</button>
                <button class="btn btn-ghost btn-sm" data-action="calcCancel">${t('common.cancel', 'Cancel')}</button>
                <button data-admin class="btn btn-primary btn-sm" data-action="calcSave"><i aria-hidden="true" class="bi bi-check-lg"></i> ${this._calcStaged() ? t('calc.toList', 'Add to the list') : t('common.save', 'Save')}</button>
            </div>
        </div>`;
    },

    _calcBindHtml() {
        // When a preset is being applied, show a <select> per input to bind it to
        // one of the device's measurement fields (substitutes {key} in the expr).
        const ed = this._calc.editing;
        if (!ed || !ed.preset) return '';
        const fieldOpts = ['<option value="">—</option>'].concat(this._calc.fields.map(f =>
            `<option value="${this._esc(f.name)}">${this._esc(f.name)}${f.unit ? ' (' + this._esc(f.unit) + ')' : ''}</option>`)).join('');
        const rows = ed.preset.inputs.map(inp => `
            <div class="form-group">
                <label class="form-label">${this._esc(this._saidText(inp.label))} <code>{${this._esc(inp.key)}}</code></label>
                <select class="input" data-bindkey="${this._esc(inp.key)}" data-action="calcBindPreset" data-on="change">${fieldOpts}</select>
            </div>`).join('');
        return `<div class="calc-bind"><div class="calc-palette-label">${this.t('calc.bindInputs', 'Bind preset inputs to your fields')}</div>
            <div class="form-row">${rows}</div></div>`;
    },

    // editor inputs (data-action, input event) write into the draft
    _calcDraftSet(field, value) {
        if (!this._calc.editing) return;
        const ed = this._calc.editing;
        ed.draft[field] = value;
        if (field === 'expr') this.calcPreview();
        // a canonical name promises its unit: filled while the unit is empty
        // or still the one filled here; a unit typed by hand stays
        if (field === 'unit') ed.autoUnit = false;
        if (field === 'name') {
            const cf = this._canonicalFields && this._canonicalFields[String(value || '').trim().toLowerCase()];
            const unitEl = document.getElementById('calcUnit');
            if (cf && cf.unit && (!ed.draft.unit || ed.autoUnit)) { ed.draft.unit = cf.unit; ed.autoUnit = true; }
            else if (!cf && ed.autoUnit) { ed.draft.unit = ''; ed.autoUnit = false; }
            if (unitEl) unitEl.value = ed.draft.unit || '';
        }
    },

    // published unless switched off: only the "no" is stored
    _calcDraftFlag(field, el) {
        const d = this._calc.editing?.draft;
        if (!d) return;
        if (el.checked) delete d[field]; else d[field] = false;
        if (field === 'mqtt') document.getElementById('calcTopic').disabled = !el.checked;
    },

    _calcFieldFilter(value) {
        this._calc.fieldFilter = value;
        this._calcRerenderChips();
    },

    // toolbar: apply or delete the preset picked in the select
    _calcPresetSel(action) {
        const v = document.getElementById('calcPresetSel')?.value || '';
        if (action === 'delete') this.calcDeleteSelectedPreset(v);
        else this.calcApplyPreset(v);
    },

    _calcRerenderChips() {
        const box = document.getElementById('calcFieldChips');
        if (!box) return;
        const flt = this._calc.fieldFilter.toLowerCase();
        box.innerHTML = this._calc.fields
            .filter(f => !flt || f.name.toLowerCase().includes(flt) || (f.label || '').toLowerCase().includes(flt))
            .slice(0, 200)
            .map(f => `<button class="calc-chip" title="${this._esc(f.label)}${f.unit ? ' · ' + this._esc(f.unit) : ''}" ${this._act('calcInsert', [f.name])}>${this._esc(f.name)}</button>`).join('')
            || `<span class="calc-empty">${this.t('calc.noMatch', 'No match')}</span>`;
    },

    calcAdd() {
        this._calc.editing = { index: null, preset: null,
            draft: { name: '', label: '', unit: '', expr: '', poll_group: 'normal', decimals: null } };
        this._calcRender();
    },

    calcEditIdx(i) {
        const c = this._calc.items[i];
        this._calc.editing = { index: i, preset: null, draft: { ...c } };
        this._calcRender();
    },

    calcApplyPreset(id) {
        if (!id) return;
        if (id.startsWith('user:')) {           // a user-saved template: concrete expr
            const u = this._calc.userTemplates.find(x => x.id === id.slice(5));
            if (!u) return;
            this._calc.editing = { index: null, preset: null,
                draft: { name: u.name, label: u.label || u.name, unit: u.unit || '',
                         expr: u.expr, poll_group: 'normal', decimals: u.decimals ?? null } };
            this._calcRender();
            return;
        }
        const p = this._calc.presets.find(x => x.id === id);   // built-in parameterized preset
        if (!p) return;
        this._calc.editing = { index: null, preset: p,
            draft: { name: p.name, label: p.label, unit: p.unit || '',
                     expr: p.template, poll_group: 'normal', decimals: p.decimals ?? null } };
        this._calcRender();
    },

    async calcSaveAsTemplate() {
        const ed = this._calc.editing;
        if (!ed) return;
        const d = ed.draft;
        d.name = (document.getElementById('calcName')?.value || '').trim();
        d.label = (document.getElementById('calcLabel')?.value || '').trim();
        d.unit = (document.getElementById('calcUnit')?.value || '').trim();
        d.expr = (document.getElementById('calcExpr')?.value || '').trim();
        const dec = document.getElementById('calcDec')?.value;
        if (!d.name || !d.expr) {
            this.showToast('error', this.t('calc.title', 'Calculated measurements'),
                this.t('calc.needNameExpr', 'Name and expression are required to save a template'));
            return;
        }
        try {
            const r = await fetch('/api/calculated/templates', {
                method: 'POST', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ name: d.name, label: d.label, unit: d.unit,
                    expr: d.expr, decimals: (dec === '' || dec == null) ? null : parseInt(dec) }),
            });
            if (!r.ok) throw new Error((await r.json()).detail?.errors?.join(' · ') || 'failed');
            this._calc.userTemplates = (await r.json()).templates;
            this.showToast('success', this.t('calc.myTemplates', 'My templates'),
                this.t('calc.templateSaved', 'Saved as reusable preset'));
            this._calcRender();
        } catch (e) {
            this.showToast('error', this.t('common.error', 'Error'), e.message);
        }
    },

    async calcDeleteSelectedPreset(value) {
        if (!value || !value.startsWith('user:')) {
            this.showToast('info', this.t('calc.myTemplates', 'My templates'),
                this.t('calc.onlyUserDeletable', 'Only your own saved presets can be deleted'));
            return;
        }
        if (!await this.confirmAction({
            title: this.t('calc.presetDeleteTitle', 'Delete preset {name}', { name: value.slice(5) }),
            message: this.t('calc.presetDeleteHint', 'Only the saved preset goes; calculated values made from it stay.'),
            confirmLabel: this.t('common.delete', 'Delete'), danger: true,
        })) return;
        try {
            const r = await fetch(`/api/calculated/templates/${encodeURIComponent(value.slice(5))}`, { method: 'DELETE' });
            if (!r.ok) throw new Error('failed');
            this._calc.userTemplates = (await r.json()).templates;
            this._calcRender();
        } catch (e) { this.showToast('error', this.t('common.error', 'Error'), e.message); }
    },

    calcBindPreset() {
        const ed = this._calc.editing;
        if (!ed || !ed.preset) return;
        let expr = ed.preset.template;
        document.querySelectorAll('.calc-bind select[data-bindkey]').forEach(sel => {
            if (sel.value) expr = expr.split('{' + sel.dataset.bindkey + '}').join(sel.value);
        });
        ed.draft.expr = expr;
        const ta = document.getElementById('calcExpr');
        if (ta) ta.value = expr;
        this.calcPreview();
    },

    calcInsert(txt) {
        const ta = document.getElementById('calcExpr');
        if (!ta) return;
        const s = ta.selectionStart ?? ta.value.length, e = ta.selectionEnd ?? ta.value.length;
        ta.value = ta.value.slice(0, s) + txt + ta.value.slice(e);
        const pos = s + txt.length;
        ta.selectionStart = ta.selectionEnd = pos;
        ta.focus();
        this._calc.editing.draft.expr = ta.value;
        this.calcPreview();
    },

    // a preset's input with no measurement chosen yet: said in words, never
    // tried as a formula
    _calcUnbound(expr) {
        const left = String(expr || '').match(/\{\w+\}/g);
        return left ? this.t('calc.unbound', 'Choose a measurement for {inputs}.', { inputs: [...new Set(left)].join(', ') }) : '';
    },

    calcPreview() {
        clearTimeout(this._calc._pvT);
        this._calc._pvT = setTimeout(async () => {
            const expr = (document.getElementById('calcExpr')?.value || '').trim();
            const box = document.getElementById('calcPreview');
            if (!box) return;
            if (!expr) { box.textContent = ''; box.className = 'calc-preview'; return; }
            if (this._calcUnbound(expr)) { box.textContent = this._calcUnbound(expr); box.className = 'calc-preview'; return; }
            try {
                const r = await window.DeviceStore.devWrite(this._calc.deviceId, 'POST',
                    `/api/devices/${encodeURIComponent(this._calc.deviceId)}/calculated/test`, { expr });
                const d = await r.json();
                if (d.ok && d.stateful) {
                    box.className = 'calc-preview';
                    box.textContent = '↻ ' + this.t('calc.statefulPreview', 'stateful — value appears once running (needs two polls)');
                }
                else if (d.ok) { box.className = 'calc-preview ok'; box.textContent = '= ' + this._calcFmt(d.value); }
                else {
                    box.className = 'calc-preview err';
                    box.textContent = d.error + (d.missing?.length ? ` (${this.t('calc.missing', 'missing')}: ${d.missing.join(', ')})` : '');
                }
            } catch (e) { box.className = 'calc-preview err'; box.textContent = e.message; }
        }, 400);
    },

    calcCancel() { this._calc.editing = null; this._calcRender(); },

    // staged: the device page's full-screen Measurements editor (L3.11b)
    _calcStaged() {
        return !!(this._ddvEditing && this._ddvFullEditor === 'measurements' && this._view?.type === 'device'
                  && this._calc && this._devDetail?.id === this._calc.deviceId);
    },

    // the staged list, written by the editor's Save: '' or why it was not
    async _calcSaveStaged() {
        const calc = this._calc;
        if (!calc || !calc.dirty || calc.failed) return '';
        const r = await window.DeviceStore.devWrite(calc.deviceId, 'POST',
            `/api/devices/${encodeURIComponent(calc.deviceId)}/calculated`, { calculated: calc.items });
        const d = await r.json().catch(() => ({}));
        if (!r.ok) return (d.detail?.errors || [this._respError(r, d)]).join(' · ');
        calc.items = d.calculated || calc.items;
        calc.dirty = false;
        if (this._calc === calc) this._calcRender();
        return '';
    },

    // the formula being typed, taken by the editor's one Save (M7): '' when
    // there is none or it joined the list, else what it still needs
    async _calcTakeDraft() {
        const calc = this._calc;
        if (!calc || !calc.editing || !this._calcStaged()) return '';
        await this.calcSave();
        if (!calc.editing) return '';
        const why = document.getElementById('calcFeedback')?.textContent || '';
        const at = !document.getElementById('calcName')?.value.trim() ? 'calcName' : 'calcExpr';
        const el = (at === 'calcExpr' && [...document.querySelectorAll('.calc-bind select')].find(s => !s.value)) || document.getElementById(at);
        el?.scrollIntoView({ block: 'center' });
        el?.focus({ preventScroll: true });
        return this.t('calc.draftOpen', 'A calculated measurement is still open: {why} Complete it, or cancel it.', { why });
    },

    // the draft differs from what the list has (a blank one from nothing)
    _calcDraftDirty() {
        const ed = this._calc && this._calc.editing;
        if (!ed) return false;
        const was = ed.index == null ? { name: '', label: '', unit: '', expr: '' } : this._calc.items[ed.index] || {};
        return ed.preset != null || Object.keys({ ...was, ...ed.draft }).some(k => !['poll_group', 'decimals'].includes(k)
            && String(was[k] ?? '') !== String(ed.draft[k] ?? ''));
    },

    async calcSave() {
        const d = this._calc.editing.draft;
        d.expr = (document.getElementById('calcExpr')?.value ?? d.expr ?? '').trim();
        d.name = (document.getElementById('calcName')?.value ?? d.name ?? '').trim();
        d.label = (document.getElementById('calcLabel')?.value ?? d.label ?? '').trim();
        d.unit = (document.getElementById('calcUnit')?.value ?? d.unit ?? '').trim();
        d.poll_group = document.getElementById('calcPoll')?.value || d.poll_group || 'normal';
        const dec = document.getElementById('calcDec')?.value ?? d.decimals;
        d.decimals = (dec === '' || dec == null) ? null : parseInt(dec);
        d.topic = String(d.topic || '').trim();
        if (!d.topic) delete d.topic;
        const items = this._calc.items.slice();
        if (this._calc.editing.index == null) items.push(d); else items[this._calc.editing.index] = d;
        const fb = document.getElementById('calcFeedback');
        // the full-screen Measurements editor stages it: written by its one Save
        if (this._calcStaged()) {
            if (!d.name || !d.expr) {
                if (fb) { fb.textContent = this.t('calc.needBoth', 'It needs a name and a formula.'); fb.className = 'save-feedback err'; }
                return;
            }
            if (this._calcUnbound(d.expr)) {
                if (fb) { fb.textContent = this._calcUnbound(d.expr); fb.className = 'save-feedback err'; }
                return;
            }
            // opened and left as it was: nothing to write
            const said = list => JSON.stringify(list.map(x => Object.entries({ poll_group: 'normal', ...x })
                .filter(([, v]) => v !== null && v !== '' && v !== undefined).sort(([a], [b]) => (a < b ? -1 : 1))));
            const same = said(items) === said(this._calc.items);
            this._calc.items = items;
            this._calc.editing = null;
            if (!same) this._calc.dirty = true;
            this._calcRender();
            if (!same) this._regStage({ selection: false });
            return;
        }
        try {
            const r = await window.DeviceStore.devWrite(this._calc.deviceId, 'POST',
                `/api/devices/${encodeURIComponent(this._calc.deviceId)}/calculated`, { calculated: items });
            if (!r.ok) {
                const errs = (await r.json()).detail?.errors || ['save failed'];
                if (fb) { fb.textContent = errs.join(' · '); fb.className = 'save-feedback err'; }
                return;
            }
            this._calc.items = (await r.json()).calculated;
            this._calc.editing = null;
            this._calcRender();
            this.showToast('success', this.t('calc.title', 'Calculated measurements'), this.t('calc.saved', 'Saved'));
        } catch (e) {
            if (fb) { fb.textContent = e.message; fb.className = 'save-feedback err'; }
        }
    },

    async calcDelete(i) {
        const calc = this._calc;
        const name = calc.items[i]?.name || '';
        if (!await this.confirmAction({
            title: this.t('calc.deleteTitle', 'Delete calculated value {name}', { name }),
            message: this.t('calc.deleteHint', 'It stops being calculated and published. Rules or virtual meters that read it see it missing.'),
            confirmLabel: this.t('common.delete', 'Delete'), danger: true,
        }) || this._calc !== calc) return;
        const items = this._calc.items.slice();
        items.splice(i, 1);
        if (this._calcStaged()) {
            this._calc.items = items;
            this._calc.dirty = true;
            this._calcRender();
            this._regStage({ selection: false });
            return;
        }
        try {
            const r = await window.DeviceStore.devWrite(this._calc.deviceId, 'POST',
                `/api/devices/${encodeURIComponent(this._calc.deviceId)}/calculated`, { calculated: items });
            if (!r.ok) throw new Error('delete failed');
            this._calc.items = (await r.json()).calculated;
            this._calcRender();
        } catch (e) { this.showToast('error', this.t('common.error', 'Error'), e.message); }
    },
});
