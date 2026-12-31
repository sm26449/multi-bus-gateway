// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
/*
 * The point list (ADR-0074): every measurement of the installation, where it
 * comes from and under which name it goes out; as CSV, and as an acceptance
 * report (FAT/SAT) printed by the browser.
 */
Object.assign(JanitzaMonitor.prototype, {

    async renderPointsPage() {
        const wire = (id, ev, fn) => { const e = document.getElementById(id); if (e && !e._wired) { e._wired = true; e.addEventListener(ev, fn); } };
        wire('pointsDevice', 'change', () => this._paintPoints());
        wire('pointsQuality', 'change', () => this._paintPoints());
        wire('pointsSearch', 'input', () => this._paintPoints());
        await this.loadPoints();
    },

    async loadPoints() {
        const el = document.getElementById('pointsContent');
        if (!el) return;
        if (!this._points) el.innerHTML = `<p class="field-hint">${this._esc(this.t('common.loading', 'Loading…'))}</p>`;
        try { this._points = await this._getJson('/api/points', 60000); }
        catch (e) {
            if (this._points && el.querySelector('details[data-dev]')) this._markOld(el, e);
            else el.innerHTML = this._loadFailed(this.t('points.loadFailed', 'The point list could not be loaded'), e,
                `<button type="button" class="btn btn-ghost btn-sm" ${this._act('loadPoints', [])}>${this._esc(this.t('common.retry', 'Try again'))}</button>`);
            return false;
        }
        const sel = document.getElementById('pointsDevice'), was = sel.value;
        const devs = new Map(this._points.points.map(p => [p.device, p.device_name]));
        sel.innerHTML = `<option value="">${this._esc(this.t('points.allDevices', 'All devices'))}</option>`
            + [...devs].map(([id, name]) => `<option value="${this._esc(id)}">${this._esc(name)}</option>`).join('');
        sel.value = devs.has(was) ? was : '';
        this._paintPoints();
        return true;
    },

    _pointsShown() {
        const dev = document.getElementById('pointsDevice').value, q = document.getElementById('pointsQuality').value;
        const fold = s => String(s ?? '').normalize('NFD').replace(/\p{M}/gu, '').toLowerCase();
        const words = fold(document.getElementById('pointsSearch').value).split(/\s+/).filter(Boolean);
        return this._points.points.filter(p => (!dev || p.device === dev) && (!q || p.quality === q || (q === 'verify' && p.verify))
            && words.every(w => fold(`${p.device_name} ${p.tag} ${p.label} ${p.address} ${p.mqtt_topic}`).includes(w)));
    },

    _pointsFilters() {
        return ['pointsDevice', 'pointsQuality', 'pointsSearch'].map(id => document.getElementById(id))
            .filter(e => e.value).map(e => e.selectedOptions ? e.selectedOptions[0].textContent.trim() : `"${e.value}"`).join(', ');
    },

    // how a point was read, in words; a held one with its device's state and its age
    _pointQuality(p) {
        const [cls, icon, txt] = { good: ['ok', 'check-lg', this.t('points.good', 'good')],
            verify: ['warn', 'question-diamond', this.t('points.verify', 'Read · check type and scale')],
            held: ['warn', window.DeviceState.icon(p.device_state), this._pointHeld(p)], old: ['warn', 'clock-history', this.t('points.old', 'old')],
            missing: ['error', 'x-lg', this.t('points.missing', 'no value')], off: ['info', 'dash', this.t('points.off', 'switched off')] }[p.quality]
            || ['info', 'question-lg', String(p.quality ?? '—')];       // a word of a newer gateway: as it came
        const doubt = p.verify && p.quality !== 'verify' ? `<div>${this._esc(this.t('points.verify', 'Read · check type and scale'))}</div>` : '';
        return `<span class="st-badge st-${cls}"><i aria-hidden="true" class="bi bi-${icon.replace(/^bi-/, '')}"></i> ${this._esc(txt)}</span>${doubt}`;
    },

    // "Reconnecting · last read 21 s ago", counted at the moment the list was taken
    _pointHeld(p) {
        return this.t('points.held', '{state} · last read {ago}', {
            state: window.DeviceState.word(p.device_state, (k, d) => this.t(k, d)),
            ago: this._ago(Math.max(0, this._points.ts - p.read_at)) });
    },

    _pointValue(p) {
        if (p.value == null) return '—';
        const v = typeof p.value === 'number' ? p.value.toLocaleString(this._loc(), { maximumFractionDigits: 3 }) : p.value;
        const said = this._esc(`${v}${p.unit ? ' ' + p.unit : ''}`);
        return ['old', 'held'].includes(p.quality) ? `<span class="held-value">${said}</span>` : said;
    },

    _pointFrom(p) {
        return p.source === 'calculated' ? this._esc(this.t('points.calculated', 'calculated')) : this._esc(`${p.source} ${p.address}`);
    },

    _pointWhen(ts) {
        return ts ? new Date(ts * 1000).toLocaleString(this._loc(), { dateStyle: 'short', timeStyle: 'medium' }) : '—';
    },

    _paintPoints() {
        const el = document.getElementById('pointsContent');
        if (!el || !this._points) return;
        const t = (k, d, p) => this._esc(this.t(k, d, p)), list = this._pointsShown();
        const csv = document.getElementById('pointsCsv'), dev = document.getElementById('pointsDevice').value;
        if (csv) csv.href = '/api/points.csv' + (dev ? '?device=' + encodeURIComponent(dev) : '');
        const lost = this._points.failed || [];
        el.innerHTML = `${lost.length ? `<div class="settings-card" role="alert" style="padding:10px 14px;border-left:3px solid var(--danger);">${t('points.failed', 'Could not be listed: {list}', { list: lost.join(', ') })}</div>` : ''}
            <div class="points-head"><p class="field-hint" role="status">${t('points.count', '{n} of {all} points', { n: list.length, all: this._points.points.length })} · ${this._esc(this._pointWhen(this._points.ts))}</p>
                ${new Set(list.map(p => p.device)).size > 1 ? `<button type="button" class="btn btn-ghost btn-sm" id="pointsAll" ${this._act('pointsToggleAll', [])}></button>` : ''}</div>
            ${!list.length ? this._emptyState({ icon: 'bi-list-columns', title: this.t('points.none', 'No points'),
                body: this.t('points.noneBody', 'No device reads anything that matches.') })
              : this._pointGroups(list)}`;
        el.querySelectorAll('details[data-dev]').forEach(d => {
            this._fillPoints(d, list);
            d.addEventListener('toggle', () => {
                this._pointsOpen.set(d.dataset.dev, d.open);
                this._fillPoints(d, list);
                this._pointsAllWord();
            });
        });
        this._pointsAllWord();
    },

    // one fold per device, its rows drawn when it is opened: a plant has thousands of points
    // and a page of 260 screens says nothing (LOOK-3)
    _pointGroups(list) {
        const t = (k, d, p) => this._esc(this.t(k, d, p)), by = new Map();
        list.forEach(p => { if (!by.has(p.device)) by.set(p.device, []); by.get(p.device).push(p); });
        // what was asked for is shown: a search, a quality or one device opens what it finds
        const asked = ['pointsDevice', 'pointsQuality', 'pointsSearch'].map(id => document.getElementById(id).value.trim()).join('|');
        if (asked !== this._pointsAsked) { this._pointsAsked = asked; this._pointsOpen = new Map(); }
        this._pointsOpen = this._pointsOpen || new Map();
        const open = dev => this._pointsOpen.get(dev) ?? (by.size === 1 || (asked !== '||' && list.length <= 200));
        return `${[...by].map(([dev, ps]) => {
                // asleep with the sun, whole or by one of its sources: what it does not give now is no doubt
                const sleeps = (this._points.asleep || []).includes(dev);
                const doubt = ps.filter(p => p.verify || !['good', 'off', ...(sleeps ? ['old', 'missing'] : [])].includes(p.quality)).length;
                return `<details class="dev-section points-dev" data-dev="${this._esc(dev)}"${open(dev) ? ' open' : ''}>
                    <summary><i aria-hidden="true" class="bi bi-chevron-right"></i> <span class="points-name">${this._esc(ps[0].device_name)}</span>
                        <span class="dev-sec-count">${t('points.nPoints', '{n} points', { n: ps.length })}</span>
                        ${doubt ? `<span class="st-badge st-warn">${t('points.nAttention', '{n} to check', { n: doubt })}</span>` : ''}
                        ${sleeps ? `<span class="st-badge st-info"><i aria-hidden="true" class="bi ${window.DeviceState.icon('asleep')}"></i> ${this._esc(window.DeviceState.word('asleep', (k, d) => this.t(k, d)))}</span>` : ''}</summary>
                    <div class="points-rows"></div></details>`;
            }).join('')}`;
    },

    _fillPoints(d, list) {
        const box = d.querySelector('.points-rows');
        if (d.open && !box.firstChild) box.innerHTML = this._pointsTable(list.filter(p => p.device === d.dataset.dev));
        else if (!d.open) box.replaceChildren();
    },

    _pointsAllWord() {
        const b = document.getElementById('pointsAll');
        if (!b) return;
        const all = [...document.querySelectorAll('#pointsContent details[data-dev]')].every(d => d.open);
        b.dataset.all = all ? '1' : '';
        b.textContent = all ? this.t('points.closeAll', 'Close all') : this.t('points.openAll', 'Open all');
    },

    pointsToggleAll() {
        const open = !document.getElementById('pointsAll').dataset.all;
        document.querySelectorAll('#pointsContent details[data-dev]').forEach(d => { d.open = open; });
    },

    _pointsTable(list) {
        const t = (k, d, p) => this._esc(this.t(k, d, p));
        return `<div class="st-scroll"><table class="st-table points-table"><thead><tr>
                <th scope="col">${t('points.tag', 'Tag')}</th><th scope="col">${t('points.what', 'Measurement')}</th><th scope="col">${t('points.from', 'Read from')}</th>
                <th scope="col">${t('points.access', 'Access')}</th><th scope="col">${t('points.out', 'Goes out as')}</th><th scope="col">${t('points.value', 'Value')}</th>
                <th scope="col">${t('points.quality', 'Quality')}</th></tr></thead><tbody>${list.map(p => `<tr>
                <td class="mono">${this._esc(p.tag)}</td><td>${this._esc(this._labelWord(p.label, p.name))}</td>
                <td class="mono">${this._pointFrom(p)}<div class="field-hint">${this._esc([p.type, this._conversion(p)].filter(Boolean).join(' · '))}</div></td>
                <td>${p.access !== 'R' ? (p.access === 'RW' ? t('points.rw', 'read, write') : t('points.cmd', 'read; written by a command')) + (p.min != null || p.max != null ? `<div class="field-hint">${this._esc(`${p.min ?? '…'} – ${p.max ?? '…'}`)}</div>` : '') : t('points.r', 'read')}</td>
                <td class="mono points-out">${[p.mqtt_topic && `MQTT ${p.mqtt_topic}`, p.influx_measurement && `InfluxDB ${p.influx_measurement}`, p.opcua_node && `OPC UA ${p.opcua_node}`]
                    .filter(Boolean).map(x => `<div>${this._esc(x)}</div>`).join('') || '—'}</td>
                <td class="num">${this._pointValue(p)}</td><td>${this._pointQuality(p)}<div class="field-hint">${this._esc(this._pointWhen(p.read_at))}</div></td>
                </tr>`).join('')}</tbody></table></div>`;
    },

    // ── the acceptance report: what was read at one moment, to be signed ──
    async pointsReport() {
        if (!this._points) return;
        const meta = await this.askValues({
            title: this.t('points.report', 'Acceptance report'),
            message: this.t('points.reportBody', 'Takes the values the gateway holds now and opens the print window; save it as PDF there. It holds the points shown, with the filters of the page.'),
            fields: [{ name: 'site', kind: 'text', label: this.t('points.site', 'Site'), required: true, initial: this._stLoad('mbg_report_site', '') },
                { name: 'by', kind: 'text', label: this.t('points.by', 'Made by'), required: false, initial: '' }],
            confirmLabel: this.t('points.print', 'Print'),
        });
        if (!meta) return;
        try { localStorage.setItem('mbg_report_site', meta.site); } catch (e) { /* private window */ }
        if (!await this.loadPoints()) {
            this.showToast('error', this.t('points.report', 'Acceptance report'), this.t('points.notFresh', 'The values could not be read again: no report was made.'));
            return;
        }
        let host = document.getElementById('printReport');
        if (!host) { host = document.createElement('div'); host.id = 'printReport'; document.body.appendChild(host); }
        host.innerHTML = this._reportHtml(this._pointsShown(), meta);
        const title = document.title, done = () => { document.title = title; host.innerHTML = ''; window.removeEventListener('afterprint', done); };
        document.title = `${meta.site} ${new Date(this._points.ts * 1000).toISOString().slice(0, 10)}`;
        window.addEventListener('afterprint', done);
        window.print();
    },

    _reportHtml(list, meta) {
        const t = (k, d, p) => this._esc(this.t(k, d, p));
        const n = { ok: 0, check: 0, nok: 0, off: 0 };
        const verdict = p => ({ good: 'ok', verify: 'check', off: 'off' }[p.quality] || 'nok');
        // beside the box to tick: what to look at before it is ticked
        const note = p => [p.quality === 'held' && this._pointHeld(p), p.verify && this.t('points.verify', 'Read · check type and scale')]
            .filter(Boolean).map(x => `<br><small>${this._esc(x)}</small>`).join('');
        list.forEach(p => { n[verdict(p)]++; });
        const word = { ok: 'OK', check: this.t('points.toCheck', 'TO CHECK'), nok: 'NOK', off: this.t('points.off', 'switched off') };
        const byDev = new Map();
        list.forEach(p => { if (!byDev.has(p.device)) byDev.set(p.device, []); byDev.get(p.device).push(p); });
        const lost = this._points.failed || [], all = this._points.points.length;
        return `<h1>${t('points.report', 'Acceptance report')}</h1>
            <dl><div><dt>${t('points.site', 'Site')}</dt><dd>${this._esc(meta.site)}</dd></div>
                <div><dt>${t('points.readAt', 'Values as held at')}</dt><dd>${this._esc(new Date(this._points.ts * 1000).toLocaleString(this._loc(), { dateStyle: 'long', timeStyle: 'long' }))}</dd></div>
                <div><dt>${t('points.by', 'Made by')}</dt><dd>${this._esc(meta.by || '')}</dd></div>
                <div><dt>Multi-Bus Gateway</dt><dd>${this._esc(this._points.version || '')}</dd></div></dl>
            <p><b>${t('points.sum', '{all} points: {ok} OK, {check} to check, {nok} NOK, {off} on devices that are switched off', { all: list.length, ...n })}</b></p>
            ${list.length < all ? `<p><b>${t('points.partial', 'Not the whole installation: {n} of its {all} points, those chosen with the filters ({filters}).', { n: list.length, all, filters: this._pointsFilters() })}</b></p>` : ''}
            ${lost.length ? `<p><b>${t('points.failed', 'Could not be listed: {list}', { list: lost.join(', ') })}</b></p>` : ''}
            <p>${t('points.meaning', 'OK: the gateway holds a value read from the device within its own rhythm. It does not say that the value is right: compare it with the device and tick the last column.')} ${t('points.meaningCheck', 'TO CHECK: a value was read, but such a value is unlikely: verify its type, scale and byte order.')}</p>
            ${[...byDev].map(([id, ps]) => `<h2>${this._esc(ps[0].device_name)} <small>${this._esc(id)}</small></h2>
            <table><thead><tr><th>${t('points.what', 'Measurement')}</th><th>${t('points.from', 'Read from')}</th><th>${t('points.value', 'Value')}</th>
                <th>${t('points.at', 'Read at')}</th><th>${t('points.result', 'Result')}</th><th>${t('points.checked', 'Compared')}</th></tr></thead><tbody>${ps.map(p => `<tr>
                <td>${this._esc(this._labelWord(p.label, p.name))}<br><small>${this._esc(p.name)}</small></td><td>${this._pointFrom(p)}</td><td>${this._pointValue(p)}</td>
                <td>${this._esc(this._pointWhen(p.read_at))}</td><td class="r-${verdict(p)}">${this._esc(word[verdict(p)])}${note(p)}</td><td class="box">☐</td></tr>`).join('')}</tbody></table>`).join('')}
            <div class="signs"><div>${t('points.signMade', 'Handed over by (name, signature, date)')}</div><div>${t('points.signTaken', 'Received by (name, signature, date)')}</div></div>`;
    },
});
