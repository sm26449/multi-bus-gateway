/* Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
 * Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>
 * SPDX-License-Identifier: AGPL-3.0-or-later
 */
// vmeters domain — augments JanitzaMonitor.prototype
Object.assign(JanitzaMonitor.prototype, {

    // "3 h ago" for event timestamps — a bare "stopped" pill read as CURRENT
    // state when it was really this morning's history (live confusion, 28.07)
    _relTime(ts) {
        return this._ago(Math.max(0, Date.now() / 1000 - ts));
    },

    // While the page is open its states and values follow the gateway. Only what
    // changed is touched: open cards, their tab, the focus and a selection stay.
    _vmFollow() {
        if (this._vmTimer) return;
        this._vmTimer = setInterval(() => {
            if (this.currentPage !== 'vmeters') { clearInterval(this._vmTimer); this._vmTimer = null; return; }
            this._vmRefresh();
        }, 5000);
    },

    // somebody is in a dialog, or a switch waits for its answer
    _vmBusy(el) {
        return document.hidden || !!document.querySelector('.modal.active')
            || (this._isAdminView() && !!el.querySelector('input[data-vm]:disabled'));
    },

    // what the page's frame is drawn from; when it changes the page is drawn again
    _vmSig(data) {
        return JSON.stringify([data.port_range || {}, (data.instances || []).map(i => [i.template, i.name, i.device])]);
    },

    async _vmRefresh() {
        const el = document.getElementById('vmetersContent');
        if (!el || this._vmRefreshing || this._vmBusy(el)) return;
        this._vmRefreshing = true;
        const drawn = this._vmDrawn;
        try {
            const data = await this._getJson('/api/virtual-meters');
            // drawn again, left or touched while it was asked: this answer is old
            if (drawn !== this._vmDrawn || this.currentPage !== 'vmeters' || this._vmBusy(el)) return;
            if (!document.getElementById('vmSubtabs') || this._vmSig(data) !== this._vmSigDrawn) { await this.renderVirtualMeters(); return; }
            el.querySelector(':scope > .load-old')?.remove();
            this._vmInsts = Object.fromEntries((data.instances || []).map(i => [i.template, i]));
            el.querySelectorAll('.vm-acc').forEach(card => {
                const m = this._vmInsts[card.dataset.mid];
                const p = this._vmCardParts(m);
                this._morph(card.querySelector('.vm-badge'), p.badge);
                this._morph(card.querySelector('.vm-head-summary'), p.summary);
                this._morph(card.querySelector('[data-vmsubpanel="overview"]'), p.overview);
                this._morph(card.querySelector('[data-vmsubpanel="live"]'), p.live);
                card.querySelector('input[data-vm]').checked = !!m.enabled;
            });
        } catch (e) {
            // the list stays, and says it is not fresh
            if (drawn === this._vmDrawn && document.getElementById('vmSubtabs')) this._markOld(el, e);
        } finally { this._vmRefreshing = false; }
    },

    // what one meter shows and a refresh renews: its state, the numbers in its
    // header, the overview and the values it serves
    _vmCardParts(m) {
        const mid = this._esc(m.template);
        const devName = id => ((this._vmAddCtx?.devices || []).find(d => d.id === id)?.name) || id;
        // One status component app-wide (same pill as the Outputs sinks) —
        // LISTENING/STALE/DOWN said six different ways was pure noise.
        const badge = m.state === 'ok'
            ? `<span class="sink-pill ok">${this.t('vmeter.listening', 'listening')}</span>`
            : m.state === 'stale'
            ? `<span class="sink-pill warn" title="${this.t('vmeter.staleTip', 'source stale — meter stopped responding (consumer fail-safe)')}">${this.t('vmeter.stale', 'stale')}</span>`
            : m.state === 'down'
            ? `<span class="sink-pill bad" title="${this.t('vmeter.downTip', 'enabled but not serving — crashed or failed to start')}">${this.t('vmeter.down', 'down')}</span>`
            : (m.enabled ? `<span class="sink-pill warn">${this.t('vmeter.starting', 'starting…')}</span>`
                         : `<span class="sink-pill off">${this.t('vmeter.disabled', 'disabled')}</span>`);
        // what the source says, not the words a client gets: those are scaled and rounded by the
        // template, and may be withheld (UI-06)
        const how = k => {
            const s = (m.preview_state || {})[k];
            return !s || s.quality === 'missing' ? '' : s.quality === 'good' ? this._ago(s.age_s)
                : s.age_s == null ? this.t('vmeter.srcNoTime', 'its time is not known') : this.t('vmeter.srcOld', 'old: {ago}', { ago: this._ago(s.age_s) });
        };
        const prev = Object.entries(m.preview || {})
            .map(([k, v]) => `<tr><td style="padding:2px 10px 2px 0;color:var(--text-secondary);">${this._esc(k)}</td>`
                + `<td style="padding:2px 0;text-align:right;font-variant-numeric:tabular-nums;">`
                + `${v === null || v === undefined ? '—' : (typeof v === 'number' ? this._fmtNum(v, 2, true) : this._esc(this._valueWord(v))) + ((m.preview_units || {})[k] ? ` ${this._esc(m.preview_units[k])}` : '')}</td>`
                + `<td class="field-hint${(m.preview_state || {})[k]?.quality === 'stale' ? ' st-warn-t' : ''}" style="padding:2px 0 2px 12px;">${this._esc(how(k))}</td></tr>`)
            .join('');
        const conns = m.connections || [];
        const connRows = conns.length
            ? conns.map(c => `<tr><td style="padding:2px 14px 2px 0;color:var(--text-secondary);font-family:monospace;">${this._esc(c.ip)}${c.port ? ':' + c.port : ''}</td>`
                + `<td style="padding:2px 0;color:var(--text-secondary);font-variant-numeric:tabular-nums;white-space:nowrap;" title="${this._esc(this.t('vmeter.connUptime', 'connection uptime'))}">${this.t('vmeter.up', 'up')} ${this._span(c.connected_s)}</td></tr>`).join('')
            : `<tr><td style="color:var(--text-secondary);">${this.t('vmeter.noConns', 'no active connections')}</td></tr>`;
        const summary = `:${m.port ?? '—'} · ${this._esc(this.tn('vmeter.sumConns', conns.length, '{n} connections'))}`
            + (m.running ? ` · ${this._esc(this.tn('vmeter.sumReqs', m.requests ?? 0, '{n} requests'))} · ${m.req_rate ?? 0}/s` : '');
        const t = this.t.bind(this);
        const overview = `
            <div style="display:flex;gap:24px 30px;flex-wrap:wrap;font-size:13px;margin-bottom:14px;">
              <div><div style="color:var(--text-secondary);font-size:12px;">${t('vmeter.sourceDevice', 'Source device')}</div><b>${this._esc(devName(m.device))}</b> <span class="dev-chip">${this._esc(m.device)}</span></div>
              ${m.device_fallback ? `<div><div style="color:var(--text-secondary);font-size:12px;">${t('vmeter.fallbackTo', 'Failover to')}</div><b>${this._esc(devName(m.device_fallback))}</b> <span class="dev-chip">${this._esc(m.device_fallback)}</span>${this._fbRouteBadge(m)}</div>` : ''}
              <div><div style="color:var(--text-secondary);font-size:12px;">${this.t('lbl.template', "Template")}</div><b>${mid}</b></div>
              <div><div style="color:var(--text-secondary);font-size:12px;">${this.t('lbl.serving', "Serving")}</div><b>:${m.port ?? '—'}</b> · ${t('vmeter.unitLc', 'unit')} <b>${m.unit_id ?? 1}</b></div>
              <div><div style="color:var(--text-secondary);font-size:12px;">${this.t('lbl.status', "Status")}</div>${badge}</div>
              <div><div style="color:var(--text-secondary);font-size:12px;">${this.t('lbl.throughput', "Throughput")}</div><b>${m.running ? (m.requests ?? 0) : '—'}</b> ${t('vmeter.requestsLc', 'requests')} · <b>${m.running ? (m.req_rate ?? 0) : 0}</b>/s</div>
              <div><div style="color:var(--text-secondary);font-size:12px;">${this.t('lbl.freshness', "Freshness")}</div>${this.t('vmeter.freshness', 'stale after <b>{s}s</b> · <b>{refresh}</b> refresh', { s: m.stale_after_s ?? 15, refresh: this._fmtInterval(m.update_interval_s ?? 1) })}</div>
              ${m.ha_mode === 'balanced' || m.waits_for_active ? `<div><div style="color:var(--text-secondary);font-size:12px;">${t('vmeter.haMode', 'In a high-availability pair')}</div><b>${this._esc(m.ha_mode)}</b>${m.waits_for_active ? ` · ${t('vmeter.waitsActive', 'waits for the active role')}` : ''}</div>` : ''}
              ${m.errors ? `<div style="color:var(--danger-text,#c0392b);"><div style="font-size:12px;">${this.t('lbl.errors', "Errors")}</div><b>${m.errors}</b></div>` : ''}
            </div>
            ${m.last_error ? `<div style="color:var(--warning-text,#c77700);font-size:12.5px;margin-bottom:10px;" title="${this._esc(m.last_error.message || '')}"><i aria-hidden="true" class="bi bi-exclamation-triangle"></i> ${this._esc(m.last_error.kind || '')}${m.last_error.ts ? ` <span style="color:var(--text-secondary);">· ${this._relTime(m.last_error.ts)}</span>` : ''}</div>` : ''}
            <div style="font-size:12.5px;margin-bottom:14px;">
              <div style="color:var(--text-secondary);margin-bottom:4px;"><i aria-hidden="true" class="bi bi-plug"></i> ${t('vmeter.connections', 'Connections ({n})', { n: conns.length })}</div>
              <table>${connRows}</table></div>
            <div style="display:flex;gap:8px;flex-wrap:wrap;">
              <button data-admin class="btn btn-ghost btn-sm" data-vm-editinst="${mid}"><i aria-hidden="true" class="bi bi-sliders"></i> ${t('common.edit', 'Edit')}</button>
              <button data-admin class="btn btn-ghost btn-sm" data-vm-del="${mid}"><i aria-hidden="true" class="bi bi-trash"></i> ${t('common.delete', 'Delete')}</button>
            </div>`;
        const live = prev
            ? `<div style="font-size:13px;"><div style="color:var(--text-secondary);margin-bottom:6px;">${this.t('vmeter.liveSource', 'Source readings')}</div><p class="field-hint" style="margin:0 0 8px;">${this.t('vmeter.liveSourceHint', 'What the source device says, before the template scales and rounds it. What a client was sent is under Logs, at Decode.')}</p><table>${prev}</table></div>`
            : `<p style="color:var(--text-secondary);">${this.t('msg.noLiveValues', "No live values yet.")}</p>`;
        return { badge, summary, overview, live };
    },

    _vmCardHtml(m) {
        const mid = this._esc(m.template);
        const devName = id => ((this._vmAddCtx?.devices || []).find(d => d.id === id)?.name) || id;
        const t = this.t.bind(this);
        const { badge, summary, overview, live } = this._vmCardParts(m);
        return `
        <div class="settings-card vm-acc" data-mid="${mid}" style="margin-bottom:12px;">
          <div class="settings-card-header vm-acc-head" style="display:flex;justify-content:space-between;align-items:center;cursor:pointer;">
            <div class="vm-head-l" role="button" tabindex="0" aria-expanded="false" style="display:flex;align-items:center;gap:10px;min-width:0;">
              <i aria-hidden="true" class="bi bi-chevron-right vm-acc-chev" style="transition:transform .15s ease;color:var(--text-secondary);"></i>
              <h3 style="margin:0;font-size:15px;min-width:0;overflow-wrap:anywhere;"><i aria-hidden="true" class="bi bi-hdd-network"></i> ${this._esc(m.name || m.template)}</h3>
              <span class="dev-chip" title="${t('vmeter.sourceDevice', 'Source device')}"><i aria-hidden="true" class="bi bi-arrow-left-short"></i>${this._esc(devName(m.device))}</span>
              <span class="vm-badge">${badge}</span>
            </div>
            <div class="vm-head-r" style="display:flex;align-items:center;gap:14px;">
              <span class="vm-head-summary" style="font-size:12px;color:var(--text-secondary);font-variant-numeric:tabular-nums;white-space:nowrap;">${summary}</span>
              <label class="toggle-switch" title="${this._esc(this.t('vmeter.enableToggle', 'Enable / disable'))}">
                <input type="checkbox" data-vm="${mid}" aria-label="${this._esc(this.t('vmeter.enableX', 'Enable virtual meter {id}', { id: m.template }))}" ${m.enabled ? 'checked' : ''} ${this._isAdminView() ? '' : 'disabled'}>
                <span class="toggle-slider"></span>
              </label>
            </div>
          </div>
          <div class="settings-card-body vm-acc-body" hidden>
            <div class="config-tabs vm-subtabs" style="margin-bottom:14px;">
              <button class="config-tab active" data-vmsub="overview">${t('vmeter.tab.overview', 'Overview')}</button>
              <button class="config-tab" data-vmsub="live">${t('vmeter.tab.live', 'Live value')}</button>
              <button class="config-tab" data-vmsub="logs">${t('vmeter.tab.logs', 'Logs')}</button>
              <button class="config-tab" data-vmsub="stats">${t('vmeter.tab.stats', 'Stats & Debug')}</button>
            </div>
            <div data-vmsubpanel="overview">${overview}</div>
            <div data-vmsubpanel="live" hidden>${live}</div>
            <div data-vmsubpanel="logs" hidden><div class="vm-log-host"></div></div>
            <div data-vmsubpanel="stats" hidden><div class="vm-stat-host"></div></div>
          </div>
        </div>`;
    },

    // which cards are open, on which tab: a redraw puts them back
    _vmOpenState(el) {
        return {
            tab: el.querySelector('#vmSubtabs .config-main-tab.active')?.dataset.vmtab,
            open: [...el.querySelectorAll('.vm-acc')].filter(c => !c.querySelector('.vm-acc-body').hidden)
                .map(c => [c.dataset.mid, c.querySelector('.vm-subtabs .config-tab.active')?.dataset.vmsub]),
        };
    },

    _vmRestoreState(el, st) {
        if (st.tab && st.tab !== 'meters') this.vmShowTab(st.tab);
        for (const [mid, sub] of st.open) {
            const card = [...el.querySelectorAll('.vm-acc')].find(c => c.dataset.mid === mid);
            if (!card) continue;
            card.querySelector('.vm-acc-body').hidden = false;
            card.querySelector('.vm-head-l').setAttribute('aria-expanded', 'true');
            card.querySelector('.vm-acc-chev').style.transform = 'rotate(90deg)';
            if (sub && sub !== 'overview') this._switchVmSub(card, mid, sub);
        }
    },

    async renderVirtualMeters() {
        const el = document.getElementById('vmetersContent');
        if (!el) return;
        this._vmDrawn = (this._vmDrawn || 0) + 1;     // a refresh already on its way is dropped
        this._vmFollow();
        this._stopVmPolls();                          // re-render → drop stale timers
        const refreshBtn = document.getElementById('vmRefreshBtn');
        if (refreshBtn && !refreshBtn._wired) {
            refreshBtn._wired = true;
            refreshBtn.addEventListener('click', () => this.renderVirtualMeters());
        }
        let data;
        try {
            data = await this._getJson('/api/virtual-meters');
        } catch (e) {
            el.innerHTML = this._loadFailed(this.t('msg.loadVmeters', "Could not load virtual meters."), e);
            return;
        }
        const insts = data.instances || [];
        this._vmInsts = Object.fromEntries(insts.map(i => [i.template, i]));   // for the edit modal
        let templates = [];
        let tplErr = null;
        try { templates = (await this._getJson('/api/virtual-meters/templates')).templates || []; } catch (e) { tplErr = e; }
        // Source devices (Phase 3): a meter re-serves ONE device's live values.
        let devices = [];
        try { devices = (await this._fetchDevices(true)) || []; } catch (e) {}
        const primaryId = this._primaryDeviceId();
        this._vmSigDrawn = this._vmSig(data);
        const configured = new Set(insts.map(i => i.template));
        const pr = data.port_range || {};
        this._vmPortRange = pr;                       // reused by the template editor
        const opts = templates.filter(t => !configured.has(t.id))
            .map(t => `<option value="${this._esc(t.id)}">${this._esc(t.name)}</option>`).join('');
        const noFree = pr.next_free == null;
        const canAdd = opts && !noFree;
        // a disabled button says why — every template in use, or no port left
        const whyNot = noFree
            ? this.t('vmeter.noFreePort', 'No free port in range — widen VMETER_PORT_END.')
            : tplErr
                ? this.t('vmeter.tplFailed', 'The template list could not be loaded: {why}', { why: this._loadWhy(tplErr) })
            : !templates.length
                ? this.t('vmeter.whyNoTpl', 'An instance serves a template — create one first.')
                : this.t('vmeter.whyAllUsed', 'Every template already has an instance — each instance serves its own template; create another one.');
        const portHint = (pr.start != null)
            ? this.t('vmeter.portRange', 'published range {start}–{end}', { start: pr.start, end: pr.end })
              + (pr.used && pr.used.length ? ' · ' + this.t('vmeter.portUsed', 'used: {list}', { list: pr.used.join(', ') }) : '')
            : '';
        // add-instance is a modal now; keep the picker data for it
        this._vmAddCtx = { devices, primaryId, templates, configured, pr };
        const addBar = `
            <div style="display:flex;justify-content:space-between;align-items:center;gap:12px;margin-bottom:14px;flex-wrap:wrap;">
              <span style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;">
              <button data-admin class="btn btn-primary btn-sm" id="vmAddInstanceBtn" ${canAdd ? '' : 'disabled'} title="${this._esc(canAdd ? '' : whyNot)}">
                <i aria-hidden="true" class="bi bi-plus-lg"></i> ${this.t('vmeter.addInstance', 'Add instance')}</button>
              ${canAdd || !insts.length ? '' : `<span class="field-hint">${this._esc(whyNot)}${opts ? '' : ` <a href="#" ${this._act('vmShowTab', ['templates'])}>${this.t('vmeter.newTemplate', 'Create a template')}</a>`}</span>`}
              </span>
              ${portHint ? `<span style="color:var(--text-secondary);font-size:12px;">${noFree ? `<span style="color:#e08e0b;">${this.t('vmeter.noFreePort', 'No free port in range — widen VMETER_PORT_END.')}</span> ` : ''}${portHint}</span>` : ''}
            </div>`;
        // say what to do FIRST: an instance needs a template, and the button
        // stays disabled until one exists that is not already in use
        const noTpl = !templates.length || !opts;
        const cards = !insts.length
            ? (noTpl
                ? this._emptyState({ icon: 'bi-broadcast', title: this.t('vmeter.noneTitle', 'No virtual meters yet'),
                    body: this.t('vmeter.needTemplateBody', 'A virtual meter serves a register map you define. First make one on the Templates tab — which registers, from which device values — then add an instance here.'),
                    actionHtml: `<button type="button" class="btn btn-secondary btn-sm" data-admin ${this._act('vmShowTab', ['templates'])}><i aria-hidden="true" class="bi bi-arrow-right"></i> ${this.t('vmeter.goTemplates', 'Open Templates')}</button>` })
                : this._emptyState({ icon: 'bi-broadcast', title: this.t('vmeter.noneTitle', 'No virtual meters yet'),
                    // never "use Add instance" while that button is disabled:
                    // a template is there, so what blocks it is the port range
                    body: canAdd
                        ? this.t('vmeter.noneConfigured', 'No virtual meters configured. Use “Add instance”.')
                        : this.t('vmeter.noneNoPort', '“Add instance” is unavailable: every port of the published range is in use. Widen VMETER_PORT_END (and publish the new ports), then add an instance here.') }))
            : insts.map(m => this._vmCardHtml(m)).join('');
        // ── Templates section (define / edit / delete) ──
        const tmplCards = templates.map(t => `
            <div class="settings-card" style="margin-bottom:10px;">
              <div class="settings-card-body" style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:12px;">
                <div style="flex:1 1 220px;min-width:0;overflow-wrap:anywhere;"><b>${this._esc(t.name)}</b><br>
                  <span style="color:var(--text-secondary);font-size:12px;">id <code>${this._esc(t.id)}</code> · ${this._esc(t.kind)} · ${t.registers} ${this._esc(this.t('vmeter.measurements', 'measurements'))}</span></div>
                <div style="display:flex;flex-wrap:wrap;gap:8px;">
                  <button data-admin class="btn btn-ghost btn-sm" data-vm-edit="${this._esc(t.id)}"><i aria-hidden="true" class="bi bi-pencil"></i> ${this.t('common.edit', 'Edit')}</button>
                  <button class="btn btn-ghost btn-sm" data-vm-export="${this._esc(t.id)}" ${this._ib(this.t('templates.exportOne', 'Export template'), t.name || t.id)}><i aria-hidden="true" class="bi bi-download"></i></button>
                  <button data-admin class="btn btn-ghost btn-sm" data-vm-tpldel="${this._esc(t.id)}" ${this._ib(this.t('common.delete', 'Delete'), t.name || t.id)}><i aria-hidden="true" class="bi bi-trash"></i></button>
                </div>
              </div>
            </div>`).join('');
        const tmplSection = `
              <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;">
                <h3 style="margin:0;"><i aria-hidden="true" class="bi bi-diagram-3"></i> ${this.t('vmeter.templates', 'Templates')}</h3>
                <div style="display:flex;gap:8px;">
                  <button data-admin class="btn btn-ghost btn-sm" id="vmImportBtn"><i aria-hidden="true" class="bi bi-upload"></i> ${this.t('common.import', 'Import')}</button>
                  <button data-admin class="btn btn-primary btn-sm" id="vmNewTplBtn"><i aria-hidden="true" class="bi bi-plus-lg"></i> ${this.t('vmeter.newTplBtn', 'New template')}</button>
                </div>
              </div>
              <p style="color:var(--text-secondary);font-size:12.5px;margin:0 0 10px;">${this.t('vmeter.templatesLead', 'Map a device\'s live measurements into the layout a consumer expects. Editing a template that an instance uses reloads it live. Export shares a template as YAML; Import validates before saving.')}</p>
              <input type="file" id="vmImportFile" accept=".yaml,.yml" style="display:none;">
              ${tmplCards || `<p style="color:var(--text-secondary);">${this.t('msg.noTemplatesYet', "No templates yet.")}</p>`}`;
        const kept = this._vmOpenState(el);
        el.innerHTML = `
            <style>
              .vm-log-row{cursor:pointer;}
              .vm-log-row:hover{background:rgba(59,130,246,.08);}
              .vm-log-row.active{background:rgba(59,130,246,.16);}
              .vm-log-row.err{background:rgba(192,57,43,.06);}
              .vm-log-row .vm-view{opacity:0;color:#3b82f6;font-weight:600;white-space:nowrap;transition:opacity .1s;}
              .vm-log-row:is(:hover,:focus-within,.active) .vm-view{opacity:1;}
              @media (hover:none){.vm-log-row .vm-view{opacity:1;}}
            </style>
            <div class="config-main-tabs" id="vmSubtabs">
              <button class="config-main-tab active" data-vmtab="meters"><i aria-hidden="true" class="bi bi-hdd-network"></i> ${this.t('vmeter.tab.meters', 'Meters')}</button>
              <button class="config-main-tab" data-vmtab="templates"><i aria-hidden="true" class="bi bi-diagram-3"></i> ${this.t('vmeter.tab.templates', 'Templates')}</button>
            </div>
            <div data-vmpanel="meters">${addBar}${cards}</div>
            <div data-vmpanel="templates" hidden>${tmplSection}</div>`;
        this._wireVmSubtabs(el);
        this._wireVmMeterCards(el);
        // wire template editor buttons
        const newTplBtn = document.getElementById('vmNewTplBtn');
        if (newTplBtn) newTplBtn.addEventListener('click', () => this.openTemplateEditor(null));
        el.querySelectorAll('button[data-vm-edit]').forEach(b =>
            b.addEventListener('click', () => this.openTemplateEditor(b.dataset.vmEdit)));
        el.querySelectorAll('button[data-vm-tpldel]').forEach(b =>
            b.addEventListener('click', () => this.deleteTemplate(b.dataset.vmTpldel)));
        el.querySelectorAll('button[data-vm-export]').forEach(b =>
            b.addEventListener('click', () => this.exportTemplate(b.dataset.vmExport)));
        // wire import (file picker → POST yaml)
        const importBtn = document.getElementById('vmImportBtn');
        const importFile = document.getElementById('vmImportFile');
        if (importBtn && importFile) {
            importBtn.addEventListener('click', () => importFile.click());
            importFile.addEventListener('change', () => this.importTemplate(importFile));
        }
        // add-instance → modal
        const addBtn = document.getElementById('vmAddInstanceBtn');
        if (addBtn) addBtn.addEventListener('click', () => this.openAddInstanceModal());
        this._vmRestoreState(el, kept);
    },

    // Wire the meter accordions: expand/collapse, per-meter sub-tabs
    // (Overview/Live/Logs/Stats), enable toggle, edit + delete.
    _wireVmMeterCards(el) {
        el.querySelectorAll('.vm-acc').forEach(card => {
            const mid = card.dataset.mid;
            const head = card.querySelector('.vm-acc-head');
            const lead = card.querySelector('.vm-head-l');
            const body = card.querySelector('.vm-acc-body');
            const chev = card.querySelector('.vm-acc-chev');
            const toggle = () => {
                const opening = body.hidden;
                body.hidden = !opening;
                lead.setAttribute('aria-expanded', String(opening));
                if (chev) chev.style.transform = opening ? 'rotate(90deg)' : '';
                if (!opening) this._stopVmPolls();       // collapsed → stop its pollers
            };
            head.addEventListener('click', (e) => { if (!e.target.closest('.vm-head-r')) toggle(); });
            // the part that opens it is a button of its own, beside the switch: a key on the
            // switch is the switch's (UI-11)
            lead.addEventListener('keydown', (e) => {
                if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); toggle(); }
            });
            // per-meter sub-tabs
            card.querySelectorAll('.vm-subtabs .config-tab').forEach(tab => {
                tab.addEventListener('click', () => this._switchVmSub(card, mid, tab.dataset.vmsub));
            });
            // enable / disable toggle
            const cb = card.querySelector('input[data-vm]');
            // disabling one is a write to what reads it: the meter stops
            // answering, and a Victron ESS reading it as its grid meter loses it
            if (cb) cb.addEventListener('change', async () => {
                const on = cb.checked;
                if (!on && !await this.confirmAction({
                    title: this.t('vmeter.disableTitle', 'Disable virtual meter {id}', { id: mid }),
                    message: this.t('vmeter.disableConfirm',
                        'It stops answering on port {port}. Anything reading it as its meter (a Victron ESS, a Fronius inverter) loses it and falls back to its own fail-safe.',
                        { port: (this._vmInsts || {})[mid]?.port ?? '—' }),
                    confirmLabel: this.t('vmeter.disable', 'Disable'),
                })) { cb.checked = true; return; }
                // what reads that port starts to act on it at once
                if (on && !await this.confirmAction({
                    title: this.t('vmeter.enableTitle', 'Enable virtual meter {id}', { id: mid }), careful: true,
                    message: this.t('vmeter.enableConfirm', 'It starts answering on port {port}. Anything set to read it (a Victron ESS, a Fronius inverter) begins to use its values at once.',
                        { port: (this._vmInsts || {})[mid]?.port ?? '—' }),
                    confirmLabel: this.t('vmeter.enable', 'Enable'),
                })) { cb.checked = false; return; }
                cb.disabled = true;
                this._vmDrawn++;                          // a refresh asked before this one is old
                try {
                    const r = await fetch(`/api/virtual-meters/${encodeURIComponent(mid)}/toggle?on=${on}`, { method: 'POST' });
                    const d = await r.json().catch(() => ({}));
                    if (!r.ok) {
                        // the switch shows what the meter is, not what was asked
                        cb.checked = !on;
                        if (r.status !== 403) this.showToast('error', this.t('toast.toggleFailed', 'Toggle failed'),
                            `${mid}: ${this._respError(r, d)}`);
                    } else {
                        const now = d.enabled ?? on;
                        cb.checked = !!now;               // what the meter is, by the server's answer
                        this.showToast('success', this.t('toast.vmeter', 'Virtual meter'),
                            `${mid} ${now ? this.t('vmeter.enabledLc', 'enabled') : this.t('vmeter.disabledLc', 'disabled')}`);
                    }
                } catch (e) { cb.checked = !on; this.showToast('error', this.t('toast.toggleFailed', 'Toggle failed'), mid); }
                finally { cb.disabled = !this._isAdminView(); }
                setTimeout(() => this.renderVirtualMeters(), 1200);
            });
            // overview edit + delete
            card.querySelectorAll('button[data-vm-editinst]').forEach(b =>
                b.addEventListener('click', () => this.openEditInstance(mid)));
            card.querySelectorAll('button[data-vm-del]').forEach(b =>
                b.addEventListener('click', () => this.openDeleteInstanceModal(mid)));
        });
    },

    _switchVmSub(card, mid, name) {
        card.querySelectorAll('.vm-subtabs .config-tab').forEach(t =>
            t.classList.toggle('active', t.dataset.vmsub === name));
        card.querySelectorAll('[data-vmsubpanel]').forEach(p =>
            p.hidden = p.dataset.vmsubpanel !== name);
        this._stopVmPolls();                          // one active poller at a time
        if (name === 'logs') this.renderVmLogs(mid, card.querySelector('.vm-log-host'));
        else if (name === 'stats') this.renderVmStats(mid, card.querySelector('.vm-stat-host'));
    },

    // ── Add-instance modal (source device / template / port / unit) ───────
    openAddInstanceModal() {
        const ctx = this._vmAddCtx || {};
        const devices = ctx.devices || [];
        const primaryId = ctx.primaryId;
        const templates = (ctx.templates || []).filter(t => !(ctx.configured || new Set()).has(t.id));
        const pr = ctx.pr || {};
        const html = (id, opts) => { const e = document.getElementById(id); if (e) e.innerHTML = opts; };
        html('vmAddTemplate', templates.length
            ? templates.map(t => `<option value="${this._esc(t.id)}">${this._esc(t.name)} · ${t.registers} ${this._esc(this.t('vmeter.measurements', 'measurements'))}</option>`).join('')
            : `<option value="">${this._esc((ctx.templates || []).length
                ? this.t('vmeter.allTplUsed', '— every template already has an instance —')
                : this.t('vmeter.noTplYet', '— no templates yet: create one on the Templates tab —'))}</option>`);
        this._vmFillInstanceFields('vmAdd', devices, {
            device: primaryId, device_fallback: '', port: pr.next_free ?? '', unit_id: 1,
            stale_after_s: 15, update_interval_s: 1, on_stale: 'legacy', quality_block: false,
            ha_mode: 'failover', max_hold_s: 30 }, pr);
        const fb = document.getElementById('vmAddFeedback');
        if (fb) { fb.textContent = ''; fb.className = 'save-feedback'; }
        this._vmAddPr = pr;
        this.openModal('vmAddInstanceModal');
    },

    // ── the fields Add and Edit share: one form, filled the same way and read
    // the same way (Add lacked the refresh, the stale limit and the HA mode)
    _vmInstanceFieldsHtml(px) {
        const t = (k, d) => this._esc(this.t(k, d));
        const hint = (k, d) => `<div class="field-hint">${t(k, d)}</div>`;
        return `
            <div class="form-group">
                <label class="form-label" for="${px}Device">${t('vmeter.sourceDevice', 'Source device')}</label>
                <select id="${px}Device" class="input"></select>
                ${hint('vmeter.whichDevice', "Which device's live values this meter re-serves.")}
            </div>
            <div class="form-group">
                <label class="form-label" for="${px}Fallback">${t('vmeter.fallbackDevice', 'Secondary source device (failover)')}</label>
                <select id="${px}Fallback" class="input"></select>
                ${hint('vmeter.fallbackHint', 'Optional. If the source device goes stale, each register transparently falls back to this twin device (same canonical field). Recovers to the source the moment it returns. Pick a device on a DIFFERENT physical path for real redundancy. Energy counters never switch: they keep their last value for as long as the source device is silent, so do not bill by them during an outage.')}
            </div>
            <div class="form-row">
                <div class="form-group">
                    <label class="form-label" for="${px}Port">${t('lbl.port', 'Port')}</label>
                    <input type="number" id="${px}Port" class="input">
                    <div class="field-hint" id="${px}PortHint"></div>
                </div>
                <div class="form-group">
                    <label class="form-label" for="${px}Unit">${t('lbl.unitId', 'Unit ID')}</label>
                    <input type="number" id="${px}Unit" class="input" min="0" max="255" step="1">
                </div>
            </div>
            <div class="form-row">
                <div class="form-group">
                    <label class="form-label" for="${px}Stale">${t('vmeter.staleAfter', 'Stale after (s)')}</label>
                    <input type="number" id="${px}Stale" class="input" min="1" step="1">
                    ${hint('vmeter.staleAfterHint', 'A source older than this stops the meter (fail-safe).')}
                </div>
                <div class="form-group">
                    <label class="form-label" for="${px}Interval">${t('vmeter.refreshInterval', 'Refresh (s)')}</label>
                    <input type="number" id="${px}Interval" class="input" min="0.1" max="3600" step="0.05">
                    ${hint('vmeter.refreshIntervalHint', 'How often the meter re-samples its source (0.1 to 3600).')}
                </div>
            </div>
            <div class="form-group">
                <label class="form-label" for="${px}OnStale">${t('vmeter.onStale', 'Stale-source policy (composite)')}</label>
                <select id="${px}OnStale" class="input">
                    <option value="legacy">${t('vmeter.onStaleLegacy', 'legacy — one watchdog for the whole meter (single-source default)')}</option>
                    <option value="fail">${t('vmeter.onStaleFail', 'fail — refuse reads touching a stale register (Modbus exception)')}</option>
                    <option value="sentinel">${t('vmeter.onStaleSentinel', 'sentinel — serve SunSpec N/A (float NaN, int 0x8000…)')}</option>
                    <option value="hold">${t('vmeter.onStaleHold', 'hold — keep last value up to a cap, then fail')}</option>
                </select>
                ${hint('vmeter.onStaleHint', 'For multi-source (device.register) maps choose fail or sentinel — absence is never served as 0.')}
            </div>
            <div class="form-group" id="${px}HoldWrap" style="display:none;">
                <label class="form-label" for="${px}MaxHold">${t('vmeter.maxHold', 'Max hold (s)')}</label>
                <input type="number" id="${px}MaxHold" class="input" min="1" step="1">
            </div>
            <div class="form-group">
                <label class="form-label" style="display:flex;align-items:center;gap:8px;">
                    <input type="checkbox" id="${px}Quality">
                    <span>${t('vmeter.qualityBlock', 'In-band quality block (registers 61440–61447)')}</span>
                </label>
                ${hint('vmeter.qualityBlockHint', 'Read-only block a Modbus consumer can poll to judge data quality: format version, state (1 ok / 2 degraded / 3 stale), fresh/stale/missing row counts, age of the newest fresh value (u32 s). All big-endian, no floats. Addresses between the meter map and 61440 still answer illegal-address.')}
            </div>
            <div class="form-group">
                <label class="form-label" for="${px}HaMode">${t('vmeter.haMode', 'In a high-availability pair')}</label>
                <select id="${px}HaMode" class="input">
                    <option value="failover">${t('vmeter.haFailover', 'failover — only the active gateway serves it (behind the load balancer, its address moves)')}</option>
                    <option value="balanced">${t('vmeter.haBalanced', "balanced — both serve it, the standby from its copy of the partner's values")}</option>
                </select>
                ${hint('vmeter.haModeHint', "Only matters with the high-availability module. Balanced: a client may read either gateway; the standby's values are its last copy, as fresh as the copy (the stale-after limit still applies).")}
            </div>`;
    },

    _vmFillInstanceFields(px, devices, m, pr) {
        const host = document.getElementById(`${px}Fields`);
        if (host) host.innerHTML = this._vmInstanceFieldsHtml(px);
        const set = (id, v) => { const e = document.getElementById(px + id); if (e) e.value = v ?? ''; };
        const dev = document.getElementById(`${px}Device`);
        if (dev) dev.innerHTML = (devices || []).map(d =>
            `<option value="${this._esc(d.id)}" ${d.id === m.device ? 'selected' : ''}>${this._esc(d.name || d.id)}</option>`).join('');
        this._wireFallbackSelect(`${px}Device`, `${px}Fallback`, devices, m.device_fallback || '');
        this._pickDevice(`${px}Device`);
        this._pickDevice(`${px}Fallback`);
        set('Port', m.port);
        const port = document.getElementById(`${px}Port`);
        if (port && pr && pr.start != null) { port.min = pr.start; port.max = pr.end; }
        const ph = document.getElementById(`${px}PortHint`);
        if (ph) ph.textContent = pr && pr.start != null
            ? this.t('vmeter.portRange', 'published range {start}–{end}', { start: pr.start, end: pr.end }) : '';
        set('Unit', m.unit_id ?? 1);
        set('Stale', m.stale_after_s ?? 15);
        set('Interval', m.update_interval_s ?? 1);
        set('OnStale', m.on_stale || 'legacy');
        set('MaxHold', m.max_hold_s ?? 30);
        set('HaMode', m.ha_mode || 'failover');
        const q = document.getElementById(`${px}Quality`);
        if (q) q.checked = !!m.quality_block;
        this._wireHoldToggle(`${px}OnStale`, `${px}HoldWrap`);
        this._markRequired(['vmAddTemplate', `${px}Device`, `${px}Port`, `${px}Unit`]);
    },

    // {values, error}: the shared fields as the API takes them; error names
    // the first field that cannot be sent (a unit of 0 stays 0)
    _vmInstanceRead(px) {
        const el = id => document.getElementById(px + id);
        const num = id => { const v = (el(id) || {}).value; return v === '' || v == null ? undefined : Number(v); };
        const values = {
            device: el('Device')?.value || '',
            // always sent (possibly '') so clearing the fallback persists
            device_fallback: el('Fallback')?.value || '',
            port: num('Port'), unit_id: num('Unit'),
            stale_after_s: num('Stale'), update_interval_s: num('Interval'),
            on_stale: el('OnStale')?.value || 'legacy',
            quality_block: !!el('Quality')?.checked,
            ha_mode: el('HaMode')?.value || 'failover',
            max_hold_s: num('MaxHold'),
        };
        const t = (k, d, p) => this.t(k, d, p);
        let error = '';
        if (!Number.isInteger(values.unit_id) || values.unit_id < 0 || values.unit_id > 255)
            error = t('vmeter.badUnit', 'Unit ID: a whole number from 0 to 255.');
        else if (values.update_interval_s !== undefined && !(values.update_interval_s >= 0.1 && values.update_interval_s <= 3600))
            error = t('vmeter.badInterval', 'Refresh: from 0.1 to 3600 seconds.');
        else if (values.stale_after_s !== undefined && !(values.stale_after_s > 0))
            error = t('vmeter.badStale', 'Stale after: a number of seconds above 0.');
        // a number that was there and is emptied is not sent, so the old one would stay: said, not "updated"
        const now = px === 'vmEdit' && (this._vmInsts || {})[document.getElementById('vmEditInstTemplate')?.value];
        const emptied = now && !error && [['Port', 'port'], ['Stale', 'stale_after_s'], ['Interval', 'update_interval_s'], ['MaxHold', 'max_hold_s']]
            .find(([id, key]) => now[key] != null && values[key] === undefined && el(id)?.offsetParent);
        if (emptied) {
            error = t('vmeter.emptied', '{field}: it cannot be empty (it was {v}).', { field: document.querySelector(`label[for="${px}${emptied[0]}"]`)?.textContent.trim() || emptied[0], v: now[emptied[1]] });
            el(emptied[0]).focus();
        }
        return { values, error };
    },

    // show the max-hold field only when the hold policy is selected
    _wireHoldToggle(selId, wrapId) {
        const sel = document.getElementById(selId);
        const wrap = document.getElementById(wrapId);
        if (!sel || !wrap) return;
        const upd = () => { wrap.style.display = sel.value === 'hold' ? '' : 'none'; };
        sel.onchange = upd;
        upd();
    },

    // Live routing badge for a meter's failover: how many registers are being
    // served from the fallback right now (warn) vs all on primary (ok).
    _fbRouteBadge(m) {
        const routes = m.failover || [];
        if (!m.running || !routes.length) return '';
        const onFb = routes.filter(r => r.active && !r.on_primary).length;
        if (onFb > 0) return ` <span class="sink-pill warn" title="${this._esc(this.t('vmeter.onFallbackTip', '{n} of {all} values are served from the failover device now', { n: onFb, all: routes.length }))}">⇢ ${onFb}/${routes.length} ${this._esc(this.t('vmeter.onFallback', 'on the failover device'))}</span>`;
        const bound = routes.filter(r => r.active).length;
        return bound ? ` <span class="sink-pill" title="${this._esc(this.t('vmeter.onPrimaryTip', 'Every value comes from the source device ({all})', { all: routes.length }))}">✓ ${this._esc(this.t('vmeter.onPrimary', 'on the source device'))}</span>` : '';
    },

    // Options for a failover-device <select>: "(none)" + every device EXCEPT the
    // currently chosen source (a meter can't fail over to itself).
    _fallbackOptions(devices, selectedId, excludeId) {
        return `<option value="" ${!selectedId ? 'selected' : ''}>${this.t('vmeter.fbNone', '— none (single source) —')}</option>`
            + (devices || []).filter(d => d.id !== excludeId)
                .map(d => `<option value="${this._esc(d.id)}" ${d.id === selectedId ? 'selected' : ''}>${this._esc(d.name || d.id)}</option>`)
                .join('');
    },

    // Populate a failover-device select and keep it in sync with its source-device
    // select (the source is excluded, and switching source that matches the
    // current fallback falls the fallback back to "none").
    _wireFallbackSelect(devSelId, fbSelId, devices, selectedFb) {
        const devSel = document.getElementById(devSelId);
        const fbSel = document.getElementById(fbSelId);
        if (!fbSel) return;
        const rebuild = () => {
            const src = devSel ? devSel.value : '';
            const keep = fbSel.value || selectedFb || '';
            fbSel.innerHTML = this._fallbackOptions(devices, keep, src);
        };
        rebuild();
        if (devSel) devSel.onchange = rebuild;     // assignment (no listener stacking)
    },

    async submitAddInstance(btn) {
        const template = document.getElementById('vmAddTemplate').value;
        const { values, error } = this._vmInstanceRead('vmAdd');
        const pr = this._vmAddPr || {};
        const fb = document.getElementById('vmAddFeedback');
        const say = msg => { if (fb) { fb.textContent = msg; fb.className = 'save-feedback err'; } };
        if (!template) { say(this.t('vmeter.pickTemplate', 'Pick a template.')); return; }
        if (pr.start != null && !(values.port >= pr.start && values.port <= pr.end)) {
            say(this.t('vmeter.portOutOfRange', 'Port must be in {start}–{end}.', { start: pr.start, end: pr.end })); return;
        }
        if (error) { say(error); return; }
        if (btn) btn.disabled = true;
        try {
            const r = await fetch('/api/virtual-meters', {
                method: 'POST', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ template, enabled: false, ...values,
                                       max_hold_s: values.max_hold_s ?? 30 }),
            });
            if (r.ok) {
                this.showToast('success', this.t('toast.vmeter', 'Virtual meter'), `${template} ${this.t('toast.addedLc', 'added')}`);
                this.closeModal('vmAddInstanceModal');
            } else {
                say(this._respError(r, await r.json().catch(() => ({}))));
                return;
            }
        } catch (e) { if (fb) { fb.textContent = e.message; fb.className = 'save-feedback err'; } return; }
        finally { if (btn) btn.disabled = false; }
        setTimeout(() => this.renderVirtualMeters(), 600);
    },

    // ── Delete instance: typed confirm (its id) ───────────────────────────
    async openDeleteInstanceModal(template) {
        if (!await this.confirmAction({
            title: this.t('vmeter.delete.title', 'Delete virtual meter {id}', { id: template }),
            message: this.t('vmeter.delete.body',
                'It stops and is removed. Any connected consumer (Victron / Fronius) drops to its own grid-loss fail-safe.'),
            confirmLabel: this.t('common.delete', 'Delete'), danger: true, typed: template,
            submit: async () => {
                const r = await fetch(`/api/virtual-meters/${encodeURIComponent(template)}`, { method: 'DELETE' });
                if (r.ok) return null;
                const d = await r.json().catch(() => ({}));
                return this._respError(r, d);
            },
        })) return;
        this.showToast('success', this.t('toast.vmeter', 'Virtual meter'), `${template} ${this.t('toast.removedLc', 'removed')}`);
        setTimeout(() => this.renderVirtualMeters(), 600);
    },

    openEditInstance(template) {
        const m = (this._vmInsts || {})[template];
        if (!m) { this.showToast('error', this.t('toast.edit', 'Edit'), `${this.t('toast.unknownInstance', 'unknown instance')} ${template}`); return; }
        const pr = this._vmPortRange || {};
        const set = (id, v) => { const e = document.getElementById(id); if (e) e.value = v; };
        document.getElementById('vmEditInstName').textContent = m.name || template;
        set('vmEditInstTemplate', template);
        const devices = (this._vmAddCtx && this._vmAddCtx.devices) || this._devices || [];
        this._vmFillInstanceFields('vmEdit', devices, m, pr);
        this.openModal('vmEditInstanceModal');
    },

    async saveEditInstance() {
        const template = document.getElementById('vmEditInstTemplate').value;
        const { values: body, error } = this._vmInstanceRead('vmEdit');
        if (error) { this.showToast('error', this.t('toast.updateFailed', 'Update failed'), error); return; }
        const mine = this._here('vmEditInstanceModal');
        try {
            const r = await fetch(`/api/virtual-meters/${encodeURIComponent(template)}`, {
                method: 'PATCH', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(body) });
            const d = await r.json().catch(() => ({}));
            if (r.ok) {
                this.showToast('success', this.t('toast.instanceUpdated', 'Instance updated'), `${template}${d.restarted ? ` · ${this.t('vmeter.restartedLc', 'restarted')}` : ''}`);
                if (mine()) this.closeModal('vmEditInstanceModal');
            } else {
                this.showToast('error', this.t('toast.updateFailed', 'Update failed'), this._respError(r, d));
                return;
            }
        } catch (e) { this.showToast('error', this.t('toast.updateFailed', 'Update failed'), this._loadWhy(e)); return; }
        setTimeout(() => this.renderVirtualMeters(), 700);
    },

    // ── Virtual-meter sub-tabs (Meters / Templates / Logs / Stats) ──────────
    _wireVmSubtabs(el) {
        const tabs = el.querySelectorAll('#vmSubtabs .config-main-tab');
        const show = (name) => {
            tabs.forEach(t => t.classList.toggle('active', t.dataset.vmtab === name));
            el.querySelectorAll('[data-vmpanel]').forEach(p => { p.hidden = p.dataset.vmpanel !== name; });
            this._stopVmPolls();                      // leaving Meters → stop any per-meter poller
        };
        tabs.forEach(t => t.addEventListener('click', () => show(t.dataset.vmtab)));

    },

    _stopVmPolls() {
        if (this._vmLogTimer) { clearInterval(this._vmLogTimer); this._vmLogTimer = null; }
        if (this._vmStatTimer) { clearInterval(this._vmStatTimer); this._vmStatTimer = null; }
    },

    async exportTemplate(id) {
        try {
            const r = await fetch(`/api/virtual-meters/template/${encodeURIComponent(id)}/export`);
            if (!r.ok) { this.showToast('error', this.t('toast.exportFailed', 'Export failed'), id); return; }
            const d = await r.json();
            const blob = new Blob([d.yaml], { type: 'text/yaml' });
            const a = document.createElement('a');
            a.href = URL.createObjectURL(blob); a.download = d.filename || `${id}.yaml`;
            document.body.appendChild(a); a.click(); a.remove();
            URL.revokeObjectURL(a.href);
            this.showToast('success', this.t('toast.exported', 'Exported'), d.filename || id);
        } catch (e) { this.showToast('error', this.t('toast.exportFailed', 'Export failed'), id); }
    },

    async importTemplate(fileInput) {
        const f = fileInput.files && fileInput.files[0];
        if (!f) return;
        fileInput.value = '';
        let text;
        try { text = await f.text(); } catch (e) { this.showToast('error', this.t('toast.readFailed', 'Read failed'), f.name); return; }
        const post = (overwrite) => fetch('/api/virtual-meters/templates/import', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ yaml: text, overwrite })
        });
        try {
            let r = await post(false);
            if (r.status === 409 && !(await r.clone().json().catch(() => ({}))).detail?.config_blocked) {
                if (!await this.confirmAction({
                    title: this.t('vmeter.overwriteTitle', 'Overwrite template?'),
                    message: this.t('vmeter.overwriteConfirm', 'A template with this id already exists. Importing replaces it.'),
                    confirmLabel: this.t('devtpl.overwrite', 'Overwrite'), danger: true,
                })) return;
                r = await post(true);
            }
            const d = await r.json().catch(() => ({}));
            if (r.ok) { this.showToast('success', this.t('toast.imported', 'Imported'), `${d.id} · ${d.registers} ${this.t('templates.measurements', 'measurements')}`); this._afterVmTemplateChange(); }
            else this.showToast('error', this.t('toast.importFailed', 'Import failed'), this._respError(r, d));
        } catch (e) { this.showToast('error', this.t('toast.importFailed', 'Import failed'), f.name); }
    },

    async renderVmLogs(mid, host) {
        if (!host) return;
        const id = mid;
        // build the logs UI inside the meter's Logs sub-panel (once)
        if (!host._built) {
            host._built = true;
            host.innerHTML = `
              <div style="display:flex;gap:10px;align-items:center;margin-bottom:12px;flex-wrap:wrap;">
                <label style="display:flex;align-items:center;gap:6px;font-size:13px;color:var(--text-secondary);">
                  <input type="checkbox" class="vm-log-live" checked> ${this._esc(this.t('vmeter.followLive', 'live'))}</label>
                <span class="vm-log-meta" style="color:var(--text-secondary);font-size:12.5px;margin-left:auto;"></span>
              </div>
              <div style="display:flex;gap:14px;align-items:flex-start;flex-wrap:wrap;">
                <div class="vm-log-content" style="flex:2 1 380px;min-width:320px;"></div>
                <aside class="vm-decode-panel" style="flex:1 1 320px;min-width:300px;position:sticky;top:8px;align-self:flex-start;"></aside>
              </div>`;
        }
        const out = host.querySelector('.vm-log-content');
        const meta = host.querySelector('.vm-log-meta');
        const live = host.querySelector('.vm-log-live');
        const panel = host.querySelector('.vm-decode-panel');
        this._vmDecodeSel = null;
        if (panel) panel.innerHTML = `<div class="settings-card" style="padding:16px;color:var(--text-secondary);">
            <div style="font-size:13px;margin-bottom:4px;"><i aria-hidden="true" class="bi bi-braces"></i> ${this.t('vmeter.decode', 'Decode')}</div>
            <div style="font-size:12.5px;line-height:1.5;">${this.t('vmeter.decodeHint', 'Press Decode on any row on the left: raw words, the value, and the source variable each maps to.')}</div></div>`;
        if (!out._decodeWired) {                  // delegated: click a row → decode in side panel
            out._decodeWired = true;
            out.addEventListener('click', (e) => {
                const row = e.target.closest('.vm-log-row');
                if (!row) return;
                out.querySelectorAll('.vm-log-row.active').forEach(r => r.classList.remove('active'));
                row.classList.add('active');
                this._vmDecodeSel = { addr: +row.dataset.addr, count: +row.dataset.count };
                this.renderDecodeInto(id, this._vmDecodeSel.addr, this._vmDecodeSel.count, panel);
            });
        }
        if (live && !live._wired) { live._wired = true; live.addEventListener('change', () => this.renderVmLogs(mid, host)); }
        const load = async () => {
            if (document.hidden) return;          // don't poll a backgrounded tab
            let d;
            try { d = await (await fetch(`/api/virtual-meters/${encodeURIComponent(id)}/stats?limit=200`)).json(); }
            catch (e) { out.innerHTML = `<p style="color:var(--danger-text,#c0392b);">${this.t('msg.couldNotLoad', "Could not load.")}</p>`; return; }
            if (d.error) { out.innerHTML = `<p style="color:var(--text-secondary);">${this._esc(d.error)}</p>`; return; }
            if (meta) meta.textContent = `${this.t('vmeter.logMeta', '{total} requests · {errors} errors · port {port}, unit {unit}', { total: d.total, errors: d.errors, port: d.port, unit: d.unit_id })}`;
            const qs = (d.queries || []).slice().reverse();
            const rows = qs.map(q => {
                const ms = String(Math.floor((q.ts % 1) * 1000)).padStart(3, '0');
                const t = new Date(q.ts * 1000).toLocaleTimeString(this._loc(), { hour12: false }) + '.' + ms;
                const resp = q.resp ? q.resp.slice(0, 6).join(' ') + (q.count > 6 ? ' …' : '') : '—';
                const res = q.err ? '<span style="color:var(--danger-text,#c0392b);font-weight:600;">EXC</span>'
                                  : '<span style="color:var(--success-text);">OK</span>';
                return `<tr class="vm-log-row${q.err ? ' err' : ''}" data-ts="${q.ts}" data-addr="${q.addr}" data-count="${q.count}" style="border-bottom:1px solid var(--border-light);">
                  <td style="padding:3px 10px 3px 0;color:var(--text-secondary);font-variant-numeric:tabular-nums;">${t}</td>
                  <td style="padding:3px 10px 3px 0;">FC${q.fc}</td>
                  <td style="padding:3px 10px 3px 0;font-variant-numeric:tabular-nums;">${q.addr}</td>
                  <td style="padding:3px 10px 3px 0;font-variant-numeric:tabular-nums;">${q.count}</td>
                  <td style="padding:3px 10px 3px 0;">${res}</td>
                  <td style="padding:3px 10px 3px 0;color:var(--text-secondary);font-variant-numeric:tabular-nums;">${q.lat_us}µs</td>
                  <td style="padding:3px 10px 3px 0;font-family:monospace;font-size:12px;color:var(--text-secondary);">${this._esc(resp)}</td>
                  <td style="padding:3px 0;text-align:right;"><button type="button" class="btn btn-ghost btn-sm vm-view" aria-label="${this._esc(this.t('vmeter.decodeRow', 'Decode this read'))} · ${t} · ${q.addr}">${this._esc(this.t('vmeter.decode', 'Decode'))}</button></td></tr>`;
            }).join('');
            // redrawn every 2 s: the reader's place and the button under the keyboard stay
            const top = out.firstElementChild?.scrollTop || 0;
            const held = document.activeElement?.closest?.('.vm-log-row');
            const heldTs = held && out.contains(held) ? held.dataset.ts : null;
            out.innerHTML = `<div style="max-height:62vh;overflow:auto;">
              <table style="width:100%;min-width:560px;font-size:12.5px;border-collapse:collapse;">
                <thead><tr style="text-align:left;color:var(--text-secondary);border-bottom:2px solid var(--border);position:sticky;top:0;background:var(--bg-secondary);">
                  <th style="padding:4px 10px 4px 0;">${this.t('lbl.time', 'Time')}</th><th>FC</th><th>${this.t('lbl.address', 'Address')}</th><th>${this.t('vmeter.colCount', 'Count')}</th><th>${this.t('vmeter.colResult', 'Result')}</th><th>${this.t('vmeter.colLatency', 'Latency')}</th><th>${this.t('vmeter.colResponse', 'Response')}</th><th><span class="sr-only">${this.t('vmeter.decode', 'Decode')}</span></th>
                </tr></thead><tbody>${rows || `<tr><td colspan="8" style="color:var(--text-secondary);padding:8px 0;">${this.t('msg.noQueries', "No queries yet.")}</td></tr>`}</tbody></table></div>`;
            out.firstElementChild.scrollTop = top;
            if (heldTs) out.querySelector(`.vm-log-row[data-ts="${heldTs}"] .vm-view`)?.focus({ preventScroll: true });
            // keep the decoded row highlighted across live refreshes
            if (this._vmDecodeSel) {
                const sel = out.querySelector(`.vm-log-row[data-addr="${this._vmDecodeSel.addr}"][data-count="${this._vmDecodeSel.count}"]`);
                if (sel) sel.classList.add('active');
            }
        };
        const gen = (this._vmPollGen = (this._vmPollGen || 0) + 1);
        await load();
        if (gen !== this._vmPollGen) return;   // user switched panels mid-load
        this._stopVmPolls();
        if (live && live.checked) this._vmLogTimer = setInterval(load, 2000);
    },

    async renderVmStats(mid, host) {
        if (!host) return;
        const id = mid;
        if (!host._built) {
            host._built = true;
            host.innerHTML = `
              <div style="display:flex;gap:10px;align-items:center;margin-bottom:12px;">
                <label style="display:flex;align-items:center;gap:6px;font-size:13px;color:var(--text-secondary);">
                  <input type="checkbox" class="vm-stat-live" checked> ${this._esc(this.t('vmeter.followLive', 'live'))}</label>
              </div>
              <div class="vm-stat-content"></div>`;
        }
        const out = host.querySelector('.vm-stat-content');
        const live = host.querySelector('.vm-stat-live');
        if (live && !live._wired) { live._wired = true; live.addEventListener('change', () => this.renderVmStats(mid, host)); }
        const load = async () => {
            if (document.hidden) return;          // don't poll a backgrounded tab
            let d;
            try { d = await (await fetch(`/api/virtual-meters/${encodeURIComponent(id)}/stats?limit=1`)).json(); }
            catch (e) { out.innerHTML = `<p style="color:var(--danger-text,#c0392b);">${this.t('msg.couldNotLoad', "Could not load.")}</p>`; return; }
            if (d.error) { out.innerHTML = `<p style="color:var(--text-secondary);">${this._esc(d.error)}</p>`; return; }
            const upt = d.first_ts ? Math.max(1, Math.round(Date.now() / 1000 - d.first_ts)) : 0;
            const rps = upt ? d.total / upt : 0;
            const kb = (n) => n > 1024 ? this._fmtNum(n / 1024, 1) + ' KB' : n + ' B';
            const cards = [
                [this.t('vmeter.statTotal', 'Total requests'), d.total, ''],
                [this.t('vmeter.statErrors', 'Errors'), d.errors, d.errors ? 'var(--danger-text)' : 'var(--success-text)'],
                [this.t('vmeter.statRate', 'Average rate'), this._fmtNum(rps, 2) + '/s', ''],
                [this.t('vmeter.statRx', 'Received'), kb(d.bytes_rx), ''],
                [this.t('vmeter.statTx', 'Sent'), kb(d.bytes_tx), ''],
                [this.t('vmeter.statUptime', 'Uptime'), upt + ' s', ''],
            ].map(([k, v, c]) => `<div class="settings-card" style="flex:1;min-width:120px;padding:12px;">
                <div style="color:var(--text-secondary);font-size:12px;">${k}</div>
                <div style="font-size:22px;font-weight:600;color:${c || 'inherit'};font-variant-numeric:tabular-nums;">${v}</div></div>`).join('');
            const rate = d.rate || [];
            const spark = this._sparkline(rate.map(r => r[1]), 560, 72);
            const top = d.top_addrs || [];
            const maxc = Math.max(1, ...top.map(t => t[1]));
            const bars = top.map(([addr, c]) => `<div style="display:flex;align-items:center;gap:8px;margin:3px 0;font-size:12.5px;">
                <code style="width:70px;text-align:right;color:var(--text-secondary);">${addr}</code>
                <div style="flex:1;background:var(--border-light);border-radius:3px;overflow:hidden;"><div style="width:${(c / maxc * 100).toFixed(1)}%;background:#3b82f6;height:14px;"></div></div>
                <span style="width:52px;text-align:right;font-variant-numeric:tabular-nums;color:var(--text-secondary);">${c}</span></div>`).join('');
            const evColor = { error: 'var(--danger-text,#c0392b)', warn: 'var(--warning-text,#c77700)', info: '#5a6470' };
            const events = (d.events || []).slice().reverse();   // newest first
            const evRows = events.map(e => {
                const t = e.ts ? new Date(e.ts * 1000).toLocaleTimeString(this._loc()) : '';
                const c = evColor[e.level] || '#5a6470';
                return `<tr>
                  <td style="white-space:nowrap;color:var(--text-secondary);font-variant-numeric:tabular-nums;">${t}</td>
                  <td><span style="display:inline-block;padding:1px 7px;border-radius:3px;font-size:12px;font-weight:600;color:#fff;background:${c};">${this._esc(e.level || '')}</span></td>
                  <td><code style="color:var(--text-secondary);">${this._esc(e.kind || '')}</code></td>
                  <td style="color:var(--text-primary);">${this._esc(e.message || '')}</td></tr>`;
            }).join('');
            out.innerHTML = `
              <div style="display:flex;gap:12px;flex-wrap:wrap;margin-bottom:18px;">${cards}</div>
              <div class="settings-card" style="padding:14px;margin-bottom:16px;">
                <div style="color:var(--text-secondary);font-size:12.5px;margin-bottom:8px;">${this.t('vmeter.rateTitle', 'Requests per second (last {n} s)', { n: rate.length })}</div>${spark}</div>
              <div class="settings-card" style="padding:14px;margin-bottom:16px;">
                <div style="color:var(--text-secondary);font-size:12.5px;margin-bottom:8px;">${this.t('vmeter.eventsTitle', 'Recent events and errors (last {n})', { n: events.length })}</div>
                ${events.length ? `<div style="overflow-x:auto;"><table class="data-table" style="width:100%;font-size:12.5px;">
                  <thead><tr><th>${this.t('lbl.time', "Time")}</th><th>${this.t('lbl.level', "Level")}</th><th>${this.t('lbl.kind', "Kind")}</th><th>${this.t('lbl.message', "Message")}</th></tr></thead>
                  <tbody>${evRows}</tbody></table></div>`
                  : `<span style="color:#1a8f4c;">${this.t('vmeter.noErrors', 'No errors — meter has been healthy.')}</span>`}</div>
              <div class="settings-card" style="padding:14px;">
                <div style="color:var(--text-secondary);font-size:12.5px;margin-bottom:8px;">${this.t('msg.mostRead', "Most-read addresses (where the consumer looks)")}</div>
                ${bars || `<span style="color:var(--text-secondary);">${this.t('msg.noReads', "No reads yet.")}</span>`}</div>`;
        };
        const gen = (this._vmPollGen = (this._vmPollGen || 0) + 1);
        await load();
        if (gen !== this._vmPollGen) return;   // user switched panels mid-load
        this._stopVmPolls();
        if (live && live.checked) this._vmStatTimer = setInterval(load, 2000);
    },

    _sparkline(values, w, h) {
        if (!values || !values.length) return `<span style="color:var(--text-secondary);">${this.t('msg.noDataYet', "No data yet.")}</span>`;
        const max = Math.max(1, ...values), n = values.length;
        const step = n > 1 ? w / (n - 1) : w;
        const pts = values.map((v, i) => `${(i * step).toFixed(1)},${(h - (v / max) * (h - 6) - 3).toFixed(1)}`).join(' ');
        const area = `0,${h} ${pts} ${((n - 1) * step).toFixed(1)},${h}`;
        return `<svg viewBox="0 0 ${w} ${h}" width="100%" height="${h}" preserveAspectRatio="none" role="img" aria-label="${this._esc(this.t('vmeter.ratePeak', 'requests per second, highest {n}', { n: max }))}" style="display:block;">
          <polygon points="${area}" fill="rgba(59,130,246,0.13)"/>
          <polyline points="${pts}" fill="none" stroke="#3b82f6" stroke-width="1.5"/>
          <text x="3" y="13" font-size="11" fill="var(--text-secondary)">max ${max}/s</text></svg>`;
    },

    // ── Decode a logged read: raw words → value → the source variable ──────
    _buildDecodeBody(d) {
        const rows = (d.registers || []).map(r => {
            const words = (r.words || []).join(' ');
            const val = (r.value === null || r.value === undefined) ? '—' : r.value;
            const scale = (r.scale !== 1) ? ` <span style="color:var(--text-tertiary)">×${r.scale}</span>` : '';
            return `<tr style="border-bottom:1px solid var(--border-light);">
              <td style="padding:3px 10px 3px 0;font-variant-numeric:tabular-nums;color:var(--text-secondary);white-space:nowrap;">${r.addr} <span style="color:var(--text-tertiary);">0x${(r.addr).toString(16)}</span></td>
              <td style="padding:3px 10px 3px 0;font-family:monospace;">${this._esc(r.source)}</td>
              <td style="padding:3px 10px 3px 0;color:var(--text-secondary);white-space:nowrap;">${this._esc(r.type)}${scale}</td>
              <td style="padding:3px 10px 3px 0;font-family:monospace;font-size:12px;color:var(--text-secondary);">${this._esc(words)}</td>
              <td style="padding:3px 0;font-weight:600;font-variant-numeric:tabular-nums;">${this._esc(val)}</td></tr>`;
        }).join('');
        return `<div style="overflow:auto;"><table style="width:100%;border-collapse:collapse;font-size:12.5px;">
            <thead><tr style="text-align:left;color:var(--text-secondary);border-bottom:2px solid var(--border);">
              <th style="padding:4px 10px 4px 0;">${this.t('lbl.address', 'Address')}</th><th>${this.t('lbl.source', 'Source')}</th><th>${this.t('lbl.type', 'Type')}</th><th>${this.t('vmeter.colWords', 'Raw words')}</th><th>${this.t('lbl.value', 'Value')}</th>
            </tr></thead><tbody>${rows || `<tr><td colspan="5" style="color:var(--text-secondary);padding:8px 0;">${this.t('msg.noRangeMap', "No measurements map into this range.")}</td></tr>`}</tbody></table></div>`;
    },

    async renderDecodeInto(id, addr, count, panelEl) {
        const panel = panelEl || document.getElementById('vmDecodePanel');
        if (!panel || !id || !Number.isFinite(addr)) return;
        const wrap = (inner) => `<div class="settings-card" style="padding:14px;">
            <h4 style="margin:0 0 8px;font-size:13.5px;"><i aria-hidden="true" class="bi bi-braces"></i> ${this._esc(this.t('vmeter.decodeHead', 'Decode · address {addr} · count {count}', { addr, count }))}</h4>${inner}</div>`;
        panel.innerHTML = wrap(`<p style="color:var(--text-secondary);font-size:12.5px;margin:0;">${this.t('vmeter.decoding', 'Decoding…')}</p>`);
        let d;
        try {
            d = await (await fetch(`/api/virtual-meters/${encodeURIComponent(id)}/decode?addr=${addr}&count=${count}`)).json();
        } catch (e) { panel.innerHTML = wrap(`<p style="color:var(--danger-text,#c0392b);font-size:12.5px;margin:0;">${this.t('msg.decodeFailed', "Decode failed.")}</p>`); return; }
        if (d.error) { panel.innerHTML = wrap(`<p style="color:var(--text-secondary);font-size:12.5px;margin:0;">${this._esc(d.error)}</p>`); return; }
        panel.innerHTML = wrap(this._buildDecodeBody(d));
    },

    async openTemplateEditor(templateId) {
        const mine = this._turn('vmTemplateModal');
        if (!this._vmSources) {
            try {
                const s = await (await fetch('/api/virtual-meters/sources')).json();
                this._vmSources = s.sources || [];
                this._vmTypes = (s.types && s.types.length) ? s.types
                    : ['int16', 'uint16', 'int32', 'uint32', 'int64', 'uint64', 'float', 'double', 'string'];
                if (s.port_range) this._vmPortRange = s.port_range;
            } catch (e) {
                this._vmSources = [];
                this._vmTypes = ['int16', 'uint16', 'int32', 'uint32', 'float', 'string'];
            }
        }
        // Composite: source groups per device. Group '' = "the instance's own
        // device" (bare names — resolved at runtime against whichever device the
        // instance binds); named groups emit explicit `device.register` values.
        try {
            const devices = (this._vmAddCtx && this._vmAddCtx.devices) || this._devices || [];
            // the bare group FOLLOWS whichever device an instance binds; its
            // values are only a preview, taken from the primary device
            const prim = devices.find(d => d.id === this._primaryDeviceId?.());
            const groups = [{ device: '', label: this.t('vmeter.srcInstance2', "The instance's own device — follows the device each instance binds (values previewed from {dev})", { dev: prim ? (prim.name || prim.id) : this.t('vmeter.primary', 'the primary device') }),
                              sources: this._vmSources }];
            const others = await Promise.all(devices.map(async d => {
                try {
                    const s = await (await fetch(`/api/virtual-meters/sources?device=${encodeURIComponent(d.id)}`)).json();
                    return { device: d.id, label: this.t('vmeter.srcFixed', 'Always {dev}', { dev: `${d.name || d.id} (${d.id})` }), sources: s.sources || [] };
                } catch (e) { return { device: d.id, label: d.id, sources: [] }; }
            }));
            this._vmSourceGroups = groups.concat(others.filter(g => g.sources.length));
            this._vmDeviceIds = new Set(devices.map(d => d.id));
        } catch (e) {
            this._vmSourceGroups = [{ device: '', label: this.t('vmeter.srcLive', 'Live values'), sources: this._vmSources }];
            this._vmDeviceIds = new Set();
        }
        const isNew = !templateId;
        let tpl = {
            id: '', name: '', byte_order: 'big',
            transport: { port: 1502, unit_id: 1, bind: '0.0.0.0' }, registers: [], in_use: false
        };
        if (!isNew) {
            try {
                tpl = await (await fetch(`/api/virtual-meters/template/${encodeURIComponent(templateId)}`)).json();
                if (tpl.error) { this.showToast('error', this.t('toast.loadFailed', 'Load failed'), tpl.error); return; }
            } catch (e) { this.showToast('error', this.t('toast.loadFailed', 'Load failed'), templateId); return; }
        }
        if (!mine()) return;
        document.getElementById('vmTplTitle').textContent = isNew ? this.t('vmeter.newTplBtn', 'New template')
            : this.t('vmeter.editTplTitle', 'Edit: {name}', { name: tpl.name });
        this._renderTemplateForm(tpl, isNew);
        this.openModal('vmTemplateModal');
    },

    _renderTemplateForm(tpl, isNew) {
        const body = document.getElementById('vmTplBody');
        const t = tpl.transport || {};
        const pr = this._vmPortRange || {};
        const defPort = isNew ? (pr.next_free ?? t.port ?? 1502) : (t.port ?? 1502);
        const portHint = (pr.start != null) ? this.t('vmeter.portRange', 'published range {start}–{end}', { start: pr.start, end: pr.end }) : '';
        body.innerHTML = `
          <div class="form-row">
            <div class="form-group"><label class="form-label" for="vmfId">${this.t('lbl.templateId', "Template id")}</label>
              <input id="vmfId" class="input" value="${this._esc(tpl.id || '')}" ${isNew ? '' : 'readonly'} placeholder="my_meter (a-z 0-9 _)"></div>
            <div class="form-group"><label class="form-label" for="vmfName">${this.t('lbl.name', "Name")}</label>
              <input id="vmfName" class="input" value="${this._esc(tpl.name || '')}" placeholder="My Custom Meter"></div>
          </div>
          <div class="form-row">
            <div class="form-group"><label class="form-label" for="vmfByteOrder">${this.t('lbl.byteOrder', "Byte order")}</label>
              <select id="vmfByteOrder" class="input">
                <option value="big" ${tpl.byte_order === 'big' ? 'selected' : ''}>${this.t('vmeter.bo.big', 'ABCD · big (high word first)')}</option>
                <option value="little" ${tpl.byte_order === 'little' ? 'selected' : ''}>${this.t('vmeter.bo.little', 'CDAB · little (word swap)')}</option>
                <option value="badc" ${tpl.byte_order === 'badc' ? 'selected' : ''}>${this.t('vmeter.bo.badc', 'BADC · byte swap')}</option>
                <option value="dcba" ${tpl.byte_order === 'dcba' ? 'selected' : ''}>${this.t('vmeter.bo.dcba', 'DCBA · full little-endian')}</option>
              </select></div>
            <div class="form-group"><label class="form-label" for="vmfPort">${this.t('lbl.port', "Port")}</label>
              <input id="vmfPort" class="input" type="number" value="${defPort}" min="${pr.start ?? ''}" max="${pr.end ?? ''}">
              ${portHint ? `<span class="hint-text" style="font-size:12px;">${portHint}</span>` : ''}</div>
            <div class="form-group"><label class="form-label" for="vmfUnit">${this.t('lbl.unitIdLc', "Unit id")}</label>
              <input id="vmfUnit" class="input" type="number" value="${t.unit_id ?? 1}"></div>
            <div class="form-group"><label class="form-label" for="vmfBind">${this.t('vmeter.bind', 'Bind')}</label>
              <input id="vmfBind" class="input" value="${this._esc(t.bind || '0.0.0.0')}"></div>
          </div>
          ${tpl.in_use ? `<p class="hint-text" style="color:#e08e0b;"><i aria-hidden="true" class="bi bi-exclamation-triangle"></i> ${this.t('vmeter.inUseNote', 'Used by an instance — saving reloads it live.')}</p>` : ''}
          <div class="form-section">
            <div style="display:flex;justify-content:space-between;align-items:center;">
              <h4 style="margin:0;">${this.t('lbl.measurements', "Measurements")}</h4>
              <button data-admin class="btn btn-ghost btn-sm" id="vmAddRowBtn"><i aria-hidden="true" class="bi bi-plus-lg"></i> ${this.t('vmeter.addRow', 'Add measurement')}</button>
            </div>
            <div style="overflow-x:auto;margin-top:8px;">
              <table class="table table-stack vm-regs">
                <thead><tr>
                  <th>${this.t('lbl.address', "Address")}</th><th>${this.t('lbl.type', "Type")}</th><th>${this.t('lbl.source', "Source")}</th>
                  <th>${this.t('lbl.valueSource', "Value / Source")}</th><th title="${this.t('vmeter.scaleHint', 'raw = value × scale; the consumer reads raw ÷ scale')}">${this.t('lbl.scale', "Scale")}</th><th>${this.t('vmeter.colLen', 'Len')}</th>
                  <th title="${this.t('vmeter.rowStaleHint', 'Per-row freshness bound (s) for composite policies — empty = auto (source device / instance)')}">${this.t('vmeter.rowStale', "Stale s")}</th>
                  <th>${this.t('lbl.note', "Note")}</th><th></th>
                </tr></thead>
                <tbody id="vmRegRows"></tbody>
              </table>
            </div>
            <p class="hint-text">${this.t('vmeter.addrHint', 'Address in hex (e.g. <code>0x0028</code>) or decimal. Scale: raw = value × scale (consumer reads raw ÷ scale). Length applies to <code>string</code> only.')}</p>
            <p class="hint-text">${this.t('vmeter.sumFailoverHint', '<b>Sum</b> adds every listed live value (any missing → the register goes stale). <b>Failover</b> takes a comma-separated list in priority order and serves the first <em>fresh</em> one — it auto-switches to the next source when the primary goes stale and switches back the moment the primary recovers. Use <code>device.register</code> to pull a redundant source from another device.')}</p>
          </div>`;
        (tpl.registers || []).forEach(r => this._addTemplateRow(r));
        if (!(tpl.registers || []).length) this._addTemplateRow();
        this._markRequired(['vmfId', 'vmfName', 'vmfPort', 'vmfUnit']);
        document.getElementById('vmAddRowBtn').addEventListener('click', () => { this._addTemplateRow(); this._vmRowsChanged(); });
        document.getElementById('vmTplSaveBtn').onclick = () => this.saveTemplate();
    },

    // Next free address after the LAST row (addr + type span) — adding ten
    // registers no longer means retyping ten addresses by hand.
    _nextTemplateAddr() {
        const rows = [...document.querySelectorAll('#vmRegRows tr')];
        if (!rows.length) return 0;
        const spans = { int16: 1, uint16: 1, int32: 2, uint32: 2, float: 2, float32: 2,
                        int64: 4, uint64: 4, double: 4 };
        const last = rows[rows.length - 1];
        const a = last.querySelector('.vm-addr')?.value.trim() || '0';
        const base = a.startsWith('0x') ? parseInt(a, 16) : parseInt(a, 10) || 0;
        const ty = last.querySelector('.vm-type')?.value || 'int32';
        const len = parseInt(last.querySelector('.vm-len')?.value, 10) || 1;
        return base + (ty === 'string' ? Math.max(1, len) : (spans[ty] || 2));
    },

    _addTemplateRow(reg) {
        reg = reg || { addr: this._nextTemplateAddr(), type: 'int32', scale: 1,
                       source_kind: 'const', source: 0, length: 1, note: '' };
        const tbody = document.getElementById('vmRegRows');
        const tr = document.createElement('tr');
        const own = !['', 'inherit', undefined, null].includes(reg.order) ? String(reg.order) : '';     // its own byte order (MF-23)
        if (own) tr.dataset.order = own;
        const typeOpts = this._vmTypes.map(ty => `<option ${ty === reg.type ? 'selected' : ''}>${ty}</option>`).join('');
        // Grouped source options: bare names = the instance's own device;
        // `device.register` values = explicit cross-device (composite) sources.
        const groups = this._vmSourceGroups
            || [{ device: '', label: this.t('vmeter.srcLive', 'Live values'), sources: this._vmSources }];
        const optFor = (s, val) => {
            const v = (s.value === null || s.value === undefined) ? '—'
                : (typeof s.value === 'number' ? this._fmtNum(s.value, 1) : this._esc(this._valueWord(s.value)));
            return `<option value="${this._esc(val)}" ${val === reg.source ? 'selected' : ''}>`
                + `${this._esc(s.name)} — ${this._esc(s.label || '')} (${v}${s.unit ? ' ' + this._esc(s.unit) : ''})</option>`;
        };
        const srcOpts = groups.map(g =>
            `<optgroup label="${this._esc(g.label)}">`
            + g.sources.map(s => optFor(s, g.device ? `${g.device}.${s.name}` : s.name)).join('')
            + '</optgroup>').join('');
        // a stored source with no value now (an inverter at night, a restart) stays the choice: without
        // it the browser would pick the first of the list and the save would rewire the register
        const known = groups.some(g => g.sources.some(s => (g.device ? `${g.device}.${s.name}` : s.name) === reg.source));
        const keptOpt = reg.source_kind === 'live' && reg.source && !known
            ? `<option value="${this._esc(reg.source)}" selected>${this._esc(reg.source)} — ${this._esc(this.t('vmeter.srcNoValue', 'no value now'))}</option>` : '';
        const addrHex = '0x' + Number(reg.addr || 0).toString(16).padStart(4, '0');
        const isLive = reg.source_kind === 'live';
        const srcVal = isLive ? '' : (Array.isArray(reg.source) ? reg.source.join(', ') : String(reg.source ?? ''));
        // both list kinds take a comma-separated name list; the hint differs
        // (sum = unordered addends, failover = priority order primary→fallback)
        const listPh = k => k === 'sum' ? 'name1, name2, …' : k === 'failover' ? 'primary, fallback, …' : '';
        tr.innerHTML = `
          <td data-l="${this._esc(this.t('lbl.address', 'Address'))}"><input class="input input-sm vm-addr" aria-label="${this._esc(`${this.t('lbl.address', 'Address')} · ${addrHex}`)}" style="width:82px;" value="${addrHex}"></td>
          <td data-l="${this._esc(this.t('lbl.type', 'Type'))}"><select class="input input-sm vm-type" aria-label="${this._esc(`${this.t('lbl.type', 'Type')} · ${addrHex}`)}" style="width:92px;">${typeOpts}</select>${own ? `<span class="vm-own-order">${this._esc(this.t('vmeter.ownOrder', 'its own byte order: {o}', { o: this._vmOrderName(own) }))}</span>` : ''}</td>
          <td data-l="${this._esc(this.t('lbl.source', 'Source'))}"><select class="input input-sm vm-kind" aria-label="${this._esc(`${this.t('lbl.source', 'Source')} · ${addrHex}`)}" style="width:110px;">
            <option value="const" ${reg.source_kind === 'const' ? 'selected' : ''}>${this.t('lbl.constNum', "Const num")}</option>
            <option value="const_str" ${reg.source_kind === 'const_str' ? 'selected' : ''}>${this.t('lbl.constText', "Const text")}</option>
            <option value="live" ${isLive ? 'selected' : ''}>${this.t('lbl.liveValue', "Live value")}</option>
            <option value="sum" ${reg.source_kind === 'sum' ? 'selected' : ''}>${this.t('lbl.sumLive', "Sum (live…)")}</option>
            <option value="failover" ${reg.source_kind === 'failover' ? 'selected' : ''}>${this.t('lbl.failoverLive', "Failover (live…)")}</option>
          </select></td>
          <td class="wide" data-l="${this._esc(this.t('lbl.valueSource', 'Value / Source'))}">
            <select class="input input-sm vm-src-live" aria-label="${this._esc(`${this.t('lbl.valueSource', 'Value / Source')} · ${addrHex}`)}" style="min-width:240px;${isLive ? '' : 'display:none;'}">${(keptOpt + srcOpts) || `<option value="">${this._esc(this.t('vmeter.noLiveValues', '(no live values)'))}</option>`}</select>
            <input class="input input-sm vm-src-val" aria-label="${this._esc(`${this.t('lbl.valueSource', 'Value / Source')} · ${addrHex}`)}" style="width:200px;${isLive ? 'display:none;' : ''}" placeholder="${listPh(reg.source_kind)}" value="${this._esc(srcVal)}">
          </td>
          <td data-l="${this._esc(this.t('lbl.scale', 'Scale'))}"><input class="input input-sm vm-scale" aria-label="${this._esc(`${this.t('lbl.scale', 'Scale')} · ${addrHex}`)}" style="width:64px;" value="${this._esc(reg.scale ?? 1)}"></td>
          <td data-l="${this._esc(this.t('vmeter.colLen', 'Len'))}"><input class="input input-sm vm-len" aria-label="${this._esc(`${this.t('vmeter.colLen', 'Len')} · ${addrHex}`)}" type="number" style="width:52px;" value="${reg.length ?? 1}"></td>
          <td data-l="${this._esc(this.t('vmeter.rowStale', 'Stale s'))}"><input class="input input-sm vm-stale" aria-label="${this._esc(`${this.t('vmeter.rowStale', 'Stale s')} · ${addrHex}`)}" type="number" style="width:64px;" min="1" placeholder="auto" value="${reg.stale_after_s ?? ''}"></td>
          <td data-l="${this._esc(this.t('lbl.note', 'Note'))}"><input class="input input-sm vm-note" aria-label="${this._esc(`${this.t('lbl.note', 'Note')} · ${addrHex}`)}" style="width:130px;" value="${this._esc(reg.note || '')}"></td>
          <td style="white-space:nowrap;"><button class="btn btn-ghost btn-sm vm-row-dup" ${this._ib(this.t('vmeter.dupRow', 'Duplicate row'), reg.name || addrHex)}><i aria-hidden="true" class="bi bi-copy"></i></button><button class="btn btn-ghost btn-sm vm-row-del" ${this._ib(this.t('common.remove', 'Remove'), reg.name || addrHex)}><i aria-hidden="true" class="bi bi-x-lg"></i></button></td>`;
        tbody.appendChild(tr);
        const kindSel = tr.querySelector('.vm-kind');
        const liveSel = tr.querySelector('.vm-src-live');
        const valInp = tr.querySelector('.vm-src-val');
        kindSel.addEventListener('change', () => {
            const live = kindSel.value === 'live';
            liveSel.style.display = live ? '' : 'none';
            valInp.style.display = live ? 'none' : '';
            valInp.placeholder = listPh(kindSel.value);
        });
        tr.querySelector('.vm-row-del').addEventListener('click', () => { tr.remove(); this._vmRowsChanged(); });
        // duplicate: copy every field, give the clone the next free address
        tr.querySelector('.vm-row-dup').addEventListener('click', () => {
            const kind2 = tr.querySelector('.vm-kind').value;
            this._addTemplateRow({
                addr: this._nextTemplateAddr(),
                type: tr.querySelector('.vm-type').value,
                scale: this._vmScale(tr) ?? tr.querySelector('.vm-scale').value,
                length: parseInt(tr.querySelector('.vm-len').value, 10) || 1,
                note: tr.querySelector('.vm-note').value,
                source_kind: kind2,
                source: kind2 === 'live' ? tr.querySelector('.vm-src-live').value
                    : tr.querySelector('.vm-src-val').value,
                stale_after_s: tr.querySelector('.vm-stale')?.value || undefined,
                order: tr.dataset.order,
            });
            this._vmRowsChanged();
        });
    },

    // a row the user added or took out types nothing: said here, so closing asks about it (UI-VMTPL-1)
    _vmRowsChanged() { document.getElementById('vmTemplateModal')._staged = true; },

    _vmOrderName(o) {
        return { big: 'ABCD', abcd: 'ABCD', little: 'CDAB', cdab: 'CDAB', badc: 'BADC', dcba: 'DCBA' }[o] || o;
    },

    // the scale as typed ("0,1" is 0.1); empty is 1; null = not a usable number
    _vmScale(tr) {
        const s = tr.querySelector('.vm-scale').value.trim().replace(',', '.');
        const n = s === '' ? 1 : Number(s);
        return Number.isFinite(n) && n !== 0 ? n : null;
    },

    async saveTemplate() {
        const id = document.getElementById('vmfId').value.trim();
        const name = document.getElementById('vmfName').value.trim();
        const byte_order = document.getElementById('vmfByteOrder').value;
        const port = parseInt(document.getElementById('vmfPort').value, 10);
        const unit_id = parseInt(document.getElementById('vmfUnit').value, 10);
        const bind = document.getElementById('vmfBind').value.trim() || '0.0.0.0';
        if (!/^[a-z0-9_]+$/.test(id)) { this.showToast('error', this.t('toast.invalidId', 'Invalid id'), this.t('toast.useIdChars', 'Use a-z 0-9 _ only')); return; }
        if (!name) { this.showToast('error', this.t('toast.nameRequired', 'Name required'), ''); return; }
        const registers = [];
        const unknownDevs = new Set();
        const badScale = [];
        document.querySelectorAll('#vmRegRows tr').forEach(tr => {
            const kind = tr.querySelector('.vm-kind').value;
            const source = kind === 'live' ? tr.querySelector('.vm-src-live').value
                : tr.querySelector('.vm-src-val').value;
            const row = {
                addr: tr.querySelector('.vm-addr').value.trim(),
                type: tr.querySelector('.vm-type').value,
                scale: this._vmScale(tr),
                length: parseInt(tr.querySelector('.vm-len').value, 10) || 1,
                note: tr.querySelector('.vm-note').value.trim(),
                source_kind: kind,
                source,
            };
            if (row.scale === null) badScale.push(row.addr);
            const st = tr.querySelector('.vm-stale')?.value;
            if (st) row.stale_after_s = Number(st);
            if (tr.dataset.order) row.order = tr.dataset.order;
            // soft validation: a dotted source whose prefix is not a known
            // device would resolve as a bare name (or come up missing at runtime).
            // live = one name; sum/failover = a comma-separated list of names.
            if (this._vmDeviceIds) {
                const names = kind === 'live' ? [source]
                    : (kind === 'sum' || kind === 'failover') ? source.split(',') : [];
                names.map(s => s.trim()).filter(s => s.includes('.'))
                    .forEach(s => { if (!this._vmDeviceIds.has(s.split('.')[0])) unknownDevs.add(s.split('.')[0]); });
            }
            registers.push(row);
        });
        if (badScale.length) {
            this.showToast('error', this.t('vmeter.badScale', 'Scale'), this.t('vmeter.badScaleBody', 'The scale must be a number other than 0: {list}', { list: badScale.join(', ') }));
            return;
        }
        if (!registers.length) { this.showToast('error', this.t('toast.noMeasurements', 'No measurements'), this.t('toast.addOneMeasurement', 'Add at least one measurement')); return; }
        if (unknownDevs.size && !await this.confirmAction({
            title: this.t('vmeter.unknownDevTitle', 'Unknown device'),
            message: this.t('vmeter.unknownDevWarn2', 'Those rows will read as plain register names (or show as missing).'),
            details: [`${this.t('vmeter.unknownDevWarn', 'Source prefix is not a known device id')}: ${[...unknownDevs].join(', ')}`],
            confirmLabel: this.t('vmeter.saveAnyway', 'Save anyway'),
        })) {
            return;
        }
        const btn = document.getElementById('vmTplSaveBtn'), mine = this._here('vmTemplateModal');
        btn.disabled = true;
        try {
            const r = await fetch(`/api/virtual-meters/template/${encodeURIComponent(id)}`, {
                method: 'PUT', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ id, name, byte_order, port, unit_id, bind, registers, create: !document.getElementById('vmfId').readOnly })
            });
            const j = await r.json();
            if (r.status === 409 && !j.detail?.config_blocked) {
                this.showToast('error', this.t('toast.saveFailed', 'Save Failed'), this.t('vmeter.idTaken', 'A template with the id {id} already exists. Choose another id, or edit that one.', { id }));
                return;
            }
            if (r.ok) {
                this.showToast('success', this.t('toast.templateSaved', 'Template saved'),
                    `${id} (${j.registers} ${this.t('vmeter.registersLc', 'registers')})${j.reloaded ? ' — ' + this.t('vmeter.reloadedLive', 'reloaded live') : ''}`);
                if (mine()) this.closeModal('vmTemplateModal');
                this._afterVmTemplateChange();
            } else {
                this.showToast('error', this.t('toast.saveFailed', 'Save Failed'), j.detail || this.t('toast.validationError', 'validation error'));
            }
        } catch (e) { this.showToast('error', this.t('toast.saveFailed', 'Save Failed'), this._errMsg(e)); }
        finally { btn.disabled = false; }
    },

    async deleteTemplate(id) {
        if (!await this.confirmAction({
            title: this.t('vmeter.deleteTplTitle', 'Delete template {id}', { id }),
            message: this.t('vmeter.deleteConfirmHint', 'Refused while a virtual meter uses it.'),
            confirmLabel: this.t('common.delete', 'Delete'), danger: true,
        })) return;
        try {
            const r = await fetch(`/api/virtual-meters/template/${encodeURIComponent(id)}`, { method: 'DELETE' });
            const j = await r.json();
            if (r.ok) this.showToast('success', this.t('toast.templateDeleted', 'Template deleted'), id);
            else this.showToast('error', this.t('toast.deleteFailed', 'Delete failed'), this._respError(r, j));
        } catch (e) { this.showToast('error', this.t('toast.deleteFailed', 'Delete failed'), id); }
        this._afterVmTemplateChange();
    },

    // The vmeter-template editor/import/delete handlers are shared between the
    // Virtual Meters page and the Template Manager; refresh whichever is open.
    _afterVmTemplateChange() {
        if (this.currentPage === 'templates') this.renderTemplateManager();
        else this.renderVirtualMeters();
    },

    vmShowTab(name) {
        document.querySelector(`[data-vmtab="${name}"]`)?.click();
    },
});
