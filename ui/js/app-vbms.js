// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
// Multi-Bus Gateway — Virtual BMS page (ADR-0037).
//
// Lists the configured Virtual BMS instances and lets an operator ARM / DISARM each one.
// Arming lets the instance transmit its aggregated battery state to an inverter over CAN, so
// it is a write-gated, confirmed action; disarming is the safe direction (the inverter falls to
// its BMS-loss safe state) and needs no confirm. Reads GET /api/vbms; acts via
// POST /api/vbms/<id>/arm | /disarm. A short self-cancelling poll keeps "transmitting" honest
// while the page is open (the executor thread can stop on a CAN fault).
Object.assign(JanitzaMonitor.prototype, {

    async renderVbmsPage() {
        const b = document.getElementById('vbmsRefreshBtn');
        if (b && !b._wired) { b._wired = true; b.addEventListener('click', () => this.renderVbmsPage()); }
        await this._loadVbms();
    },

    async _loadVbms(quiet = false) {
        const el = document.getElementById('vbmsContent');
        if (!el) return;
        let data;
        try {
            const r = await fetch('/api/vbms');
            if (!r.ok) throw new Error(`HTTP ${r.status}`);
            data = await r.json();
        } catch (e) {
            if (!quiet) this._morph(el, this._emptyState({
                icon: 'bi-exclamation-triangle', title: this.t('vbms.loadFail', 'Could not load the Virtual BMS list'),
                body: this._errMsg(e),
            }));
            // a quiet refresh that failed leaves the last cards on screen: say they are stale,
            // never a "transmitting" badge that nobody is checking any more — and keep polling,
            // one failed request must not end the refresh for good (WK7-UI-2)
            else this._vbmsMarkStale(el, true);
            if (this.currentPage === 'vbms') this._vbmsSchedulePoll();
            return;
        }
        this._vbmsMarkStale(el, false);
        const ids = Object.keys(data || {}).sort();
        if (!ids.length) {
            this._morph(el, this._emptyState({
                icon: 'bi-battery-charging',
                title: this.t('vbms.noneTitle', 'No Virtual BMS configured'),
                body: this.t('vbms.noneBody', 'A Virtual BMS aggregates battery packs and speaks a battery CAN protocol to an inverter. Its source packs are devices: add them first, then use “Add Virtual BMS”.'),
                actionHtml: `<a class="btn btn-secondary btn-sm" href="#/devices"><i aria-hidden="true" class="bi bi-cpu"></i> ${this._esc(this.t('vbms.goDevices', 'Go to Devices'))}</a>`,
            }));
        } else {
            // only what changed is touched: the focus and a selection survive the refresh
            this._morph(el, ids.map(id => this._vbmsCardHtml(id, data[id] || {})).join(''));
            for (const id of [...(this._vbmsOpen || [])]) {
                if (ids.includes(id)) this._vbmsFillPreview(id); else this._vbmsOpen.delete(id);
            }
        }
        this._vbmsSchedulePoll();
    },

    // armed + running → transmitting (ok); armed + !running → listen-only / transmitter refused
    // (warn); disarmed → silent (neutral). An honest badge, never a reassuring green when idle.
    _vbmsState(s) {
        const t = (k, d, p) => this.t(k, d, p);
        // configured, but its settings are refused: it does not exist for the gateway until corrected
        if (s.not_built) return { dot: 'var(--danger,#c62828)', pill: 'bad', text: t('vbms.status.notBuilt', 'Not started · settings refused'), tip: s.not_built };
        if (!s.armed) return { dot: 'var(--muted,#8a94a6)', pill: 'off', text: t('vbms.status.disarmed', 'Disarmed'), tip: t('vbms.status.disarmedTip', 'Silent — it is not transmitting, so the inverter sees no BMS on this bus.') };
        // the last cycle failed (the bus is down, a value does not fit): said before anything about
        // what it "sends" — the loop is alive, the frames are not going out
        if (s.running && s.last_error) return { dot: 'var(--danger,#c62828)', pill: 'bad', text: t('vbms.status.armedFailing', 'Armed · sending fails'), tip: s.last_error };
        // a pack that answers and still may not be counted; one that is simply silent is said below
        const out = Object.entries(s.left_out || {}).filter(([, why]) => why.some(w => w.why !== 'not_read' || !w.fields.includes('soc')));
        if (s.running && s.data_state !== 'ok' && out.length) return { dot: 'var(--warning,#b7791f)', pill: 'warn', text: t('vbms.status.armedLeftOut', 'Armed · a pack is left out'), tip: out.map(([d, why]) => `${d}: ${this._vbmsWhyOut(why)}`).join('; ') };
        const missing = Object.entries(s.limits_missing || {}), vetoed = Object.entries(s.limits_vetoed || {});
        const side = f => (f === 'charge_current_limit' ? t('vbms.sideCharge', 'charge') : t('vbms.sideDischarge', 'discharge'));
        if (s.running && s.data_state === 'ok' && vetoed.length) return { dot: 'var(--warning,#b7791f)', pill: 'warn', text: t('vbms.status.armedVeto', 'Armed · a pack allows no current'), tip: t('vbms.status.armedVetoTip', 'A pack that is not counted now still says 0 A, so that limit is sent as 0: {packs}', { packs: vetoed.map(([f, ds]) => `${side(f)}: ${ds.join(', ')}`).join('; ') }) };
        if (s.running && s.data_state === 'ok' && missing.length) {
            return { dot: 'var(--warning,#b7791f)', pill: 'warn', text: t('vbms.status.armedNoLimit', 'Armed · a pack gives no limit'), tip: t('vbms.status.armedNoLimitTip', 'A battery pack that should give its current limit gives none now, so that limit is sent as 0: {packs}', { packs: missing.map(([f, ds]) => `${side(f)}: ${ds.join(', ')}`).join('; ') }) };
        }
        // armed and running, but the bank cannot be vouched for (too few live packs): it is
        // sending zero limits, or nothing at all — never the green "transmitting"
        if (s.running && s.data_state === 'silent') return { dot: 'var(--warning,#b7791f)', pill: 'warn', text: t('vbms.status.armedSilent', 'Armed · silent — source packs missing'), tip: t('vbms.status.armedSilentTip', 'Too few source packs are live, so nothing is sent: the inverter sees a BMS loss. It resumes when the packs are back.') };
        if (s.running && s.data_state === 'hold') return { dot: 'var(--warning,#b7791f)', pill: 'warn', text: t('vbms.status.armedHold', 'Armed · sending zero limits'), tip: t('vbms.status.armedHoldTip', 'Too few source packs are live: charge and discharge limits are sent as 0. It goes silent if they do not come back.') };
        // alive, no error, but no whole set lately (just armed, or the loop hangs)
        if (s.running && s.transmitting === false) return { dot: 'var(--warning,#b7791f)', pill: 'warn', text: t('vbms.status.armedWaiting', 'Armed · nothing sent yet'), tip: t('vbms.status.armedWaitingTip', 'No complete set of frames has gone out in the last seconds.') };
        if (s.running) return { dot: 'var(--success,#2e7d32)', pill: 'ok', text: t('vbms.status.armedTx', 'Armed · transmitting'), tip: t('vbms.status.armedTxTip', 'Transmitting its limits and readings to the inverter over CAN.') };
        return { dot: 'var(--warning,#b7791f)', pill: 'warn', text: t('vbms.status.armedIdle', 'Armed · not transmitting'), tip: s.last_error || t('vbms.status.armedIdleTip', 'Armed, but the transmitter is not running — the CAN interface is in listen-only. Take it out of listen-only on the host, then disarm and arm again.') };
    },

    // why a pack may not be counted, in words: every reason that holds now
    _vbmsWhyOut(why) {
        const t = (k, d, p) => this.t(k, d, p);
        return (why || []).map(w => (w.why === 'sensor_fault' ? t('vbms.out.sensor', 'its own sensors report a failure ({fields})', { fields: w.fields.join(', ') })
            : w.why === 'is_a_bank' ? t('vbms.out.bank', 'it is a bank of {n} modules, not one pack: use it alone', { n: w.modules })
                : t('vbms.out.notRead', 'no reading for {fields}', { fields: w.fields.join(', ') }))).join('; ');
    },

    // one source pack: its name, and what keeps it out of the bank. A pack held for
    // dropping out again and again stays out until somebody readmits it.
    _vbmsPackHtml(id, pack, a) {
        const t = (k, d, p) => this.t(k, d, p);
        const chip = `<span class="dev-chip">${this._esc(pack)}</span>`;
        const st = (a || {}).state;
        if (st === 'held') return `${chip} <span class="sink-pill bad" title="${this._esc(t('vbms.pack.heldTip', 'It dropped out {n} times in a short time, so it is left out of the bank until it is readmitted.', { n: a.drops }))}">${this._esc(t('vbms.pack.held', 'held out: {n} drops', { n: a.drops }))}</span>
            <button type="button" data-admin class="btn btn-secondary btn-sm" ${this._act('readmitVbmsPack', [id, pack])} aria-label="${this._esc(t('vbms.pack.readmitX', 'Readmit {pack}', { pack }))}"><i aria-hidden="true" class="bi bi-arrow-return-left"></i> ${this._esc(t('vbms.pack.readmit', 'Readmit…'))}</button>`;
        if (st === 'out') return `${chip} <span class="sink-pill warn" title="${this._esc(t('vbms.pack.outTip', 'It gives no usable reading now, so the bank is counted without it.'))}">${this._esc(t('vbms.pack.out', 'out'))}</span>`;
        if (st === 'returning') return `${chip} <span class="sink-pill warn" title="${this._esc(t('vbms.pack.returningTip', 'It reads again, and is counted once it has stayed good for the whole return time.'))}">${this._esc(a.return_in_s != null ? t('vbms.pack.returningIn', 'returns in {s} s', { s: Math.ceil(a.return_in_s) }) : t('vbms.pack.returning', 'returning'))}</span>`;
        return chip;
    },

    async readmitVbmsPack(id, pack) {
        const t = (k, d, p) => this.t(k, d, p);
        if (this._vbmsBusy) return;
        if (!await this.confirmAction({
            title: t('vbms.pack.readmitTitle', 'Readmit {pack}?', { pack }),
            message: t('vbms.pack.readmitMsg', 'It was left out of {name} because it kept dropping out. Check its wiring and readings first. It is counted again only after it has stayed good for the whole return time.', { name: id }),
            confirmLabel: t('vbms.pack.readmitGo', 'Readmit'),
            submit: async () => {
                try {
                    const r = await fetch(`/api/vbms/${encodeURIComponent(id)}/packs/${encodeURIComponent(pack)}/clear`, { method: 'POST' });
                    return r.ok ? null : this._respError(r, await r.json().catch(() => ({})));
                } catch (e) { return this._loadWhy(e); }
            },
        })) return;
        this.showToast('success', t('vbms.pack.readmitted', '{pack} readmitted', { pack }));
        this._loadVbms(true);
    },

    _vbmsCardHtml(id, s) {
        const t = (k, d) => this.t(k, d);
        const st = this._vbmsState(s);
        const packs = (s.packs || []);
        // an aggregation the user opened is drawn open, with what it last showed (VBMS-UI-1)
        const pvOpen = !!this._vbmsOpen?.has(id);
        const packsHtml = packs.length
            ? packs.map(p => this._vbmsPackHtml(id, p, (s.admission || {})[p])).join(' ')
            : `<span class="field-hint">${this._esc(t('vbms.packsNone', 'none'))}</span>`;
        return `
        <div class="settings-card" data-key="${this._esc(id)}" data-vbms="${this._esc(id)}">
            <div class="settings-card-header card-head">
                <h3>
                    <span class="card-name"><span class="status-dot" style="--dot:${st.dot}" aria-hidden="true"></span><span>${this._esc(id)}</span></span>
                    <span class="sink-pill ${st.pill}" title="${this._esc(st.tip)}">${this._esc(st.text)}</span>
                </h3>
                <div class="header-actions">
                    ${s.not_built ? '' : s.armed
                        ? `<button data-admin class="btn btn-secondary btn-sm" ${this._act('setVbmsArmed', [id, false])}><i aria-hidden="true" class="bi bi-shield-slash"></i> ${this._esc(t('vbms.disarm', 'Disarm'))}</button>`
                        : `<button data-admin class="btn btn-primary btn-sm" ${this._act('setVbmsArmed', [id, true])}><i aria-hidden="true" class="bi bi-shield-check"></i> ${this._esc(t('vbms.arm', 'Arm…'))}</button>`}
                    <button data-admin class="btn btn-ghost btn-sm" ${this._act('openVbmsModal', [id])} ${s.armed ? `disabled title="${this._esc(t('vbms.armedEditTip', 'Disarm first to edit'))}"` : ''}><i aria-hidden="true" class="bi bi-pencil"></i> ${this._esc(t('common.edit', 'Edit'))}</button>
                    <button data-admin class="btn btn-ghost btn-sm" ${this._act('deleteVbms', [id])} ${s.armed ? 'disabled' : ''}><i aria-hidden="true" class="bi bi-trash"></i> ${this._esc(t('common.delete', 'Delete'))}</button>
                </div>
            </div>
            <div class="settings-card-body">
                <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-bottom:6px;">
                    <span class="field-hint" style="min-width:110px;">${this._esc(t('vbms.channel', 'CAN interface'))}</span> <code>${this._esc(s.channel || '—')}</code></div>
                <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
                    <span class="field-hint" style="min-width:110px;">${this._esc(t('vbms.packs', 'Source packs'))}</span> ${packsHtml}</div>
                ${s.not_built ? `<p style="margin:8px 0 0;">${this._esc(s.not_built)}</p><p class="field-hint">${this._esc(t('vbms.notBuiltFix', 'The edit form does not show every setting. If it is refused again, correct the virtual_bms block in config.yaml, or delete this one and create it again.'))}</p>` : ''}
                <div style="margin-top:8px;"${s.not_built ? ' hidden' : ''}>
                    <button class="btn btn-ghost btn-sm" data-vbms-pvbtn="${this._esc(id)}" aria-expanded="${pvOpen}" ${this._act('toggleVbmsPreview', [id])}><i aria-hidden="true" class="bi bi-table"></i> <span>${this._esc(pvOpen ? t('vbms.hideAgg', 'Hide aggregation') : t('vbms.showAgg', 'Show aggregation'))}</span></button>
                    <div class="vbms-preview" data-vbms-pv="${this._esc(id)}"${pvOpen ? '' : ' hidden'} style="margin-top:8px;">${(pvOpen && (this._vbmsPvHtml || {})[id]) || ''}</div>
                </div>
            </div>
        </div>`;
    },

    _vbmsPvEl(id) {
        return document.querySelector(`.vbms-preview[data-vbms-pv="${(window.CSS && CSS.escape) ? CSS.escape(id) : id}"]`);
    },

    _vbmsPvButton(id, open) {
        const btn = document.querySelector(`[data-vbms-pvbtn="${(window.CSS && CSS.escape) ? CSS.escape(id) : id}"]`);
        if (!btn) return;
        btn.setAttribute('aria-expanded', open ? 'true' : 'false');
        const span = btn.querySelector('span');
        if (span) span.textContent = open ? this.t('vbms.hideAgg', 'Hide aggregation') : this.t('vbms.showAgg', 'Show aggregation');
    },

    async toggleVbmsPreview(id) {
        const el = this._vbmsPvEl(id);
        if (!el) return;
        this._vbmsOpen = this._vbmsOpen || new Set();
        if (!el.hidden) { el.hidden = true; this._vbmsOpen.delete(id); this._vbmsPvButton(id, false); return; }   // a second click collapses it
        this._vbmsOpen.add(id);
        el.hidden = false;
        el.innerHTML = `<p class="field-hint">${this._esc(this.t('common.loading', 'Loading…'))}</p>`;
        await this._vbmsFillPreview(id);
    },

    // the page's 5 s refresh re-renders every card: an aggregation the user opened stays open
    // and is filled again with fresh values, never collapsed under them (VBMS-UI-1)
    async _vbmsFillPreview(id) {
        const el = this._vbmsPvEl(id);
        if (!el) return;
        this._vbmsPvHtml = this._vbmsPvHtml || {};
        if (!el.innerHTML && this._vbmsPvHtml[id]) el.innerHTML = this._vbmsPvHtml[id];   // no blank flash
        el.hidden = false;
        this._vbmsPvButton(id, true);
        try {
            const pv = await this._getJson(`/api/vbms/${encodeURIComponent(id)}/preview`);
            const now = this._vbmsPvEl(id);                 // the list may have been re-rendered meanwhile
            if (now && this._vbmsOpen && this._vbmsOpen.has(id)) {
                now._stHtml = null;                         // the cards' own redraw wrote in it too
                this._morph(now, this._vbmsPvHtml[id] = this._vbmsPreviewHtml(pv));
            }
        } catch (e) {
            const now = this._vbmsPvEl(id);
            if (now) now.innerHTML = this._vbmsPvHtml[id] = `<p role="alert" style="color:var(--danger-text);">${this._esc(this._loadWhy(e))}</p>`;
        }
    },

    // what the Virtual BMS sends, and from which packs (ADR-0045 L2 transparency)
    _vbmsPreviewHtml(pv) {
        const t = (k, d, p) => this.t(k, d, p);
        const packs = pv.packs || [];
        // the union of canonical keys across packs, in a stable order
        const keys = [...new Set(packs.flatMap(p => Object.keys(p.values || {})))];
        // a pack contributes `voltage`; it is SENT as `pack_voltage` — look the sent value up
        // under the name the gateway says it is sent as, not under the pack's own key
        // nothing goes out while it is not armed, or silent: what it WOULD send is
        // said so, and with too few packs there is nothing it would send either
        const silent = pv.data_state === 'silent', idle = pv.transmitting === false;
        // a pack's own limits go out as the control limits below, under those names
        const limit = { ccl: 'charge_current_limit', dcl: 'discharge_current_limit' };
        const sent = k => (silent ? null : limit[k] ? (pv.control || {})[limit[k]] : (pv.sends || {})[(pv.sent_as || {})[k] || k]);
        const ctl = k => (silent ? null : pv.control[k]);
        // the number in the page's language, with the unit of its field: both the pack's keys and the sent ones
        const unit = k => (/^(soc|soh)$/.test(k) ? '%' : /current|^[cd]cl$/.test(k) ? 'A' : /voltage|^cell_v_/.test(k) ? 'V' : /temp/.test(k) ? '°C' : /capacity/.test(k) ? 'Ah' : '');
        const short = (v, k) => (typeof v !== 'number' ? this._valueWord(v) : v.toLocaleString(this._loc(), { maximumFractionDigits: 3 }) + (unit(k) && ' ' + unit(k)));
        const head = `<tr><th style="text-align:left;">${this._esc(t('vbms.pvField', 'Field'))}</th>`
            + packs.map(p => `<th style="text-align:right;">${this._esc(p.id)}${p.eligible ? '' : ' ⚠'}</th>`).join('')
            + `<th style="text-align:right;">${this._esc(idle ? t('vbms.pvWould', 'Would send') : t('vbms.pvSends', 'Sends'))}</th></tr>`;
        const rows = keys.map(k => `<tr><td><code>${this._esc(k)}</code></td>`
            + packs.map(p => `<td style="text-align:right;">${p.values && p.values[k] != null ? this._esc(short(p.values[k], k)) : '—'}</td>`).join('')
            + `<td style="text-align:right;"><strong>${sent(k) != null ? this._esc(short(sent(k), k)) : '—'}</strong></td></tr>`).join('')
            // the control fields have no pack column: they come from the EMS / the floor, and
            // they are what the inverter obeys — shown, not left out
            + Object.keys(pv.control || {}).map(k => `<tr><td><code>${this._esc(k)}</code></td>`
                + packs.map(() => '<td style="text-align:right;">·</td>').join('')
                + `<td style="text-align:right;"><strong>${ctl(k) != null ? this._esc(short(ctl(k), k)) : '—'}</strong></td></tr>`).join('');
        const packNote = t('vbms.pvLive', '{live} of {total} packs live', { live: pv.packs_live, total: pv.packs_total });
        let cross = '';
        const xc = pv.inverter_check;
        if (xc) {
            const cell = (c, unit) => `${c.sent != null ? this._esc(short(c.sent, unit)) : '—'} → ${c.received != null ? this._esc(short(c.received, unit)) : '—'} ${c.received == null ? '' : (c.match ? '✓' : '⚠')}`;
            cross = `<p class="field-hint" style="margin-bottom:4px;">${this._esc(t('vbms.feeds', 'Feeds'))} <code>${this._esc(xc.inverter)}</code> — ${this._esc(t('vbms.pvSent', 'we send → it reads'))}: SOC ${cell(xc.soc, 'soc')} · V ${cell(xc.voltage, 'voltage')}</p>`;
        }
        const line = text => `<p class="field-hint" data-vbms-gap><i aria-hidden="true" class="bi bi-exclamation-triangle"></i> ${this._esc(text)}</p>`;
        const gaps = packs.map(p => ((p.left_out || []).length ? line(t('vbms.pvLeftOut', '{pack} is not counted: {why}', { pack: p.id, why: this._vbmsWhyOut(p.left_out) })) : '')
            + ((p.not_read || []).length ? line(t('vbms.pvNotRead', 'Not read from {pack}: {fields}', { pack: p.id, fields: p.not_read.join(', ') })) : '')).join('');
        const quiet = silent ? t('vbms.pvSilent', 'Too few packs are live: it sends nothing.') : idle ? t('vbms.pvIdle', 'It is not transmitting now.') : '';
        return cross + gaps + (quiet ? `<p class="field-hint" data-vbms-quiet><i aria-hidden="true" class="bi bi-info-circle"></i> ${this._esc(quiet)}</p>` : '') + `<p class="field-hint">${this._esc(packNote)} · ${this._esc(t('vbms.pvFrames', 'frames'))}: ${this._esc((pv.frames || []).join(' '))}${pv.send_optional === false ? ` (${this._esc(t('vbms.pvCoreOnly', 'core only'))})` : ''}</p>${keys.includes('current') ? `<p class="field-hint">${this._esc(t('vbms.pvSign', 'Current: + is charging, − is discharging.'))}</p>` : ''}
            <table class="data-table" style="font-size:12.5px;"><thead>${head}</thead><tbody>${rows || `<tr><td colspan="99" class="field-hint">${this._esc(t('vbms.pvNoData', 'no live pack data'))}</td></tr>`}</tbody></table>`;
    },

    async setVbmsArmed(id, arm) {
        const t = (k, d, p) => this.t(k, d, p);
        if (this._vbmsBusy) return;                     // one change at a time: a second click is not a second request
        const cur = this._vbmsCardEl(id);
        const channel = (cur && cur.querySelector('code')) ? cur.querySelector('code').textContent : 'CAN';
        if (arm && !await this.confirmAction({
            title: t('vbms.armTitle', 'Arm {name}?', { name: id }),
            message: t('vbms.armConfirm', 'The Virtual BMS starts transmitting to the inverter over {channel}. The inverter will follow its limits and readings — make sure the CAN interface is out of listen-only.', { channel }),
            confirmLabel: t('vbms.armGo', 'Arm'),
            danger: true,
        })) return;
        this._vbmsBusy = true;
        const doIt = () => fetch(`/api/vbms/${encodeURIComponent(id)}/${arm ? 'arm' : 'disarm'}`, { method: 'POST' });
        try {
            let r = await doIt();
            let d = await r.json().catch(() => ({}));
            // a 409 carrying prerequisites is the guided case (ADR-0046); any other 409 falls
            // through to the error toast below (a config_blocked config.yaml is shown as-is)
            if (r.status === 409 && d.detail?.prerequisites) {   // not config_blocked → the guided path
                if (!await this._resolvePrerequisites(d.detail.prerequisites)) return;   // later / fix failed
                r = await doIt();                           // retry once the prerequisite is enabled
                d = await r.json().catch(() => ({}));
            }
            if (!r.ok) {
                const why = d.detail?.errors ? d.detail.errors.join(' ') : this._errMsg(d);
                this.showToast('error', arm ? t('vbms.armFail', 'Could not arm') : t('vbms.disarmFail', 'Could not disarm'), why);
                return;
            }
            this.showToast('success', arm ? t('vbms.armedToast', '{name} armed', { name: id }) : t('vbms.disarmedToast', '{name} disarmed', { name: id }), '');
        } catch (e) {
            this.showToast('error', arm ? t('vbms.armFail', 'Could not arm') : t('vbms.disarmFail', 'Could not disarm'), this._errMsg(e));
        } finally {
            this._vbmsBusy = false;
        }
        this._loadVbms(true);
    },

    // the list could not be refreshed: a visible notice above the (now unverified) cards
    _vbmsMarkStale(el, stale) {
        if (!el) return;
        const old = document.getElementById('vbmsStaleNote');
        if (old && old.remove) old.remove();
        if (!stale || !el.insertAdjacentHTML) return;
        el.insertAdjacentHTML('afterbegin', `<p id="vbmsStaleNote" role="status" class="field-hint" style="color:var(--warning-text);"><i aria-hidden="true" class="bi bi-exclamation-triangle"></i> ${this._esc(this.t('vbms.stale', 'The gateway did not answer — what is shown below may be out of date. Retrying…'))}</p>`);
    },

    _vbmsCardEl(id) {
        return document.querySelector(`.settings-card[data-vbms="${(window.CSS && CSS.escape) ? CSS.escape(id) : id}"]`);
    },

    // a self-cancelling poll: keeps "transmitting" honest (the executor can stop on a CAN
    // fault) without a leaked interval — it stops itself the moment we leave the page, and
    // never re-renders over an open confirm / an in-flight action.
    _vbmsSchedulePoll() {
        clearTimeout(this._vbmsPoll);
        this._vbmsPoll = setTimeout(() => {
            if (this.currentPage !== 'vbms') return;        // left the page → stop (renderVbmsPage re-arms it)
            if (this._vbmsBusy) { this._vbmsSchedulePoll(); return; }   // an action is in flight → try again later
            this._loadVbms(true);                           // reloads, which reschedules the next tick
        }, 5000);
    },

    // ── add / edit modal (ADR-0045 L1) ───────────────────────────────────
    async openVbmsModal(id) {
        const t = (k, d) => this.t(k, d);
        this._vbmsEditing = id || null;
        const mine = this._turn('vbmsModal');
        const body = document.getElementById('vbmsModalBody');
        const fb = document.getElementById('vbmsModalFeedback');
        if (fb) fb.textContent = '';
        document.getElementById('vbmsModalTitle').textContent = id ? t('vbms.editTitle', 'Edit Virtual BMS') : t('vbms.add', 'Add Virtual BMS');
        body.innerHTML = `<p class="field-hint">${this._esc(t('common.loading', 'Loading…'))}</p>`;
        this.openModal('vbmsModal');
        let ports, sources, profiles, inst = {};
        try {
            [ports, sources, profiles] = await Promise.all([
                this._getJson(`/api/vbms/ports${id ? `?editing=${encodeURIComponent(id)}` : ''}`).then(d => d.ports || []),
                this._getJson('/api/vbms/sources').then(d => d.sources || []),
                this._getJson('/api/vbms/profiles').then(d => d.profiles || []),
            ]);
            if (id) inst = await this._getJson(`/api/vbms/${encodeURIComponent(id)}`);
        } catch (e) {
            if (mine()) body.innerHTML = this._loadFailed(t('vbms.formFailed', 'The form could not be loaded'), e,
                `<button type="button" class="btn btn-ghost btn-sm" ${this._act('openVbmsModal', [id || ''])}>${this._esc(t('common.retry', 'Try again'))}</button>`);
            return;
        }
        if (mine()) body.innerHTML = this._vbmsFormHtml(inst, ports, sources, profiles);
    },

    _vbmsFormHtml(inst, ports, sources, profiles) {
        const t = (k, d) => this.t(k, d);
        const editing = !!this._vbmsEditing;
        const bounds = inst.bounds || {}, floor = inst.floor || {};
        const ccl = (bounds.charge_current_limit || [])[1] ?? 80;
        const dcl = (bounds.discharge_current_limit || [])[1] ?? 180;
        const cvl = floor.charge_voltage_limit ?? 57.6;
        const dvl = floor.discharge_voltage_limit ?? 46.4;
        const chosenPacks = new Set(inst.packs || []);
        const num = (id, label, val, step) => `<div class="form-group"><label class="form-label" for="${id}">${this._esc(label)}</label>
            <input class="input" type="number" id="${id}" value="${val}" step="${step || 'any'}" min="0"></div>`;
        const portOpt = p => {
            const reserved = p.availability === 'reserved';
            const note = reserved ? ` — ${t('vbms.portReserved', 'reserved by')} ${p.publisher}`
                : p.availability === 'available_shared' ? ` — ${t('vbms.portShared', 'also used by')} ${(p.readers || []).join(', ')}` : '';
            const lo = p.listen_only ? ' ⚠ listen-only' : '';
            const sel = p.name === inst.channel ? 'selected' : '';
            return `<option value="${this._esc(p.name)}" ${reserved ? 'disabled' : ''} ${sel}>${this._esc(p.name + note + lo)}</option>`;
        };
        const warnLO = ports.some(p => p.listen_only && (p.name === inst.channel || p.availability !== 'reserved'));
        return `
        <div class="form-group"><label class="form-label" for="vbfId">${this._esc(t('vbms.fId', 'Id'))}</label>
            <input class="input" id="vbfId" value="${this._esc(inst.id || '')}" ${editing ? 'disabled' : ''} placeholder="deye-vbms"></div>
        <div class="form-group"><label class="form-label" for="vbfName">${this._esc(t('vbms.fName', 'Name (optional)'))}</label>
            <input class="input" id="vbfName" value="${this._esc(inst.name || '')}"></div>
        <div class="form-group"><label class="form-label" for="vbfProfile">${this._esc(t('vbms.fProfile', 'Protocol profile'))}</label>
            <select class="input" id="vbfProfile">${profiles.map(p => `<option value="${this._esc(p.id)}" ${p.id === inst.profile ? 'selected' : ''}>${this._esc(p.name || p.id)}</option>`).join('')}</select></div>
        <div class="form-group"><label class="form-label" for="vbfPort">${this._esc(t('vbms.channel', 'CAN interface'))}</label>
            <select class="input" id="vbfPort">${ports.map(portOpt).join('') || `<option value="">${this._esc(t('vbms.noPorts', 'no CAN interfaces found'))}</option>`}</select>
            ${warnLO ? `<p class="field-hint" style="color:var(--warning-text);">${this._esc(t('vbms.loWarn', 'A listen-only port can be saved, but it will not transmit until it is taken out of listen-only on the host.'))}</p>` : ''}</div>
        <div class="form-group"><div class="form-label" id="vbfPacksLabel">${this._esc(t('vbms.packs', 'Source packs'))}</div>
            <div id="vbfPacks" class="check-grid" role="group" aria-labelledby="vbfPacksLabel">${sources.length ? sources.map(s => `<label class="checkbox-label"><input type="checkbox" value="${this._esc(s.id)}" ${chosenPacks.has(s.id) ? 'checked' : ''}> <span>${this._esc(s.name || s.id)}</span></label>`).join('')
                : `<span class="field-hint">${this._esc(t('vbms.noSources', 'no battery devices configured'))}</span>`}</div></div>
        <div class="field-grid">
            ${num('vbfCcl', t('vbms.fCcl', 'Charge limit (A)'), ccl)}
            ${num('vbfDcl', t('vbms.fDcl', 'Discharge limit (A)'), dcl)}
            ${num('vbfCvl', t('vbms.fCvl', 'Charge voltage (V)'), cvl, '0.1')}
            ${num('vbfDvl', t('vbms.fDvl', 'Discharge voltage (V)'), dvl, '0.1')}
        </div>
        <div class="form-group"><label class="form-label" for="vbfManuf">${this._esc(t('vbms.fManuf', 'Manufacturer'))}</label>
            <input class="input" id="vbfManuf" value="${this._esc(editing ? inst.manufacturer || '' : 'SHEnergy')}"></div>
        <div class="form-group"><label class="form-label" for="vbfInverter">${this._esc(t('vbms.fInverter', 'Inverter it feeds (optional)'))}</label>
            <input class="input" id="vbfInverter" value="${this._esc(inst.inverter || '')}" placeholder="deye">
            <p class="field-hint">${this._esc(t('vbms.inverterHint', 'A device id — the preview then cross-checks what we send against what this inverter reports receiving.'))}</p></div>
        <div class="form-group"><label class="checkbox-label"><input type="checkbox" id="vbfSendOptional" ${((inst.fields || {}).send_optional !== false) ? 'checked' : ''}> <span>${this._esc(t('vbms.fSendOptional', 'Send optional detail frames (cell extremes, alarms, manufacturer)'))}</span></label>
            <p class="field-hint">${this._esc(t('vbms.sendOptionalHint', 'Off sends only the frames the inverter needs (limits, SOC, V/I/T, enables).'))}</p></div>`;
    },

    async saveVbmsModal() {
        const t = (k, d) => this.t(k, d);
        const fb = document.getElementById('vbmsModalFeedback');
        const val = id => (document.getElementById(id) || {}).value;
        const numv = id => parseFloat(val(id));
        const packs = [...document.querySelectorAll('#vbfPacks input:checked')].map(c => c.value);
        const editing = this._vbmsEditing;
        if (!document.getElementById('vbfId')) return;            // the form did not load: nothing to save
        // left empty: null clears what is stored, a new one simply has none
        const text = id => (val(id) || '').trim() || (editing ? null : undefined);
        const body = {
            id: editing || (val('vbfId') || '').trim(),
            name: text('vbfName'),
            profile: val('vbfProfile'),
            channel: val('vbfPort'),
            packs,
            bounds: { charge_current_limit: [0, numv('vbfCcl')], discharge_current_limit: [0, numv('vbfDcl')] },
            floor: { charge_current_limit: 0, discharge_current_limit: 0,
                     charge_voltage_limit: numv('vbfCvl'), discharge_voltage_limit: numv('vbfDvl'),
                     charge_enable: 0, discharge_enable: 0 },
            manufacturer: text('vbfManuf'),
            inverter: text('vbfInverter'),
            fields: { send_optional: !!(document.getElementById('vbfSendOptional') || {}).checked },
        };
        if (fb) fb.textContent = '';
        const mine = this._here('vbmsModal');
        try {
            const url = editing ? `/api/vbms/${encodeURIComponent(editing)}` : '/api/vbms';
            const r = await fetch(url, { method: editing ? 'PATCH' : 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
            const d = await r.json().catch(() => ({}));
            if (!r.ok) {
                const why = d.detail?.errors ? d.detail.errors.join('\n') : this._errMsg(d);
                if (fb && mine()) fb.textContent = why; else this.showToast('error', t('vbms.saveFail', 'Could not save'), why);
                return;
            }
            if (mine()) this.closeModal('vbmsModal');
            this.showToast('success', editing ? t('vbms.savedEdit', 'Virtual BMS updated') : t('vbms.savedNew', 'Virtual BMS created'), body.id);
            this._loadVbms(true);
        } catch (e) {
            if (fb && mine()) fb.textContent = this._errMsg(e); else this.showToast('error', t('vbms.saveFail', 'Could not save'), this._errMsg(e));
        }
    },

    async deleteVbms(id) {
        const t = (k, d, p) => this.t(k, d, p);
        if (!await this.confirmAction({
            title: t('vbms.deleteTitle', 'Delete {name}?', { name: id }),
            message: t('vbms.deleteConfirm', 'The Virtual BMS and its configuration are removed. This cannot be undone.'),
            confirmLabel: t('common.delete', 'Delete'), danger: true,
        })) return;
        try {
            const r = await fetch(`/api/vbms/${encodeURIComponent(id)}`, { method: 'DELETE' });
            const d = await r.json().catch(() => ({}));
            if (!r.ok) {
                this.showToast('error', t('vbms.deleteFail', 'Could not delete'), d.detail?.errors ? d.detail.errors.join(' ') : this._errMsg(d));
                return;
            }
            this.showToast('success', t('vbms.deleted', 'Virtual BMS deleted'), id);
            this._loadVbms(true);
        } catch (e) {
            this.showToast('error', t('vbms.deleteFail', 'Could not delete'), this._errMsg(e));
        }
    },
});
