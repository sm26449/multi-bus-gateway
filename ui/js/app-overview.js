/* Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
 * Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>
 * SPDX-License-Identifier: AGPL-3.0-or-later
 */
// energy overview — augments JanitzaMonitor.prototype (ADR-0067)
//
// The first thing the dashboard says: solar, grid, battery and consumption now, two bars
// on one scale (where the power comes from, where it goes) and the energy of today. The
// numbers and their balance are the gateway's (/api/overview); nothing is worked out here.
Object.assign(JanitzaMonitor.prototype, {

    _OV_ROLES: ['solar', 'grid', 'battery', 'load'],
    _OV_ICON: { solar: 'bi-sun', grid: 'bi-lightning-charge', battery: 'bi-battery-half', load: 'bi-house' },
    _OV_ENERGY: { solar: ['energy'], grid: ['energy_in', 'energy_out'], battery: ['energy_in', 'energy_out'], load: ['energy'] },
    _OV_SIGNS: { solar: ['generation', 'consumption'], grid: ['import', 'export'],
                 battery: ['charging', 'discharging'], load: ['consumption', 'generation'] },

    _ovName(role) {
        return { solar: this.t('eo.solar', 'Solar'), grid: this.t('eo.grid', 'Grid'),
                 battery: this.t('eo.battery', 'Battery'), load: this.t('eo.load', 'Consumption') }[role];
    },

    initOverview() {
        const box = document.getElementById('energyOverview');
        if (!box || this._ovTimer) return;
        box.addEventListener('click', e => { if (e.target.closest('[data-ov-setup]')) this.openOverviewSetup(); });
        this.refreshOverview();
        this._ovTimer = setInterval(() => { if (document.visibilityState === 'visible') this.refreshOverview(); }, 5000);
    },

    // the dashboard is opened again: what was read a moment ago stands there at once, and is asked anew
    // (it waited for the next 5 s step, and the page jumped when it came: UI-OV-1)
    enterOverview() {
        if (Date.now() - (this._ovAt || 0) < 30000) this.renderOverview();
        this.refreshOverview();
    },

    // the overview's face: the list of devices, or the only device there is
    _ovVisible() {
        return this.currentPage === 'dashboard' && ((this._dashMode || 'fleet') === 'fleet' || !this._fleetCapable());
    },

    async refreshOverview() {
        if (!this._ovVisible()) { this.renderOverview(); return; }
        if (this._ovBusy) return;
        this._ovBusy = true;
        try {
            const d = await this._getJson('/api/overview', 8000);
            // two readings of one moment can disagree for a cycle (a load that just started): said as a
            // fault only when it lasts. Until then the last picture that agreed stays whole, with its
            // time: part of it beside newer figures would be a balance that never was (UI-04)
            const off = d.roles.load && d.roles.load.state === 'disagree';
            this._ovOff = off ? (this._ovOff || 0) + 1 : 0;
            this._ovKept = off && this._ovOff < 3 && !!this._ov;
            if (!this._ovKept) { this._ov = d; this._ovAt = Date.now(); }
            this._ovLost = false;
        } catch (e) { this._ovLost = true; } finally { this._ovBusy = false; }
        this.renderOverview();
        if (this._ov && this._ov.configured && !(Date.now() - (this._ovTodayAt || 0) < 60000)) {
            const asked = this._ovTodayAt = Date.now();
            let got = null;
            try { got = await this._getJson('/api/overview/today', 25000); } catch (e) { /* no line */ }
            if (this._ovTodayAt !== asked) return;       // saved meanwhile: asked again
            this._ovToday = got;
            this.renderOverview();
        }
    },

    _ovPower(w) {
        // kW from the first kilowatt on: the four are read against each other
        const a = Math.abs(w);
        if (a >= 999500) return { v: this._fmtNum(w / 1e6, 2), u: 'MW' };
        if (a >= 1000) return { v: this._fmtNum(w / 1000, a < 99500 ? 1 : 0), u: 'kW' };
        return { v: this._fmtNum(w, 0), u: 'W' };
    },

    // what the power does, in a word
    _ovWord(role, r) {
        const idle = Math.abs(r.w) < 10;
        if (r.state === 'asleep') return this.t('eo.asleep', 'asleep, the sun is down');
        if (r.state === 'partial') return this.t('eo.partial', 'part of it: some units have no recent value');
        if (role === 'grid') return idle ? this.t('eo.balanced', 'balanced')
            : r.w > 0 ? this.t('eo.importing', 'importing') : this.t('eo.exporting', 'exporting');
        if (role === 'battery') return idle ? this.t('eo.idle', 'idle')
            : r.w > 0 ? this.t('eo.charging', 'charging') : this.t('eo.discharging', 'discharging');
        if (role === 'load') return r.calculated ? this.t('eo.calculated', 'calculated') : '';
        return '';
    },

    _ovWhy(r) {
        return { stale: this.t('eo.stale', 'no recent value'), missing: this.t('eo.missing', 'its source no longer exists'),
                 off: this.t('eo.off', 'its device is disabled'), unit: this.t('eo.unit', 'its unit is not a power'),
                 disagree: this.t('eo.disagree', 'the readings do not agree: check the signs'),
                 unknown: this.t('eo.needsAll', 'needs a recent value from the others') }[r.state] || '';
    },

    _ovEnergy(role) {
        const d = this._ovToday && this._ovToday.roles && this._ovToday.roles[role];
        if (!d) return '';
        const one = (cell, word) => {
            if (!cell || cell.kwh == null) return '';
            const at = s => new Date(s * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', hour12: false });
            const since = cell.since ? this.t('eo.since', 'since {time}', { time: at(cell.since) }) : '';
            const until = cell.until ? this.t('eo.until', 'until {time}', { time: at(cell.until) }) : '';
            const note = [cell.partial ? this.t('eo.partialShort', 'partial') : '', since, until].filter(Boolean).join(', ');
            return `<span class="eo-kwh">${word ? this._esc(word) + ' ' : ''}<b>${this._fmtNum(cell.kwh, cell.kwh < 100 ? 1 : 0)}</b> kWh${note ? ` <i>(${this._esc(note)})</i>` : ''}</span>`;
        };
        const parts = role === 'grid' ? [one(d.energy_in, this.t('eo.in', 'imported')), one(d.energy_out, this.t('eo.out', 'exported'))]
            : role === 'battery' ? [one(d.energy_in, this.t('eo.charged', 'charged')), one(d.energy_out, this.t('eo.discharged', 'discharged'))]
            : [one(d.energy, '')];
        const said = parts.filter(Boolean);
        return said.length ? `<div class="eo-today"><span class="eo-day">${this._esc(this.t('eo.today', 'Today'))}</span> ${said.join(' ')}</div>` : '';
    },

    _ovTile(role, r) {
        const known = r.w != null;
        const p = known ? this._ovPower(role === 'grid' || role === 'battery' ? Math.abs(r.w) : r.w) : null;
        const word = known ? this._ovWord(role, r) : this._ovWhy(r);
        const soc = r.soc != null ? `<span class="eo-soc">${this._fmtNum(r.soc, 0)} %</span>` : '';
        return `<div class="eo-tile eo-${role}" title="${this._esc((r.names || []).join(', '))}">
            <div class="eo-name"><i aria-hidden="true" class="bi ${this._OV_ICON[role]}"></i> ${this._esc(this._ovName(role))}${soc}</div>
            <div class="eo-power">${known ? `${p.v}<span class="eo-unit">${this._esc(p.u)}</span>` : '--'}</div>
            <div class="eo-word${known && r.state !== 'partial' ? '' : ' eo-warn'}">${this._esc(word)}</div>
            ${this._ovEnergy(role)}
        </div>`;
    },

    _ovBar(label, parts, scale) {
        const segs = parts.filter(([, w]) => w > 0 && w / scale >= 0.004).map(([role, w]) => {
            const p = this._ovPower(w), name = role === 'difference' ? this.t('eo.difference', 'difference') : this._ovName(role);
            const text = `${name} ${p.v} ${p.u}`;
            return `<div class="eo-seg eo-${role}" style="width:${(w / scale * 100).toFixed(2)}%" title="${this._esc(text)}"><span>${this._esc(text)}</span></div>`;
        });
        return `<div class="eo-row"><span class="eo-side">${this._esc(label)}</span><div class="eo-bar">${segs.join('')}</div></div>`;
    },

    _ovBars(b) {
        const from = ['solar', 'battery', 'grid'].map(r => [r, b.from[r]]);
        const to = ['load', 'battery', 'grid'].map(r => [r, b.to[r]]);
        (b.difference > 0 ? to : from).push(['difference', Math.abs(b.difference)]);
        const sum = x => x.reduce((n, [, w]) => n + w, 0);
        const scale = Math.max(sum(from), sum(to));
        if (scale < 10) return '';
        return `<div class="eo-bars">${this._ovBar(this.t('eo.from', 'Comes from'), from, scale)}${this._ovBar(this.t('eo.to', 'Goes to'), to, scale)}</div>`;
    },

    renderOverview() {
        const box = document.getElementById('energyOverview');
        if (!box) return;
        const d = this._ov, admin = this._isAdminView();
        // "Not now" is not "never": the way back stands beside the search
        const back = document.getElementById('overviewBack');
        if (back) back.hidden = !(admin && d && !d.configured && this._ovHidden());
        if (!this._ovVisible() || !d || (!d.configured && (!admin || this._ovHidden() || (Array.isArray(this._devices) && !this._devices.length)))) { box.hidden = true; return; }
        box.hidden = false;
        const late = this._ovLost && Date.now() - (this._ovAt || 0) > 15000;
        box.classList.toggle('eo-late', late);
        if (!d.configured) {
            this._morph(box, `<div class="eo-offer"><span>${this._esc(this.t('eo.offer', 'Show solar, grid, battery and consumption here, with the energy of today.'))}</span>
                <button type="button" class="btn btn-primary btn-sm" data-ov-setup>${this._esc(this.t('eo.setup', 'Set up'))}</button>
                <button type="button" class="btn btn-ghost btn-sm" data-action="overviewNotNow">${this._esc(this.t('eo.notNow', 'Not now'))}</button></div>`);
            return;
        }
        const tiles = this._OV_ROLES.filter(r => d.roles[r]).map(r => this._ovTile(r, d.roles[r])).join('');
        const unsaid = admin && (d.unsaid || []).length
            ? `<div class="eo-note">${this._esc(this.t('eo.unsaid', 'To see where the power goes, say what answers for: {roles}.', { roles: d.unsaid.map(r => this._ovName(r)).join(', ') }))}</div>` : '';
        this._morph(box, `<div class="eo-tiles">${tiles}</div>${d.balance ? this._ovBars(d.balance) : ''}${unsaid}
            ${this._ovKept && !late ? `<div class="eo-note" role="status">${this._esc(this.t('eo.kept', 'Values of {time}: the newest readings do not agree yet, they are read again.', { time: new Date(this._ovAt).toLocaleTimeString(this._loc()) }))}</div>` : ''}
            ${late ? `<div class="eo-note eo-warn">${this._esc(this.t('eo.late', 'The gateway does not answer: these are the last values.'))}</div>` : ''}
            ${admin ? `<button type="button" class="btn btn-ghost btn-sm eo-edit" data-key="setup" data-ov-setup ${this._ib(this.t('eo.edit', 'Set up the energy overview'))}><i aria-hidden="true" class="bi bi-sliders"></i></button>` : ''}`);
    },

    _ovHidden() { try { return localStorage.getItem('mbg-overview-later') === '1'; } catch (e) { return false; } },
    overviewShow() { try { localStorage.removeItem('mbg-overview-later'); } catch (e) { /* asked anyway */ } this.renderOverview(); this.openOverviewSetup(); },
    overviewNotNow() { try { localStorage.setItem('mbg-overview-later', '1'); } catch (e) { /* asks again */ } this.renderOverview(); },

    // ── setup ────────────────────────────────────────────────────────────────
    async openOverviewSetup() {
        let r, d;
        try {
            r = await this._fetchT('/api/overview/config', {}, 15000);
            d = await r.json();
            if (!r.ok) throw new Error(this._cfgWhy(r, d));
        } catch (e) { this.showToast('error', this.t('eo.edit', 'Set up the energy overview'), this._loadWhy(e)); return; }
        const fresh = !Object.keys(d.config).length;
        const c = JSON.parse(JSON.stringify(fresh ? d.proposal : d.config));
        if (c.solar && !Array.isArray(c.solar)) c.solar = [c.solar];
        this._ovs = { sources: d.sources, cfg: c, etag: r.headers.get('ETag'), fresh };
        document.getElementById('overviewRemove').hidden = fresh;
        this._ovSay('');
        this._ovsPaint();
        const body = document.getElementById('overviewBody');
        if (!body._wired) {
            body._wired = true;
            body.addEventListener('change', e => this._ovsChange(e.target));
            body.addEventListener('click', e => {
                const b = e.target.closest('[data-ovs]');
                if (!b) return;
                const list = this._ovs.cfg.solar;
                if (b.dataset.ovs === 'add') list.push({});
                else list.splice(Number(b.dataset.ovs), 1);
                this._ovsPaint();
                document.getElementById(`ovs-solar-${list.length - 1}-src`)?.focus();
            });
        }
        const was = JSON.stringify(this._ovsBody());
        document.getElementById('overviewModal')._dirty = () => JSON.stringify(this._ovsBody()) !== was;
        this.openModal('overviewModal');
    },

    closeOverviewSetup() { this.closeModal('overviewModal'); },

    _ovSay(text, kind = '') {
        const f = document.getElementById('overviewFeedback');
        f.textContent = text;
        f.className = 'eo-say' + (kind ? ' ' + kind : '');
    },

    _ovsKey(s) { return s.device ? 'd:' + s.device : s.endpoint ? `e:${s.endpoint}/${s.group || ''}` : ''; },
    _ovsFind(row) {
        const key = this._ovsKey(row || {});
        return this._ovs.sources.find(s => this._ovsKey(s) === key)
            || (row && row.endpoint && !row.group ? this._ovs.sources.find(s => s.endpoint === row.endpoint) : null);
    },

    _ovsRow(role, i, row) {
        const id = `ovs-${role}-${i}`, src = this._ovsFind(row);
        const word = w => ({ generation: this.t('eo.s.generation', 'generating'), consumption: this.t('eo.s.consumption', 'consuming'),
            import: this.t('eo.importing', 'importing'), export: this.t('eo.exporting', 'exporting'),
            charging: this.t('eo.charging', 'charging'), discharging: this.t('eo.discharging', 'discharging') }[w]);
        const opt = (v, text, on) => `<option value="${this._esc(v)}"${on ? ' selected' : ''}>${this._esc(text)}</option>`;
        const pick = (key, label, rows, none) => `<label class="ovs-field"><span>${this._esc(label)}</span>
            <select class="input input-sm" id="${id}-${key}" data-k="${key}" data-role="${role}" data-i="${i}">${opt('', none, !row[key])}${
            rows.map(f => opt(f.name, f.unit ? `${f.label} (${f.unit})` : f.label, f.name === row[key])).join('')}${
            row[key] && !rows.some(f => f.name === row[key]) ? opt(row[key], `${row[key]} ?`, true) : ''}</select></label>`;
        let more = '';
        if (src || row.device || row.endpoint) {
            const f = (src && src.fields) || { power: [], energy: [], percent: [] };
            const p = f.power.find(x => x.name === row.power), signs = this._OV_SIGNS[role];
            const none = this.t('eo.none', 'none'), sign = row.positive_is || signs[0];
            let now = '';
            if (p) {
                if (p.value == null) now = this.t('eo.nowNothing', 'no recent value to check the sign with');
                else {
                    const x = this._ovPower(Math.abs(p.value * ({ kw: 1000, mw: 1e6 }[p.unit.toLowerCase()] || 1)));
                    now = this.t('eo.nowReads', 'Now: {value}, {word}', { value: `${x.v} ${x.u}`, word: word(p.value >= 0 ? sign : signs.find(s => s !== sign)) });
                }
            }
            const names = { energy: this.t('eo.f.energy', 'Energy counter'),
                energy_in: role === 'grid' ? this.t('eo.f.gridIn', 'Imported energy') : this.t('eo.f.batIn', 'Charged energy'),
                energy_out: role === 'grid' ? this.t('eo.f.gridOut', 'Exported energy') : this.t('eo.f.batOut', 'Discharged energy') };
            more = `<div class="ovs-fields">${pick('power', this.t('eo.f.power', 'Power'), f.power, this.t('eo.choose', 'choose'))}
                <label class="ovs-field"><span>${this._esc(this.t('eo.f.sign', 'A positive value means'))}</span>
                <select class="input input-sm" id="${id}-sign" data-k="positive_is" data-role="${role}" data-i="${i}">${signs.map(s => opt(s, word(s), s === sign)).join('')}</select></label>
                ${this._OV_ENERGY[role].map(k => pick(k, names[k], f.energy, none)).join('')}
                ${role === 'battery' && !row.endpoint ? pick('soc', this.t('eo.f.soc', 'State of charge'), f.percent, none) : ''}</div>
                ${now ? `<div class="ovs-now">${this._esc(now)}</div>` : ''}`;
        }
        const c = this._ovs.cfg, absent = (c.absent || []).includes(role);
        const first = role === 'load' ? this.t('eo.calcIt', 'calculated from the others') : this.t('eo.notSet', 'not set');
        const cur = src ? this._ovsKey(src) : this._ovsKey(row);
        const label = role === 'solar' && i > 0 ? this.t('eo.another', 'Solar, another source') : this._ovName(role);
        return `<div class="ovs-role"><div class="ovs-head"><label for="${id}-src"><i aria-hidden="true" class="bi ${this._OV_ICON[role]}"></i> ${this._esc(label)}</label>
            <select class="input input-sm" id="${id}-src" data-k="src" data-role="${role}" data-i="${i}">${opt('', first, !cur && !absent)}${
            role === 'solar' && i === 0 || role === 'battery' ? opt('-', this.t('eo.absent', 'there is none here'), absent) : ''}${
            this._ovs.sources.map(s => opt(this._ovsKey(s), s.name, this._ovsKey(s) === cur)).join('')}${
            cur && !src ? opt(cur, `${cur.slice(2)} ?`, true) : ''}</select>
            ${role === 'solar' && i > 0 ? `<button type="button" class="btn btn-ghost btn-sm" data-ovs="${i}" ${this._ib(this.t('common.remove', 'Remove'), label)}><i aria-hidden="true" class="bi bi-x-lg"></i></button>` : ''}</div>${more}</div>`;
    },

    _ovsPaint() {
        const c = this._ovs.cfg, focus = document.activeElement && document.activeElement.id;
        const solar = c.solar && c.solar.length ? c.solar : (c.solar = [{}]);
        document.getElementById('overviewBody').innerHTML =
            (this._ovs.fresh && Object.keys(c).some(k => k !== 'solar' || this._ovsKey(solar[0]))
                ? `<p class="field-hint">${this._esc(this.t('eo.guess', 'This is a first guess. Check each source and the reading under it, then save.'))}</p>` : '')
            + solar.map((s, i) => this._ovsRow('solar', i, s)).join('')
            + (this._ovsKey(solar[solar.length - 1]) && solar.length < 8 ? `<button type="button" class="btn btn-ghost btn-sm" data-ovs="add"><i aria-hidden="true" class="bi bi-plus-lg"></i> ${this._esc(this.t('eo.addSolar', 'Add another solar source'))}</button>` : '')
            + ['grid', 'battery', 'load'].map(r => this._ovsRow(r, 0, c[r] || {})).join('')
            + `<p class="field-hint">${this._esc(this.t('eo.calcHint', 'A calculated consumption also holds the losses of the inverters. The energy of today is read from InfluxDB.'))}</p>`;
        if (focus) document.getElementById(focus)?.focus();
    },

    _ovsChange(el) {
        const { role, k } = el.dataset, i = Number(el.dataset.i), c = this._ovs.cfg;
        if (!role) return;
        const put = row => { if (role === 'solar') c.solar[i] = row; else if (Object.keys(row).length) c[role] = row; else delete c[role]; };
        const row = (role === 'solar' ? c.solar[i] : c[role]) || {};
        if (k !== 'src') { if (el.value) row[k] = el.value; else delete row[k]; put(row); this._ovsPaint(); return; }
        c.absent = (c.absent || []).filter(a => a !== role);
        if (el.value === '-') { c.absent.push(role); if (role === 'solar') c.solar = [{}]; else put({}); this._ovsPaint(); return; }
        const s = this._ovs.sources.find(x => this._ovsKey(x) === el.value);
        const next = {};
        if (s) {
            ['device', 'endpoint', 'group'].forEach(x => { if (s[x]) next[x] = s[x]; });
            // the same names on the new source stay chosen
            ['power', 'soc', ...this._OV_ENERGY[role]].forEach(x => {
                const rows = s.fields[x === 'power' ? 'power' : x === 'soc' ? 'percent' : 'energy'];
                if (row[x] && rows.some(f => f.name === row[x])) next[x] = row[x];
            });
            next.positive_is = this._OV_SIGNS[role][0];
        }
        put(next);
        this._ovsPaint();
    },

    // what Save sends for what is on the form
    _ovsBody() {
        const c = this._ovs.cfg, body = {};
        const solar = (c.solar || []).filter(s => this._ovsKey(s));
        if (solar.length) body.solar = solar;
        ['grid', 'battery', 'load'].forEach(r => { if (c[r] && this._ovsKey(c[r])) body[r] = c[r]; });
        if ((c.absent || []).length) body.absent = c.absent;
        return body;
    },

    async saveOverviewSetup(remove) {
        const body = remove === true ? {} : this._ovsBody();
        const btns = ['overviewSave', 'overviewRemove'].map(id => document.getElementById(id));
        btns.forEach(b => { b.disabled = true; });
        try {
            const r = await fetch('/api/overview/config', { method: 'PUT',
                headers: { 'Content-Type': 'application/json', 'If-Match': this._ovs.etag || '*' }, body: JSON.stringify(body) });
            const d = await r.json().catch(() => ({}));
            if (r.status === 412) throw new Error(this.t('eo.changed', 'Someone else changed it meanwhile. Close this and open it again.'));
            if (!r.ok) throw new Error(this._cfgWhy(r, d));
            this.closeOverviewSetup();
            this._ovToday = null;
            this._ovTodayAt = 0;
            this._ovOff = 3;                          // what it showed was of the setup before: not kept
            this.showToast('success', this.t('eo.title', 'Energy overview'), this.t('common.saved', 'Saved'));
            await this.refreshOverview();
        } catch (e) { this._ovSay(this._loadWhy(e), 'error'); } finally { btns.forEach(b => { b.disabled = false; }); }
    },

    async removeOverviewSetup() {
        if (await this.confirmAction({ title: this.t('eo.title', 'Energy overview'), danger: true,
            message: this.t('eo.removeAsk', 'Remove the energy overview from the dashboard? No device and no history is touched.'),
            confirmLabel: this.t('common.remove', 'Remove') })) await this.saveOverviewSetup(true);
    },
});
