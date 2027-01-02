/* Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
 * Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>
 * SPDX-License-Identifier: AGPL-3.0-or-later
 */
// history domain — augments JanitzaMonitor.prototype
Object.assign(JanitzaMonitor.prototype, {

    // ── History view (InfluxDB read-back) ─────────────────────────────────
    _histColors() {
        return ['#2f81f7', '#e0a000', '#3fb950', '#db61a2', '#f85149', '#1f9c9c', '#a371f7', '#d29922'];
    },

    // Cap the bucket resolution on long ranges so we never pull ~tens of
    // thousands of points/series (keeps the payload + canvas sane).
    _effMinutes(s) {
        const m = String(s).match(/^(\d+)([mh])$/);
        return m ? (m[2] === 'h' ? +m[1] * 60 : +m[1]) : 5;
    },

    _effectiveEvery(range, sel) {
        const toMin = (s) => this._effMinutes(s);
        const floors = { '-7d': 15, '-30d': 60, '-90d': 180, '-365d': 720, '-1095d': 1440 };   // minutes
        const eff = Math.max(toMin(sel), floors[range] || 0);
        return (eff >= 60 && eff % 60 === 0) ? `${eff / 60}h` : `${eff}m`;
    },

    _histCategory(reg) {
        if (reg.past) return 'past';
        if (reg.calculated) return 'calculated';
        const u = (reg.unit || '').toLowerCase();
        if (u === 'v') return 'voltage';
        if (u === 'a') return 'current';
        if (u === 'w' || u === 'kw') return 'power';
        if (u === 'wh' || u === 'kwh') return 'energy';
        if (u === 'hz') return 'frequency';
        if (u === 'var' || u === 'kvar') return 'reactive';
        if (u === 'va' || u === 'kva') return 'apparent';
        if (u === '°c' || u === 'c') return 'temperature';
        if (u === '%') return 'percentage';
        return 'other';
    },

    // ── Energy view (monthly totals + daily import/export, from InfluxDB) ──
    initEnergyPage() {
        const inp = document.getElementById('energyMonth');
        if (!inp) return;
        if (!inp._wired) {
            inp._wired = true;
            if (!inp.value) { const d = new Date(); inp.value = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`; }
            inp.addEventListener('change', () => this.loadEnergy());
            document.getElementById('energyRefresh')?.addEventListener('click', () => this.loadEnergy());
        }
        // the device first: with none primary, a question without one has no answer
        this._renderViewDeviceSelector('energyViewDevice', () => this.loadEnergy()).finally(() => this.loadEnergy());
    },

    async loadEnergy() {
        const inp = document.getElementById('energyMonth');
        const info = document.getElementById('energyInfo');
        const totals = document.getElementById('energyTotals');
        if (!inp) return;
        if (!inp.value) {
            // no month, no question: the figures on screen are of the month
            // and the device asked before, never of the ones named now
            this._energySeq = (this._energySeq || 0) + 1;
            this._energyOf = '';
            if (info) info.textContent = this.t('energy.pickMonth', 'Choose a month.');
            if (totals) totals.innerHTML = '';
            this._energyDraw(null);
            this._renderEnergyTable(null);
            return;
        }
        const [y, m] = inp.value.split('-').map(Number);
        const py = m === 1 ? y - 1 : y, pm = m === 1 ? 12 : m - 1;
        if (info) info.textContent = this.t('common.loading');
        const of = `${y}-${m}:${this._viewDeviceId()}`;
        if (of !== this._energyOf) {              // the figures of another month or device do not wait under this name (UI-10)
            if (totals) totals.innerHTML = '';
            this._energyDraw(null);
            this._renderEnergyTable(null);
        }
        this._energyOf = of;
        // the last question asked wins: a slow answer about another month or
        // device must not land under this one's name
        const seq = (this._energySeq = (this._energySeq || 0) + 1);
        try {
            const dq = this._viewDeviceQS('&');
            // the month before only gives the comparison: a slow or failed one does not hold this month back
            const before = fetch(`/api/energy/monthly?year=${py}&month=${pm}${dq}`).then(x => (x.ok ? x.json() : null)).catch(() => null);
            const r = await fetch(`/api/energy/monthly?year=${y}&month=${m}${dq}`);
            if (!r.ok) {
                const d = await r.json().catch(() => ({}));
                if (seq !== this._energySeq) return;
                const msg = r.status === 503
                    ? this.t('energy.notConfigured')
                    : `${this.t('history.queryFailed', 'Query failed')}: ${this._respError(r, d)}`;
                if (info) {
                    info.textContent = msg;
                    if (r.status === 503) info.insertAdjacentHTML('beforeend', this._dbSettingsBtn());
                }
                if (totals) totals.innerHTML = '';
                this._energyDraw(null);
                this._renderEnergyTable(null);
                return;
            }
            const d = await r.json();
            if (seq !== this._energySeq) return;
            this._energyTotals(d, {});
            if (info) info.textContent = new Date(y, m - 1, 1).toLocaleDateString(this._loc(), { month: 'long', year: 'numeric' });
            this._energyDraw(d);
            this._renderEnergyTable(d);
            const prev = Object.fromEntries(((await before)?.totals || []).map(t => [t.name, t.delta]));
            if (seq === this._energySeq && Object.keys(prev).length) this._energyTotals(d, prev);
        } catch (e) {
            if (seq !== this._energySeq) return;
            if (info) info.textContent = `${this.t('history.queryFailed', 'Query failed')}: ${this._loadWhy(e)}`;
            if (totals) totals.innerHTML = '';       // not another month's figures under this one
            this._energyDraw(null);
            this._renderEnergyTable(null);
        }
    },

    // the month's figure of each counter, and how it compares with `prev` ({name: figure} of the month before)
    _energyTotals(d, prev) {
        const totals = document.getElementById('energyTotals');
        if (totals) totals.innerHTML = (d.totals || []).map((t, i) => {
                const pv = prev[t.name];
                let trend = '<div style="font-size:12px;color:var(--text-secondary);margin-top:3px;">&nbsp;</div>';
                if (t.delta != null && pv != null) {
                    if (pv !== 0) {
                        const pct = (t.delta - pv) / Math.abs(pv) * 100;
                        const up = pct >= 0;   // no colour: more is good for production, not for consumption
                        trend = `<div style="font-size:12px;color:var(--text-primary);margin-top:3px;">${up ? '▲' : '▼'} ${Math.abs(pct).toLocaleString(this._loc(), { minimumFractionDigits: 1, maximumFractionDigits: 1 })}% <span style="color:var(--text-secondary);">${this._esc(this.t('energy.vsPrev'))}</span></div>`;
                    } else {
                        trend = `<div style="font-size:12px;color:var(--text-secondary);margin-top:3px;">${this._esc(this.t('energy.vsPrev'))}</div>`;
                    }
                }
                const why = this._energyWhy(t);
                return `<div class="settings-card">
                    <div style="color:var(--text-secondary);font-size:12px;"><span style="display:inline-block;width:8px;height:8px;border-radius:50%;background:${this._energyColor(i)};margin-right:5px;"></span>${this._esc(this._labelWord(t.label, t.name))}</div>
                    <div style="font-size:24px;font-weight:700;line-height:1.2;color:var(--text-primary);">${t.delta == null ? '—' : Number(t.delta).toLocaleString(this._loc())}</div>
                    <div style="color:var(--text-secondary);font-size:12px;">${this._esc(t.unit)}</div>${trend}
                    ${why ? `<div class="field-hint" style="margin-top:4px;"><i aria-hidden="true" class="bi bi-exclamation-triangle"></i> ${this._esc(why)}</div>` : ''}
                </div>`;
        }).join('');
    },

    // why a month's figure is not the whole month, in words (ADR-0070)
    _energyWhy(t) {
        const day = (iso) => new Date(iso).toLocaleDateString(this._loc(), { day: 'numeric', month: 'long' });
        const out = [];
        if (t.since) out.push(this.t('energy.since', 'recorded from {date}').replace('{date}', day(t.since)));
        if (t.until) out.push(this.t('energy.until', 'last reading on {date}').replace('{date}', day(t.until)));
        if ((t.resets || []).length) out.push(this.t('energy.reset', 'the counter started again on {date}: a little may be missing')
            .replace('{date}', [...new Set(t.resets.map(day))].slice(0, 3).join(', ') + (t.resets.length > 3 ? '…' : '')));
        if (t.unassigned) out.push(this.t('energy.unassigned', '{n} {unit} counted while nothing was recorded: in the total, in no day')
            .replace('{n}', Number(t.unassigned).toLocaleString(this._loc())).replace('{unit}', t.unit || ''));
        return out.join(' · ');
    },

    // the same days as numbers, for reading and for screen readers (CX-A11Y-02)
    _renderEnergyTable(d) {
        const box = document.getElementById('energyDays');
        if (!box) return;
        const daily = d?.daily || [];
        const by = daily.map(s => Object.fromEntries((s.days || []).map(x => [x.date, x])));
        const dates = [...new Set(by.flatMap(m => Object.keys(m)))].sort();
        box.hidden = !dates.length;
        const num = (x) => x == null || x.delta == null ? '—'
            : Number(x.delta).toLocaleString(this._loc()) + (x.partial ? ` <span title="${this._esc(this.t('energy.partOfDay', 'known only for part of the day'))}">*<span class="sr-only"> ${this._esc(this.t('energy.partOfDay', 'known only for part of the day'))}</span></span>` : '');
        const body = document.getElementById('energyDaysTable');
        if (!body) return;
        body.innerHTML = !dates.length ? '' : `<thead><tr><th scope="col">${this._esc(this.t('energy.day', 'Day'))}</th>${daily.map(s =>
            `<th scope="col" style="text-align:right;">${this._esc(this._labelWord(s.label, s.name))} (${this._esc(s.unit)})</th>`).join('')}</tr></thead><tbody>${dates.map(dt =>
            `<tr><th scope="row" style="font-weight:400;text-align:left;">${this._esc(new Date(dt + 'T12:00').toLocaleDateString(this._loc(), { day: 'numeric', month: 'short' }))}</th>${by.map(m =>
                `<td style="text-align:right;font-variant-numeric:tabular-nums;">${num(m[dt])}</td>`).join('')}</tr>`).join('')}</tbody>`;
    },

    // ── Energy field picker: which cumulative counters to total, per device,
    //    in what order, with editable display labels ──────────────────────────
    async openEnergyFields() {
        const list = document.getElementById('energyFieldsList');
        const fb = document.getElementById('energyFieldsFeedback');
        if (fb) { fb.textContent = ''; fb.className = 'save-feedback'; }
        // nothing of the device looked at before may be saved on this one: no
        // rows and no Save until this one's have come
        const qs = this._viewDeviceQS();
        const save = document.querySelector('#energyFieldsModal [data-action="saveEnergyFields"]');
        const seq = (this._efSeq = (this._efSeq || 0) + 1);
        this._efRows = null;
        this._efRev = null;
        if (save) save.disabled = true;
        list.innerHTML = `<span class="field-hint">${this.t('common.loading', 'Loading…')}</span>`;
        const modal = document.getElementById('energyFieldsModal');
        const now = () => { this._syncEnergyRows(); return JSON.stringify(this._efRows || []); };
        let was = null;
        modal._dirty = () => was !== null && now() !== was;
        if (!modal.classList.contains('active')) this.openModal('energyFieldsModal');
        try {
            const rsp = await this._fetchT('/api/energy/fields' + qs, {}, 15000);
            const r = await rsp.json().catch(() => ({}));
            if (seq !== this._efSeq) return;
            if (!rsp.ok) throw new Error(this._respError(rsp, r));
            // the selection's own revision, sent back on Save (ADR-0030)
            this._efRev = { qs, tag: rsp.headers.get('ETag') };
            const cands = r.candidates || [];
            if (!cands.length) {
                this._efRows = [];
                list.innerHTML = `<span class="field-hint">${this.t('energy.noFields', 'No cumulative energy counters (Wh / varh / VAh) in this device’s selected measurements. Add some in Measurements first.')}</span>`;
                return;
            }
            const byName = {}; cands.forEach(c => { byName[c.name] = c; });
            const sel = r.selected || [];
            const noneYet = sel.length === 0;                   // default: track all, source order
            const rows = [], seen = new Set();
            sel.forEach(f => { const c = byName[f.name]; if (c && !seen.has(f.name)) {   // saved first, saved order + labels
                rows.push({ ...c, label: f.label || c.label, checked: true }); seen.add(f.name); } });
            cands.forEach(c => { if (!seen.has(c.name)) rows.push({ ...c, checked: noneYet }); });
            this._efRows = rows;
            this._renderEnergyRows();
            was = now();
            if (save) save.disabled = false;
        } catch (e) {
            if (seq !== this._efSeq) return;
            list.innerHTML = this._loadFailed(this.t('energy.fieldsLoadFailed', 'The Energy fields could not be loaded'), e,
                `<button type="button" class="btn btn-ghost btn-sm" ${this._act('openEnergyFields')}>${this._esc(this.t('common.retry', 'Try again'))}</button>`);
        }
    },

    _renderEnergyRows() {
        const list = document.getElementById('energyFieldsList');
        const rows = this._efRows || [];
        list.innerHTML = rows.map((c, i) => `
            <div class="ef-row" data-efi="${i}">
                <input type="checkbox" class="ef-check" ${c.checked ? 'checked' : ''} aria-label="${this._esc(this.t('energy.track', 'Total {name} each month', { name: c.label }))}">
                <input type="text" class="ef-label input" value="${this._esc(c.label)}" placeholder="${this._esc(c.name)}" aria-label="${this._esc(this.t('history.seriesLabel', 'Label'))}">
                <span class="ef-meta">${this._esc(c.name)} · ${this._esc(c.unit)}</span>
                <span class="ef-move">
                    <button type="button" class="ef-btn" ${this._ib(this.t('common.moveUp', 'Move up'), c.label || c.name)} ${i === 0 ? 'disabled' : ''} ${this._act('energyMoveField', [i, -1])}><i aria-hidden="true" class="bi bi-chevron-up"></i></button>
                    <button type="button" class="ef-btn" ${this._ib(this.t('common.moveDown', 'Move down'), c.label || c.name)} ${i === rows.length - 1 ? 'disabled' : ''} ${this._act('energyMoveField', [i, 1])}><i aria-hidden="true" class="bi bi-chevron-down"></i></button>
                </span>
            </div>`).join('');
    },

    _syncEnergyRows() {   // read the live checkbox + label edits back into _efRows
        document.querySelectorAll('#energyFieldsList .ef-row').forEach(el => {
            const row = (this._efRows || [])[+el.dataset.efi];
            if (!row) return;
            row.checked = el.querySelector('.ef-check')?.checked ?? row.checked;
            const lbl = el.querySelector('.ef-label')?.value.trim();
            row.label = lbl || row.name;
        });
    },

    energyMoveField(i, dir) {
        this._syncEnergyRows();
        const j = i + dir;
        if (j < 0 || j >= this._efRows.length) return;
        [this._efRows[i], this._efRows[j]] = [this._efRows[j], this._efRows[i]];
        this._renderEnergyRows();
    },

    async saveEnergyFields() {
        this._syncEnergyRows();
        const fb = document.getElementById('energyFieldsFeedback');
        const picked = (this._efRows || []).filter(r => r.checked)
            .map(r => ({ name: r.name, label: r.label, unit: r.unit, div: r.div }));
        try {
            const qs = this._viewDeviceQS();
            if (!this._efRows || !this._efRev || this._efRev.qs !== qs) {
                throw new Error(this.t('energy.fieldsNotRead', 'This device\'s counters are not loaded. Close the dialog and open it again.'));
            }
            // the gateway reads an empty choice as "choose for me", so it would come back all ticked
            if (!picked.length) {
                throw new Error(this.t('energy.fieldsNone', 'Tick at least one counter: with none ticked the gateway totals all of them.'));
            }
            const headers = { 'Content-Type': 'application/json' };
            if (this._efRev.tag) headers['If-Match'] = this._efRev.tag;
            const r = await fetch('/api/energy/fields' + qs, { method: 'POST', headers, body: JSON.stringify({ fields: picked }) });
            if (r.status === 412) throw new Error(this.t('energy.fieldsChanged', 'The Energy fields were changed elsewhere since this dialog opened. Nothing was saved: close it, open it again and apply your change again.'));
            if (!r.ok) {
                const d = await r.json().catch(() => ({}));
                throw new Error(this._respError(r, d));
            }
            this.closeModal('energyFieldsModal');
            this.showToast('success', this.t('energy.fields', 'Fields'),
                           this.t('energy.fieldsSaved', 'Energy fields saved'));
            this.loadEnergy();
        } catch (e) {
            if (fb) { fb.textContent = this._loadWhy(e); fb.className = 'save-feedback err'; }
        }
    },

    // one colour per counter, never the same twice in a month's figures
    _energyColor(i) {
        const P = ['#e0a000', '#3fb950', '#a371f7', '#12a3b2', '#f7768e', '#2f81f7', '#b35900', '#8a94a0'];
        return P[i] || `hsl(${Math.round(i * 137.5) % 360} 60% 48%)`;
    },

    // the month as plots: one per unit (kWh, kvarh and kVAh share no scale),
    // active energy first, every day between the first and the last of them
    _energyPlots(d) {
        const names = Object.fromEntries((d?.totals || []).map(x => [x.name, x.label]));
        const plots = new Map();
        (d?.daily || []).forEach((s, i) => {
            if (!(s.days || []).length) return;
            const unit = s.unit || '';
            if (!plots.has(unit)) plots.set(unit, { unit, series: [] });
            plots.get(unit).series.push({ label: this._labelWord(s.label || names[s.name] || s.name, s.name), color: this._energyColor(i),
                                          days: Object.fromEntries(s.days.map(x => [x.date, x.delta ?? null])) });
        });
        const known = [...plots.values()].flatMap(p => p.series.flatMap(s => Object.keys(s.days))).sort();
        const dates = [];
        for (let t = Date.parse(known[0]); t <= Date.parse(known[known.length - 1]); t += 864e5) dates.push(new Date(t).toISOString().slice(0, 10));
        const active = p => (/^[kMG]?Wh$/i.test(p.unit) ? 0 : 1);
        return [...plots.values()].sort((a, b) => active(a) - active(b)).map(p => {
            const v = p.series.flatMap(s => dates.map(x => s.days[x] ?? null));
            const seen = v.filter(x => x !== null);
            return { ...p, dates, missing: seen.length < v.length, ...this._energyScale(Math.min(0, ...seen), Math.max(0, ...seen)) };
        });
    },

    // round ticks around zero, zero always one of them
    _energyScale(lo, hi) {
        const raw = (hi - lo || 1) / 4, mag = 10 ** Math.floor(Math.log10(raw));
        const step = [1, 2, 5, 10].map(x => x * mag).find(x => x >= raw * 0.999);
        const from = Math.floor(lo / step), to = Math.max(Math.ceil(hi / step), from + 1);
        return { ticks: Array.from({ length: to - from + 1 }, (_, i) => +((from + i) * step).toPrecision(12)) };
    },

    _energyDraw(d) {
        const box = document.getElementById('energyPlots');
        if (!box) return;
        const plots = this._energyPlots(d);
        if (!plots.length) {
            box.innerHTML = d ? `<p class="field-hint" role="status">${this._esc(this.t('energy.noDaily'))}</p>` : '';
            return;
        }
        box.innerHTML = plots.map(p => `<figure class="energy-plot">
            <figcaption><b>${this._esc(this.t('energy.perDay', 'Energy per day, {unit}', { unit: p.unit }))}</b>
                ${p.ticks[0] < 0 ? `<span class="field-hint">${this._esc(this.t('energy.signed', 'Below zero: a negative day. For net energy (import − export), more was exported than imported.'))}</span>` : ''}</figcaption>
            <div class="graph-legend">${p.series.map(s => `<span class="legend-item"><span class="legend-color" style="background:${s.color};"></span>${this._esc(s.label)}</span>`).join('')}
                ${p.missing ? `<span class="legend-item"><span class="energy-nodata" aria-hidden="true"></span>${this._esc(this.t('energy.noData', 'no data'))}</span>` : ''}</div>
            <div class="graph-container"><canvas role="img" aria-label="${this._esc(this.t('a11y.energyChart', 'Energy per day, {unit}: {list}. The same figures are in the table below.', { unit: p.unit, list: p.series.map(s => s.label).join(', ') }))}"></canvas></div>
        </figure>`).join('');
        box.querySelectorAll('canvas').forEach((c, i) => this.drawEnergyBars(c, plots[i]));
    },

    // one plot: signed bars on both sides of the zero line, a hatched gap for a day without a figure
    drawEnergyBars(canvas, p) {
        if (!canvas) return;
        this._chartBox(canvas, true);
        const ctx = canvas.getContext('2d');
        const W = canvas.clientWidth || 800, H = canvas.clientHeight || 260, dpr = window.devicePixelRatio || 1;
        canvas.width = W * dpr; canvas.height = H * dpr; ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, W, H);
        canvas._redraw = () => this.drawEnergyBars(canvas, p);
        const muted = this._resolveCssColor('var(--text-secondary)');      // canvas reads no var()
        const dates = p.dates || [];
        ctx.fillStyle = muted; ctx.font = '12px system-ui, sans-serif';
        if (!dates.length) { ctx.fillText(this.t('energy.noDaily'), 20, 28); return; }
        ctx.font = '11px system-ui, sans-serif';
        const lo = p.ticks[0], hi = p.ticks[p.ticks.length - 1];
        const words = p.ticks.map(v => v.toLocaleString(this._loc(), { maximumFractionDigits: 3 }));
        const ml = Math.ceil(Math.max(...words.map(w => ctx.measureText(w).width))) + 14, mr = 8, mt = 10, mb = 24;
        const plotW = W - ml - mr, plotH = H - mt - mb;
        const y = v => mt + (hi - v) / (hi - lo) * plotH;
        ctx.textAlign = 'right';
        p.ticks.forEach((v, i) => {
            ctx.strokeStyle = v === 0 ? muted : 'rgba(128,128,128,0.18)';
            ctx.beginPath(); ctx.moveTo(ml, y(v)); ctx.lineTo(W - mr, y(v)); ctx.stroke();
            ctx.fillStyle = muted; ctx.fillText(words[i], ml - 6, y(v) + 4);
        });
        const slot = plotW / dates.length, n = p.series.length;
        const bw = Math.max(1, Math.min(18, (slot * 0.84) / n));
        dates.forEach((day, i) => p.series.forEach((s, k) => {
            const x = ml + slot * (i + 0.5) + (k - n / 2) * bw, v = s.days[day] ?? null;
            if (v === null) return this._energyGap(ctx, x, mt, bw, plotH);
            ctx.fillStyle = s.color;
            ctx.fillRect(x, Math.min(y(0), y(v)), Math.max(1, bw - 1), Math.max(1, Math.abs(y(v) - y(0))));
        }));
        ctx.fillStyle = muted; ctx.textAlign = 'center';
        const step = Math.max(1, Math.ceil(dates.length * 22 / plotW));
        dates.forEach((day, i) => { if (i % step === 0) ctx.fillText(String(Number(day.slice(8))), ml + slot * (i + 0.5), H - 8); });
        ctx.textAlign = 'left';
    },

    _energyGap(ctx, x, top, w, h) {
        ctx.save();
        ctx.beginPath(); ctx.rect(x, top, w, h); ctx.clip();
        ctx.strokeStyle = 'rgba(128,128,128,0.45)';
        for (let at = top - w; at < top + h; at += 6) { ctx.beginPath(); ctx.moveTo(x, at + w); ctx.lineTo(x + w, at); ctx.stroke(); }
        ctx.restore();
    },

    // the way to what is missing, for who may change it
    _dbSettingsBtn() {
        if (this._isAdminView && !this._isAdminView()) return '';
        return `<br><button type="button" class="btn btn-secondary btn-sm" style="margin-top:10px;" ${this._act('openSettingsTab', ['influxdb'])}>${this._esc(this.t('energy.openDb', 'Open the InfluxDB settings'))}</button>`;
    },

    _renderHistoryDisabled() {
        const l = document.getElementById('histRegList');
        const info = document.getElementById('histInfo');
        if (l) l.innerHTML = '<div style="padding:22px 16px;color:var(--text-secondary);font-size:13px;line-height:1.55;">'
            + '<i aria-hidden="true" class="bi bi-database-x" style="font-size:18px;"></i><br><br>'
            + `<b>${this._esc(this.t('history.notConfigured'))}</b><br>${this._esc(this.t('history.notConfiguredBody'))}${this._dbSettingsBtn()}</div>`;
        if (info) info.textContent = this.t('history.notConfigured');
        this._histClearPlot();
    },

    // nothing of what was asked before stays: not its curve, its legend, its
    // value under the mouse, nor an answer still on its way (UI-01)
    _histClearPlot() {
        this._histSeq = (this._histSeq || 0) + 1;
        this._histSeries = null;
        const canvas = document.getElementById('historyCanvas'), leg = document.getElementById('histLegend'), info = document.getElementById('histInfo');
        if (canvas) this._clearCanvas(canvas);
        if (leg) leg.innerHTML = '';
        if (info) info.classList.remove('history-mixed-units');
        if (this._histTip) this._histTip.style.display = 'none';
    },

    initHistoryPage() {
        if (!this._histWired) {
            this._histWired = true;
            document.getElementById('histSearch')?.addEventListener('input', (e) => {
                this.histSearch = e.target.value.toLowerCase();
                this.renderHistoryRegisters();
            });
            ['histRange', 'histEvery'].forEach(id =>
                document.getElementById(id)?.addEventListener('change', () => this.loadHistory()));
            document.getElementById('histRefresh')?.addEventListener('click', () => this.loadHistory());
            document.getElementById('histClear')?.addEventListener('click', () => {
                this.histSelected = []; this.renderHistoryRegisters(); this.loadHistory();
            });
            const canvas = document.getElementById('historyCanvas');
            if (canvas) {
                canvas.addEventListener('mousemove', (e) => {
                    if (!this._histSeries) return;
                    const rect = canvas.getBoundingClientRect();
                    this._histHoverX = e.clientX - rect.left;
                    this._renderHistory(this._histHoverX);
                });
                canvas.addEventListener('mouseleave', () => {
                    this._histHoverX = null;
                    this._renderHistory(null);
                    if (this._histTip) this._histTip.style.display = 'none';
                });
            }
        }
        this._renderViewDeviceSelector('histViewDevice', () => this._reloadHistoryForDevice());
        // another device was looked at meanwhile (a device page, the Energy page):
        // its measurements are not this one's
        if (this._histOf !== undefined && this._histOf !== this._viewDeviceId()) { this._histForget(); }
        if (!this.histRegisters || !this.histRegisters.length) {
            this._loadHistoryRegisters();
        } else {
            this.renderHistoryRegisters();
            this.loadHistory();
        }
    },

    _loadHistoryRegisters() {
        this._histOf = this._viewDeviceId();
        const of = this._histOf, list = document.getElementById('histRegList'), info = document.getElementById('histInfo');
        if (list) list.innerHTML = `<div style="padding:20px;color:var(--text-secondary);" role="status">${this._esc(this.t('common.loading', 'Loading…'))}</div>`;
        if (info) info.textContent = '';
        this._getJson('/api/history/registers' + this._viewDeviceQS()).then(d => {
            if (of !== this._histOf) return;            // another device was picked meanwhile
            if (d.influx_enabled === false) { this._renderHistoryDisabled(); return; }
            this.histRegisters = d.registers || [];
            this._histRegMeta = Object.fromEntries(this.histRegisters.map(r => [r.name, { unit: r.unit || '', label: r.label || r.name }]));
            if (!this.histSelected) this.histSelected = [];
            if (!this.histSelected.length && this.histRegisters.length) this.histSelected = [this.histRegisters[0].name];
            this.renderHistoryRegisters();
            this.loadHistory();
            this._loadHistoryPast(of);
        }).catch(e => {
            const l = document.getElementById('histRegList');
            if (of !== this._histOf) return;
            if (info) info.textContent = this.t('history.loadRegsFailed', 'Could not load measurements.');
            if (l) l.innerHTML = this._loadFailed(this.t('history.loadRegsFailed', 'Could not load measurements.').replace(/\.$/, ''), e,
                `<button type="button" class="btn btn-ghost btn-sm" ${this._act('_reloadHistoryForDevice')}>${this._esc(this.t('common.retry', 'Try again'))}</button>`);
        });
    },

    // what this device measured before its template was changed or the row was
    // taken out: still in the database, so still offered, under its own heading (F12)
    async _loadHistoryPast(of) {
        let past;
        try { past = (await this._getJson('/api/history/registers?past=true' + this._viewDeviceQS('&'), 20000)).past || []; } catch (e) { return; }
        if (of !== this._histOf || !past.length) return;
        this.histRegisters = [...(this.histRegisters || []).filter(r => !r.past), ...past.map(r => ({ ...r, past: true }))];
        past.forEach(r => { this._histRegMeta[r.name] = { unit: r.unit || '', label: this._histPastLabel(r) }; });
        this.renderHistoryRegisters();
    },

    _histPastLabel(r) { return r.label && r.label !== r.name ? r.label : this._humanizeKey(r.name); },

    _histForget() {
        this.histRegisters = [];
        this.histSelected = [];
        this._histClearPlot();
    },

    // Device changed → its register set (and history) differ; reload both.
    _reloadHistoryForDevice() {
        this._histForget();
        this._loadHistoryRegisters();
    },

    renderHistoryRegisters() {
        const container = document.getElementById('histRegList');
        if (!container) return;
        const sel = new Set(this.histSelected || []);
        const palette = this._histColors();
        const colorOf = (name) => palette[(this.histSelected || []).indexOf(name) % palette.length];
        const cats = new Map();
        (this.histRegisters || []).forEach(reg => {
            const cat = this._histCategory(reg);
            if (!cats.has(cat)) cats.set(cat, []);
            cats.get(cat).push(reg);
        });
        let html = '';
        // what is measured no more comes last
        for (const catName of Array.from(cats.keys()).sort((a, b) => (a === 'past') - (b === 'past') || (a < b ? -1 : 1))) {
            const items = cats.get(catName).filter(it => this._labelFound(this.histSearch, it.past ? this._histPastLabel(it) : it.label || it.name, it.name, it.label, it.unit));
            if (!items.length) continue;
            const disp = catName === 'past' ? this.t('history.past', 'No longer measured') : this._catName(catName);
            html += `<div class="monitor-category expanded" data-category="${this._esc(catName)}">
                <div class="monitor-category-header" role="button" tabindex="0" aria-expanded="true"><span class="arrow">&#9654;</span><span>${this._esc(disp)}</span><span style="margin-left:auto;color:var(--text-tertiary);">(${items.length})</span></div>
                <div class="monitor-category-items">
                ${catName === 'past' ? `<p class="field-hint" style="margin:4px 12px 8px;">${this._esc(this.t('history.pastHint', 'Recorded before this device changed. Choose a period in which it was measured.'))}</p>` : ''}
                ${items.map(it => {
                    const on = sel.has(it.name);
                    const dot = on ? `<span class="hist-dot" style="background:${colorOf(it.name)};"></span>`
                                   : '<span class="hist-dot hist-dot-empty"></span>';
                    return `<div class="monitor-item hist-item ${on ? 'selected' : ''}" role="button" tabindex="0" aria-pressed="${on}" data-name="${this._esc(it.name)}" title="${this._esc(it.name)}">${dot}<span class="item-name">${this._esc(this._labelWord(it.past ? this._histPastLabel(it) : it.label || it.name, it.name))}</span><span class="item-unit">${this._esc(it.unit || '')}</span></div>`;
                }).join('')}
                </div></div>`;
        }
        // toggling re-renders the list: keep the keyboard user's place
        const _foc = (document.activeElement && container.contains(document.activeElement))
            ? document.activeElement.dataset.name : null;
        container.innerHTML = html || `<div style="padding:20px;color:var(--text-secondary);">${this._esc(this.t('history.noMatch', 'No measurements match.'))}</div>`;
        // keyboard-reachable like the Monitor page: Enter/Space activate — the
        // picker was mouse-only, so a keyboard user could not chart anything
        const act = (el, fn) => {
            el.addEventListener('click', fn);
            el.addEventListener('keydown', e => {
                if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); fn(); }
            });
        };
        container.querySelectorAll('.monitor-category-header').forEach(h =>
            act(h, () => {
                const open = h.parentElement.classList.toggle('expanded');
                h.setAttribute('aria-expanded', String(open));
            }));
        container.querySelectorAll('.hist-item').forEach(item =>
            act(item, () => this.toggleHistRegister(item.dataset.name)));
        if (_foc) container.querySelector(`.hist-item[data-name="${CSS.escape(_foc)}"]`)?.focus();
    },

    toggleHistRegister(name) {
        if (!this.histSelected) this.histSelected = [];
        const i = this.histSelected.indexOf(name);
        if (i >= 0) this.histSelected.splice(i, 1);
        else this.histSelected.push(name);
        this.renderHistoryRegisters();
        this.loadHistory();
    },

    async loadHistory() {
        const names = (this.histSelected || []).slice();
        const range = document.getElementById('histRange')?.value || '-6h';
        const selEvery = document.getElementById('histEvery')?.value || '5m';
        const every = this._effectiveEvery(range, selEvery);   // cap resolution on large ranges
        const canvas = document.getElementById('historyCanvas');
        const info = document.getElementById('histInfo');
        const leg = document.getElementById('histLegend');
        if (!canvas) return;
        if (!names.length) {
            this._histClearPlot();
            if (info) info.textContent = this.t('history.pickHint', 'Click measurements in the list to add them to the chart.');
            return;
        }
        if (info) info.textContent = this.t('common.loading', 'Loading…');
        const single = names.length === 1;
        const colors = this._histColors();
        // Sequence guard: rapid range/register changes fire overlapping queries;
        // a slow earlier one must not overwrite a newer one's result (last-wins).
        const seq = (this._histSeq = (this._histSeq || 0) + 1);
        try {
            const results = await Promise.all(names.map(n =>
                fetch(`/api/history?name=${encodeURIComponent(n)}&start=${encodeURIComponent(range)}&every=${encodeURIComponent(every)}&fn=all${this._viewDeviceQS('&')}`)
                    .then(async r => r.ok ? r.json() : Promise.reject(new Error(this._respError(r, await r.json().catch(() => ({}))))))));
            if (seq !== this._histSeq) return;         // superseded by a newer load
            const series = [], empty = [];
            results.forEach((d, i) => {
                const mean = d.series_mean || [];
                const meta = (this._histRegMeta || {})[names[i]] || {}, label = this._labelWord(meta.label || names[i], names[i]);
                if (!mean.length) { empty.push(label); return; }
                series.push({
                    name: names[i], label, unit: meta.unit || '',
                    color: colors[i % colors.length], mean,
                    mins: single ? (d.series_min || mean) : null,
                    maxs: single ? (d.series_max || mean) : null,
                });
            });
            if (!series.length) {
                if (info) info.textContent = this.t('history.noData', 'No data in range');
                this._histSeries = null; this._clearCanvas(canvas); if (leg) leg.innerHTML = '';
                return;
            }
            this._histSeries = series;
            const old = results.map(d => d.archived_before).filter(Boolean).sort().pop();
            const from = old && this._effMinutes(every) < 5
                ? ' · ' + this.t('history.archived', 'before {date}: one value every 5 min', { date: new Date(old).toLocaleDateString(this._loc()) }) : '';
            const ofPoints = results.some(d => d.mean === 'points') ? ' · ' + this.t('history.meanPoints', 'mean of the points, not of the time') : '';
            const total = series.reduce((a, s) => a + s.mean.length, 0);
            const res = every !== selEvery ? ' · ' + this.t('history.resRaised', '{every} (raised for {range})', { every, range: range.replace('-', '') }) : ` · ${every}`;
            if (info) {
                let axisNote = '';
                if (series.length > 1) {
                    // tell the truth about the shared Y axis: only "same-unit"
                    // when every series really shares a unit; otherwise warn
                    // that a small-magnitude series may be dwarfed.
                    const units = [...new Set(series.map(s => (s.unit || '').trim()).filter(Boolean))];
                    if (units.length <= 1) {
                        axisNote = ' · ' + this.t('history.sharedAxis', 'shared Y axis (same-unit)');
                        info.classList.remove('history-mixed-units');
                    } else {
                        axisNote = ' · ⚠ ' + this.t('history.mixedUnits', 'shared Y axis · mixed units ({units}) — not directly comparable', { units: units.join(', ') });
                        info.classList.add('history-mixed-units');
                    }
                } else {
                    info.classList.remove('history-mixed-units');
                }
                const none = empty.length ? ' · ⚠ ' + this.t('history.noDataFor', 'no data in this range: {names}', { names: empty.join(', ') }) : '';
                info.textContent = `${this.tn('history.seriesPts', series.length, '{n} series · {pts} pts', { pts: total })}${res}${from}${ofPoints}${axisNote}${none}`;
            }
            this._renderHistory(this._histHoverX || null);
        } catch (e) {
            if (seq !== this._histSeq) return;         // a newer load owns the UI now
            this._histSeries = null; this._clearCanvas(canvas); if (leg) leg.innerHTML = '';     // not another question's curve
            if (info) info.textContent = `${this.t('history.queryFailed', 'Query failed')}: ${this._loadWhy(e)}`;
        }
    },

    // no chart, no empty box where it would be (what draws one opens it again)
    _chartBox(canvas, on) {
        const box = canvas && canvas.closest && canvas.closest('.graph-container');
        if (box) box.hidden = !on;
    },

    _clearCanvas(canvas) {
        this._chartBox(canvas, false);
        try { canvas._redraw = null; canvas.getContext('2d').clearRect(0, 0, canvas.width, canvas.height); } catch (e) {}
    },

    // the chart's margins: tick values on the left, times below. With a
    // shared unit, a band above the plot holds it — its baseline (unitY)
    // well above the top tick value (drawn at mt + 3, 11 px text), so the
    // two never touch
    _histFrame(withUnit) {
        return { ml: 58, mr: 14, mb: 26, mt: withUnit ? 28 : 12, unitY: 12 };
    },

    _renderHistory(hoverX, opts = {}) {
        // Reusable: History page (defaults) or the dashboard value-history modal
        // (opts.canvas / opts.series / opts.legendId).
        const canvas = opts.canvas || document.getElementById('historyCanvas');
        const series = opts.series || this._histSeries;
        if (!canvas || !series || !series.length) return;
        this._chartBox(canvas, true);
        const ctx = canvas.getContext('2d');
        const W = canvas.clientWidth || 800, H = canvas.clientHeight || 400;
        const dpr = window.devicePixelRatio || 1;
        canvas.width = W * dpr; canvas.height = H * dpr;
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        ctx.clearRect(0, 0, W, H);
        const X = p => new Date(p.t).getTime();
        let t0 = Infinity, t1 = -Infinity, vlo = Infinity, vhi = -Infinity;
        series.forEach(s => {
            s.mean.forEach(p => { const t = X(p); if (t < t0) t0 = t; if (t > t1) t1 = t; });
            (s.mins || s.mean).forEach(p => { if (p.v < vlo) vlo = p.v; });
            (s.maxs || s.mean).forEach(p => { if (p.v > vhi) vhi = p.v; });
        });
        if (!isFinite(t0)) return;
        if (t1 <= t0) t1 = t0 + 1;
        if (vlo === vhi) { vlo -= 1; vhi += 1; }
        const pad = (vhi - vlo) * 0.08; vlo -= pad; vhi += pad;
        // as many decimals and seconds as tell two neighbouring labels apart
        const dec = Math.min(4, Math.max(1, Math.ceil(-Math.log10((vhi - vlo) / 4))));
        const units = new Set(series.map(s => s.unit || '').filter(Boolean));
        const commonUnit = units.size === 1 ? [...units][0] : '';
        // the unit sits ABOVE the top tick value, in a band of its own: the
        // top grid line (and its value) start below it
        const { ml: left, mr, mt, mb, unitY } = this._histFrame(!!commonUnit);
        const words = [0, 1, 2, 3, 4].map(i => this._fmtNum(vlo + (vhi - vlo) * i / 4, dec, true));
        ctx.font = '11px system-ui, sans-serif';
        const ml = Math.max(left, Math.ceil(Math.max(...words.map(w => ctx.measureText(w).width))) + 14);
        const px = t => ml + (t - t0) / ((t1 - t0) || 1) * (W - ml - mr);
        const py = v => mt + (1 - (v - vlo) / ((vhi - vlo) || 1)) * (H - mt - mb);
        canvas._redraw = () => this._renderHistory(null, opts);
        const muted = this._resolveCssColor('var(--text-secondary)');      // canvas reads no var()
        ctx.font = '11px system-ui, sans-serif';
        ctx.strokeStyle = 'rgba(128,128,128,0.18)'; ctx.lineWidth = 1; ctx.fillStyle = muted; ctx.textAlign = 'left';
        for (let i = 0; i <= 4; i++) {
            const y = py(vlo + (vhi - vlo) * i / 4);
            ctx.beginPath(); ctx.moveTo(ml, y); ctx.lineTo(W - mr, y); ctx.stroke();
            ctx.fillText(words[i], 6, y + 3);
        }
        // unit label on the Y axis (meaningful because we only mix same-unit series)
        if (commonUnit) { ctx.font = '600 11px system-ui, sans-serif'; ctx.fillText(commonUnit, 6, unitY); ctx.font = '11px system-ui, sans-serif'; }
        const span = t1 - t0, n = W < 480 ? 2 : 4;          // on a phone five times would lie over each other
        for (let i = 0; i <= n; i++) {
            const t = t0 + span * i / n, x = px(t), dt = new Date(t);
            const lbl = span > 2 * 864e5 ? dt.toLocaleDateString(this._loc()) : dt.toLocaleTimeString(this._loc(), { hour: '2-digit', minute: '2-digit', ...(span < 5 * 60e3 ? { second: '2-digit' } : {}) });
            // the first and the last time stay inside the chart
            ctx.textAlign = i === 0 ? 'left' : i === n ? 'right' : 'center';
            ctx.fillText(lbl, i === 0 ? Math.max(x, 2) : i === n ? Math.min(x, W - 2) : x, H - 8);
        }
        ctx.textAlign = 'left';
        // min/max band only when a single register is shown
        if (series.length === 1 && series[0].mins) {
            const s = series[0];
            ctx.beginPath();
            s.maxs.forEach((p, i) => { const x = px(X(p)), y = py(p.v); i ? ctx.lineTo(x, y) : ctx.moveTo(x, y); });
            for (let i = s.mins.length - 1; i >= 0; i--) ctx.lineTo(px(X(s.mins[i])), py(s.mins[i].v));
            ctx.closePath(); ctx.fillStyle = this._hexA(s.color, 0.13); ctx.fill();
        }
        series.forEach(s => {
            s._pts = s.mean.map(p => ({ x: px(X(p)), y: py(p.v), t: X(p), v: p.v }));
            ctx.beginPath();
            s._pts.forEach((p, i) => { i ? ctx.lineTo(p.x, p.y) : ctx.moveTo(p.x, p.y); });
            ctx.strokeStyle = s.color; ctx.lineWidth = 1.6; ctx.stroke();
        });
        const leg = document.getElementById(opts.legendId || 'histLegend');
        if (leg) leg.innerHTML = series.map(s =>
            `<span style="display:inline-flex;align-items:center;gap:5px;margin-right:14px;font-size:12px;"><span style="width:11px;height:11px;border-radius:2px;background:${s.color};display:inline-block;"></span>${this._esc(s.label)}${s.unit ? ' <span style="color:var(--text-secondary);">(' + this._esc(s.unit) + ')</span>' : ''}</span>`).join('');
        if (hoverX != null) this._histHover(ctx, series, hoverX, { mt, mb, H }, canvas);
    },

    _histHover(ctx, series, hoverX, g, hoverCanvas) {
        let anchor = null, bd = Infinity;
        (series[0]._pts || []).forEach(p => { const dx = Math.abs(p.x - hoverX); if (dx < bd) { bd = dx; anchor = p; } });
        if (!anchor) return;
        const x = anchor.x;
        ctx.strokeStyle = 'rgba(128,128,128,0.55)'; ctx.lineWidth = 1; ctx.setLineDash([4, 3]);
        ctx.beginPath(); ctx.moveTo(x, g.mt); ctx.lineTo(x, g.H - g.mb); ctx.stroke(); ctx.setLineDash([]);
        const rows = [];
        series.forEach(s => {
            let bp = null, bbd = Infinity;
            (s._pts || []).forEach(p => { const dx = Math.abs(p.x - x); if (dx < bbd) { bbd = dx; bp = p; } });
            if (bp) {
                ctx.fillStyle = s.color; ctx.beginPath(); ctx.arc(bp.x, bp.y, 3.2, 0, 2 * Math.PI); ctx.fill();
                ctx.strokeStyle = '#fff'; ctx.lineWidth = 1.4; ctx.stroke();
                rows.push(`<div style="display:flex;align-items:center;gap:6px;white-space:nowrap;"><span style="width:9px;height:9px;border-radius:2px;background:${s.color};display:inline-block;"></span><b>${this._fmtNum(bp.v, 2, true)}</b>${s.unit ? ' ' + this._esc(s.unit) : ''} <span style="color:rgba(255,255,255,.7);">${this._esc(s.label)}</span></div>`);
            }
        });
        const canvas = hoverCanvas || document.getElementById('historyCanvas');
        if (!this._histTip) {
            const tip = document.createElement('div');
            tip.style.cssText = 'position:absolute;pointer-events:none;background:rgba(18,22,27,0.94);color:#fff;padding:6px 9px;border-radius:5px;font-size:12px;z-index:6;display:none;box-shadow:0 2px 8px rgba(0,0,0,.3);';
            canvas.parentElement.style.position = 'relative';
            canvas.parentElement.appendChild(tip);
            this._histTip = tip;
        }
        const tip = this._histTip;
        tip.style.display = 'block';
        tip.innerHTML = `<div style="color:rgba(255,255,255,.7);margin-bottom:3px;">${new Date(anchor.t).toLocaleString(this._loc())}</div>${rows.join('')}`;
        const cw = canvas.parentElement.clientWidth;
        const tw = tip.offsetWidth || 170;
        let left = x + 14; if (left + tw > cw) left = x - 14 - tw;
        tip.style.left = Math.max(2, left) + 'px';
        tip.style.top = (g.mt + 4) + 'px';
    }
});
