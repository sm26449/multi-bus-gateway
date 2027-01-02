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
        // scrolled away, the stop is said by the notice above the page
        if (!this._drmScroll) document.getElementById('mainContent')?.addEventListener('scroll', this._drmScroll = () => {
            if (this.currentPage === 'drm') requestAnimationFrame(() => this._drmNotice());
        }, { passive: true });
        if (this._drmDirty) { this._drmLive(); return; }            // what was typed and not saved stays
        await this.loadDrm();
    },

    async loadDrm() {
        const el = document.getElementById('drmContent'), form = this._drmForm = (this._drmForm || 0) + 1;
        let d;
        try { d = await this._drmAsk('/api/drm?boards=true', 10000); }
        catch (e) {
            if (form !== this._drmForm) return;
            el.innerHTML = this._loadFailed(this.t('drm.loadFailed', 'The order could not be read'), e,
                `<button type="button" class="btn btn-ghost btn-sm" ${this._act('loadDrm', [])}>${this._esc(this.t('common.retry', 'Try again'))}</button>`);
            return;
        }
        if (form !== this._drmForm) return;                         // the form is made from the last one asked for
        this._drmBoards = d.boards || [];
        this._drmRows = d.inputs.map(r => ({ device: r.device, field: r.field, label: r.label || '', active: r.active, mode: r.mode, percent: r.percent ?? '' }));
        this._drmMeter = d.configured_meter;
        this._drmRev = d.revision;                                  // what this form was made from: the live readings do not move it
        this._drmBase = d.inputs;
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
              <dl><dt>${t('drm.needEsp', 'KinCony KC868 (ESP32)')}</dt><dd>${t('drm.needEspHow', 'A4: 4 inputs, A6: 6, A8: 8, A16: 16. It is flashed from the ESP nodes page, over USB, then found under Devices.')}${nodes || !admin ? '' : ' ' + t('drm.needNodes', 'The ESP nodes service is not set up here: Settings, Security.')}</dd>
                <dt>${t('drm.needWs', 'Waveshare Modbus RTU Relay (D)')}</dt><dd>${t('drm.needWsHow', '8 inputs, over RS485. Nothing to flash: add it as a device, with its template.')}</dd></dl></div>
            ${admin ? `<div class="settings-card-footer"><a class="btn btn-${nodes ? 'ghost' : 'primary'} btn-sm" href="#/devices">${t('drm.toDevices', 'Devices')}</a>${nodes ? `<a class="btn btn-primary btn-sm" href="${this._esc(nodes)}">${t('drm.toNodes', 'Flash an ESP32 board')}</a>` : ''}</div>` : ''}</section>`;
    },

    // The answers count in the order they were asked: one that comes after a newer one, or fails after it, changes nothing.
    async _drmAsk(url, ms) {
        const n = this._drmAsked = (this._drmAsked || 0) + 1, take = (lost, d) => {
            if (n < (this._drmTaken || 0) && (lost || this._drm)) return;
            this._drmTaken = Math.max(n, this._drmTaken || 0);
            this._drmLost = lost;
            if (d) { this._drm = d; this._drmAt = this._mono(); }
        };
        try { const d = await this._getJson(url, ms); take(false, d); return d; }
        catch (e) { take(true); throw e; }
    },

    async _drmLive() {
        try { await this._drmAsk('/api/drm', 8000); } catch (e) { /* said on the page */ }
        if (this.currentPage === 'drm') this._drmPaintNow();
    },

    _drmKw(w) { return w === null || w === undefined ? '–' : `${(w / 1000).toLocaleString(this._loc(), { maximumFractionDigits: 2 })} kW`; },
    _drmMode(m) {
        return { reduce: this.t('drm.m.reduce', 'Reduce the export by'), maximum: this.t('drm.m.maximum', 'Export at most'),
                 stop: this.t('drm.m.stop', 'Stop the plant'), disconnect: this.t('drm.m.disconnect', 'Leave the grid') }[m] || m;
    },
    _drmStops(m) { return m === 'stop' || m === 'disconnect'; },

    // the order in percent, in the same words here and on the dashboard; one that is not known is never a number
    _drmOrder(d) { return d.order_pct === null || d.order_pct === undefined ? this.t('drm.unknown', 'not known') : this.t('drm.orderPct', 'at most {n} %', { n: d.order_pct }); },
    // whether that limit is kept, the same way. how: armed, held or none; asked: an order stands now
    _drmLimitSays(how, asked, shadow) {
        return how === 'armed' ? '' : asked ? this._drmGap('limit', how || 'none', true) : how === 'held' ? this._drmGap('limit', 'held')
            : shadow ? this.t('drm.p.shadow', 'The export rule is not armed: nothing keeps this limit now.') : this.t('drm.p.noArmed', 'No rule keeps this limit.');
    },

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
                <p class="field-hint">${t('drm.inputsHint', 'Up to 256, from one board or several. The percent is always of the connection limit. When several are active, the smallest limit holds.')}</p>
                ${points.length > 1 || this._drmMeter ? `<label class="drm-f drm-meter"><span>${t('drm.f.meter', 'Meter at the grid connection')}</span><select class="input" id="drmMeter" ${dis}>${opt('', '…', !this._drmMeter)}${points.map(p => opt(p.device, data.byId.get(p.device)?.name || p.device, p.device === this._drmMeter)).join('')}</select></label>` : ''}
                <div id="drmRows">${this._drmRows.map(row).join('') || `<p class="field-hint">${t('drm.none', 'No input yet. Without one, the connection limit holds.')}</p>`}</div>
              </div>
              ${admin ? `<div class="settings-card-footer"><span class="save-feedback" id="drmSay" role="alert"></span>
                <button type="button" class="btn btn-ghost btn-sm" ${this._act('drmAdd', [])} ${this._drmBoards.length ? '' : 'disabled'}><i aria-hidden="true" class="bi bi-plus-lg"></i> ${t('drm.add', 'Add input')}</button>
                <button type="button" class="btn btn-primary btn-sm" id="drmSave" ${this._act('saveDrm', [])} ${this._drmDirty || this._drm.gone ? '' : 'disabled'}><i aria-hidden="true" class="bi bi-check-lg"></i> ${t('common.save', 'Save')}</button></div>` : ''}</section>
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
        const halt = d.stop ? `<div class="drm-halt" role="alert" data-key="halt"><i aria-hidden="true" class="bi bi-stop-circle"></i><div><b>${this._esc(this._drmHalt(d.disconnect))}</b>
            <p>${t('drm.halt.why', 'Asked by: {by}. It stays so until it is ended here, also after the contact is released.', { by: this._drmBy(Object.values(d.latched).map(x => x.by)) })}</p>${this._drmBlockedHtml(d.blocked)}</div>
            ${this._drmEndHtml(d.blocked, 'drmWhyNot', ['page'])}</div>` : '';
        const unread = d.inputs.filter(r => r.level === null || r.level === undefined), unknown = !d.order_known;
        const full = !d.order_active && d.inputs.some(r => r.ordered && !this._drmStops(r.mode));          // asked for in so many words: 100 %
        const follow = (d.rules || []).filter(r => this._drmFollows(r)), armed = follow.some(r => r.armed && !r.held), held = follow.some(r => r.armed && r.held);
        const warn = (text, strong) => `<p class="drm-problem${strong ? ' drm-strong' : ''}"><i aria-hidden="true" class="bi bi-${strong ? 'exclamation-octagon' : 'exclamation-triangle'}"></i> ${this._esc(text)}</p>`;
        const noLimit = !d.inputs.length ? '' : this._drmLimitSays(armed ? 'armed' : held ? 'held' : 'none', d.order_active, follow.length > 0);
        const html = `${this._drmLost ? `<p class="field-hint">${t('drm.lost', 'The gateway does not answer; this is what it said last.')}</p>` : ''}${halt}
            ${problem ? `<p class="drm-problem"><i aria-hidden="true" class="bi bi-exclamation-triangle"></i> ${this._esc(problem)}${d.meter ? ` <a href="#/devices/${encodeURIComponent(d.meter)}/attributes">${t('drm.openMeter', 'Open the meter')}</a>` : ''}</p>` : ''}
            ${d.error ? `<p class="drm-problem"><i aria-hidden="true" class="bi bi-exclamation-triangle"></i> ${d.gone ? t('drm.p.gone', 'The file with the inputs (drm.yaml) is gone. Those it held are kept as they were: look at them below and save them again.') : this._esc(d.error)}</p>` : ''}
            ${unknown ? `<p class="drm-problem" role="status"><i aria-hidden="true" class="bi bi-exclamation-triangle"></i> ${t('drm.p.unknown', 'It is not known whether an order stands. Never read: {inputs}. Until then no rule raises the inverters.', { inputs: unread.map(r => r.label || r.field).join(', ') })}</p>` : ''}
            ${this._drmGaps(d.carried, { stop: d.stop, disconnect: d.disconnect }).map(g => warn(g.text, g.now)).join('')}
            ${noLimit ? warn(noLimit, d.order_active) : ''}
            <dl class="drm-sum"><div><dt>${t('drm.limitNow', 'Export allowed now')}</dt><dd class="drm-big">${d.stop ? `${t('drm.limitStop', 'none: the plant is to stop')}${d.export_limit_w === null ? '' : ` <small>${t('drm.limitAfter', 'without the stop: {w}', { w: this._drmKw(d.export_limit_w) })}</small>`}` : unknown && !d.order_active ? t('drm.unknown', 'not known') : this._drmKw(d.export_limit_w)}${!d.stop && unknown && d.order_active ? ` <small>${t('drm.orLess', 'or less')}</small>` : ''}</dd></div>
                <div><dt>${t('drm.connection', 'Connection limit')}</dt><dd>${this._drmKw(d.connection_limit_w)}</dd></div>
                <div><dt>${t('drm.exportNow', 'Exported now')}</dt><dd class="${d.over ? 'drm-over' : ''}">${this._drmKw(d.export_w)}${d.over ? ` <small>${t('drm.over', 'over the limit')}</small>` : ''}</dd></div>
                <div><dt>${t('drm.order', 'Order')}</dt><dd>${d.stop ? this._esc(this._drmMode(d.disconnect ? 'disconnect' : 'stop')) + (d.order_active ? ', ' : '') : ''}${d.stop && !d.order_active ? '' : d.order_active || full || unknown ? this._esc(this._drmOrder(d)) : t('drm.noOrder', 'none')}</dd></div></dl>`;
        // in place: the button that has the focus keeps it. When it is off by now, the reason has it
        const at = document.activeElement;
        this._morph(now, html);
        if (at?.disabled && now.contains(at)) document.getElementById('drmWhyNot')?.focus();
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
        this._drmNotice();
    },

    _drmFollows(r) { return r.reads.includes('export_limit_w') || r.reads.includes('room_pct'); },

    _drmPaintRules() {
        const box = document.getElementById('drmRules'), d = this._drm, t = (k, df, p) => this._esc(this.t(k, df, p));
        const rules = d.rules || [], limit = rules.some(r => this._drmFollows(r));
        const named = list => list.map(r => r.label).join(', '), wrong = rules.filter(r => r.sign_wrong), own = rules.filter(r => r.own_sign && !r.sign_wrong);
        const warn = text => `<p class="drm-problem"><i aria-hidden="true" class="bi bi-exclamation-triangle"></i> ${text}</p>`;
        const html = `<section class="settings-card" aria-labelledby="drmRulesH"><div class="settings-card-header"><h3 id="drmRulesH"><i aria-hidden="true" class="bi bi-sliders2"></i> ${t('drm.rules', 'The rules that read the order')}</h3></div><div class="settings-card-body">
            ${rules.length ? `<ul class="drm-rules">${rules.map(r => `<li><a href="#/rules/${encodeURIComponent(r.id)}">${this._esc(r.label)}</a> <span class="st-badge st-${r.armed ? 'ok' : 'info'}">${r.armed ? t('rules.armed', 'Armed') : t('rules.shadow', 'Shadow')}</span>${r.held ? ` <span class="field-hint">${t('drm.held', 'paused or forced')}</span>` : ''}${
                r.drives ? `<br><small>${t('drm.drives', 'Writes to {name}: {command}', { name: r.drives.name, command: this._labelWord(r.drives.command, r.target?.command) })}</small>` : ''}</li>`).join('')}</ul>
            <p class="field-hint">${t('drm.onlyTest', 'The page cannot tell what a rule achieves. Only a test shows that every inverter obeys.')}</p>` : ''}
            ${rules.some(r => r.meter && d.meter && r.meter !== d.meter && r.reads.includes('export_limit_w')) ? warn(t('drm.otherMeter', 'The export rule reads another meter than the one at the grid connection.')) : ''}
            ${wrong.length ? warn(t('drm.signWrong', '{rules}: the meter is set to count the other way than this rule was written for, so over the limit it would raise the inverters. Put it in shadow, then use drm.room_pct as its signal, or correct the meter.', { rules: named(wrong) })) : ''}
            ${own.length ? `<p class="field-hint">${t('drm.ownSign', 'Works the room out by itself: {rules}. If the meter goes silent during an order, the inverters stay as they are. With drm.room_pct as its signal they go down.', { rules: named(own) })}</p>` : ''}
            ${limit ? '' : `<p class="field-hint">${t('drm.noRule', 'No rule follows this limit yet: an order would change nothing.')}</p>${this._isAdminView() ? `<button type="button" class="btn btn-ghost btn-sm" ${this._act('drmMakeRule', [])} ${d.missing ? 'disabled' : ''}><i aria-hidden="true" class="bi bi-plus-lg"></i> ${t('drm.makeRule', 'Create the export rule, in shadow')}</button>` : ''}`}
            </div></section>`;
        if (box) this._morph(box, html);
    },

    _drmPaintLog() {
        const box = document.getElementById('drmLog'), d = this._drm, t = (k, df, p) => this._esc(this.t(k, df, p));
        const what = x => x.halt === 'disconnect' ? t('drm.m.disconnect', 'Leave the grid') : x.halt ? t('drm.m.stop', 'Stop the plant') : x.pct < 100 || x.by.length ? t('drm.orderPct', 'at most {n} %', { n: x.pct }) : t('drm.ended', 'order ended');
        const html = !d.log.length ? '' : `<section class="settings-card" aria-labelledby="drmLogH"><div class="settings-card-header"><h3 id="drmLogH"><i aria-hidden="true" class="bi bi-journal-text"></i> ${t('drm.log', 'What was asked')}</h3></div><div class="settings-card-body drm-scroll">
            <table class="drm-table"><thead><tr><th>${t('drm.l.when', 'When')}</th><th>${t('drm.l.what', 'What')}</th><th>${t('drm.l.limit', 'Limit')}</th><th>${t('drm.l.export', 'Exported then')}</th><th>${t('drm.l.met', 'Under the limit after')}</th></tr></thead><tbody>
            ${d.log.map(x => `<tr><td>${this._esc(this._pointWhen(x.at))}</td><td>${what(x)}${x.by.length ? `<br><small>${this._esc(x.by.join(', '))}</small>` : ''}</td><td>${this._drmKw(x.limit_w)}</td><td>${this._drmKw(x.export_w)}</td>
                <td>${x.halt || x.pct >= 100 ? '' : x.met_s === null ? t('drm.l.notYet', 'not seen') : t('drm.l.seconds', '{n} s', { n: Math.round(x.met_s) })}</td></tr>`).join('')}</tbody></table></div></section>`;
        if (box) this._morph(box, html);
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
        const btn = document.getElementById('drmSave'), form = [...document.querySelectorAll('#drmRows :is(input, select, button), #drmMeter, [data-action="drmAdd"]')];
        [btn, ...form].forEach(x => { x.disabled = true; });
        const free = text => { [btn, ...form].forEach(x => { x.disabled = false; }); this._drmSay(text); };
        for (;;) {
            try {
                await this._ruleOp('/api/drm', body, 'PUT', this._drmRev ? { 'If-Match': `"${this._drmRev}"` } : {});
                this.showToast('success', 'DRM', this.t('common.saved', 'Saved'));
                return await this.loadDrm();
            } catch (e) {
                // both are asked, then sent again; the gateway looks at the contacts anew each time
                const ask = e.status === 409 && !e.detail?.config_blocked && e.detail?.effects ? { title: this.t('drm.duringQ', 'Change the inputs now?'), danger: true, message: this._drmEffects(e.detail.effects) }
                    : e.status === 412 && e.detail?.current ? { title: this.t('drm.theirsQ', 'Somebody else changed the inputs'), danger: true,
                        message: this.t('drm.theirs', 'Changed since you opened the page: {rows}. Save yours over them?', { rows: this._drmDiffers(e.detail.current) }) } : null;
                if (!ask) return free(e.message);
                if (!await this.confirmAction({ ...ask, confirmLabel: this.t('common.save', 'Save') }))
                    return free(e.status === 412 ? this.t('drm.kept', 'Not saved. What you typed is still here; reload the page to see theirs.') : this.t('drm.notSaved', 'Not saved.'));
                if (e.status === 412) this._drmRev = e.detail.revision; else body.accept = e.detail.effects;
            }
        }
    },

    // what a save would do at once, with the contacts as they are
    _drmEffects(x) {
        const say = [];
        if (x.disconnect) say.push(this.t('drm.e.disconnect', 'The plant is to stop and leave the grid at once, asked by: {by}. It stays so until you end it here.', { by: x.disconnect.join(', ') }));
        if (x.stop) say.push(this.t('drm.e.stop', 'The plant is to stop at once, asked by: {by}. It stays so until you end it here.', { by: x.stop.join(', ') }));
        if (x.limit_w) say.push(this.t('drm.e.limit', 'The export allowed changes at once from {a} to {b}.', { a: this._drmKw(x.limit_w[0]), b: this._drmKw(x.limit_w[1]) }));
        else if (x.pct) say.push(this.t('drm.e.limit', 'The export allowed changes at once from {a} to {b}.', { a: `${x.pct[0]} %`, b: `${x.pct[1]} %` }));
        return say.join(' ');
    },

    // the inputs that are not as this form found them
    _drmDiffers(now) {
        const key = r => r.device + '.' + r.field, row = r => r && JSON.stringify([r.label || '', r.active ?? 1, r.mode, r.percent ?? null]);
        const was = new Map((this._drmBase || []).map(r => [key(r), r])), is = new Map(now.inputs.map(r => [key(r), r]));
        const rows = [...new Set([...was.keys(), ...is.keys()])].filter(k => row(was.get(k)) !== row(is.get(k)));
        return rows.map(k => { const r = is.get(k) || was.get(k); return (r.label || k) + (!is.has(k) ? ` (${this.t('drm.takenOut', 'taken out')})` : this._drmStops(r.mode) ? ` (${this._drmMode(r.mode)})` : ` (${this._drmMode(r.mode)} ${r.percent} %)`); }).join(', ')
            || this.t('drm.f.meter', 'Meter at the grid connection');
    },

    // the stop this page shows, in the form of the one every page is told
    _drmStanding() {
        const d = this._drm || {}, all = Object.values(d.latched || {});
        return { id: d.stop_id, kind: d.disconnect ? 'disconnect' : 'stop', by: [...new Set(all.map(x => x.by))], since: Math.min(...all.map(x => x.at)) };
    },

    // It ends the stop that the question names, and no other: one that came meanwhile is asked about anew.
    async drmReset(from) {
        let s = from === 'page' ? this._drmStanding() : this.status?.drm?.stop, other = null;
        while (s) {
            const sure = await this.confirmAction({ title: this.t('drm.resetQ', 'End the stop?'), danger: true, confirmLabel: this.t('drm.reset', 'End the stop'),
                message: this.t('drm.resetMsg', 'The inverters may start again. Make sure that nobody works on the plant. The contactor is closed by hand, not by this.'),
                details: [other ? this.t('drm.resetOther', 'The stop changed meanwhile and was not ended. This one stands now:') : '',
                    `${this._drmHalt(s.kind === 'disconnect')}. ${this.t('drm.n.by', 'Asked by: {by}, since {t}.', { by: this._drmBy(s.by), t: this._alarmWhen(s.since) })}`],
                submit: async () => {
                    other = null;
                    try { await this._ruleOp('/api/drm/reset', { seen: s.id ?? null }, 'POST'); } catch (e) {
                        const now = e.status === 409 && !e.detail?.config_blocked && e.detail?.stop;
                        if (!now || now.id === s.id) return e.message;
                        other = e.detail.stop;
                    }
                } });
            s = sure ? other : null;
            if (sure) await Promise.all([this._drmLive(), this.loadStatus()]);
        }
    },

    // ── a stop, and an order in percent, on every page (/api/status) ──
    _drmHalt(disconnect) { return disconnect ? this.t('drm.halt.disconnect', 'The plant is to stop and leave the grid') : this.t('drm.halt.stop', 'The plant is to stop'); },
    // the inputs that asked; a state that could not be read holds the plant stopped too
    _drmBy(list) { return (list || []).join(', ').replace(/\S+ \(damaged\)/g, () => this.t('drm.damaged', 'the saved state, which was damaged')); },

    _drmGap(mode, how, now) {
        const T = { stop: {
            none: ['drm.c.stop.none', 'No armed rule stops the plant: a stop would only be shown here.'],
            noneNow: ['drm.c.stop.noneNow', 'Nothing stops the plant: no armed rule carries this out. Stop it by hand now.'],
            held: ['drm.c.stop.held', 'The rule that stops the plant is paused or forced: until that ends, it does not react to a stop.'],
            heldNow: ['drm.c.stop.heldNow', 'The rule that stops the plant is paused or forced and does not act now. End that, or stop the plant by hand.'] },
        disconnect: {
            none: ['drm.c.disconnect.none', 'No armed rule takes the plant off the grid: the request would only be shown here.'],
            noneNow: ['drm.c.disconnect.noneNow', 'Nothing takes the plant off the grid: no armed rule carries this out. Disconnect it by hand now.'],
            held: ['drm.c.disconnect.held', 'The rule that takes the plant off the grid is paused or forced: until that ends, it does not react.'],
            heldNow: ['drm.c.disconnect.heldNow', 'The rule that takes the plant off the grid is paused or forced and does not act now. End that, or disconnect by hand.'] },
        limit: {
            held: ['drm.c.limit.held', 'The export rule is paused or forced: nothing keeps this limit now.'],
            noneNow: ['drm.c.limit.now', 'An order stands and no armed rule keeps it: lower the inverters by hand.'],
            heldNow: ['drm.c.limit.heldNow', 'An order stands, and the export rule is paused or forced: nothing keeps it now. End that, or lower the inverters by hand.'] } }[mode];
        const [k, d] = T[how + (now ? 'Now' : '')];
        return this.t(k, d);
    },

    // the stops that are set up and that no rule carries out; asked: those that stand now
    _drmGaps(carried, asked) {
        return ['stop', 'disconnect'].filter(m => ['none', 'held'].includes((carried || {})[m]))
            .map(m => ({ mode: m, now: !!(asked || {})[m], text: this._drmGap(m, carried[m], !!(asked || {})[m]) }));
    },

    _drmBlockedHtml(b, id = 'drmWhyNot') {
        if (!b) return '';
        const p = { inputs: (b.inputs || []).join(', ') };
        return `<p class="field-hint" id="${id}" tabindex="-1">${this._esc(b.why === 'standby' ? this.t('drm.b.standby', 'This gateway is the standby: end the stop on the active one.')
            : b.why === 'asked' ? this.t('drm.b.asked', 'It can be ended after this no longer asks for it: {inputs}.', p)
            : this.t('drm.b.notSeen', 'It cannot be ended yet: it is not seen that the contact is released ({inputs}). Bring its board back, or take the input out on the page DRM.', p))}</p>`;
    },
    _drmEndHtml(b, id = 'drmWhyNot', args = []) {
        return b?.why === 'standby' ? '' : `<button type="button" class="btn btn-danger btn-sm" data-live ${this._act('drmReset', args)}${b ? ` disabled aria-describedby="${id}"` : ''}>${this._esc(this.t('drm.reset', 'End the stop'))}</button>`;
    },

    // the page DRM says this very stop itself, with more: freshly read, and where a person sees it
    _drmSaysIt(s) {
        const d = this._drm, mine = this.currentPage === 'drm' && s && d?.stop && d.stop_id === s.id && !this._drmLost && this._mono() - this._drmAt < 6;
        const r = mine && document.querySelector('#drmNow .drm-halt')?.getBoundingClientRect(), box = document.getElementById('mainContent')?.getBoundingClientRect();
        if (!r || !box) return false;
        const mid = (r.top + r.bottom) / 2;
        return mid > box.top && mid < box.bottom;
    },

    // One notice for the whole interface, above every page while a stop stands: from the status each page asks for, which
    // does not need the live connection. What the gateway said last stays when it is silent, and says so.
    _drmNotice() {
        const box = document.getElementById('drmNotice'), line = document.getElementById('drmLine');
        if (!box || !line) return;
        const d = (this.status || {}).drm, s = d?.stop, lost = !!this._signLost, t = (k, df, p) => this._esc(this.t(k, df, p));
        const old = lost && d ? `<p class="field-hint">${t('drm.n.old', 'The gateway does not answer: this is what it said at {t}.', { t: this._alarmWhen((this._statusAt || 0) / 1000) })}</p>` : '';
        box.hidden = !s || !lost && this._drmSaysIt(s);
        this._morph(box, box.hidden ? '' : `<i aria-hidden="true" class="bi bi-stop-circle"></i><div class="drm-notice-text"><b>${this._esc(this._drmHalt(s.kind === 'disconnect'))}</b>
            <p>${t('drm.n.by', 'Asked by: {by}, since {t}.', { by: this._drmBy(s.by), t: this._alarmWhen(s.since) })}</p>${this._drmGaps(d.carried, { stop: d.modes.includes('stop'), disconnect: s.kind === 'disconnect' }).map(g => `<p class="drm-strong">${this._esc(g.text)}</p>`).join('')}${old}${this._drmBlockedHtml(s.blocked, 'drmNoticeWhyNot')}</div>
            <div class="drm-notice-do"><a class="btn btn-ghost btn-sm" href="#/drm">${t('drm.n.open', 'Open DRM')}</a>${this._drmEndHtml(s.blocked, 'drmNoticeWhyNot')}</div>`);
        // said aloud once for each stop, not at each answer
        const said = s ? s.kind + s.by.join() : '';
        if (said !== (this._drmSaid || '')) {
            this._drmSaid = said;
            const live = document.getElementById('drmAlert');
            if (live) live.textContent = s ? `${this._drmHalt(s.kind === 'disconnect')}. ${this.t('drm.n.by', 'Asked by: {by}, since {t}.', { by: this._drmBy(s.by), t: this._alarmWhen(s.since) })}` : '';
            if (this.currentPage === 'dashboard' && this._fleetVisible?.()) this.renderFleet();
        }
        line.hidden = !d || !!s || !d.order_active || !['dashboard', 'status'].includes(this.currentPage);
        this._morph(line, line.hidden ? '' : `<i aria-hidden="true" class="bi bi-toggles"></i><div>${t('drm.n.limit', "Grid operator's order for the export: {order} of the connection limit, {w}.", { order: this._drmOrder(d), w: this._drmKw(d.export_limit_w) + (d.order_known ? '' : ` ${this.t('drm.orLess', 'or less')}`) })}${
            (d.carried || {}).limit === 'armed' ? '' : ` <b>${this._esc(this._drmLimitSays(d.carried?.limit, true))}</b>`}${old}</div><a class="ub-inline" href="#/drm">${t('drm.n.open', 'Open DRM')}</a>`);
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
        const one = found[0];
        if (!await this.confirmAction({ title: this.t('drm.makeRule', 'Create the export rule, in shadow'), confirmLabel: this.t('drm.create', 'Create'),
            message: this.t('drm.makeRuleMsg', 'For {name}. In shadow it only shows what it would do; you arm it on its page after you watched it.', { name: one.name }) })) return;
        try {
            await this._ruleOp('/api/rules', { id: 'export-limit', label: this.t('drm.ruleName', "Export limit, with the grid operator's order"), layer: 'safety', mode: 'shadow', target: one.target, kind: 'trim',
                signal: 'drm.room_pct', signal_unit: '%', below: 0, above: 7, step: 10, gain: 0.6, min: 0, max: 100,
                params: { revert_s: 0 }, safe_params: { value: 100, revert_s: 0 }, timing: { every_s: 5, debounce: 2, min_interval_s: 15, reassert_s: 120 }, stale_after_s: 30, on_stale: 'hold', on_disable: 'safe' }, 'POST');
            location.hash = '#/rules/export-limit';
        } catch (e) { this.showToast('error', 'DRM', e.message); }
    },
});
