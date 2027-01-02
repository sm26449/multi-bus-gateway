/* Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
 * Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>
 * SPDX-License-Identifier: AGPL-3.0-or-later
 */
// settings domain — augments JanitzaMonitor.prototype
Object.assign(JanitzaMonitor.prototype, {

    updateConfigTabs() {
        const container = document.getElementById('configTabs');
        if (!container) return;

        // Get categories from influxdb_measurement or derive from label/unit
        const categories = new Map();
        categories.set('all', 0);

        this.selectedRegisters.forEach(reg => {
            categories.set('all', categories.get('all') + 1);

            // the server names what a measurement IS (canonical name → category);
            // older selections without it fall back to the old derivation
            let cat = reg.category || '';
            if (!cat) cat = (reg.influxdb_measurement || '').toLowerCase();
            if (!cat) {
                // Fallback: derive from unit
                const unit = (reg.unit || '').toLowerCase();
                if (unit === 'v') cat = 'voltage';
                else if (unit === 'a') cat = 'current';
                else if (unit === 'w' || unit === 'kw') cat = 'power';
                else if (unit === 'wh' || unit === 'kwh') cat = 'energy';
                else if (unit === 'hz') cat = 'frequency';
                else if (unit === 'var' || unit === 'kvar') cat = 'reactive';
                else if (unit === 'va' || unit === 'kva') cat = 'apparent';
                else cat = 'other';
            }

            // Store category on register for filtering
            reg._category = cat;
            categories.set(cat, (categories.get(cat) || 0) + 1);
        });

        // Sort categories: all first, then alphabetically
        const sortedCats = ['all', ...Array.from(categories.keys()).filter(k => k !== 'all').sort()];

        // Generate tabs HTML
        container.innerHTML = sortedCats
            .filter(cat => categories.get(cat) > 0)
            .map(cat => {
                const count = categories.get(cat);
                const label = cat === 'all' ? this.t('common.all', 'All') : (this._regCatLabel ? this._regCatLabel(cat) : cat);
                const isActive = this.configTab === cat ? 'active' : '';
                return `<button class="config-tab ${isActive}" data-tab="${this._esc(cat)}">${this._esc(label)} <span class="count">(${count})</span></button>`;
            })
            .join('');

        // Rebind click events
        container.querySelectorAll('.config-tab').forEach(btn => {
            btn.addEventListener('click', () => {
                container.querySelectorAll('.config-tab').forEach(b => b.classList.remove('active'));
                btn.classList.add('active');
                this.configTab = btn.dataset.tab;
                this.renderSelectedRegistersList();
            });
        });
    },

    // ============ A settings form: saveable only while it shows what is stored (ADR-0064) ============
    //
    // state: 'loading' (nothing shown yet) → 'ready' | 'failed'. A read that failed
    // is not a blank form to be saved: Save stays off and the section says why.
    _CFG_FORMS: {
        mqtt:     ['[data-action="saveAndApply"][data-args=\'["mqtt"]\']', 'mqttSaveFeedback'],
        influx:   ['[data-action="saveAndApply"][data-args=\'["influx"]\']', 'influxSaveFeedback'],
        general:  ['[data-action="saveGeneralConfig"]', 'generalSaveFeedback'],
        identity: ['[data-action="saveIdentityConfig"]', 'identitySaveFeedback'],
        preview:  ['[data-action="savePreviewBudget"]', 'previewBudgetFeedback'],
        opcua:    ['[data-action="saveOpcUa"]', 'opcuaSaveFeedback'],
        alerts:   ['[data-action="saveAlerts"]', 'alertsSaveFeedback'],
        security: ['[data-action="saveSecurity"]', 'securitySaveFeedback'],
    },

    _cfgForm(name) {
        const all = this._cfgFormsNow || (this._cfgFormsNow = {});
        const f = all[name] || (all[name] = { name, state: 'loading', dirty: false, seq: 0, busy: false, why: '' });
        if (!f.btn || !f.btn.isConnected) {
            const [sel, fb] = this._CFG_FORMS[name];
            f.btn = document.querySelector(sel);
            f.fb = document.getElementById(fb);
            f.root = f.btn && (f.btn.closest('.settings-card') || f.btn.closest('.cfg-panel'));
            if (f.fb && !f.fb.hasAttribute('role')) f.fb.setAttribute('role', 'status');
            // Save and what it came to, in one bar that follows the reader while there is something to save (MF-10)
            f.bar = name === 'security' ? null : f.btn && f.btn.parentElement;
            if (f.bar && !f.bar.querySelector('.sec-dirty')) {
                f.bar.classList.add('cfg-savebar');
                f.bar.insertAdjacentHTML('afterbegin', `<span class="sec-dirty" role="status" hidden><span aria-hidden="true">●</span> <span data-i18n="security.unsaved">${this._esc(this.t('security.unsaved', 'Unsaved changes'))}</span></span>`);
            }
            const edited = ev => {
                f.dirty = true; f.edits = (f.edits || 0) + 1;
                this._cfgMark(f);
                if (ev.target.getAttribute && ev.target.getAttribute('aria-invalid') === 'true') ev.target.removeAttribute('aria-invalid');
            };
            f.root?.addEventListener('input', edited);
            f.root?.addEventListener('change', edited);
        }
        return f;
    },

    _cfgMark(f) {
        if (!f.bar) return;
        const on = f.dirty && f.state === 'ready' && (!this._isAdminView || this._isAdminView());
        f.bar.classList.toggle('sec-is-dirty', on);
        f.bar.querySelector('.sec-dirty').hidden = !on;
    },

    _cfgPaint(f) {
        this._cfgMark(f);
        if (f.btn) f.btn.disabled = f.busy || f.state !== 'ready';
        if (!f.root) return;
        // what is shown while it is read again is not to be edited: the answer replaces it
        f.root.inert = f.state === 'loading' && !!f.reading;
        let box = f.root.querySelector(':scope > .cfg-load-failed');
        if (f.state !== 'failed') { box?.remove(); return; }
        if (!box) {
            box = document.createElement('div');
            box.className = 'cfg-load-failed';
            box.setAttribute('role', 'alert');
            f.root.prepend(box);
        }
        box.innerHTML = `<i aria-hidden="true" class="bi bi-exclamation-triangle"></i>
            <span>${this._esc(this.t('settings.loadFailed', 'These settings could not be read ({why}). What is shown here is not what the gateway has, so it cannot be saved.', { why: f.why }))}</span>
            <button type="button" class="btn btn-ghost btn-sm" ${this._act('cfgReload', [f.name])}>${this._esc(this.t('common.retry', 'Try again'))}</button>`;
    },

    // ── how long each bucket keeps its points (ADR-0078) ──
    _keepText(s) {
        return s ? this.tn('keep.days', Math.round(s / 86400), '{n} days') : this.t('keep.forever', 'for ever');
    },

    _keepArchive(b) {
        const day = (ts) => new Date(ts * 1000).toLocaleDateString(this._loc(), { day: 'numeric', month: 'short', year: 'numeric' });
        if (b.why === 'no_bucket') return '⚠ ' + this.t('keep.noBucket', 'none: the bucket does not exist, or the token may not see it');
        const why = b.why || (b.last && b.last.state === 'error' ? 'error' : '');
        if (why === 'name_taken') return '⚠ ' + this.t('keep.nameTaken', 'none: a bucket named {name} exists and is not the gateway’s', { name: b.bucket + '_5m' });
        if (why === 'archive_expires') return '⚠ ' + this.t('keep.archiveExpires', 'none: {name} has an expiry; remove it in InfluxDB', { name: b.bucket + '_5m' });
        if (why) return '⚠ ' + this.t('keep.archiveError', 'the last run failed; the next one is within the hour');
        return b.archived_until ? this.t('keep.until', 'up to {date}', { date: day(b.archived_until) }) : this.t('keep.notYet', 'not begun');
    },

    async loadHistoryStorage(enabled = true) {
        const box = document.getElementById('historyStorage');
        if (!box) return;
        const seq = this._keepSeq = (this._keepSeq || 0) + 1;
        const say = (html) => { if (seq === this._keepSeq) box.innerHTML = html; };
        if (!enabled) return say(`<p class="field-hint">${this._esc(this.t('keep.off', 'InfluxDB is off.'))}</p>`);
        say(`<p class="field-hint">${this._esc(this.t('common.loading', 'Loading…'))}</p>`);
        try {
            const r = await fetch('/api/history/storage');
            const d = await r.json().catch(() => ({}));
            if (!r.ok) throw new Error(this._respError(r, d));
            const rows = d.buckets.map(b => {
                const blocked = b.change === 'shorter' && b.blocked;
                const btn = !b.change ? '' : blocked
                    ? `<span class="field-hint">${this._esc(this.t('keep.wait', 'can be shortened to {want} once the archive is complete', { want: this._keepText(b.wanted_s) }))}</span>`
                    : `<button type="button" class="btn btn-ghost btn-sm" data-admin ${this._act('keepBucket', [b.bucket, b.change, b.wanted_s, b.refused || 0])}>${this._esc(this.t('keep.set', 'Keep {want}', { want: this._keepText(b.wanted_s) }))}</button>`;
                return `<tr><td style="font-weight:500;">${this._esc(b.bucket)}</td>
                    <td>${b.change === 'longer' ? '⚠ ' : ''}${this._esc(b.keep_s === null ? '—' : this._keepText(b.keep_s))}</td>
                    <td>${this._esc(d.archive ? this._keepArchive(b) : this.t('keep.archiveOff', 'off'))}</td><td>${btn}</td></tr>`;
            }).join('');
            say(`<p class="field-hint">${this._esc(this.t('keep.hint', 'Every point is kept for the first period; what is older stays as one row every 5 minutes. The archive is brought up to date once an hour.'))}</p>
                <div style="overflow-x:auto;"><table class="data-table"><thead><tr><th scope="col" style="text-align:left;">${this._esc(this.t('keep.bucket', 'Bucket'))}</th>
                <th scope="col" style="text-align:left;">${this._esc(this.t('keep.points', 'Every point'))}</th><th scope="col" style="text-align:left;">${this._esc(this.t('keep.archive', '5-minute archive'))}</th><th></th></tr></thead><tbody>${rows}</tbody></table></div>`);
        } catch (e) {
            say(`<p class="field-hint" role="alert">${this._esc(this.t('keep.failed', 'The buckets could not be read: {why}', { why: this._loadWhy(e) }))}</p>
                <button type="button" class="btn btn-ghost btn-sm" ${this._act('loadHistoryStorage')}>${this._esc(this.t('common.retry', 'Try again'))}</button>`);
        }
    },

    async keepBucket(bucket, change, wanted, refused = 0) {
        const want = this._keepText(wanted);
        if (change === 'shorter') {
            const before = new Date(Date.now() - wanted * 1000).toLocaleDateString(this._loc(), { day: 'numeric', month: 'long', year: 'numeric' });
            const ok = await this.confirmAction({
                title: this.t('keep.shortTitle', 'Delete the full resolution before {date}?', { date: before }),
                message: this.t('keep.shortText', '{bucket} will keep every point for {want}. What is older is deleted for good; one row every 5 minutes stays in the archive.', { bucket, want })
                    + (refused ? ' ' + this.tn('keep.refused', refused, 'InfluxDB refused {n} rows of the archive: those are lost.') : ''),
                confirmLabel: this.t('keep.set', 'Keep {want}', { want }),
            });
            if (!ok) return;
        }
        try {
            const r = await fetch(`/api/history/storage/${encodeURIComponent(bucket)}/keep`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ keep_s: wanted }) });
            const d = await r.json().catch(() => ({}));
            if (!r.ok) throw new Error(this._respError(r, d));
            this.showToast('success', this.t('keep.done', '{bucket}: every point is kept {want}', { bucket, want }));
        } catch (e) {
            this.showToast('error', this.t('keep.notDone', '{bucket} was not changed: {why}', { bucket, why: this._loadWhy(e) }));
        }
        this.loadHistoryStorage();
    },

    // get() → what fill(…) shows. Edits not saved yet stay (unless force); an
    // answer older than the last read or save is dropped.
    async _cfgLoad(name, get, fill, { force = false } = {}) {
        const f = this._cfgForm(name);
        // Security knows its own edits (its panel also holds passkeys, tokens, the audit search)
        const dirty = () => f.state === 'ready' && (name === 'security' ? this._secDirty : f.dirty);
        f.reload = () => this._cfgLoad(name, get, fill, { force: true });
        if (force) { f.dirty = false; f.state = 'loading'; }      // old or abandoned values: not saveable
        if (!force && dirty()) return;
        const n = ++f.seq;
        f.reading = true;
        this._cfgPaint(f);
        try {
            const got = await get();
            if (n !== f.seq || (!force && dirty())) return;
            f.reading = false;
            fill(got);
            f.state = 'ready'; f.dirty = false; f.why = '';
        } catch (e) {
            if (n !== f.seq) return;
            console.error(`settings (${name}) not loaded:`, e);
            f.reading = false;
            f.state = 'failed'; f.why = this._loadWhy(e);
        }
        this._cfgPaint(f);
    },

    // ── one answer to "is anything here not saved?" for every settings form: asked on
    // leaving the page, on a change of tab, and by the browser on a reload ──
    _cfgDirtyForms() {
        if (this._isAdminView && !this._isAdminView()) return [];      // nothing this account could save
        const forms = Object.keys(this._CFG_FORMS).filter(n => {
            const f = (this._cfgFormsNow || {})[n];
            return !!f && f.state === 'ready' && !!(n === 'security' ? this._secDirty : f.dirty);
        });
        // the site's attributes have an editor of their own, on the Site tab
        if (this._attrState?.host?.closest('#configPage') && this._attrDirty()) forms.push('site');
        return forms;
    },

    // the tabs those forms are on, as their buttons name them
    _cfgDirtyNames(forms) {
        return [...new Set(forms.map(n => {
            const root = n === 'site' ? this._attrState.host : this._cfgForm(n).root;
            const tab = root?.closest('[data-cfgpanel]')?.dataset.cfgpanel;
            return document.querySelector(`#configSubtabs [data-cfgtab="${tab}"]`)?.textContent.trim() || n;
        }))].join(', ');
    },

    _cfgAskLeave() {
        return this.confirmAction({
            title: this.t('security.leaveTitle', 'Leave without saving?'),
            message: this.t('settings.leaveUnsaved', 'There are changes not saved in: {tabs}. Leaving puts the saved values back.', { tabs: this._cfgDirtyNames(this._cfgDirtyForms()) }),
            confirmLabel: this.t('security.leave', 'Leave'),
            cancelLabel: this.t('security.stay', 'Stay'),
        });
    },

    // reload: the page stays open, so the stored values are read back into it
    _cfgDiscard({ reload = false } = {}) {
        for (const n of this._cfgDirtyForms()) {
            if (n === 'security') { this._secDiscard(); continue; }
            if (n === 'site') { this.attrCancel(); continue; }
            this._cfgForm(n).dirty = false;
            this._cfgMark(this._cfgForm(n));
            if (reload) this.cfgReload(n);
        }
    },

    cfgReload(name) {
        const f = this._cfgForm(name);
        return f.reload ? f.reload() : this.loadSettingsConfig();
    },

    // Around a save. body() reads the form (it may throw: nothing is sent), send()
    // sends it. A disabled button is not the guard — this is.
    async _cfgSave(name, run) {
        const f = this._cfgForm(name);
        if (f.busy) return;
        if (f.state !== 'ready') {
            this._cfgSay(f, this.t('settings.notLoaded', 'Not saved: these settings have not been read from the gateway yet.'), 'err');
            this._cfgPaint(f);
            return;
        }
        f.seq++;                          // an answer asked for before this save is old
        const edits = f.edits;
        f.saved = () => { if (f.edits === edits) f.dirty = false; };     // what was typed meanwhile is not saved
        f.busy = true;
        f.root?.querySelectorAll('[aria-invalid="true"]').forEach(el => el.removeAttribute('aria-invalid'));
        const html = f.btn && f.btn.innerHTML;
        if (f.btn) f.btn.innerHTML = `<span class="btn-spinner"></span> ${this._esc(this.t('common.saving', 'Saving...'))}`;
        this._cfgPaint(f);
        this._cfgSay(f, '', '');
        try {
            await run(f);
        } catch (e) {
            this._cfgSay(f, `${this.t('settings.saveFailed', 'Save failed')}: ${this._loadWhy(e)}`, 'err');
            if (e && e.field) { e.field.setAttribute('aria-invalid', 'true'); e.field.focus(); }
        } finally {
            f.busy = false;
            if (f.btn) f.btn.innerHTML = html;
            this._cfgPaint(f);
        }
    },

    _cfgSay(f, text, cls) {
        if (!f.fb) return;
        f.fb.textContent = text;
        f.fb.className = 'save-feedback' + (cls ? ' ' + cls : '');
        if (cls === 'ok') setTimeout(() => { if (f.fb.textContent === text) f.fb.textContent = ''; }, 4000);
    },

    async _cfgPost(url, body, method = 'POST') {
        const r = await this._fetchT(url, { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }, 30000);
        const d = await r.json().catch(() => ({}));
        if (!r.ok) throw Object.assign(new Error(this._cfgWhy(r, d)), { status: r.status });
        return d;
    },

    // what a refusal says: {fields}, {errors}, a pydantic list or a sentence
    _cfgWhy(r, d) {
        const det = d && d.detail;
        if (Array.isArray(det)) return det.map(x => [(x.loc || []).slice(1).join('.'), x.msg].filter(Boolean).join(': ')).join('; ');
        const why = this._whySaid(det);
        if (why) return why;
        const said = det && typeof det === 'object' ? [...Object.values(det.fields || {}), ...(det.errors || [])] : [];
        return [...new Set(said)].join('; ') || (typeof det === 'string' && det) || `HTTP ${r.status}`;
    },

    // Chromium drops a comma typed or pasted in a number field unless the browser
    // itself speaks a language with a decimal comma: "1,5" became 15 without a word.
    // One comma is a decimal point here (a field that asks for a whole number says
    // so); text that may be thousands (1,000) does not go in, and the field says why.
    _numComma(ev) {
        const el = ev.target, text = ev.data;
        if (!(el instanceof HTMLInputElement) || el.type !== 'number' || !text || !text.includes(',')
            || ev.isComposing || !ev.cancelable || ev.defaultPrevented) return;
        ev.preventDefault();
        const step = el.getAttribute('step');
        const whole = step !== null && /^\d+$/.test(step.trim());
        const one = /^\s*[-+]?\d*,\d*(e[-+]?\d+)?\s*$/i.test(text);
        const isPoint = one && (text === ',' || !/^\s*[-+]?[1-9]\d{0,2},\d{3}\s*$/.test(text));
        if (isPoint) {
            // also where a whole number is asked: a comma left out would make 1,5 a valid 15
            document.execCommand('insertText', false, text.trim().replace(',', '.'));
            if (!whole) return;
        }
        el.setCustomValidity(isPoint ? this.t('num.noComma', 'A whole number is asked here: no comma.')
                                   : this.t('num.whichComma', 'Is this comma a decimal point or a thousands separator? Type the number without separators, with a point for decimals.'));
        el.reportValidity();
        const clear = () => { el.setCustomValidity(''); el.removeEventListener('input', clear); el.removeEventListener('blur', clear); };
        el.addEventListener('input', clear);
        el.addEventListener('blur', clear);
    },

    // The one reader of a number: the number, or an error that names the field.
    // Never a default in its place. blank: true = "a blank field keeps the
    // stored value" (undefined).
    _cfgNum(id, { min = null, max = null, int = false, blank = false } = {}) {
        const el = document.getElementById(id);
        const raw = el.value.trim();
        const n = Number(raw);
        let why = '';
        if (el.validity?.badInput || (raw === '' && !blank)) why = this.t('num.enter', 'enter a number');
        else if (raw === '') return undefined;
        else if (!Number.isFinite(n)) why = this.t('num.enter', 'enter a number');
        else if (int && !/^[-+]?\d+$/.test(raw)) why = this.t('num.whole', 'enter a whole number');
        else if (min !== null && max !== null && (n < min || n > max)) why = this.t('num.between', 'between {min} and {max}', { min, max });
        else if (min !== null && n < min) why = this.t('num.min', '{min} or more', { min });
        else if (max !== null && n > max) why = this.t('num.max', '{max} or less', { max });
        if (!why) return n;
        const label = (document.querySelector(`label[for="${id}"]`)?.textContent || id).trim();
        throw Object.assign(new Error(`${label} — ${why}`), { field: el });
    },

    // ============ Settings Config (MQTT, InfluxDB, general, identity) ============

    // force: what the gateway has, whatever was typed here (entering the page, a
    // restore); else a section with unsaved edits keeps them.
    async loadSettingsConfig({ force = false } = {}) {
        if (force) Object.keys(this._CFG_FORMS).forEach(n => { Object.assign(this._cfgForm(n), { dirty: false, state: 'loading' }); });
        // tolerate missing nodes: some fields are drawn in the device detail only
        const setVal = (id, val) => { const e = document.getElementById(id); if (e) e.value = val; };
        const setChk = (id, val) => { const e = document.getElementById(id); if (e) e.checked = val; };
        const show = (id, on) => { const e = document.getElementById(id); if (e) e.style.display = on ? '' : 'none'; };
        // how new devices are named (ADR-0026): the MQTT and InfluxDB sections show
        // the pattern CHOSEN, which only this answer knows — never the effective
        // one first and the chosen one a request later (QA-R1-01)
        const asked = {};
        const get = url => asked[url] || (asked[url] = this._getJson(url));
        // each section on its own: one that cannot be read does not lock the others.
        // A retry asks again.
        const read = (...urls) => {
            let first = true;
            return () => {
                const how = first ? get : u => this._getJson(u);
                first = false;
                return Promise.all(urls.map(how));
            };
        };
        const ID = '/api/config/identity';

        const parts = [
            this._cfgLoad('mqtt', read('/api/config/mqtt', ID), ([mqtt, identity]) => {
                setChk('cfgMqttEnabled', mqtt.enabled);
                setVal('cfgMqttBroker', mqtt.broker || '');
                setVal('cfgMqttPort', mqtt.port ?? 1883);
                setVal('cfgMqttUsername', mqtt.username || '');
                this._secretShow('mqtt', mqtt.password_set);
                setVal('cfgMqttPublishMode', mqtt.publish_mode || 'changed');
                setVal('cfgMqttQos', mqtt.qos || 0);
                setChk('cfgMqttRetain', mqtt.retain !== false);
                // HA discovery: the per-device switch is in the device detail; the
                // broker-wide prefix is here
                setChk('cfgMqttHaEnabled', mqtt.ha_discovery_enabled !== false);
                setVal('cfgMqttHaPrefix', mqtt.ha_discovery_prefix || 'homeassistant');
                setVal('cfgMqttHaDeviceName', mqtt.ha_device_name || '');
                setChk('cfgMqttTls', !!mqtt.tls_enabled);
                setVal('cfgMqttTlsCa', mqtt.tls_ca_cert || '');
                setVal('cfgMqttTlsCert', mqtt.tls_client_cert || '');
                setVal('cfgMqttTlsKey', mqtt.tls_client_key || '');
                setChk('cfgMqttTlsInsecure', !!mqtt.tls_insecure);
                show('mqttTlsFields', !!mqtt.tls_enabled);
                this._identityPattern('cfgMqttDefaultTopic', identity, 'topic');
                this.toggleSettingsBody('mqtt', mqtt.enabled);
            }, { force }),

            this._cfgLoad('influx', read('/api/config/influxdb', ID), ([influx, identity]) => {
                setChk('cfgInfluxEnabled', influx.enabled);
                setVal('cfgInfluxUrl', influx.url || '');
                this._secretShow('influx', influx.token_set);
                setVal('cfgInfluxOrg', influx.org || '');
                setVal('cfgInfluxBucket', influx.bucket || '');
                setVal('cfgInfluxWriteInterval', influx.write_interval ?? 5);      // 0 = no minimum gap
                setVal('cfgInfluxPublishMode', influx.publish_mode || 'changed');
                // the stored value, 0 included — never a blank that means "built in" (ADR-0029)
                setVal('cfgInfluxHeartbeat', influx.heartbeat_interval ?? '');
                setVal('cfgInfluxRawDays', influx.raw_days ?? '');
                setChk('cfgInfluxArchive', influx.archive !== false);
                this.loadHistoryStorage(influx.enabled);
                this._identityPattern('cfgInfluxDefaultBucket', identity, 'bucket');
                this.toggleSettingsBody('influx', influx.enabled);
            }, { force }),

            this._cfgLoad('general', read('/api/config/general'), ([g]) => {
                setVal('cfgTimezone', g.timezone || 'Europe/Bucharest');
                setVal('cfgNtpServer', g.ntp_server || '');
                setChk('cfgUpdatesCheck', g.updates_check === true);
                const dl = document.getElementById('tzList');
                if (dl && !dl.children.length && Array.isArray(g.timezones)) {
                    dl.innerHTML = g.timezones.map(z => `<option value="${this._esc(z)}">`).join('');
                }
                const dc = g.default_colors || {};
                this._defaultColors = dc;
                this._applyDefaultColors();
                setVal('cfgPhaseConv', dc.phase_convention || 'distinct');
                const pc = dc.phase_custom || [];
                if (pc.length === 3) { setVal('cfgPhaseC1', pc[0]); setVal('cfgPhaseC2', pc[1]); setVal('cfgPhaseC3', pc[2]); }
                const cats = dc.categories || {};
                setVal('cfgColTemp', cats.temperature || '#f97316');
                setVal('cfgColHum', cats.humidity || '#06b6d4');
                setVal('cfgColPow', cats.power || '#12a3b2');
                setVal('cfgColEn', cats.energy || '#d29922');
                const conv = document.getElementById('cfgPhaseConv');
                const wrap = document.getElementById('cfgPhaseCustomWrap');
                const updWrap = () => { if (wrap) wrap.style.display = conv.value === 'custom' ? '' : 'none'; };
                if (conv && !conv._wired) { conv._wired = true; conv.addEventListener('change', updWrap); }
                updWrap();
            }, { force }),

            this._cfgLoad('identity', read(ID), ([identity]) => this._identityApply(identity), { force }),

            // the read preview's budget (Settings → Modbus)
            this._cfgLoad('preview', read('/api/config/preview'), ([pv]) => {
                setVal('cfgPreviewMaxRequests', pv.max_requests ?? 4);
                setVal('cfgPreviewListen', pv.listen_s ?? 10);
            }, { force }),

            get('/api/config/env-overrides').then(o => this.showEnvOverrides(o))
                .catch(e => console.warn('environment overrides not shown:', e)),
        ];
        this.renderDevicesList();
        this.loadSecurity({ force });
        await Promise.all(parts);
    },

    async loadSecurity({ force = false } = {}) {
        await this._cfgLoad('security',
            () => Promise.all(['/api/config/security', '/api/config/ui-security', '/api/config/mqtt'].map(u => this._getJson(u))),
            ([sec, ui, mqtt]) => {
                this._secData = { sec, ui, mqtt };
                this._secError = '';
                this._secFill(sec, ui, mqtt);
            }, { force });
        const f = this._cfgForm('security');
        if (f.state === 'failed') {
            // never judge, or snapshot as clean, a form that did not load
            this._secData = null;
            this._secSnap = null;
            this._secError = f.why;
            this._secPaint();
        }
    },

    // puts the stored values in the form (on load, and when edits are dropped)
    _secFill(sec, ui, mqtt) {
        const v = id => document.getElementById(id);
        v('cfgAllowlist').value = (sec.allowlist || []).join('\n');
        v('cfgMetricsAllow').value = (sec.metrics_allowlist || []).join('\n');
        this._secMetricsError([]);
        if (v('cfgAllowWrites')) v('cfgAllowWrites').checked = !!sec.allow_writes;
        if (v('cfgAllowNonlanHttp')) v('cfgAllowNonlanHttp').checked = !!sec.allow_nonlan_http_devices;
        v('cfgAllowWriteEntities').checked = !!(mqtt || {}).allow_write_entities;
        const ipEl = v('allowlistYourIp');
        if (ipEl) ipEl.textContent = sec.your_ip
            ? this.t('security.allowlist.yourIp', 'Your current IP:') + ' ' + sec.your_ip : '';
        // HTTPS
        v('cfgUiTls').checked = !!ui.tls_enabled;
        v('cfgUiTlsCert').value = ui.tls_cert || '';
        v('cfgUiTlsKey').value = ui.tls_key || '';
        v('uiTlsFields').style.display = ui.tls_enabled ? '' : 'none';
        // Auth
        v('cfgAuthEnabled').checked = !!ui.auth_enabled;
        v('cfgAuthUser').value = ui.auth_username || '';
        v('cfgViewerUser').value = ui.viewer_username || '';
        v('cfgOperatorUser').value = ui.operator_username || '';
        if (v('cfgCanonicalUrl')) v('cfgCanonicalUrl').value = ui.canonical_url || '';
        if (v('cfgNodesUrl')) v('cfgNodesUrl').value = ui.nodes_url || '';
        v('cfgLockoutN').value = ui.lockout_threshold ?? 5;
        v('cfgLockoutMin').value = ui.lockout_minutes ?? 5;
        this._secClearPasswords();
        v('authFields').style.display = ui.auth_enabled ? '' : 'none';
        this._secSnap = this._secFormState();
        this._secCheckDirty();
        this._secPaint();
        if (!v('cfgUiTls')._wired) {
            v('cfgUiTls')._wired = true;
            v('cfgUiTls').addEventListener('change', e =>
                v('uiTlsFields').style.display = e.target.checked ? '' : 'none');
            v('cfgAuthEnabled').addEventListener('change', e =>
                v('authFields').style.display = e.target.checked ? '' : 'none');
        }
    },

    // "leave without saving": the form goes back to what is stored
    _secDiscard() {
        if (this._secData) this._secFill(this._secData.sec, this._secData.ui, this._secData.mqtt);
        this._secDirty = false;
    },

    _secClearPasswords() {
        for (const id of ['cfgAuthPass', 'cfgViewerPass', 'cfgOperatorPass']) {
            for (const el of [id, id + '2']) document.getElementById(el).value = '';
        }
    },

    // a new password, typed twice: undefined when the field is blank
    _secPassword(id) {
        const one = document.getElementById(id), two = document.getElementById(id + '2');
        if (one.value === two.value) return one.value || undefined;
        throw Object.assign(new Error(this.t('security.auth.mismatch', 'The two passwords are not the same.')), { field: two });
    },

    // listeners wired once: the dirty check and the tab keys
    _secWire() {
        const tabs = document.getElementById('secTabs');
        if (!tabs || tabs._wired) return;
        tabs._wired = true;
        for (const id of ['secPanel-network', 'secPanel-accounts', 'secPanel-writes']) {
            const panel = document.getElementById(id);
            if (!panel) continue;
            panel.addEventListener('input', () => this._secCheckDirty());
            panel.addEventListener('change', () => this._secCheckDirty());
        }
        tabs.addEventListener('keydown', ev => {
            const names = ['network', 'accounts', 'access', 'writes', 'audit'];
            const i = names.indexOf(this._secTab);
            const j = ev.key === 'ArrowRight' ? (i + 1) % names.length : ev.key === 'ArrowLeft' ? (i + names.length - 1) % names.length
                : ev.key === 'Home' ? 0 : ev.key === 'End' ? names.length - 1 : -1;
            if (j < 0) return;
            ev.preventDefault();
            this.securityTab(names[j]);
        });
    },

    // ── Settings → Security: posture, tabs, unsaved changes ──
    // focus: a pill, an Open button or a key moved here — the selected tab
    // takes the focus, so the reader is where the content changed
    securityTab(name, focus = true) {
        const TABS = ['network', 'accounts', 'access', 'writes', 'audit'];
        if (!TABS.includes(name)) name = 'network';
        this._secTab = name;
        this._stSave('mbg-security-tab', name);
        document.querySelectorAll('#secTabs .st-tab').forEach(b => {
            const on = b.id === 'secTab-' + name;
            b.setAttribute('aria-selected', on);
            b.tabIndex = on ? 0 : -1;
        });
        TABS.forEach(n => { const p = document.getElementById('secPanel-' + n); if (p) p.hidden = n !== name; });
        const bar = document.getElementById('secSaveBar');
        if (bar) bar.hidden = !['network', 'accounts', 'writes'].includes(name);
        if (name === 'audit') this.loadAudit();
        this._secPaint();
        if (focus) document.getElementById('secTab-' + name)?.focus();
    },

    // every field Save sends, as one comparable value
    _secFormState() {
        const out = {};
        for (const id of ['secPanel-network', 'secPanel-accounts', 'secPanel-writes']) {
            document.getElementById(id)?.querySelectorAll('input, textarea, select').forEach(el => {
                if (el.id) out[el.id] = el.type === 'checkbox' ? el.checked : el.value;
            });
        }
        return JSON.stringify(out);
    },

    _secCheckDirty() {
        this._secDirty = !!this._secSnap && this._secFormState() !== this._secSnap;
        const d = document.getElementById('secDirty');
        if (d) d.hidden = !this._secDirty;
        // the bar follows the reader only while there is something to save
        document.getElementById('secSaveBar')?.classList.toggle('sec-is-dirty', this._secDirty);
        const fb = document.getElementById('securitySaveFeedback');
        if (this._secDirty && fb && fb.textContent) { fb.textContent = ''; fb.className = 'save-feedback'; }
    },

    _secPaint() {
        const D = this._secData;
        if (!window.SecurityModel || !document.getElementById('secHead')) return;
        const t = (k, d, p) => this._esc(this.t(k, d, p));
        if (!D) {
            if (!this._secError) return;
            // the section's own notice says why (_cfgPaint)
            this._morph(document.getElementById('secHead'), '');
            this._morph(document.getElementById('secPills'), '');
            this._morph(document.getElementById('secAttention'), '');
            return;
        }
        const P = SecurityModel.posture(D.sec, D.ui, {
            https: location.protocol === 'https:', passkeys: this._secPasskeys || [], tokens: this._secTokens ?? null,
            credential: this._gwWrites?.credential });
        const note = document.getElementById('secAccessNote');
        if (note) note.hidden = P.login;
        const cls = P.warnings ? 'st-warn' : '';
        this._morph(document.getElementById('secHead'), `<div class="st-head ${cls}">
            <div class="st-head-state">
                <div class="st-head-title" role="heading" aria-level="3"><i aria-hidden="true" class="bi ${P.warnings ? 'bi-exclamation-triangle-fill st-warn-t' : 'bi-shield-check'}"></i>
                    ${P.warnings ? this.tn('status.nWarnings', P.warnings, '{n} warnings') : t('security.allGood', 'Security settings in order')} ${this._helpBtn('config/security')}</div>
                <div class="st-head-sub">${t('security.sub', 'Who may reach the gateway, who may sign in, and what it may write.')}</div>
            </div></div>`);
        const pill = (key, icon, label, value, sub) => {
            const p = P.pills[key];
            const c = p.sev === 'warn' ? 'st-warn' : p.sev === 'off' ? 'st-off' : p.sev === 'info' ? 'st-info' : '';
            // label, value and sub arrive escaped (t() here escapes)
            return `<button type="button" class="st-pill ${c}" data-key="${key}" ${this._act('securityTab', [p.tab])}${this._secTab === p.tab ? ' aria-current="true"' : ''}
                aria-label="${label}: ${value}${sub ? ', ' + sub : ''}">
                <span class="st-pill-label"><i aria-hidden="true" class="bi ${icon}"></i> ${label}${p.sev === 'warn' ? ' <span class="st-warn-t">▲</span>' : ''}</span>
                <span class="st-pill-value">${value}</span><span class="st-pill-sub">${sub || ''}</span></button>`;
        };
        const L = P.pills, onOff = b => b ? t('security.on', 'on') : t('status.off', 'off');
        this._morph(document.getElementById('secPills'),
            pill('login', 'bi-person-lock', t('security.auth.title', 'Login'), onOff(L.login.on),
                 !L.login.on ? t('security.loginOffSub', 'open to anyone who reaches it')
                 : P.lockoutHigh ? this.tn('security.lockoutHigh', D.ui.lockout_threshold, 'lockout only after {n} failures')
                 : t('security.loginOnSub', 'required for the UI and API'))
            + pill('https', 'bi-lock', 'HTTPS', L.https.how === 'pending' ? t('security.pending', 'not active') : onOff(L.https.on),
                 t('security.httpsHow.' + L.https.how, { served: 'served by the gateway', proxy: 'through a proxy; the LAN address stays plain HTTP',
                   canonical: 'via the canonical address; the LAN address stays plain HTTP', pending: 'enabled, but this page came over HTTP', off: 'plain HTTP' }[L.https.how]))
            + pill('network', 'bi-globe2', t('security.tab.network', 'Network'), L.network.open ? t('security.open', 'open') : t('security.nAllowed', '{n} allowed', { n: L.network.n }),
                 L.network.open ? t('security.openSub', 'every IP that reaches it') : t('security.allowlistSub', 'IP allowlist'))
            + pill('writes', 'bi-pencil-square', t('security.tab.writes', 'Writes'), L.writes.armed ? t('status.armed', 'armed') : t('status.off', 'off'),
                 L.writes.armed ? (L.writes.people ? t('security.writesArmedSub', 'rules and operators may write')
                     : t('security.writesNoOne', 'rules already armed may write; people cannot, without a login or an API key')) : t('security.writesOffSub', 'read-only'))
            + pill('access', 'bi-key', t('security.tab.access', 'Passkeys & tokens'), `${L.access.passkeys} · ${L.access.tokens == null ? '—' : L.access.tokens}`,
                 t('security.accessSub', 'passkeys · service tokens')));
        this._morph(document.getElementById('secAttention'), !P.issues.length ? '' : `<div class="st-attn-box">
            <div class="st-attn-title">${t('status.attention', 'Needs attention')} · ${P.issues.length}</div><ul>${P.issues.map(i => {
                const what = t(i.what.k, i.what.d, i.what.p);
                return `<li class="st-issue st-warn" data-key="${this._esc(i.key)}"><span class="st-issue-icon" aria-hidden="true">▲</span><span class="sr-only">${t('status.sev.warn', 'Warning')}:</span>
                    <span class="st-issue-what st-issue-wide">${what}</span>
                    <button type="button" class="btn btn-ghost btn-sm" ${this._act('securityTab', [i.tab])} aria-label="${this._esc(this.t('status.openX', 'Open {x}', { x: this.t(i.what.k, i.what.d, i.what.p) }))}">${t('status.open', 'Open')} <i aria-hidden="true" class="bi bi-arrow-right"></i></button></li>`;
            }).join('')}</ul></div>`);
        for (const n of ['network', 'accounts', 'access', 'writes', 'audit']) {
            const mark = document.getElementById('secMark-' + n);
            if (!mark) continue;
            const warn = P.tabSev[n] === 'warn';
            this._morph(mark, warn ? `<span aria-hidden="true">▲</span><span class="sr-only">, ${t('status.hasWarnings', 'has warnings')}</span>` : '');
            mark.className = 'st-tab-mark' + (warn ? ' st-warn' : '');
        }
    },

    // the entries of the /metrics list that are not an address, said under it
    _secMetricsError(bad) {
        const box = document.getElementById('cfgMetricsAllow'), p = document.getElementById('cfgMetricsAllowError');
        p.textContent = bad.length ? this.t('security.metrics.bad', 'Not an IP address or a subnet: {list}', { list: bad.join(', ') }) : '';
        p.hidden = !bad.length;
        box.toggleAttribute('aria-invalid', !!bad.length);
        if (bad.length) box.setAttribute('aria-invalid', 'true');
    },

    saveSecurity() {
        const v = id => document.getElementById(id);
        return this._cfgSave('security', async f => {
            const list = v('cfgAllowlist').value.split('\n').map(s => s.trim()).filter(Boolean);
            const was = (this._secData && this._secData.sec) || {};
            const metrics = v('cfgMetricsAllow').value.split('\n').map(s => s.trim()).filter(Boolean);
            // asked before anything is stored: the accounts are saved first
            this._secMetricsError([]);
            try {
                if (metrics.length) await this._cfgPost('/api/config/security', { metrics_allowlist: metrics, dry_run: true });
            } catch (e) {
                const bad = [...String(e.message).matchAll(/invalid IP\/CIDR: ([^·;]+)/g)].map(m => m[1].trim());
                if (!bad.length) throw e;
                this._secMetricsError(bad);
                this.securityTab('network');
                v('cfgMetricsAllow').focus({ preventScroll: true });
                v('cfgMetricsAllow').scrollIntoView({ block: 'center' });      // not under the save bar
                this._cfgSay(f, this.t('security.notSaved', 'Nothing was saved'), 'err');
                return;
            }
            if (list.length) {
                const chk = await this._cfgPost('/api/config/security', { allowlist: list, dry_run: true });
                if (!chk.covers_you) {
                    const add = await this.confirmAction({
                        title: this.t('security.lockoutTitle', 'This list shuts you out'),
                        message: this.t('security.lockoutMsg', 'Your address, {ip}, is not in the list. Once saved, this browser is refused and the list can only be corrected in the file on the host.', { ip: chk.your_ip }),
                        confirmLabel: this.t('security.lockoutAdd', 'Add my address and save'),
                    });
                    if (!add) { this._cfgSay(f, this.t('security.notSaved', 'Nothing was saved'), 'err'); return; }
                    v('cfgAllowlist').value = [...list, chk.your_ip].join('\n');
                }
            }
            if (v('cfgAllowWrites')?.checked && was.allow_writes === false && !await this.confirmAction({
                title: this.t('security.writesOnTitle', 'Turn writes on?'),
                message: this.t('security.writesOnMsg', 'Armed rules, enabled commands and an armed virtual BMS start writing to the devices as soon as this is saved.'),
                confirmLabel: this.t('security.writesOnGo', 'Turn writes on'), danger: true,
            })) { this._cfgSay(f, this.t('security.notSaved', 'Nothing was saved'), 'err'); return; }
            const mqttWas = !!((this._secData && this._secData.mqtt) || {}).allow_write_entities;
            const mqttOn = v('cfgAllowWriteEntities').checked;
            if (mqttOn && !mqttWas && !await this.confirmAction({
                title: this.t('security.mqttWritesOnTitle', 'Allow writes over MQTT?'),
                message: this.t('security.mqttWritesOnMsg', 'Whoever may publish on the broker, Home Assistant included, can then write to the devices that are not write-locked. The broker login is the only check on those messages.'),
                confirmLabel: this.t('security.mqttWritesOnGo', 'Allow writes over MQTT'), danger: true,
            })) { this._cfgSay(f, this.t('security.notSaved', 'Nothing was saved'), 'err'); return; }
            const net = {
                allowlist: v('cfgAllowlist').value.split('\n').map(s => s.trim()).filter(Boolean),
                metrics_allowlist: metrics,
                allow_writes: v('cfgAllowWrites') ? v('cfgAllowWrites').checked : undefined,
                allow_nonlan_http_devices: v('cfgAllowNonlanHttp') ? v('cfgAllowNonlanHttp').checked : undefined,
            };
            const ui = {
                tls_enabled: v('cfgUiTls').checked,
                tls_cert: v('cfgUiTlsCert').value.trim(),
                tls_key: v('cfgUiTlsKey').value.trim(),
                auth_enabled: v('cfgAuthEnabled').checked,
                auth_username: v('cfgAuthUser').value.trim(),
                viewer_username: v('cfgViewerUser').value.trim(),
                operator_username: v('cfgOperatorUser').value.trim(),
                canonical_url: (v('cfgCanonicalUrl') ? v('cfgCanonicalUrl').value.trim() : ''),
                nodes_url: (v('cfgNodesUrl') ? v('cfgNodesUrl').value.trim() : ''),
                lockout_threshold: this._cfgNum('cfgLockoutN', { min: 1, int: true }),
                lockout_minutes: this._cfgNum('cfgLockoutMin', { min: 1, int: true }),
            };
            for (const [id, key] of [['cfgAuthPass', 'auth_password'], ['cfgViewerPass', 'viewer_password'], ['cfgOperatorPass', 'operator_password']]) {
                const pass = this._secPassword(id);
                if (pass) ui[key] = pass;
            }
            // two endpoints. Accounts first: they are the ones refused for more than a
            // typo. But turning login or HTTPS on may end this page's session (a Secure
            // cookie does not come back over HTTP), so then they go last
            const had = (this._secData && this._secData.ui) || {};
            // the server drops what belongs to a name that is gone; an empty admin name keeps the old one
            const gone = ['auth_username', 'viewer_username', 'operator_username']
                .filter(k => had[k] && ui[k] !== had[k] && (ui[k] || k !== 'auth_username')).map(k => had[k]);
            if (gone.length && !await this.confirmAction({
                title: this.t('security.renameTitle', 'Rename or remove: {names}?', { names: gone.join(', ') }),
                message: this.t('security.renameMsg', 'The passkeys of this account are deleted and everyone signed in, except you, has to sign in again.'),
                confirmLabel: this.t('security.renameGo', 'Save and end the sessions'), danger: true,
            })) { this._cfgSay(f, this.t('security.notSaved', 'Nothing was saved'), 'err'); return; }
            // turning login on ends the live connection of every page, this one too: expected, not an outage
            if (ui.auth_enabled && !had.auth_enabled) this._outageSaid = true;
            const last = (ui.auth_enabled && !had.auth_enabled) || (ui.tls_enabled && !had.tls_enabled);
            const steps = [['ui', '/api/config/ui-security', ui], ['sec', '/api/config/security', net]];
            if (last) steps.reverse();
            // the MQTT switch is stored with the broker's settings; before the accounts when those go last
            if (mqttOn !== mqttWas) steps.splice(last ? 1 : 2, 0, ['mqtt', '/api/config/mqtt', { allow_write_entities: mqttOn }]);
            const done = {};
            for (const [key, url, body] of steps) {
                try {
                    done[key] = await this._cfgPost(url, body);
                } catch (e) {
                    const halves = Object.keys(done);
                    if (!halves.length) throw e;
                    // half is stored: "leave without saving" must go back to that, not
                    // to what was before it, and saved passwords are not sent twice
                    if (done.ui) this._secClearPasswords();
                    for (const h of halves) {
                        await this._getJson(steps.find(s => s[0] === h)[1])
                            .then(now => { if (this._secData) this._secData[h] = now; }).catch(() => {});
                    }
                    this._secCheckDirty();
                    const why = this._loadWhy(e);
                    if (key === 'mqtt') throw new Error(done.ui
                        ? this.t('security.halfSavedMqtt', 'everything else was saved; the switch for writes over MQTT was not: {why}', { why })
                        : this.t('security.halfSavedOnlyNet', 'only the network list and the main write switch were saved; writes over MQTT, login and HTTPS were not: {why}', { why }));
                    throw new Error(done.ui
                        ? this.t('security.halfSaved', 'login and HTTPS were saved; the network list and the write switches were not: {why}', { why })
                        : this.t('security.halfSavedNet', 'the network list and the write switches were saved; login and HTTPS were not: {why}', { why }));
                }
            }
            const res = done.ui;
            this._secDirty = false;
            if (!!ui.auth_enabled !== !!had.auth_enabled && await this._checkAuth()) this._paintLogout();
            await this.loadSecurity({ force: true });
            this._cfgSay(f, '✓ ' + this.t('common.saved', 'Saved'), 'ok');
            this.showToast('success', this.t('security.saved', 'Security updated'),
                res.restart_needed ? this.t('security.restartHint', 'Restart the container to apply HTTPS.') : '');
            if (res.warning) this.showToast('warning', this.t('security.saved', 'Security updated'),
                this.t('auth.revokeUnsaved', 'The session is ended, but this could not be written to disk: a restart before it can be written would bring it back. Check the disk.'));
        });
    },

    loadAlerts({ force = false } = {}) {
        return this._cfgLoad('alerts', () => this._getJson('/api/config/alerts'), a => {
            const v = id => document.getElementById(id);
            v('cfgAlertsEnabled').checked = !!a.enabled;
            v('cfgAlertMqtt').checked = a.mqtt !== false;
            v('cfgAlertWebhookUrl').value = a.webhook_url || '';
            v('cfgAlertWebhookHeaders').value = (a.webhook_headers && Object.keys(a.webhook_headers).length)
                ? JSON.stringify(a.webhook_headers) : '';
            v('cfgAlertWebhookBody').value = a.webhook_body ? JSON.stringify(a.webhook_body) : '';
            v('cfgAlertMinInterval').value = a.min_interval_s ?? 300;
            v('cfgAlertLatency').value = a.latency_ms ?? 1000;
            v('cfgAlertBuffer').value = a.buffer_points ?? 1000;
            const sig = a.signals || {};
            v('cfgAlertSigDevice').checked = sig.device !== false;
            v('cfgAlertSigSink').checked = sig.sink !== false;
            v('cfgAlertSigLatency').checked = sig.latency !== false;
            v('cfgAlertSigBuffer').checked = sig.buffer !== false;
            v('cfgAlertSigAlarm').checked = sig.alarm !== false;
            v('cfgAlertSigThreshold').checked = sig.threshold === true;
            v('cfgAlertSigBridge').checked = sig.bridge === true;
            const bt = a.bridge || {};
            v('cfgAlertBridgeLine').value = bt.line_errors_per_min ?? 10;
            v('cfgAlertBridgeSilent').value = bt.silent_s ?? 120;
            v('cfgAlertBridgeReconnects').value = bt.reconnects_per_10min ?? 6;
            const ad = a.alertd || {};
            v('cfgAlertdEnabled').checked = ad.enabled === true;
            v('cfgAlertdUrl').value = ad.url || '';
            v('cfgAlertdKey').value = ad.api_key || '';       // masked (••••••) when a key is stored
            v('cfgAlertdSource').value = ad.source || '';
            const out = document.getElementById('alertTestResult'); if (out) out.innerHTML = '';
        }, { force });
    },

    saveAlerts() {
        const v = id => document.getElementById(id);
        const json = (id, bad) => {
            const raw = v(id).value.trim();
            if (!raw) return null;
            let got;
            try { got = JSON.parse(raw); } catch (_) { got = null; }
            if (!got || typeof got !== 'object' || Array.isArray(got)) throw Object.assign(new Error(bad), { field: v(id) });
            return got;
        };
        return this._cfgSave('alerts', async f => {
            const res = await this._cfgPost('/api/config/alerts', {
                enabled: v('cfgAlertsEnabled').checked,
                mqtt: v('cfgAlertMqtt').checked,
                webhook_url: v('cfgAlertWebhookUrl').value.trim(),
                webhook_headers: json('cfgAlertWebhookHeaders', this.t('alerts.badHeaders', 'Webhook headers must be valid JSON')) || {},
                webhook_body: json('cfgAlertWebhookBody', this.t('alerts.badBody', 'Webhook body must be valid JSON')),
                min_interval_s: this._cfgNum('cfgAlertMinInterval', { min: 1 }),
                latency_ms: this._cfgNum('cfgAlertLatency', { min: 1 }),
                buffer_points: this._cfgNum('cfgAlertBuffer', { min: 0, int: true }),
                signals: {
                    device: v('cfgAlertSigDevice').checked, sink: v('cfgAlertSigSink').checked,
                    latency: v('cfgAlertSigLatency').checked, buffer: v('cfgAlertSigBuffer').checked,
                    alarm: v('cfgAlertSigAlarm').checked, threshold: v('cfgAlertSigThreshold').checked,
                    bridge: v('cfgAlertSigBridge').checked,
                },
                bridge: {
                    line_errors_per_min: this._cfgNum('cfgAlertBridgeLine', { min: 0.1 }),
                    silent_s: this._cfgNum('cfgAlertBridgeSilent', { min: 1 }),
                    reconnects_per_10min: this._cfgNum('cfgAlertBridgeReconnects', { min: 1 }),
                },
                alertd: {
                    enabled: v('cfgAlertdEnabled').checked,
                    url: v('cfgAlertdUrl').value.trim(),
                    api_key: v('cfgAlertdKey').value,        // masked value round-trips unchanged
                    source: v('cfgAlertdSource').value.trim(),
                },
            });
            f.saved();
            await this.loadAlerts();
            this._cfgSay(f, '✓ ' + this.t('common.saved', 'Saved'), 'ok');
            this.showToast('success', this.t('alerts.saved', 'Alerts updated'),
                           (res.channels || []).join(', ') || this.t('status.noChannel', 'no channel'));
        });
    },

    showEnvOverrides(overrides) {
        // Map config paths to field IDs
        const mapping = {
            'modbus.host': 'envModbusHost',
            'mqtt.broker': 'envMqttBroker',
            'influxdb.url': 'envInfluxUrl'
        };

        Object.keys(mapping).forEach(path => {
            const el = document.getElementById(mapping[path]);
            if (el) {
                if (overrides[path]) {
                    el.textContent = `ENV: ${path.toUpperCase().replace('.', '_')}=${overrides[path]}`;
                    el.classList.add('visible');
                } else {
                    el.classList.remove('visible');
                }
            }
        });
    },

    toggleSettingsBody(service, enabled) {
        const body = document.getElementById(`${service}SettingsBody`);
        if (body) {
            if (enabled) {
                body.classList.remove('disabled');
            } else {
                body.classList.add('disabled');
            }
        }
    },

    setupConfigMainTabs() {
        document.querySelectorAll('#configSubtabs .config-main-tab').forEach(tab => {
            tab.addEventListener('click', () => this.switchConfigTab(tab.dataset.cfgtab));
        });
    },

    // Show one Config sub-tab panel (mqtt|influxdb|backup|security).
    switchConfigTab(name, { leave = false } = {}) {
        if (!name) name = 'mqtt';
        if (!leave && this._cfgTab && name !== this._cfgTab && this._cfgDirtyForms().length) {
            this._cfgAskLeave().then(ok => {
                if (!ok) return;
                this._cfgDiscard({ reload: true });
                this.switchConfigTab(name, { leave: true });
            });
            return;
        }
        this._cfgTab = name;
        document.querySelectorAll('#configPage .cfg-panel').forEach(p => { p.id = p.id || 'cfgPanel-' + p.dataset.cfgpanel; });
        document.querySelectorAll('#configSubtabs .config-main-tab').forEach(t => {
            t.dataset.panelId = document.querySelector(`#configPage .cfg-panel[data-cfgpanel="${CSS.escape(t.dataset.cfgtab)}"]`)?.id || '';
            t.classList.toggle('active', t.dataset.cfgtab === name);
        });
        this._tabAria('#configSubtabs');
        document.querySelectorAll('#configPage .cfg-panel').forEach(p =>
            p.style.display = p.dataset.cfgpanel === name ? '' : 'none');
        if (name === 'alerts') this.loadAlerts();
        if (name === 'backup') this.loadSnapshots();
        if (name === 'security') {
            this.loadPasskeys(); this.loadTokens();
            this._secWire();
            this.securityTab(this._secTab || this._stLoad('mbg-security-tab', 'network'), false);
        }
        if (name === 'opcua') this.loadOpcUa();
        if (name === 'can') this.loadCanInterfaces();
        if (name === 'plant') this._loadAttributes('site', '', document.getElementById('plantAttrHost'));
    },

    // ── CAN interfaces (ADR-0046 L3): see each port's mode, switch it ──
    async loadCanInterfaces() {
        const el = document.getElementById('cfgCanContent');
        if (!el) return;
        const rb = document.getElementById('cfgCanRefresh');
        if (rb && !rb._wired) { rb._wired = true; rb.addEventListener('click', () => this.loadCanInterfaces()); }
        let data;
        try { data = await this._getJson('/api/can-interfaces'); }
        catch (e) { el.innerHTML = `<p style="color:var(--danger-text);">${this._esc(this._errMsg(e))}</p>`; return; }
        const itfs = data.interfaces || [];
        if (!itfs.length) {
            el.innerHTML = this._emptyState({ icon: 'bi-diagram-2', title: this.t('can.none', 'No CAN interfaces on this host'),
                body: data.error || this.t('can.noneBody', 'This gateway has no CAN interface.') });
            return;
        }
        el.innerHTML = itfs.map(i => this._canRowHtml(i)).join('');
    },

    _canRowHtml(i) {
        const t = (k, d) => this.t(k, d);
        const lo = i.listen_only === true;
        const mode = lo ? t('can.listenOnly', 'Listen-only') : t('can.transmit', 'Transmit');
        const pill = lo ? 'warn' : 'ok';
        const dot = lo ? 'var(--warning,#b7791f)' : 'var(--success,#2e7d32)';
        const readers = (i.devices || []).length
            ? (i.devices || []).map(d => `<span class="dev-chip">${this._esc(d)}</span>`).join(' ')
            : `<span class="field-hint">${this._esc(t('can.noReaders', 'none'))}</span>`;
        return `
        <div class="settings-card" data-can="${this._esc(i.name)}">
            <div class="settings-card-header card-head">
                <h3>
                    <span class="card-name"><span class="status-dot" style="--dot:${dot}" aria-hidden="true"></span><code>${this._esc(i.name)}</code></span>
                    <span class="sink-pill ${pill}">${this._esc(mode)}</span>
                    ${i.up === false ? `<span class="sink-pill off">${this._esc(t('can.down', 'down'))}</span>` : ''}
                </h3>
                <div class="header-actions">
                    ${lo
                        ? `<button data-admin class="btn btn-primary btn-sm" ${this._act('switchCanMode', [i.name, 'transmit'])}><i aria-hidden="true" class="bi bi-broadcast"></i> ${this._esc(t('can.toTransmit', 'Switch to Transmit'))}</button>`
                        : `<button data-admin class="btn btn-secondary btn-sm" ${this._act('switchCanMode', [i.name, 'listen_only'])}><i aria-hidden="true" class="bi bi-ear"></i> ${this._esc(t('can.toListen', 'Switch to Listen-only'))}</button>`}
                </div>
            </div>
            <div class="settings-card-body">
                <div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:6px;"><span class="field-hint" style="min-width:110px;">${this._esc(t('can.bitrate', 'Bitrate'))}</span> <code>${i.bitrate ? i.bitrate + ' bit/s' : '—'}</code>${i.state ? ` · <span class="field-hint">${this._esc(i.state)}</span>` : ''}</div>
                <div style="display:flex;gap:8px;flex-wrap:wrap;"><span class="field-hint" style="min-width:110px;">${this._esc(t('can.readers', 'Reads here'))}</span> ${readers}</div>
            </div>
        </div>`;
    },

    async switchCanMode(name, mode) {
        const t = (k, d, p) => this.t(k, d, p);
        if (mode === 'listen_only' && !await this.confirmAction({
            title: t('can.toListenTitle', 'Switch {name} to Listen-only?', { name }),
            message: t('can.toListenMsg', 'The interface stops sending at once. A Virtual BMS armed on it goes silent, and the inverter sees the loss of its BMS. Reading goes on.'),
            confirmLabel: t('can.toListen', 'Switch to Listen-only'),
        })) return;
        if (mode === 'transmit' && !await this.confirmAction({
            title: t('can.toTransmitTitle', 'Switch {name} to Transmit?', { name }),
            message: t('can.toTransmitMsg', 'The interface will be able to send on the bus. A Virtual BMS armed on it will then transmit to the inverter.'),
            confirmLabel: t('can.toTransmit', 'Switch to Transmit'), danger: true,
        })) return;
        try {
            const send = () => fetch(`/api/can-interfaces/${encodeURIComponent(name)}`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ mode }) });
            let r = await send(), d = await r.json().catch(() => ({}));
            if (!r.ok && d.detail?.prerequisites) {            // the guided dialog (ADR-0046)
                if (!await this._resolvePrerequisites(d.detail.prerequisites)) return;
                r = await send(); d = await r.json().catch(() => ({}));
            }
            if (!r.ok) { this.showToast('error', t('can.switchFail', 'Could not switch {name}', { name }), d.detail?.errors ? d.detail.errors.join(' ') : this._errMsg(d)); return; }
            this.showToast('success', t('can.switched', '{name} switched', { name }), '');
            this.loadCanInterfaces();
        } catch (e) { this.showToast('error', t('can.switchFail', 'Could not switch {name}', { name }), this._errMsg(e)); }
    },

    // ── OPC UA server ──
    _opcuaStatusText(st) {
        const t = (k, d) => this.t(k, d);
        if (!st.enabled) return t('opcua.off', 'Off.');
        if (st.error) return `${t('opcua.failed', 'Did not start')}: ${st.error}`;
        if (!st.running) return t('opcua.notRunning', 'Enabled, not running.');
        const auth = st.allow_anonymous ? t('opcua.anon', 'anonymous allowed') : (st.auth_enabled ? t('opcua.accounts', 'the gateway accounts') : t('opcua.noAccounts', 'no accounts: turn on login, or allow anonymous'));
        return `● ${t('opcua.running', 'Running')} — ${st.endpoint} · ${st.devices} ${t('opcua.devices', 'devices')}, ${st.variables} ${t('opcua.values', 'values')}, ${st.commands || 0} ${t('opcua.commands', 'commands')} · ${auth}`;
    },

    loadOpcUa({ force = false } = {}) {
        const g = id => document.getElementById(id);
        if (!g('cfgOpcUaEnabled')) return undefined;
        return this._cfgLoad('opcua', () => this._getJson('/api/opcua'), st => {
            g('cfgOpcUaEnabled').checked = !!st.enabled;
            g('cfgOpcUaPort').value = st.port ?? 4840;
            g('cfgOpcUaHost').value = st.host || '0.0.0.0';
            g('cfgOpcUaEncryption').value = st.encryption || 'required';
            g('cfgOpcUaAnonymous').checked = !!st.allow_anonymous;
            g('cfgOpcUaUpdate').value = st.update_s ?? 1;
            g('cfgOpcUaPublic').value = st.public_url || '';
            g('opcuaStatus').textContent = this._opcuaStatusText(st);
        }, { force });
    },

    saveOpcUa() {
        const g = id => document.getElementById(id);
        return this._cfgSave('opcua', async f => {
            const d = await this._cfgPost('/api/opcua', {
                enabled: g('cfgOpcUaEnabled').checked, port: this._cfgNum('cfgOpcUaPort', { min: 1, max: 65535, int: true }),
                host: g('cfgOpcUaHost').value.trim() || '0.0.0.0', encryption: g('cfgOpcUaEncryption').value,
                allow_anonymous: g('cfgOpcUaAnonymous').checked, update_s: this._cfgNum('cfgOpcUaUpdate', { min: 0.2, max: 60 }),
                public_url: g('cfgOpcUaPublic').value.trim() }, 'PUT');
            f.saved();
            g('opcuaStatus').textContent = this._opcuaStatusText(d);
            this._cfgSay(f, '✓ ' + this.t('settings.saved', 'Saved & applied'), 'ok');
        });
    },

    // Settings → Modbus: the read preview's budget, alone (the primary's
    // connection fields are the device's, never sent from here)
    savePreviewBudget() {
        return this._cfgSave('preview', async f => {
            await this._cfgPost('/api/config/preview', {
                max_requests: this._cfgNum('cfgPreviewMaxRequests', { min: 1, max: 20, int: true }),
                listen_s: this._cfgNum('cfgPreviewListen', { min: 1, max: 60, int: true }) });
            f.saved();
            this._cfgSay(f, '✓ ' + this.t('settings.saved', 'Saved & applied'), 'ok');
        });
    },

    setupSettingsListeners() {
        // The enable toggles only show/hide the section body. Nothing is persisted
        // until the section's explicit "Save & Apply" button is pressed — a single,
        // clear save path (no silent autosave, no separate apply banner).
        document.getElementById('cfgMqttEnabled')?.addEventListener('change', (e) => {
            this.toggleSettingsBody('mqtt', e.target.checked);
        });
        document.getElementById('cfgInfluxEnabled')?.addEventListener('change', (e) => {
            this.toggleSettingsBody('influx', e.target.checked);
        });
        document.getElementById('cfgMqttTls')?.addEventListener('change', (e) => {
            const f = document.getElementById('mqttTlsFields');
            if (f) f.style.display = e.target.checked ? '' : 'none';
        });
        // a reload, a logout or a re-login would drop the edits silently
        window.addEventListener('beforeunload', ev => {
            if (this.currentPage === 'config' && this._cfgDirtyForms().length) { ev.preventDefault(); ev.returnValue = ''; }
        });
    },

    // ── a stored secret: the server says whether there is one, never what it is ──
    _SECRETS: {
        mqtt:   ['cfgMqttPassword', 'password'],
        influx: ['cfgInfluxToken', 'token'],
    },

    _secretShow(section, stored) {
        const el = document.getElementById(this._SECRETS[section][0]);
        el.value = '';
        // the attribute too: a language switch writes the placeholder from it
        el.setAttribute('data-i18n-placeholder', stored ? 'common.phStored' : section === 'influx' ? 'common.phRequired' : 'common.phOptional');
        el.placeholder = stored ? this.t('common.phStored', 'stored, leave blank to keep')
            : section === 'influx' ? this.t('common.phRequired', '(required)') : this.t('common.phOptional', '(optional)');
        document.getElementById(el.id + 'Remove').style.display = stored ? '' : 'none';    // .btn's display beats [hidden]
    },

    async removeSecret(section) {
        const [id, field] = this._SECRETS[section], broker = section === 'mqtt';
        const name = document.querySelector(`label[for="${id}"]`)?.textContent.trim() || field;
        if (!await this.confirmAction({
            title: this.t('secret.removeTitle', 'Remove the stored value: {name}?', { name }),
            message: this.t('secret.removeMsg', 'It is deleted from the configuration now. A connection that is open keeps it until the next Save & Apply or restart.'),
            confirmLabel: this.t('common.remove', 'Remove'), danger: true,
            submit: async () => {
                try { await this._cfgPost(broker ? '/api/config/mqtt' : '/api/config/influxdb', { [field]: '' }); return null; } catch (e) { return this._loadWhy(e); }
            },
        })) return;
        this._secretShow(section, false);
        (this._cfgUnapplied = this._cfgUnapplied || {})[section] = true;
        this.showToast('success', this.t('secret.removed', 'Removed: {name}', { name }));
    },

    // Build [endpoint, body] for one settings section from its form fields.
    // Throws (naming the field) on a number that is none.
    _gatherSettings(section) {
        const v = id => document.getElementById(id);
        const val = (id, d = '') => { const e = v(id); return e ? e.value : d; };
        const chk = (id, d = false) => { const e = v(id); return e ? e.checked : d; };
        if (section === 'mqtt') return ['/api/config/mqtt', {
            enabled: chk('cfgMqttEnabled'), broker: val('cfgMqttBroker'),
            port: this._cfgNum('cfgMqttPort', { min: 1, max: 65535, int: true }), username: val('cfgMqttUsername'),
            password: val('cfgMqttPassword') || undefined,
            // empty = the identity scope's default (Settings → General)
            default_topic_pattern: val('cfgMqttDefaultTopic').trim(),
            publish_mode: val('cfgMqttPublishMode'), qos: parseInt(val('cfgMqttQos')) || 0,
            retain: chk('cfgMqttRetain', true), ha_discovery_enabled: chk('cfgMqttHaEnabled', true),
            ha_discovery_prefix: val('cfgMqttHaPrefix'), ha_device_name: val('cfgMqttHaDeviceName'),
            tls_enabled: chk('cfgMqttTls'), tls_ca_cert: val('cfgMqttTlsCa'),
            tls_client_cert: val('cfgMqttTlsCert'), tls_client_key: val('cfgMqttTlsKey'),
            tls_insecure: chk('cfgMqttTlsInsecure'),
        }];
        return ['/api/config/influxdb', {
            enabled: chk('cfgInfluxEnabled'), url: val('cfgInfluxUrl'),
            token: val('cfgInfluxToken') || undefined, org: val('cfgInfluxOrg'),
            bucket: val('cfgInfluxBucket'),
            default_bucket_pattern: val('cfgInfluxDefaultBucket').trim(),
            write_interval: this._cfgNum('cfgInfluxWriteInterval', { min: 0, int: true }),
            publish_mode: val('cfgInfluxPublishMode'),
            // a blank field keeps the stored value, as its hint says
            heartbeat_interval: this._cfgNum('cfgInfluxHeartbeat', { min: 0, max: 86400, int: true, blank: true }),
            raw_days: this._cfgNum('cfgInfluxRawDays', { min: Number(val('cfgInfluxRawDays')) === 0 ? 0 : 30, max: 3650, int: true, blank: true }),
            archive: chk('cfgInfluxArchive', true),
        }];
    },

    // The settings section -> the key it reports under in POST /api/config/apply's
    // `results` map. Save & Apply is only wired for mqtt and influx.
    _applyResultKey: { mqtt: 'mqtt', influx: 'influxdb' },

    // Decide the honest outcome of a Save & Apply from the apply response alone
    // (UX-01). Pure + DOM-free so it is unit-testable. Returns one of:
    //   'applied'      — saved AND the relevant service (re)connected
    //   'not_applied'  — saved, but apply failed (HTTP error) or the enabled
    //                    service did not (re)connect; keep the error, offer retry
    // `enabled` is this section's own enabled flag: a DISABLED service reporting
    // false is NOT a failure (it was asked to stop), so we never require its result.
    _applyOutcome(section, enabled, applyOk, applyData) {
        if (!applyOk) {
            const msg = (typeof applyData?.detail === 'string' && applyData.detail)
                || (applyData?.message) || '';
            return { state: 'not_applied', reason: msg };
        }
        if (enabled) {
            const key = this._applyResultKey[section] || section;
            const svc = applyData?.results ? applyData.results[key] : undefined;
            if (svc === false) {
                const why = applyData?.reasons?.[key];
                return why ? { state: 'not_applied', reason: 'service', why } : { state: 'not_applied', reason: 'service' };
            }
        }
        return { state: 'applied' };
    },

    // Explicit per-section Save & Apply: persist that section to config.yaml then
    // reconnect the service, with inline feedback (clearer than the silent autosave).
    // Feedback is HONEST (UX-01): a save that succeeds but whose apply fails — an
    // apply HTTP error, or the enabled service failing to reconnect — never shows
    // full success. fetch does not reject on an HTTP error status, so the apply
    // response must be inspected, not awaited-and-ignored.
    saveAndApply(section) {
        return this._cfgSave(section, async f => {
            // nothing typed and the last apply took: applying again only drops and
            // makes again a connection that works, so it takes a second press
            if (!f.dirty && !(this._cfgUnapplied || {})[section] && this._cfgServiceUp(section)) {
                (this._cfgUnapplied = this._cfgUnapplied || {})[section] = true;
                this._cfgSay(f, this.t('settings.nothingToSave', 'Nothing changed, so nothing was sent. Press again to reconnect anyway.'), 'ok');
                return;
            }
            // 1. Save the section. A refusal throws: nothing was persisted — not a
            // saved-but-not-applied state.
            const [url, body] = this._gatherSettings(section);
            await this._cfgPost(url, body);
            f.saved();
            if (body[this._SECRETS[section][1]]) this._secretShow(section, true);
            // 2. Apply, and inspect the outcome instead of assuming success.
            let applyOk = false, applyData = {};
            try {
                const ar = await fetch('/api/config/apply', { method: 'POST' });
                applyOk = ar.ok;
                applyData = await ar.json().catch(() => ({}));
            } catch (netErr) {
                applyOk = false;   // apply unreachable (network) — saved, not applied
            }
            const outcome = this._applyOutcome(section, body.enabled !== false, applyOk, applyData);
            await this.loadStatus();   // reflect the real connection state either way
            if (section === 'influx') this.loadHistoryStorage(body.enabled);     // the list is judged by what was saved
            (this._cfgUnapplied = this._cfgUnapplied || {})[section] = outcome.state !== 'applied';
            if (outcome.state === 'applied') {
                this._cfgSay(f, '✓ ' + this.t('settings.saved', 'Saved & applied'), 'ok');
            } else {
                // Saved to config.yaml, but the running service was NOT updated. Keep
                // the message visible (no auto-fade) — the re-enabled button is the retry.
                const told = { token_missing: this.t('settings.influxNoToken', 'InfluxDB refuses the write: no token is set. Enter the token and apply again'),
                               refused: this.t('settings.influxRefused', 'InfluxDB refuses the write with this token: it is wrong, or it may not write to this bucket'),
                               not_found: this.t('settings.influxNotFound', 'InfluxDB does not know this bucket or this organisation'),
                               unreachable: this.t('settings.influxUnreachable', 'InfluxDB does not answer at this address') }[outcome.why];
                const tail = told || (outcome.reason === 'service'
                    ? this.t('settings.applyServiceFailed', 'the service did not reconnect — check the settings and apply again')
                    : (outcome.reason || this.t('settings.applyFailedGeneric', 'the running service was not updated')));
                this._cfgSay(f, `⚠ ${this.t('settings.savedNotApplied', 'Saved, but not applied')}: ${tail}`, 'warn');
            }
        });
    },

    // the service of a section works now (so an unchanged save has nothing to do)
    _cfgServiceUp(section) {
        return !!(this._svcUp || {})[section];
    },

    // General settings (report timezone): validated server-side against the
    // IANA database; applies live (the Energy report reads it per request).
    saveGeneralConfig() {
        return this._cfgSave('general', async f => {
            const val = id => document.getElementById(id)?.value;
            const saved = await this._cfgPost('/api/config/general', {
                timezone: (val('cfgTimezone') || '').trim(),
                ntp_server: (val('cfgNtpServer') || '').trim(),
                updates_check: !!document.getElementById('cfgUpdatesCheck')?.checked,
                default_colors: {
                    phase_convention: val('cfgPhaseConv') || 'distinct',
                    phase_custom: [val('cfgPhaseC1'), val('cfgPhaseC2'), val('cfgPhaseC3')].filter(Boolean),
                    categories: { temperature: val('cfgColTemp'), humidity: val('cfgColHum'),
                                  power: val('cfgColPow'), energy: val('cfgColEn') },
                },
            });
            f.saved();
            this._defaultColors = saved.default_colors || this._defaultColors;
            this._applyDefaultColors();               // convention applies live
            this._cfgSay(f, '✓ ' + this.t('settings.saved', 'Saved & applied'), 'ok');
        });
    },

    // How new devices are named: this gateway's id and the identity scope —
    // the card and the default-pattern fields, from one answer
    // (loadSettingsConfig fetches it with the MQTT and InfluxDB settings)
    _identityApply(g) {
        const id = document.getElementById('cfgGatewayId');
        const sc = document.getElementById('cfgIdentityScope');
        if (id) id.value = g.gateway_id || '';
        if (sc) sc.value = g.identity_scope || 'legacy';
        this._identityShowExample(g);
    },

    // the default patterns (MQTT / InfluxDB tabs): a pattern chosen is shown
    // as such; none chosen is an empty field whose placeholder is the scope's
    _identityPattern(elId, g, key) {
        const e = document.getElementById(elId), chosen = (g.explicit || {})[key];
        if (!e || chosen === undefined) return;
        e.value = chosen || '';
        const dflt = ((g.defaults || {})[g.identity_scope] || {})[key];
        if (dflt) e.placeholder = dflt;
    },

    _identityShowExample(g) {
        // the words are the page's (data-i18n, a language switch redraws
        // them); the values are the gateway's
        const tp = document.getElementById('cfgIdentityExTopic');
        const bk = document.getElementById('cfgIdentityExBucket');
        if (!tp || !bk || !g || !g.example) return;
        tp.textContent = g.example.topic_prefix;
        bk.textContent = g.example.bucket;
    },

    saveIdentityConfig() {
        return this._cfgSave('identity', async f => {
            const d = await this._cfgPost('/api/config/identity', {
                gateway_id: (document.getElementById('cfgGatewayId')?.value || '').trim(),
                identity_scope: document.getElementById('cfgIdentityScope')?.value || 'legacy' });
            f.saved();
            this._identityShowExample(d);
            // the MQTT and InfluxDB tabs were loaded under the old identity: read
            // again, so a later Save there sends what is now in effect (one with
            // unsaved edits keeps them)
            await this.loadSettingsConfig();
            this._cfgSay(f, '✓ ' + this.t('settings.saved', 'Saved & applied'), 'ok');
        });
    },

    // ============ Raw Config Modal ============

    async openRawConfigModal() {
        // the stored rows, never a full editor's staged ones (asked about first)
        if (this._regToolsLeave && !await this._regToolsLeave()) return;
        // the rows shown are the register editor's, as they are now: so is the tag
        this._rawSel = this._regSel ? { ...this._regSel } : null;
        const modal = document.getElementById('rawConfigModal');
        const editor = document.getElementById('rawConfigEditor');

        // Prepare config data for display
        // every field of a row: one left out here went back to its default at the save (AUD-UI-2)
        const configData = this.selectedRegisters;

        editor.value = JSON.stringify(configData, null, 2);
        this.openModal('rawConfigModal');
        this.validateRawConfig();
    },

    closeRawConfigModal() {
        this.closeModal('rawConfigModal');
    },

    formatRawConfig() {
        const editor = document.getElementById('rawConfigEditor');
        try {
            const parsed = JSON.parse(editor.value);
            editor.value = JSON.stringify(parsed, null, 2);
            this.validateRawConfig();
        } catch (e) {
            // Can't format invalid JSON
        }
    },

    validateRawConfig() {
        const editor = document.getElementById('rawConfigEditor');
        const statusEl = document.getElementById('editorStatus');

        try {
            const parsed = JSON.parse(editor.value);

            if (!Array.isArray(parsed)) {
                throw new Error(this.t('raw.notList', 'the configuration must be a list'));
            }

            // Validate each register
            for (let i = 0; i < parsed.length; i++) {
                const reg = parsed[i];
                if (!Number.isInteger(reg?.address)) {
                    throw new Error(this.t('raw.badAddress', "row {n}: 'address' must be a whole number", { n: i + 1 }));
                }
                if (!reg.name || typeof reg.name !== 'string') {
                    throw new Error(this.t('raw.badName', "row {n}: 'name' is missing", { n: i + 1 }));
                }
            }

            statusEl.textContent = this.t('raw.valid', 'Valid, measurements: {n}', { n: parsed.length });
            statusEl.className = 'editor-status valid';
            return true;

        } catch (e) {
            statusEl.textContent = this.t('raw.invalid', 'Not valid: {why}', { why: e.message });
            statusEl.className = 'editor-status invalid';
            return false;
        }
    },

    async saveRawConfig() {
        if (!this.validateRawConfig()) {
            this.showToast('error', this.t('toast.invalidJson', 'Invalid JSON'), this.t('toast.fixErrors', 'Please fix the errors before saving.'));
            return;
        }

        const btn = document.getElementById('rawConfigSave');
        this.setButtonLoading(btn, true);

        try {
            const parsed = JSON.parse(document.getElementById('rawConfigEditor').value);

            const response = await this._selSave(this._rawSel, this._regDeviceQS(), parsed);

            if (!response.ok) {
                throw new Error(this._respError(response, await response.json().catch(() => ({}))));
            }

            this.closeRawConfigModal();
            await this.loadSelectedRegisters();
            this.updateConfigTabs();
            this.renderSelectedRegistersList();
            this.showToast('success', this.t('toast.configSaved', 'Configuration Saved'), this.t('toast.changesApplied', 'Changes applied successfully.'));

        } catch (error) {
            this.showToast('error', this.t('toast.saveFailed', 'Save Failed'), error.message);
        } finally {
            this.setButtonLoading(btn, false);
        }
    },

    // ── Backup / Restore ────────────────────────────────────────────────────
    async exportConfig() {
        if (this._exporting) return;
        this._exporting = true;
        const secrets = document.getElementById('backupSecrets')?.checked ? 'true' : 'false';
        let left = '';
        try {
            // fetched, not linked: a refusal (secrets are the administrator's) is said, never saved as a file
            const r = await fetch(`/api/config/export?include_secrets=${secrets}`);
            if (!r.ok) throw new Error(this._respError(r, await r.json().catch(() => ({}))));
            left = r.headers.get('X-Backup-Left-Out');
            const url = URL.createObjectURL(await r.blob());
            const a = document.createElement('a');
            a.href = url;
            a.download = 'multibus-config-backup.zip';
            a.click();
            setTimeout(() => URL.revokeObjectURL(url), 60000);
        } catch (e) {
            this.showToast('error', this.t('backup.exportFail', 'Backup not made'), this._loadWhy(e));
            return;
        } finally { this._exporting = false; }
        if (left) this.showToast('warning', this.t('backup.exported', 'Backup downloaded'),
            this.t('backup.leftOut', 'These files could not be read and are not in the backup: {list}. Repair them and export again.', { list: left }), 12000);
        else this.showToast('info', this.t('backup.exported', 'Backup downloaded'),
            this.t('backup.exportedMsg', 'Keep it somewhere safe.'));
    },

    // what a backup does to the rules and the sequences (ADR-0077), a sentence a line
    _backupControlText(res) {
        const r = res?.rules, s = res?.sequences, q = res?.quick_actions, out = [];
        if (!r || !s) return '';
        const drm = this._backupDrmText(res.drm);
        if (!r.in_backup && !s.in_backup) {
            out.push(this.t('backup.noRules', 'This backup holds no rules and no sequences (an older version made it, or it could not read them). Yours stay as they are.'));
            return out.concat(drm || []).join('\n');
        }
        const names = l => l.map(x => x.id || x).join(', ');
        const came = [...r.added, ...r.replaced], armed = came.filter(id => r.were_armed.includes(id));
        const seqs = s.added, refused = [...r.refused, ...s.refused, ...(q?.refused || [])];
        if (came.length) out.push(this.t('backup.rulesShadow', 'Rules that arrive in shadow, to be checked and armed by you: {list}.', { list: names(came) }));
        if (armed.length) out.push(this.t('backup.wereArmed', 'Armed when the backup was made: {list}.', { list: names(armed) }));
        if (r.kept_armed.length) out.push(this.t('backup.keptArmed', 'Armed here, so not replaced: {list}.', { list: names(r.kept_armed) }));
        if (seqs.length) out.push(this.t('backup.seqs', 'Sequences added: {list}.', { list: names(seqs) }));
        if (s.kept?.length) out.push(this.t('backup.seqsKept', 'Sequences that are here with other steps, so not replaced: {list}.', { list: names(s.kept) }));
        if (q?.added.length) out.push(this.t('backup.quick', 'Actions added: {list}.', { list: names(q.added) }));
        if (q?.kept?.length) out.push(this.t('backup.quickKept', 'Actions that are here with another definition, so not replaced: {list}.', { list: names(q.kept) }));
        if (refused.length) out.push(this.t('backup.refused', 'Left out, because they are not valid: {list}.', { list: names(refused) }));
        return out.concat(drm || []).join('\n');
    },

    // the grid operator's settings follow their own rule (F19): what is set up here is never replaced
    _backupDrmText(d) {
        const t = (k, x, p) => this.t(k, x, p), check = t('backup.drmCheck', 'Check it on the DRM page.');
        switch (d?.result) {
        case 'added': return `${t('backup.drmAdded', 'Grid operator inputs (DRM): added from the backup.')} ${check}`;
        case 'same': return t('backup.drmSame', 'Grid operator inputs (DRM): the same as here.');
        case 'kept': return `${t('backup.drmKept', 'Grid operator inputs (DRM): not replaced. Others are set up here, and those stay.')} ${check}`;
        case 'refused': return `${t('backup.drmRefused', 'Grid operator inputs (DRM): left out, because they are not valid: {why}', { why: (d.errors || []).join('; ') })}`;
        default: return '';
        }
    },

    // after an import or a restore: the devices that go on with the settings from before, by name,
    // until a restart (F20). True when there was something to say.
    async _askRestart(res, ok) {
        const list = (res?.restart_devices || []).map(d => d.name || d.id);
        if (!list.length && !res?.primary_changed) return false;
        await this.confirmAction({
            title: this.t('snap.restartTitle', 'Restart the gateway to finish'),
            message: list.length
                ? this.t('snap.restartThese', 'These devices still read with the settings from before: {list}. Restart the gateway (its container or service): they start with the restored ones. Until then the Status page lists them.', { list: list.join(', ') })
                : this.t('snap.restartMain', 'The main device was switched on or off. This takes effect when the gateway (its container or service) is restarted.'),
            confirmLabel: ok,
        });
        return true;
    },

    importConfig() {
        const input = document.getElementById('backupFileInput');
        input.onchange = async () => {
            const file = input.files[0];
            input.value = '';
            if (!file) return;
            const bytes = await file.arrayBuffer();
            let unlock = null, control = '';
            try {
                const dr = await fetch('/api/config/import?dry_run=true', {
                    method: 'POST', headers: { 'Content-Type': 'application/zip' }, body: bytes });
                const dd = await dr.json().catch(() => ({}));
                if (!dr.ok) throw new Error(this._respError(dr, dd));
                unlock = dd.would_unlock;
                control = this._backupControlText(dd);
            } catch (e) {            // a file that cannot be restored: said now, not after the questions
                this.showToast('error', this.t('backup.cannotRestore', 'This file cannot be restored: {name}', { name: file.name }), this._loadWhy(e), 9000);
                return;
            }
            const ans = await this.askValues({
                title: this.t('backup.importTitle', 'Restore backup'),
                message: this.t('backup.importConfirm',
                    'It overwrites the current devices, measurement selections, templates and virtual meters, then reloads. Rules and sequences are added to yours; a rule always arrives in shadow, and an armed rule is never replaced.'),
                details: [...control.split('\n'), this._f20DisclosureText(unlock, false)],
                fields: [this._f20LockField()],
                confirmLabel: this.t('backup.restoreGo', 'Restore'), danger: true, typed: file.name,
            });
            if (!ans) return;
            const lock = ans.lock !== 'keep';
            const fb = document.getElementById('backupFeedback');
            if (fb) { fb.textContent = this.t('backup.restoring', 'Restoring…'); fb.className = 'save-feedback'; }
            try {
                const r = await fetch(`/api/config/import?lock_writes=${lock}`, {
                    method: 'POST', headers: { 'Content-Type': 'application/zip' },
                    body: bytes,
                });
                const res = await r.json();
                if (!r.ok) throw new Error(this._respError(r, res));
                if (fb) { fb.textContent = '✓ ' + this.t('backup.restored', 'Backup restored'); fb.className = 'save-feedback ok'; }
                this.showToast('success', this.t('backup.restored', 'Backup restored'),
                    this.t('backup.restoredCounts', 'Devices with measurements: {devices} · templates: {templates}', { devices: res.device_registers, templates: res.templates }));
                if (res.kept?.length) this.showToast('warning', this.t('backup.restored', 'Backup restored'),
                    this.t('snap.kept', 'Not in this restore point, so left as they are and still in use: {list}', { list: res.kept.join(', ') }));
                const said = this._backupControlText(res);
                if (said) this.showToast(res.rules?.refused?.length || res.sequences?.refused?.length || ['kept', 'refused'].includes(res.drm?.result) ? 'warning' : 'info',
                    this.t('backup.restored', 'Backup restored'), said, 12000);
                await this.loadSettingsConfig({ force: true });
                await this.loadSelectedRegisters();
                await this._askRestart(res, this.t('common.understood', 'Understood'));
            } catch (e) {
                if (fb) { fb.textContent = '✗ ' + e.message; fb.className = 'save-feedback err'; }
                this.showToast('error', this.t('backup.importFail', 'Restore failed'), e.message);
            }
        };
        input.click();
    }
});

// ── Config snapshots & rollback ──
Object.assign(JanitzaMonitor.prototype, {

    // the change before a snapshot ("PATCH /api/devices/em2") in words
    _snapWhat(trigger) {
        const m = /^(GET|POST|PUT|PATCH|DELETE) \/api\/([^/?]+)(?:\/([^/?]+))?/.exec(String(trigger || ''));
        if (!m) return String(trigger || '');
        const t = (k, d, p) => this.t(k, d, p), area = m[2], id = m[3] ? decodeURIComponent(m[3]) : '';
        const what = ({ devices: t('snap.w.device', 'Device'), endpoints: t('snap.w.installation', 'Installation'), bridges: t('snap.w.bridge', 'Bridge'),
            buses: t('snap.w.bus', 'Bus line'), 'device-templates': t('snap.w.template', 'Template'), rules: t('snap.w.rule', 'Rule'),
            sequences: t('snap.w.sequence', 'Sequence'), 'virtual-meters': t('snap.w.vmeter', 'Virtual meter'), registers: t('snap.w.registers', 'Measurements'),
            config: t('snap.w.settings', 'Settings'), overview: t('snap.w.overview', 'Energy overview') })[area] || area;
        // a settings page or a list has a name, not an id
        const part = area === 'config' ? ({ 'ui-security': t('snap.w.access', 'Login and access'), security: t('snap.w.access', 'Login and access'), mqtt: 'MQTT', influxdb: 'InfluxDB', modbus: 'Modbus' })[id] || ''
            : area === 'registers' || area === 'overview' ? '' : id;
        const on = [what, part].filter(Boolean).join(' ');
        return m[1] === 'DELETE' ? t('snap.w.deleted', '{what}: deleted', { what: on })
            : m[1] === 'POST' && !id ? t('snap.w.added', '{what}: added', { what: on }) : t('snap.w.changed', '{what}: changed', { what: on });
    },

    async loadSnapshots() {
        const body = document.getElementById('snapTableBody');
        if (!body) return;
        try {
            const rows = (await this._getJson('/api/config/snapshots')).snapshots || [];
            if (!rows.length) {
                body.innerHTML = `<tr><td colspan="5" class="diag-empty">${this._esc(
                    this.t('snap.empty', 'No snapshots yet — one is taken automatically after the first config change.'))}</td></tr>`;
                return;
            }
            body.innerHTML = rows.map(s => {
                const when = new Date(s.ts * 1000).toLocaleString(this._loc());
                const kb = s.size ? this._fixed(s.size / 1024, 1) + ' KB' : '—';
                const lkg = s.lkg ? ` <span class="badge badge-success">LKG</span>` : '';
                const trig = { manual: this.t('snap.trigManual', 'manual'),
                               baseline: this.t('snap.trigBaseline', 'baseline'),
                               'pre-import': this.t('snap.trigPreImport', 'before import'),
                               'pre-restore': this.t('snap.trigPreRestore', 'before rollback'),
                               'recovered': this.t('snap.trigRecovered', 'found again (the list was damaged)'),
                               'healthy-boot': this.t('snap.trigLkg', 'healthy boot') }[s.trigger] || this._snapWhat(s.trigger);
                return `<tr>
                    <td style="white-space:nowrap;">${this._esc(when)}${lkg}</td>
                    <td title="${this._esc(s.trigger || '')}">${this._esc(trig)}</td>
                    <td>${this._esc(s.note || '')}</td>
                    <td class="mono">${kb}</td>
                    <td style="white-space:nowrap;text-align:right;">
                        <button class="btn btn-ghost btn-sm" ${this._act('diffSnapshot', [s.id])}
                                ${this._ib(this.t('snap.diff', 'What changed since'), when)}><i aria-hidden="true" class="bi bi-file-diff"></i></button>
                        <button data-admin class="btn btn-ghost btn-sm" ${this._act('restoreSnapshot', [s.id])}
                                ${this._ib(this.t('snap.restore', 'Restore'), when)}><i aria-hidden="true" class="bi bi-arrow-counterclockwise"></i></button>
                        <button data-admin class="btn btn-ghost btn-sm" ${this._act('downloadSnapshot', [s.id])}
                                ${this._ib(this.t('snap.download', 'Download'), when)}><i aria-hidden="true" class="bi bi-download"></i></button>
                        ${s.lkg ? '' : `<button data-admin class="btn btn-ghost btn-sm" ${this._act('deleteSnapshot', [s.id])}
                                ${this._ib(this.t('common.delete', 'Delete'), when)}><i aria-hidden="true" class="bi bi-trash"></i></button>`}
                    </td></tr>`;
            }).join('');
        } catch (e) {
            body.innerHTML = `<tr><td colspan="5">${this._loadFailed(this.t('snap.loadFailed', 'The snapshots could not be loaded'), e,
                `<button type="button" class="btn btn-ghost btn-sm" ${this._act('loadSnapshots', [])}>${this._esc(this.t('common.retry', 'Try again'))}</button>`)}</td></tr>`;
        }
    },

    // the file is the whole configuration, secrets with it: said before it leaves
    async downloadSnapshot(id) {
        if (!await this.confirmAction({
            title: this.t('snap.downloadTitle', 'Download snapshot {id}?', { id }),
            message: this.t('snap.downloadSecrets', 'The file holds the whole configuration, secrets included: password hashes, access tokens, the MQTT and InfluxDB credentials. Keep it as you keep a password.'),
            confirmLabel: this.t('snap.download', 'Download'),
        })) return;
        const a = document.createElement('a');
        a.href = `/api/config/snapshots/${encodeURIComponent(id)}/download`;
        a.click();
    },

    async createSnapshot() {
        const v = await this.askValues({
            title: this.t('snap.createTitle', 'Take a snapshot'),
            fields: [{ name: 'note', kind: 'text', required: false,
                       label: this.t('snap.notePrompt', 'Optional note for this snapshot:') }],
            confirmLabel: this.t('common.save', 'Save'),
        });
        if (!v) return;
        const note = v.note || '';
        try {
            const r = await fetch('/api/config/snapshots', {
                method: 'POST', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ note }),
            });
            if (!r.ok) throw new Error(await r.text());
            this.showToast('success', this.t('snap.title', 'Snapshots & Rollback'),
                           this.t('snap.created', 'Snapshot saved.'));
            this.loadSnapshots();
        } catch (e) {
            this.showToast('error', this.t('snap.title', 'Snapshots & Rollback'), String(e.message || e));
        }
    },

    // F20 (ADR-0041 L2): a plain-language line of what a bundle would re-enable, for
    // the restore/import confirm dialog. Zero → reassuring; else the counts + the note
    // that locking also suspends the safety/OV rules.
    _f20DisclosureText(u, isRestore) {
        const t = (k, d, p) => this.t(k, d, p);
        if (!u) return '';
        if (u.nothing) return '✓ ' + t('f20.nothing', 'Nothing is unlocked — every write path stays locked.');
        const parts = [];
        if (u.devices) parts.push(this.tn('f20.nDevices', u.devices, '{n} device(s)'));
        if (u.components) parts.push(this.tn('f20.nComponents', u.components, '{n} component(s)'));
        if (u.units) parts.push(this.tn('f20.nUnits', u.units, '{n} installation unit(s)'));
        if (u.bindings) parts.push(this.tn('f20.nBindings', u.bindings, '{n} enabled command(s)'));
        if (isRestore && u.rules) parts.push(this.tn('f20.nRules', u.rules, '{n} armed rule(s)'));
        return t('f20.wouldUnlock', 'This would re-enable writes on: {list}.', { list: parts.join(', ') })
            + ' ' + t('f20.ovNote', 'Locking writes also SUSPENDS the safety / over-voltage rules until you unlock them (the GX failsafe still backstops). Keep writes locked unless you mean to resume control now.');
    },

    // the pre-selected safe option: lock all writes after a restore/import
    _f20LockField() {
        return { name: 'lock', kind: 'select', required: true, initial: 'lock',
            label: this.t('f20.afterLabel', 'After it is applied'),
            options: [{ value: 'lock', label: this.t('f20.lockOn', 'Lock all writes (recommended)') },
                      { value: 'keep', label: this.t('f20.lockOff', "Keep the backup's own write states") }] };
    },

    async restoreSnapshot(id) {
        let unlock = null;
        try {
            const dr = await fetch(`/api/config/snapshots/${encodeURIComponent(id)}/restore?dry_run=true`, { method: 'POST' });
            if (dr.ok) unlock = (await dr.json()).would_unlock;
        } catch (e) { /* the real call will surface a bundle problem */ }
        const ans = await this.askValues({
            title: this.t('snap.restoreTitle', 'Roll back to snapshot {id}', { id }),
            message: this.t('snap.restoreConfirm',
                'Devices, measurements, templates, virtual meters and settings all revert to that moment. The current state is snapshotted first, so you can roll forward again.'),
            details: this._f20DisclosureText(unlock, true),
            fields: [this._f20LockField()],
            confirmLabel: this.t('snap.restoreGo', 'Roll back'), danger: true, typed: id,
        });
        if (!ans) return;
        const lock = ans.lock !== 'keep';
        const fb = document.getElementById('snapFeedback');
        if (fb) fb.textContent = this.t('snap.restoring', 'Restoring…');
        try {
            const r = await fetch(`/api/config/snapshots/${encodeURIComponent(id)}/restore?lock_writes=${lock}`, { method: 'POST' });
            const data = await r.json();
            if (!r.ok) throw new Error((data.detail?.errors || [data.detail || r.statusText]).join('; '));
            if (fb) fb.textContent = '';
            const kept = (data.summary?.kept || data.restored?.kept || data.kept || []);
            if (kept.length) {
                this.showToast('warning', this.t('snap.title', 'Snapshots & Rollback'),
                    this.t('snap.kept', 'Not in this restore point, so left as they are and still in use: {list}', { list: kept.join(', ') }));
            }
            this.showToast('success', this.t('snap.title', 'Snapshots & Rollback'),
                           lock ? this.t('snap.restoredLocked', 'Rolled back — writes are LOCKED. Reloading…')
                                : this.t('snap.restored', 'Configuration rolled back. Reloading…'));
            this._cfgDiscard();                    // what was typed here belongs to the configuration just replaced
            // read before the page goes: the devices running now keep what they started with
            if (await this._askRestart(data, this.t('snap.restartOk', 'Understood, reload the page'))) {
                this._reload();
                return;
            }
            setTimeout(() => this._reload(), kept.length ? 8000 : 1200);
        } catch (e) {
            if (fb) fb.textContent = '';
            this.showToast('error', this.t('snap.title', 'Snapshots & Rollback'), String(e.message || e));
        }
    },

    async deleteSnapshot(id) {
        if (!await this.confirmAction({
            title: this.t('snap.deleteTitle', 'Delete snapshot {id}', { id }),
            confirmLabel: this.t('common.delete', 'Delete'), danger: true,
        })) return;
        try {
            const r = await fetch(`/api/config/snapshots/${encodeURIComponent(id)}`, { method: 'DELETE' });
            if (!r.ok) throw new Error(await r.text());
            this.loadSnapshots();
        } catch (e) {
            this.showToast('error', this.t('snap.title', 'Snapshots & Rollback'), String(e.message || e));
        }
    },
});

// ── Audit trail ──
Object.assign(JanitzaMonitor.prototype, {

    _auditSearchInput() {
        clearTimeout(this._auditT);
        this._auditT = setTimeout(() => this.loadAudit(), 300);
    },

    async loadAudit() {
        const body = document.getElementById('auditTableBody');
        if (!body) return;
        const q = document.getElementById('auditFilter')?.value?.trim() || '';
        const user = document.getElementById('auditUser')?.value || '';
        // people / machine traffic / both (ADR-0057): commands never push a person's change out of view
        const stream = document.getElementById('auditStream')?.value || 'people';
        this._auditCsvHref();
        const seq = this._auditSeq = (this._auditSeq || 0) + 1;      // the last request wins
        try {
            // the user filter is the server's too: 500 rows of junk failed
            // logins must not push an admin's own entries out of reach
            const r = await fetch(`/api/audit?limit=500&stream=${encodeURIComponent(stream)}${q ? '&q=' + encodeURIComponent(q) : ''}${user ? '&user=' + encodeURIComponent(user) : ''}`);
            if (seq !== this._auditSeq) return;
            if (r.status === 403) {
                this._auditRows = null;
                ['all', 'ok', 'checked', 'failed', 'denied'].forEach(k => { const el = document.getElementById('auditN-' + k); if (el) el.textContent = ''; });
                const cnt = document.getElementById('auditCount');
                if (cnt) cnt.textContent = '';
                body.innerHTML = `<tr><td colspan="6" class="diag-empty">${this._esc(
                    this.t('audit.adminOnly', 'The audit trail requires the admin role.'))}</td></tr>`;
                return;
            }
            if (!r.ok) throw new Error('HTTP ' + r.status);
            const rows = (await r.json()).entries || [];
            if (seq !== this._auditSeq) return;
            this._auditRows = rows;
            this._auditOpen = null;
            if (!user) this._auditUsers = [...new Set(rows.map(e => e.user || '-'))];
            this._auditPaint();
        } catch (e) {
            body.innerHTML = `<tr><td colspan="6" class="err">${this._esc(String(e.message || e))}</td></tr>`;
        }
    },

    _auditUserChange() { this.loadAudit(); },

    // the file holds what the table shows, by the same filters (F18)
    _auditCsvHref() {
        const v = id => document.getElementById(id)?.value?.trim() || '', csv = document.getElementById('auditCsv');
        const res = this._auditRes && this._auditRes !== 'all' ? this._auditRes : '';
        if (csv) csv.href = '/api/audit/export.csv?' + new URLSearchParams(Object.entries({ stream: v('auditStream') || 'people', q: v('auditFilter'), user: v('auditUser'), result: res }).filter(([, x]) => x));
    },

    // all of one entry, under it: a phone has no room for its address and its detail
    auditOpen(i) {
        this._auditOpen = this._auditOpen === i ? null : i;
        this._auditPaint();
        document.querySelector(`#auditTableBody [data-i="${i}"]`)?.focus();
    },

    _auditMore(e) {
        const row = (k, d, v) => (v ? `<dt>${this._esc(this.t(k, d))}</dt><dd class="mono">${this._esc(v)}</dd>` : '');
        return `<tr class="audit-more"><td colspan="6"><dl>${row('audit.colWhen', 'When', new Date(e.ts * 1000).toLocaleString(this._loc()))}${row('audit.colUser', 'User', e.user || '-')}${row('audit.from', 'From', e.ip || '-')}${row('audit.colAction', 'Action', [e.action, e.target].filter(Boolean).join(' · '))}${row('audit.colStatus', 'Status', e.result === 'checked' ? this.t('audit.checked', 'Checked only') : e.status)}${row('audit.colDetail', 'Detail', e.detail || '-')}</dl></td></tr>`;
    },

    auditResult(v) {
        this._auditRes = v;
        document.querySelectorAll('#auditResult button').forEach(b => b.setAttribute('aria-pressed', b.dataset.v === v));
        this._auditCsvHref();
        this._auditPaint();
    },

    // filters the loaded entries by result and user; the search is the server's
    _auditPaint() {
        const body = document.getElementById('auditTableBody');
        const rows = this._auditRows;
        if (!body || !rows) return;
        const res = this._auditRes || 'all';
        const sel = document.getElementById('auditUser');
        const user = sel ? sel.value : '';
        const users = [...new Set([...(this._auditUsers || []), ...(user ? [user] : [])])].sort((a, b) => a.localeCompare(b));
        if (sel) {
            const sig = this._lang + '\n' + users.join('\n');
            if (sel._sig !== sig) {
                sel._sig = sig;
                sel.innerHTML = `<option value="">${this._esc(this.t('audit.allUsers', 'All users'))}</option>`
                    + users.map(u => `<option value="${this._esc(u)}">${this._esc(u)}</option>`).join('');
                sel.value = users.includes(user) ? user : '';
            }
        }
        const byUser = rows;                                   // the server filtered by user
        const how = e => e.result || SecurityModel.auditResult(e.status, e.action);
        const n = { all: byUser.length, ok: 0, checked: 0, failed: 0, denied: 0 };
        byUser.forEach(e => { n[how(e)]++; });
        for (const k of Object.keys(n)) { const el = document.getElementById('auditN-' + k); if (el) el.textContent = String(n[k]); }
        const shown = byUser.filter(e => res === 'all' || how(e) === res);
        const cnt = document.getElementById('auditCount');
        if (cnt) cnt.textContent = this.t('status.nOfM', '{n} of {m}', { n: shown.length, m: rows.length });
        if (!rows.length) {
            body.innerHTML = `<tr><td colspan="6" class="diag-empty">${this._esc(
                this.t('audit.empty', 'Nothing recorded yet — config changes, logins and device writes will appear here.'))}</td></tr>`;
            return;
        }
        if (!shown.length) {
            body.innerHTML = `<tr><td colspan="6" class="diag-empty">${this._esc(this.t('status.noMatch', 'Nothing matches.'))}</td></tr>`;
            return;
        }
        const badge = { ok: 'st-ok', checked: 'st-off', failed: 'st-warn', denied: 'st-error' };
        body.innerHTML = shown.map(e => { const i = rows.indexOf(e), open = this._auditOpen === i; return `<tr>
            <td class="num st-muted"><button type="button" class="audit-go" data-i="${i}" aria-expanded="${open}" aria-label="${this._esc(this.t('audit.more', 'Everything about {x}', { x: e.action }))}" ${this._act('auditOpen', [i])}><i aria-hidden="true" class="bi bi-chevron-${open ? 'down' : 'right'}"></i> ${this._esc(this._stWhen ? this._stWhen(e.ts) : new Date(e.ts * 1000).toLocaleString(this._loc()))}</button></td>
            <td>${this._esc(e.user || '-')}</td>
            <td class="mono st-muted st-hide-sm" style="font-size:12px;">${this._esc(e.ip || '-')}</td>
            <td class="mono" style="font-size:12px;">${this._esc(e.action)}${e.target ? ' · ' + this._esc(e.target) : ''}</td>
            <td><span class="st-badge ${badge[how(e)]}">${this._esc(how(e) === 'checked' ? this.t('audit.checked', 'Checked only') : e.status)}</span></td>
            <td class="mono st-hide-sm" style="font-size:12px;max-width:340px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;"
                title="${this._esc(e.detail || '')}">${this._esc((e.detail || '').slice(0, 160))}</td>
        </tr>${open ? this._auditMore(e) : ''}`; }).join('');
    },
});

// ── snapshot diff (what changed since) ──
Object.assign(JanitzaMonitor.prototype, {

    async diffSnapshot(id) {
        let host = document.getElementById('snapDiffModal');
        if (!host) {
            host = document.createElement('div');
            host.id = 'snapDiffModal';
            host.className = 'modal';
            host.innerHTML = `
              <div class="modal-content" style="max-width:820px;">
                <div class="modal-header">
                  <h3><i class="bi bi-file-diff" aria-hidden="true"></i> <span id="snapDiffTitle"></span></h3>
                  <button class="modal-close" ${this._act('closeModal', ["snapDiffModal"])} aria-label="${this._esc(this.t('common.close', 'Close'))}">&times;</button>
                </div>
                <div class="modal-body" id="snapDiffBody" style="max-height:65vh;overflow-y:auto;"></div>
              </div>`;
            document.body.appendChild(host);
        }
        document.getElementById('snapDiffTitle').textContent =
            this.t('snap.diffTitle', 'Changes since this snapshot');
        const body = document.getElementById('snapDiffBody');
        body.innerHTML = `<div class="field-hint">${this._esc(this.t('common.loading', 'Loading…'))}</div>`;
        // through openModal, not a bare display:flex — it carries the dialog
        // semantics, focus trap, Escape and focus restore (a11y audit: this
        // was the one modal bypassing the shared machinery)
        this.openModal('snapDiffModal');
        const mine = this._turn('snapDiffModal');
        try {
            const r = await fetch(`/api/config/snapshots/${encodeURIComponent(id)}/diff`);
            const d = await r.json();
            if (!r.ok) throw new Error(d.detail || r.statusText);
            if (mine()) body.innerHTML = this._snapDiffHtml(d);
        } catch (e) {
            if (mine()) body.innerHTML = `<div class="err">${this._esc(String(e.message || e))}</div>`;
        }
    },

    _snapDiffHtml(d) {
        if (!d.totals.files_changed) {
            return `<div class="field-hint" style="padding:12px;">${this._esc(
                this.t('snap.diffNone', 'Nothing changed — the current configuration is identical to this snapshot.'))}</div>`;
        }
        const KIND = { added: ['badge-success', '+'], removed: ['badge-danger', '−'], changed: ['badge-warning', '~'] };
        const fileBlocks = d.files.filter(f => f.status !== 'unchanged').map(f => {
            if (f.status !== 'changed') {
                const label = f.status === 'added'
                    ? this.t('snap.diffFileAdded', 'file added since the snapshot (a rollback removes it)')
                    : this.t('snap.diffFileRemoved', 'file existed in the snapshot (a rollback brings it back)');
                return `<div class="snap-diff-file"><h4 class="mono">${this._esc(f.name)}</h4>
                        <div class="field-hint">${this._esc(label)}</div></div>`;
            }
            const rows = f.changes.map(c => {
                const [cls, sym] = KIND[c.kind] || ['badge-secondary', '?'];
                const oldv = c.old !== undefined ? `<span class="snap-diff-old">${this._esc(c.old)}</span>` : '';
                const newv = c.new !== undefined ? `<span class="snap-diff-new">${this._esc(c.new)}</span>` : '';
                const arrow = (oldv && newv) ? ' → ' : '';
                return `<tr>
                    <td><span class="badge ${cls}">${sym}</span></td>
                    <td class="mono" style="font-size:12px;">${this._esc(c.path)}</td>
                    <td class="mono" style="font-size:12px;word-break:break-all;">${oldv}${arrow}${newv}</td>
                </tr>`;
            }).join('');
            return `<div class="snap-diff-file">
                <h4 class="mono">${this._esc(f.name)} <span class="ss-dim">(${f.changes.length})</span></h4>
                ${f.truncated ? `<div class="field-hint">${this._esc(this.t('snap.diffTruncated', 'List truncated.'))}</div>` : ''}
                <table class="data-table"><tbody>${rows}</tbody></table>
            </div>`;
        }).join('');
        return `<p class="field-hint">${this._esc(this.t('snap.diffHint',
            'These changes happened AFTER the snapshot — restoring it would undo them. Secret values are masked but still marked when they changed.'))}</p>${fileBlocks}`;
    },
});
