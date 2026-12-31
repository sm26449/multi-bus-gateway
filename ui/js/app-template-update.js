// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>
//
// template updates — augments JanitzaMonitor.prototype
//
// A unit's register map is a COPY of its template taken when the unit was
// made. When the template improves (a clearer label, a new calculated field)
// the copies are told so here: the page shows a notice only while there is
// something to bring in, and the modal lists exactly what would change —
// computed by the server with the same rule the apply uses — before anything
// is written. Nothing to apply → nothing to press.

Object.assign(JanitzaMonitor.prototype, {

    // the notice on an installation / device page; '' when up to date
    _tplUpdateNotice(kind, id, summary) {
        const s = summary || {};
        const miss = s.missing_templates || [];
        if (miss.length) {
            // the map the units were made from is gone: they keep working
            // from their own copy, but nothing can update them
            return `
            <div class="tpl-update-notice tpl-missing" role="status">
                <i aria-hidden="true" class="bi bi-exclamation-triangle"></i>
                <div class="tpl-update-text">
                    <b>${this._esc(this.t('tplu.missingTitle', 'Template not available'))}</b>
                    <span>${this._esc(this.t('tplu.missingText', '{tpl} is not in the library (deleted, renamed, or it failed to load). The units keep reading with their own copy, but cannot be updated from it. Restore or re-import the template on the Templates page.', { tpl: miss.join(', ') }))}</span>
                </div>
            </div>`;
        }
        if (!s.pending && !s.reading) return '';
        const t = (k, d, p) => this.t(k, d, p);
        const parts = [];
        if (s.new) parts.push(this.tn('tplu.nNew', s.new, '{n} new fields'));
        if (s.changes) parts.push(this.tn('tplu.nChanges', s.changes, '{n} changes'));
        // a scale the template corrected is told, and left to the operator (it may be theirs)
        if (s.reading) parts.push(this.tn('tplu.nRead', s.reading, '{n} values read differently'));
        return `
        <div class="tpl-update-notice" role="status">
            <i aria-hidden="true" class="bi ${s.pending ? 'bi-stars' : 'bi-rulers'}"></i>
            <div class="tpl-update-text">
                <b>${this._esc(s.pending ? t('tplu.noticeTitle', 'The template has been updated') : t('tplu.readNotice', 'The template reads some values differently'))}</b>
                <span>${this._esc(parts.join(' · '))}${s.units_affected ? ' · ' + this._esc(this.tn('tplu.nUnits', s.units_affected, '{n} units affected')) : ''}</span>
                <span class="tpl-update-viewer">${this._esc(t('tplu.adminApplies', 'An admin can review and apply it.'))}</span>
            </div>
            <button data-admin class="btn btn-primary btn-sm" ${this._act('openTemplateUpdate', [kind, id])}>
                <i aria-hidden="true" class="bi bi-eye"></i> ${this._esc(t('tplu.review', 'Review and apply'))}</button>
        </div>`;
    },

    async openTemplateUpdate(kind, id) {
        const t = (k, d, p) => this.t(k, d, p);
        const base = kind === 'endpoint' ? '/api/endpoints/' : '/api/devices/';
        const st = this._tplUpdate = { kind, id, base };
        const mine = this._turn('tplUpdateModal');
        const body = document.getElementById('tplUpdateBody');
        const fb = document.getElementById('tplUpdateFeedback');
        const apply = document.getElementById('tplUpdateApply');
        if (fb) fb.textContent = '';
        if (apply) apply.disabled = true;               // until what it would apply is known
        body.innerHTML = `<p class="field-hint">${this._esc(t('common.loading', 'Loading…'))}</p>`;
        this.openModal('tplUpdateModal');
        let plan;
        try {
            const r = await fetch(`${base}${encodeURIComponent(id)}/template-changes`);
            plan = await r.json();
            if (!r.ok) throw new Error(plan.detail || r.statusText);
        } catch (e) {
            if (mine()) body.innerHTML = `<p class="field-hint">${this._esc(String(e.message || e))}</p>`;
            return;
        }
        if (!mine()) return;
        st.plan = plan;
        if (apply) apply.disabled = !plan.pending;
        body.innerHTML = this._tplUpdateHtml(plan, kind);
    },

    // the ticked "how it is read" fields; Apply waits for one when nothing else is there to apply
    _tplUpdateRead() {
        return [...document.querySelectorAll('#tplUpdateBody [data-tplu-read]:checked')].map(b => b.dataset.tpluRead);
    },
    _tplUpdateSync() {
        const apply = document.getElementById('tplUpdateApply');
        if (apply) apply.disabled = !this._tplUpdate?.plan?.pending && !this._tplUpdateRead().length;
        const all = document.getElementById('tplUpdateAllRead');
        if (all) {
            const n = document.querySelectorAll('#tplUpdateBody [data-tplu-read]').length, on = this._tplUpdateRead().length;
            all.checked = n > 0 && on === n;
            all.indeterminate = on > 0 && on < n;
        }
    },
    _tplUpdateAll(el) {
        document.querySelectorAll('#tplUpdateBody [data-tplu-read]').forEach(b => { b.checked = el.checked; });
        this._tplUpdateSync();
    },

    _tplUpdateHtml(plan, kind) {
        const t = (k, d, p) => this.t(k, d, p);
        const esc = v => this._esc(v);
        const tpl = (plan.templates || []).map(x => `${esc(x.name)}${x.version ? ' <span class="dev-chip">' + esc(x.version) + '</span>' : ''}`).join(', ');
        const reading = plan.reading || [];
        if (!plan.pending && !reading.length) {
            return `<p><i aria-hidden="true" class="bi bi-check-circle"></i> ${esc(t('tplu.upToDate', 'Up to date with its template — nothing to apply.'))}</p>`;
        }
        const whole = kind === 'endpoint'
            ? t('tplu.introBank', 'The template {tpl} has changes for this installation. They are applied to every unit, so all units stay alike.', { tpl: '§' })
            : t('tplu.introDevice', 'The template {tpl} has changes for this device.', { tpl: '§' });
        const KEY = {
            label: t('tplu.k.label', 'Name'), unit: t('tplu.k.unit', 'Unit'),
            description: t('tplu.k.description', 'Description'), category: t('tplu.k.category', 'Section'),
            aggregates: t('tplu.k.aggregates', 'Installation totals'),
            address: t('tplu.k.address', 'Address'), register_type: t('tplu.k.registerType', 'Register table'),
            data_type: t('tplu.k.dataType', 'Data type'), scale: t('tplu.k.scale', 'Divide by'),
            offset: t('tplu.k.offset', 'Offset'), scale_from: t('tplu.k.scaleFrom', 'Scale factor from'),
        };
        const show = v => {
            if (v == null || v === '') return `<span class="tplu-none">${esc(t('tplu.none', 'none'))}</span>`;
            if (typeof v === 'object') return esc(Object.entries(v).map(([k, o]) => `${k}: ${o}`).join(', '));
            const s = String(v);
            return esc(s.length > 90 ? s.slice(0, 87) + '…' : s);
        };
        const units = n => plan.units_total > 1
            ? ` <span class="tplu-units">${esc(t('tplu.onUnits', '{n}/{m} units', { n, m: plan.units_total }))}</span>` : '';
        let html = `<p style="margin-top:0;">${esc(whole).replace('§', tpl)}</p>`;
        if ((plan.new || []).length) {
            html += `<h4 class="tplu-h">${esc(t('tplu.newTitle', 'New calculated fields'))}</h4>
            <label class="tplu-check"><input type="checkbox" id="tplUpdateAddNew" checked>
                ${esc(t('tplu.addNew', 'Add them'))}</label>
            <ul class="tplu-list">${plan.new.map(n => `
                <li><b>${esc(n.label)}</b> <code>${esc(n.field)}</code>${units(n.units)}
                ${n.description ? `<div class="field-hint">${esc(n.description)}</div>` : ''}</li>`).join('')}</ul>`;
        }
        if ((plan.changes || []).length) {
            html += `<h4 class="tplu-h">${esc(t('tplu.changesTitle', 'Changes to existing fields'))}</h4>
            <table class="tplu-table"><thead><tr>
                <th>${esc(t('tplu.field', 'Field'))}</th><th>${esc(t('tplu.what', 'What'))}</th>
                <th>${esc(t('tplu.now', 'Now'))}</th><th>${esc(t('tplu.becomes', 'Becomes'))}</th></tr></thead><tbody>
            ${plan.changes.map(c => `<tr>
                <td><code>${esc(c.field)}</code>${units(c.units)}</td>
                <td>${esc(KEY[c.key] || c.key)}</td>
                <td class="tplu-before">${show(c.before)}</td>
                <td class="tplu-after">${show(c.after)}</td></tr>`).join('')}
            </tbody></table>`;
        }
        if (reading.length) {
            const fields = new Map();
            reading.forEach(c => fields.set(c.field, [...(fields.get(c.field) || []), c]));
            html += `<h4 class="tplu-h">${esc(t('tplu.readTitle', 'How values are read'))}</h4>
            <p class="field-hint">${esc(t('tplu.readHint', 'The template reads these fields in another way than the device does: it was corrected since, or you changed it here on purpose. Nothing below is applied unless you tick it.'))}</p>
            <label class="tplu-check"><input type="checkbox" id="tplUpdateAllRead" ${this._act('_tplUpdateAll', [], { el: true, on: 'change' })}>
                ${esc(t('tplu.readAll', 'Select all'))}</label>
            <table class="tplu-table"><thead><tr>
                <th>${esc(t('tplu.field', 'Field'))}</th><th>${esc(t('tplu.what', 'What'))}</th>
                <th>${esc(t('tplu.now', 'Now'))}</th><th>${esc(t('tplu.becomes', 'Becomes'))}</th></tr></thead><tbody>
            ${[...fields].map(([field, list]) => list.map((c, i) => `<tr>
                <td>${i ? '' : `<label class="tplu-check"><input type="checkbox" data-tplu-read="${esc(field)}" ${this._act('_tplUpdateSync', [], { on: 'change' })}
                    aria-label="${esc(t('tplu.readTick', 'Read {field} as the template does', { field }))}"> <code>${esc(field)}</code></label>`}${units(c.units)}</td>
                <td>${esc(KEY[c.key] || c.key)}</td>
                <td class="tplu-before">${show(c.before)}</td>
                <td class="tplu-after">${show(c.after)}</td></tr>`).join('')).join('')}
            </tbody></table>`;
        }
        html += `<p class="field-hint tplu-kept"><i aria-hidden="true" class="bi bi-shield-check"></i>
            ${esc(t('tplu.kept', 'Kept as you set them: which fields are read, dashboard choices, MQTT/InfluxDB outputs, thresholds and every formula. The units restart for a few seconds.'))}</p>`;
        return html;
    },

    async applyTemplateUpdate() {
        const st = this._tplUpdate;
        const read = this._tplUpdateRead();
        if (!st || !st.plan || (!st.plan.pending && !read.length)) return;
        const t = (k, d, p) => this.t(k, d, p);
        const btn = document.getElementById('tplUpdateApply');
        const fb = document.getElementById('tplUpdateFeedback');
        const addNew = !!document.getElementById('tplUpdateAddNew')?.checked;
        const orig = btn ? btn.innerHTML : '', mine = this._here('tplUpdateModal');
        if (btn) { btn.disabled = true; btn.innerHTML = '<span class="btn-spinner"></span> …'; }
        try {
            const e = encodeURIComponent(st.id), qs = addNew ? '?add_new=true' : '';
            // a device's refresh is a device write (its tag: ADR-0030); an
            // installation's is not
            const r = st.kind === 'endpoint'
                ? await fetch(`/api/endpoints/${e}/refresh-from-template${qs}`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ read }) })
                : await window.DeviceStore.devWrite(st.id, 'POST', `/api/devices/${e}/refresh-from-template${qs}`, { read });
            const d = await r.json().catch(() => ({}));
            if (!r.ok) {
                const det = d.detail;
                const msgs = Array.isArray(det) ? det.map(x => x?.msg || String(x))
                    : det?.errors || [typeof det === 'string' ? det : r.statusText];
                throw new Error(msgs.join(' · '));
            }
            // an installation's refresh changed its units' entries: a unit
            // open on the device page takes its new tag (no tag on that route)
            if (st.kind === 'endpoint' && this._devDetail?.endpoint_id === st.id) {
                await window.DeviceStore.refresh(this._devDetail.id);
            }
            const list = d.units || [d];
            const sum = k => list.reduce((a, u) => a + (u[k] || 0), 0);
            if (mine()) this.closeModal('tplUpdateModal');
            this.showToast('success', t('tplu.done', 'Template update applied'),
                t('tplu.doneDetail', '{c} field(s) updated, {a} added, on {u} unit(s)',
                  { c: sum('registers') + sum('calculated'), a: sum('added'), u: list.length }));
            // refresh wherever the review was opened from
            if (this.currentPage === 'templates') this.renderTemplateManager?.();
            else if (st.kind === 'endpoint') this._refreshEndpointDetail?.(st.id);
            else this.openDeviceDetail?.(st.id);
        } catch (e) {
            if (fb && mine()) fb.textContent = String(e.message || e);
            else this.showToast('error', t('tplu.failed', 'Template update not applied'), String(e.message || e));
        } finally {
            if (btn) { btn.disabled = false; btn.innerHTML = orig; }
            if (!mine()) this._tplUpdateSync();
        }
    },
});
