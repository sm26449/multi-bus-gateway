/* Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
 * Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>
 * SPDX-License-Identifier: AGPL-3.0-or-later
 */
/* Rules — the declarative controller's page (docs/rules-design.md §6).
 *
 * One card per rule: state in words, the signal, want → actual per unit, the
 * last decision and its reason, Arm / Shadow, Clamp, Override, Edit, Delete,
 * and the decision log. The editor builds a rule from its parts with a live
 * preview of what it would decide right now. A new rule is always shadow.
 */
Object.assign(JanitzaMonitor.prototype, {

    _stopRulesPolls() {
        if (this._rulesTimer) { clearInterval(this._rulesTimer); this._rulesTimer = null; }
    },

    /** A command's result on the rule card, in the page's language (the
     *  API answers in words: sent, queued, success, cancelled …). */
    _ruleResult(r) {
        const known = ['sent', 'queued', 'success', 'rejected', 'cancelled', 'error', 'mismatch', 'unverified', 'timeout'];
        return known.includes(r) ? this.t(`rules.result.${r}`, r) : r;
    },

    // what a rule decided, in words; one the page does not know stays as the API says it
    _ruleAct(a) {
        const known = ['idle', 'hold', 'shadow', 'yield', 'sweep', 'run', 'stale'];
        return known.includes(a) ? this.t(`rules.act_${a}`, a) : a;
    },

    _ruleWhy(reason) {
        return String(reason || '').replace('read-back already matches, nothing to send',
            () => this.t('rules.why.matches', 'the device already holds it, nothing to send'));
    },

    async renderRulesPage() {
        const el = document.getElementById('rulesContent');
        if (!el) return;
        this._stopRulesPolls();
        for (const [id, fn] of [['rulesAddBtn', () => this.openRuleModal('')], ['rulesRefreshBtn', () => this.renderRulesPage()],
                                ['rulesImportBtn', () => this.openRulesImport()]]) {
            const b = document.getElementById(id);
            if (b && !b._wired) { b._wired = true; b.addEventListener('click', fn); }
        }
        const sa = document.getElementById('seqAddBtn');
        if (sa && !sa._wired) { sa._wired = true; sa.addEventListener('click', () => this.openSequenceModal('')); }
        await this._loadRules();
        if (this._loadSequences) await this._loadSequences();
        this._rulesTimer = setInterval(() => { this._loadRules(true); if (this._loadSequences) this._loadSequences(true); }, 5000);
    },

    async _loadRules(quiet = false) {
        const el = document.getElementById('rulesContent');
        if (!el) return;
        const t = (k, d) => this.t(k, d);
        let rules;
        try { rules = (await this._getJson('/api/rules')).rules || []; }
        catch (e) {
            if (this._rules && el.children.length && !el.querySelector(':scope > [role="alert"]')) this._markOld(el, e);
            else this._morph(el, this._loadFailed(t('rules.loadFailed', 'The rules could not be loaded'), e,
                `<button type="button" class="btn btn-ghost btn-sm" ${this._act('_loadRules', [])}>${t('common.retry', 'Try again')}</button>`));
            return;
        }
        this._rules = rules;
        el.querySelector(':scope > .load-old')?.remove();
        const open = new Set([...el.querySelectorAll('[data-rule-decisions]:not([hidden])')].map(x => x.dataset.ruleDecisions));
        if (!rules.length) {
            this._morph(el, this._emptyState({ icon: 'bi-sliders2', title: t('rules.noneTitle', 'No rules yet'),
                body: t('rules.noneBody', 'A rule watches live values and asks a device for what it wants — an over-voltage limit, a restore when the grid is gone. A new rule starts in shadow: it decides and says so, but writes nothing until you arm it.') }));
            return;
        }
        // only what changed is touched: an open menu, the focus and a selection survive the refresh
        this._morph(el, rules.map(r => this._ruleCardHtml(r, open.has(r.id))).join(''));
        for (const id of open) this._loadRuleDecisions(id);
        // a rule opened from the Status page keeps its highlight across a redraw
        if (this._applyPendingFocus) this._applyPendingFocus();
    },

    _ruleStateDot(r) {
        const st = r.live?.state;
        if (st === 'stale') return 'var(--text-secondary,#888)';
        if (st === 'normal' || st === 'false' || st === 'off' || st === 'holding') return 'var(--success,#22c55e)';
        if (r.kind === 'steps') {
            const i = (r.steps || []).findIndex(s => s.label === st);
            return i >= (r.steps || []).length - 1 ? 'var(--danger,#ef4444)' : 'var(--warning,#f59e0b)';
        }
        return 'var(--warning,#f59e0b)';
    },

    // a rule's signal: a number, a yes/no, or — a condition with a release —
    // the pair [when, release]
    _tipWant() {
        return this.t('rules.wantTip', 'What the rule wants the device to hold. In shadow, what it would send.');
    },

    _tipActual() {
        return this.t('rules.actualTip', 'What the device says it holds, read back from it; in brackets, how long ago that reading was taken.');
    },

    _fmtSig(sig) {
        if (Array.isArray(sig)) {
            const yn = x => x ? this.t('rules.yes', 'yes') : this.t('rules.no', 'no');
            return `${this.t('rules.when', 'When')} ${yn(sig[0])} · ${this.t('rules.untilShort', 'until')} ${yn(sig[1])}`;
        }
        return typeof sig === 'number' ? sig.toFixed(1) : String(sig);
    },

    // days as people read them on the card (translated), or as the field
    // takes them back (`raw`: Mon-Fri, `all`) whatever the page language
    _daysText(days, raw = false) {
        const names = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].map(d => raw ? d : this.t(`rules.day${d}`, d));
        if ((days || []).length === 7) return raw ? 'all' : this.t('rules.everyDay', 'every day');
        const runs = []; let start = null;
        days.forEach((d, i) => {
            if (start === null) start = d;
            if (i + 1 === days.length || days[i + 1] !== d + 1) { runs.push(start === d ? names[d - 1] : `${names[start - 1]}-${names[d - 1]}`); start = null; }
        });
        return runs.join(',');
    },

    _scheduleLine(r) {
        return (r.schedule || []).map(e => `${e.label ? e.label + ': ' : ''}${this._daysText(e.days)} ${e.at} → ${e.params ? this._fmtWant(e.params) : e.value}`).join(' · ')
            + (r.when ? ` · ${this.t('rules.onlyWhen', 'only when')} ${r.when}` : '');
    },

    _trimLine(r) {
        const t = (k, d) => this.t(k, d);
        const by = r.gain != null ? `${t('rules.trimGainShort', 'gain')} ${r.gain} (≤ ${r.step})` : `± ${r.step}`;
        return `${t('rules.trimAbove', 'Raise while over')} ${r.above} · ${t('rules.trimBelow', 'Lower while under')} ${r.below} · ${by} · ${r.min}…${r.max}`
            + (r.off_value != null ? ` · ${t('rules.trimOffShort', 'off')} ${r.off_value}` : '');
    },

    _fmtMinutes(m) {
        return m >= 60 ? `${Math.floor(m / 60)} h ${m % 60} min` : `${m} min`;
    },

    _fmtWant(w) {
        if (!w) return '—';
        return Object.entries(w).map(([k, v]) => `${k} ${v}`).join(', ');
    },

    _ruleTargetText(r) {
        const tg = r.target || {};
        return tg.device ? `${tg.device} · ${tg.command}` : `${tg.endpoint} / ${tg.group} · ${tg.command}`;
    },

    // what a rule's formulas read that this gateway does not have (the
    // server's `inputs`), one problem in words
    _ruleInputText(p) {
        const t = (k, d, x) => this.t(k, d, x);
        const ref = p.ref || '';
        const dot = ref.indexOf('.');
        const dev = dot < 0 ? ref : ref.slice(0, dot), field = dot < 0 ? '' : ref.slice(dot + 1);
        if (p.problem === 'no_device') return t('rules.in.noDevice', '{ref}: there is no device or installation {dev}', { ref, dev });
        if (p.problem === 'nothing_read') return t('rules.in.nothingRead', '{ref}: {dev} reads no measurement yet', { ref, dev });
        return t('rules.in.noField', '{ref}: {dev} has no field {field}', { ref, dev, field })
            + (p.hint ? ' — ' + t('rules.in.didYouMean', 'did you mean {hint}?', { hint: `${dev}.${p.hint}` }) : '');
    },

    // red when an armed rule reads a device that is not here (it can only
    // ever be stale); amber for a field or a device that reads nothing yet
    _ruleInputsSev(r) {
        const ins = r.inputs || [];
        if (!ins.length) return '';
        return r.mode === 'armed' && r.enabled !== false && ins.some(p => p.problem === 'no_device') ? 'bad' : 'warn';
    },

    _ruleInputsHtml(inputs, sev) {
        if (!inputs || !inputs.length) return '';
        const color = sev === 'bad' ? 'var(--danger,#c0392b)' : 'var(--warning,#b7791f)';
        return `<ul data-rule-inputs-list style="margin:0 0 8px;padding-left:18px;color:${color};font-size:12.5px;">
            ${inputs.map(p => `<li>${this._esc(this._ruleInputText(p))}</li>`).join('')}</ul>`;
    },

    _ruleCardHtml(r, decisionsOpen) {
        const t = (k, d) => this.t(k, d);
        const lv = r.live || {};
        const armed = r.mode === 'armed';
        const units = Object.entries(lv.units || {});
        const last = lv.last;
        const tm = r.timing || {};
        const inSev = this._ruleInputsSev(r);
        const lit = !!this._pendingFocus?.done && this._pendingFocus.sel === `[data-rule="${CSS.escape(String(r.id))}"]`;
        // UX-02: an armed badge is a configured MODE, not proof that protection is
        // operating. When a rule that reads device values is armed but has no current
        // input — it cannot run, its device is absent, or its signal is null (e.g. the
        // source is asleep at night) — say so on the badge instead of a reassuring
        // green "Armed". This is honest presentation, not a claim of a fault.
        const readsDevice = r.kind === 'steps' || r.kind === 'trim' || (r.inputs && r.inputs.length);
        const inputUnavailable = armed && (!!lv.error || inSev === 'bad' || (lv.signal == null && readsDevice));
        // on/off is known when the rule has an off value: `off`, or a condition's `else`
        const counting = r.off_value != null || (r.kind === 'condition' && r.else) || ['min_on_s', 'min_off_s', 'max_on_s', 'max_starts_per_h'].some(k => tm[k]);
        const today = u => `${this._fmtMinutes(u.run_today_min || 0)} · ${u.starts_today || 0}×`;
        const unitsHtml = units.map(([dev, u]) => {
            const paused = u.paused_until && u.paused_until * 1000 > Date.now();
            return `<tr>
                <td><code>${this._esc(dev)}</code></td>
                <td>${this._esc(u.state || '')}</td>
                <td>${this._esc(this._fmtWant(u.want))}</td>
                ${counting ? `<td title="${t('rules.todayHint', 'Run time and starts today (local time); in shadow, what it would have done')}">${this._esc(today(u))}</td>` : ''}
                <td>${u.actual != null ? `${u.actual}${u.actual_age_s != null ? ` <span class="field-hint">(${this.t('rules.readAgo', 'read {ago}', { ago: this._ago(u.actual_age_s) })})</span>` : ''}` : '—'}</td>
                <td>${u.clamp ? `≤ ${u.clamp.max}${u.clamp.expires_at ? ` ${t('rules.until', 'until')} ${new Date(u.clamp.expires_at * 1000).toLocaleTimeString(this._loc())}` : ''}` : ''}
                    ${paused ? `<span class="sink-pill warn">${t('rules.paused', 'paused')} ${t('rules.until', 'until')} ${new Date(u.paused_until * 1000).toLocaleTimeString(this._loc())}</span>` : ''}
                    ${u.failures ? `<span class="sink-pill bad">${u.failures} ${t('rules.failures', 'failures')}</span>` : ''}
                    ${u.yielding_to ? `<span class="sink-pill off" title="${t('rules.yieldsHint', 'Another rule drives this target now; this one writes nothing until it wins again')}">${t('rules.yieldsTo', 'yields to')} ${this._esc(u.yielding_to)}</span>` : ''}
                    ${u.forced && u.forced.until * 1000 > Date.now() ? `<span class="sink-pill warn">${t('rules.forcedPill', 'forced')} ${this._esc(this._fmtWant(u.forced.params))} ${t('rules.until', 'until')} ${new Date(u.forced.until * 1000).toLocaleTimeString(this._loc())}</span>` : ''}</td></tr>`;
        }).join('');
        return `
        <div class="settings-card${lit ? ' st-highlight' : ''}" data-key="${this._esc(r.id)}" data-rule="${this._esc(r.id)}"${lit ? ' tabindex="-1"' : ''}>
            <div class="settings-card-header card-head">
                <h3>
                    <span class="card-name"><span class="status-dot" style="--dot:${this._ruleStateDot(r)}" aria-hidden="true"></span><span>${this._esc(r.label || r.id)}</span></span> <span class="dev-chip">${this._esc(r.id)}</span>
                    <span class="sink-pill ${armed ? (inputUnavailable ? 'warn' : 'ok') : 'warn'}"${inputUnavailable ? ` title="${this._esc(t('rules.armedNoInput.tip', 'The rule is armed, but it has no current input value right now (the source may be asleep or unreachable), so it cannot act until a reading returns.'))}"` : ''}>${armed ? (inputUnavailable ? t('rules.armedNoInput', 'Armed · input unavailable') : t('rules.armed', 'Armed')) : t('rules.shadow', 'Shadow')}</span>
                    ${r.layer || r.priority != null ? `<span class="dev-chip" title="${t('rules.layerHint', 'Several rules may drive one target: the higher priority wins it')}">${this._esc(t('rules.layer_' + (r.layer || 'schedule'), r.layer || 'schedule'))}${r.priority != null ? ` · ${r.priority}` : ''}</span>` : ''}
                    ${r.enabled ? '' : `<span class="sink-pill off">${t('devices.disabled', 'disabled')}</span>`}
                    ${lv.error ? `<span class="sink-pill bad" title="${this._esc(lv.error)}">${t('rules.cannotRun', 'cannot run')}</span>` : ''}
                    ${inSev ? `<span class="sink-pill ${inSev}" data-rule-inputs title="${this._esc((r.inputs || []).map(p => this._ruleInputText(p)).join('\n'))}">${t('rules.inputsUnknown', 'inputs unknown')}</span>` : ''}
                </h3>
                <div class="header-actions">
                    <!-- UX-07: the frequent READ-ONLY action leads and is prominent; the
                         consequential overrides (clamp/pause/force) move into one explicit
                         control menu; edit and delete stay secondary icons. -->
                    <button class="btn btn-secondary btn-sm" ${this._act('toggleRuleDecisions', [r.id])}><i aria-hidden="true" class="bi bi-journal-text"></i> ${t('rules.decisions', 'Decisions')}</button>
                    <button data-admin class="btn btn-sm ${armed ? 'btn-secondary' : 'btn-primary'}" ${this._act('setRuleMode', [r.id, armed ? 'shadow' : 'armed'])} ${lv.error && !armed ? 'disabled' : ''}>
                        <i aria-hidden="true" class="bi ${armed ? 'bi-eye' : 'bi-shield-check'}"></i> ${armed ? t('rules.toShadow', 'To shadow') : t('rules.arm', 'Arm…')}</button>
                    <button data-admin class="btn btn-ghost btn-sm" ${this._act('setRuleEnabled', [r.id, !r.enabled])} title="${r.enabled ? t('rules.disableHint', 'Stop the rule: it decides nothing until enabled again') : t('rules.enableHint', 'Let the rule decide again')}"><i aria-hidden="true" class="bi ${r.enabled ? 'bi-toggle-on' : 'bi-toggle-off'}"></i> ${r.enabled ? t('rules.disable', 'Disable') : t('rules.enable', 'Enable')}</button>
                    ${(() => { const mid = 'ruleOv-' + String(r.id).replace(/[^\w-]/g, '_'), shown = document.getElementById(mid)?.hidden === false; return `<div class="mbg-menu-wrap">
                        <button data-admin type="button" class="btn btn-ghost btn-sm" aria-haspopup="menu" aria-expanded="${shown}" aria-controls="${mid}" ${this._act('_menuToggle', [], { el: true })} title="${t('rules.overridesHint', 'Manual overrides: clamp, pause or force this rule')}"><i aria-hidden="true" class="bi bi-sliders"></i> ${t('rules.overrides', 'Overrides')} <i aria-hidden="true" class="bi bi-chevron-down"></i></button>
                        <div class="mbg-menu" role="menu" id="${mid}"${shown ? '' : ' hidden'}>
                            <button role="menuitem" data-admin type="button" ${this._act('openRuleClamp', [r.id])}><i aria-hidden="true" class="bi bi-arrow-down-square"></i> ${t('rules.clamp', 'Clamp…')}</button>
                            <button role="menuitem" data-admin type="button" ${this._act('openRuleOverride', [r.id])}><i aria-hidden="true" class="bi bi-pause-circle"></i> ${t('rules.override', 'Pause…')}</button>
                            <button role="menuitem" data-admin type="button" ${this._act('openRuleForce', [r.id])}><i aria-hidden="true" class="bi bi-lightning-charge"></i> ${t('rules.force', 'Force…')}</button>
                        </div></div>`; })()}
                    <a class="btn btn-ghost btn-sm" href="/api/rules/export?ids=${encodeURIComponent(r.id)}" download title="${t('rules.exportOne', 'Export this rule (YAML)')}" aria-label="${t('rules.exportOne', 'Export this rule (YAML)')}"><i aria-hidden="true" class="bi bi-download"></i></a>
                    <button data-admin class="btn btn-ghost btn-sm" ${this._act('openRuleModal', [r.id])} title="${t('common.edit', 'Edit')}" aria-label="${t('common.edit', 'Edit')}"><i aria-hidden="true" class="bi bi-pencil"></i></button>
                    <button data-admin class="btn btn-ghost btn-sm" ${this._act('deleteRule', [r.id])} title="${t('common.delete', 'Delete')}" aria-label="${t('common.delete', 'Delete')}"><i aria-hidden="true" class="bi bi-trash"></i></button>
                </div>
            </div>
            <div class="settings-card-body">
                ${lv.error ? `<p style="margin:0 0 8px;color:var(--danger,#c0392b);">${this._esc(lv.error)}</p>` : ''}
                ${this._ruleInputsHtml(r.inputs, inSev)}
                <div style="display:flex;gap:18px;flex-wrap:wrap;font-size:13px;margin-bottom:8px;">
                    <span><b>${t('rules.target', 'Target')}</b>: ${this._esc(this._ruleTargetText(r))}</span>
                    <span><b>${t('rules.state', 'State')}</b>: ${this._esc(lv.state || '—')}</span>
                    <span title="${t('rules.signalTip', 'The rule\'s expression, worked out now from the live values. Steps compare it with their thresholds; a trim lowers while it is under the low threshold, raises while it is over the high one, and holds between.')}"><b>${t('rules.signal', 'Signal')}</b>: ${lv.signal == null ? '—' : this._esc(this._fmtSig(lv.signal))}${r.signal_unit && lv.signal != null ? ` ${this._esc(r.signal_unit)}` : ''}
                        <span class="field-hint">${this._esc(r.kind === 'condition' || r.kind === 'schedule' ? (r.when || '') : r.signal)}</span></span>
                </div>
                ${r.kind === 'schedule' ? `<div class="field-hint" style="margin-bottom:8px;">${this._esc(this._scheduleLine(r))}</div>`
                 : r.kind === 'trim' ? `<div class="field-hint" style="margin-bottom:8px;">${this._esc(this._trimLine(r))}</div>`
                 : r.kind === 'steps' ? `<div class="field-hint" style="margin-bottom:8px;">${t('rules.stepsLine', 'Steps')}: ${this._esc((r.steps || []).map(s => `${s.label} ≥ ${s.at} → ${s.value}${s.fast ? ' ⚡' : ''}`).join(' · '))} · ${t('rules.releaseLine', 'normal under')} ${this._esc(r.release_below)} → ${this._esc(this._fmtWant(r.normal))}${this._ruleTuningLine(r)}</div>`
                                     : `<div class="field-hint" style="margin-bottom:8px;">${t('rules.whenTrue', 'when true')}: ${this._esc(this._fmtWant(r.then?.params))} · ${t('rules.whenFalse', 'when false')}: ${this._esc(r.else ? this._fmtWant(r.else.params) : t('rules.nothing', 'nothing'))}</div>`}
                ${units.length ? `<div class="table-wrap"><table class="table"><thead><tr>
                    <th>${t('rules.unit', 'Unit')}</th><th>${t('rules.state', 'State')}</th><th title="${this._esc(this._tipWant())}">${t('rules.want', 'Want')} <i aria-hidden="true" class="bi bi-info-circle"></i></th>${counting ? `<th>${t('rules.today', 'Today')}</th>` : ''}<th title="${this._esc(this._tipActual())}">${t('rules.actual', 'Actual')} <i aria-hidden="true" class="bi bi-info-circle"></i></th><th></th></tr></thead>
                    <tbody>${unitsHtml}</tbody></table></div>` : ''}
                <div style="margin-top:8px;font-size:12.5px;">
                    ${last ? `<b>${t('rules.lastDecision', 'Last decision')}</b>: ${this._esc(this._ruleAct(last.action))} — ${this._esc(this._ruleWhy(last.reason))} <span class="field-hint">${new Date(last.ts * 1000).toLocaleTimeString(this._loc())}${last.result ? ` · ${this._esc(this._ruleResult(last.result))}` : ''}</span>`
                           : `<span class="field-hint">${t('rules.noDecision', 'No decision yet.')}</span>`}
                </div>
                <div data-rule-decisions="${this._esc(r.id)}" ${decisionsOpen ? '' : 'hidden'} style="margin-top:10px;">${(this._ruleDecs || {})[r.id] || ''}</div>
            </div>
        </div>`;
    },

    async toggleRuleDecisions(id) {
        const box = document.querySelector(`[data-rule-decisions="${CSS.escape(id)}"]`);
        if (!box) return;
        box.hidden = !box.hidden;
        if (!box.hidden) this._loadRuleDecisions(id);
    },

    async _loadRuleDecisions(id) {
        const t = (k, d) => this.t(k, d);
        const box = document.querySelector(`[data-rule-decisions="${CSS.escape(id)}"]`);
        if (!box) return;
        const sigUnit = ((this._rules || []).find(x => x.id === id) || {}).signal_unit || '';
        // kept, so that a redraw of the cards draws the same list (_ruleCardHtml)
        const show = html => {
            this._ruleDecs = { ...(this._ruleDecs || {}), [id]: html };
            const now = document.querySelector(`[data-rule-decisions="${CSS.escape(id)}"]`);
            if (now) { now._stHtml = null; this._morph(now, html); }
        };
        let rows;
        try { rows = (await this._getJson(`/api/rules/${encodeURIComponent(id)}/decisions?limit=50`)).decisions || []; }
        catch (e) {
            show(this._loadFailed(t('rules.decisionsFailed', 'The decisions could not be loaded'), e,
                `<button type="button" class="btn btn-ghost btn-sm" ${this._act('_loadRuleDecisions', [id])}>${t('common.retry', 'Try again')}</button>`));
            return;
        }
        show(rows.length ? `<div class="table-wrap"><table class="table"><thead><tr>
            <th>${t('rules.h.when', 'When')}</th><th>${t('rules.unit', 'Unit')}</th><th>${t('rules.signal', 'Signal')}${sigUnit ? ` <span class="field-hint">(${this._esc(sigUnit)})</span>` : ''}</th><th>${t('rules.state', 'State')}</th>
            <th title="${this._esc(this._tipWant())}">${t('rules.want', 'Want')}</th><th title="${this._esc(this._tipActual())}">${t('rules.actual', 'Actual')}</th><th>${t('rules.h.decision', 'Decision')}</th></tr></thead><tbody>
            ${rows.map(d => `<tr data-key="${this._esc(`${d.ts}:${d.device}`)}"><td>${new Date(d.ts * 1000).toLocaleTimeString(this._loc())}</td><td><code>${this._esc(d.device)}</code></td>
                <td>${d.signal == null ? '—' : this._esc(this._fmtSig(d.signal))}</td>
                <td>${this._esc(d.state ?? '')}</td><td>${this._esc(this._fmtWant(d.want))}</td><td>${d.actual == null ? '—' : d.actual}</td>
                <td><b>${this._esc(this._ruleAct(d.action))}</b> — ${this._esc(this._ruleWhy(d.reason))}${d.result ? ` · ${this._esc(this._ruleResult(d.result))}${d.result_reason ? ` (${this._esc(d.result_reason)})` : ''}` : ''}</td></tr>`).join('')}
            </tbody></table></div>` : `<div class="field-hint">${t('rules.noDecision', 'No decision yet.')}</div>`);
    },

    async _ruleOp(url, body, method = 'POST', headers = {}) {
        const r = await fetch(url, { method, headers: { 'Content-Type': 'application/json', ...headers }, body: body ? JSON.stringify(body) : undefined });
        const d = await r.json().catch(() => ({}));
        if (!r.ok) {
            const e = new Error((d.detail?.errors || [d.detail || d.reason || r.statusText || `HTTP ${r.status}`]).join(' · '));
            e.status = r.status;            // a role's 403 is already explained (_roleSpeaks)
            e.detail = d.detail;
            throw e;
        }
        return d;
    },

    // the same, for what makes a rule write: with writes off the refusal carries
    // the prerequisite, offered in the guided dialog (ADR-0046), then sent once
    // more. null: declined, and already said
    async _ruleArmOp(url, body, method = 'POST', headers = {}) {
        try { return await this._ruleOp(url, body, method, headers); }
        catch (e) {
            const need = e.detail?.prerequisites;
            if (!need) throw e;
            return await this._resolvePrerequisites(need) ? this._ruleOp(url, body, method, headers) : null;
        }
    },

    // what leaving armed does to the target: the safe values go out now,
    // unless the rule says to leave the device as it is
    _ruleLeaveText(r) {
        const t = (k, d, p) => this.t(k, d, p);
        const safe = Object.entries(r.safe_params || {}).map(([k, v]) => `${k}=${v}`).join(', ');
        return (r.on_disable || (r.raw || {}).on_disable || 'safe') === 'hold' || !safe
            ? t('rules.disarmHold', '{target} keeps the values it has now.', { target: this._ruleTargetText(r) })
            : t('rules.disarmSafe', '{target} is sent its safe values now: {safe}.', { target: this._ruleTargetText(r), safe });
    },

    // what a rule writes and when, in full: read before it is armed
    _ruleDoes(r) {
        const t = (k, d, p) => this.t(k, d, p);
        const sig = `${t('rules.signal', 'Signal')}: ${r.signal || '—'}`;
        if (r.kind === 'schedule') return this._scheduleLine(r);
        if (r.kind === 'trim') return `${sig}\n${this._trimLine(r)}`;
        if (r.kind === 'steps') {
            return `${sig}\n${(r.steps || []).map(s => `${s.label} ≥ ${s.at} → ${s.value}`).join('\n')}\n${
                t('rules.releaseLine', 'normal under')} ${r.release_below} → ${this._fmtWant(r.normal)}`;
        }
        return [t('rules.does.when', 'When {when}: {value}', { when: r.when || '—', value: this._fmtWant(r.then?.params) }),
                t('rules.does.else', 'Otherwise: {value}', { value: r.else ? this._fmtWant(r.else.params) : t('rules.nothing', 'nothing') })].join('\n');
    },

    // the command a rule drives, as its device or group offers it; null: not known here
    async _ruleCommandOf(r) {
        const tg = r.target || {};
        try {
            const from = tg.device ? await this._getJson(`/api/devices/${encodeURIComponent(tg.device)}/commands`)
                : ((await this._getJson(`/api/endpoints/${encodeURIComponent(tg.endpoint)}`)).groups || []).find(g => g.id === tg.group);
            return (from?.commands || []).find(c => c.name === tg.command) || null;
        } catch (e) { return null; }
    },

    // the device's own timer in everything the rule may ask for: its seconds, each once
    _ruleTimers(r, cmd) {
        const asked = r.kind === 'steps' ? [{}, r.normal] : r.kind === 'condition' ? [r.then?.params, r.else?.params]
            : r.kind === 'schedule' ? (r.schedule || []).map(e => e.params || {}) : [{}];
        return [...new Set(asked.filter(Boolean).map(w => Number({ ...r.params, ...w }.revert_s ?? cmd.params.revert_s.default ?? 0)))];
    },

    // what holds when the signal is lost and when the gateway stops, from the
    // rule's and the command's own parameters, and whether a read-back was seen
    _ruleIfLost(r, cmd) {
        const t = (k, d, p) => this.t(k, d, p), out = [];
        if (r.kind !== 'schedule' || r.when) {
            const safe = this._fmtWant(r.safe_params || {}) || '—', p = { s: r.stale_after_s, safe, value: r.on_stale };
            out.push(r.on_stale === 'safe' ? t('rules.lost.safe', 'Signal lost for {s} s: it asks for the safe values ({safe}).', p)
                : this._ruleIsNum(r.on_stale) ? t('rules.lost.value', 'Signal lost for {s} s: it asks for {value}.', p)
                    : t('rules.lost.hold', 'Signal lost for {s} s: it keeps asking for its last value.', p));
        }
        const timers = cmd?.params?.revert_s ? this._ruleTimers(r, cmd) : [], n = Math.max(0, ...timers);
        out.push(!cmd ? t('rules.dead.unknown', 'Gateway stopped: not known what the device does; the command could not be read.')
            : n > 0 && timers.length === 1 ? t('rules.dead.timer', 'Gateway stopped: the device\'s own timer is set to end the value {n} s after the last write.', { n })
                : n > 0 ? t('rules.dead.mixed', 'Gateway stopped: the device\'s own timer depends on the value asked for: {list} s after the last write (0 = no timer, the value stays).', { list: timers.join(' / ') })
                    : timers.length ? t('rules.dead.off', 'Gateway stopped: the device\'s own timer is off (revert_s 0), so the last value stays until something else writes it.')
                        : cmd.refresh_s ? t('rules.dead.refresh', 'Gateway stopped: the value is no longer written again every {n} s; the device drops it in its own time.', { n: cmd.refresh_s })
                            : t('rules.dead.none', 'Gateway stopped: the command sets no timer in the device, so the last value stays until something else writes it.'));
        const units = Object.entries(r.live?.units || {}), blind = units.filter(([, u]) => u.actual == null).map(([d]) => d);
        if (!units.length || blind.length) out.push(t('rules.noReadback', 'No read-back seen yet ({units}): nothing shows that the device takes the value.',
            { units: blind.join(', ') || this._ruleTargetText(r) }));
        return out.join('\n');
    },

    async setRuleMode(id, mode) {
        const t = (k, d, p) => this.t(k, d, p);
        const r = (this._rules || []).find(x => x.id === id);
        if (!r) return;
        const title = `${r.label || r.id}`;
        const lost = mode === 'armed' ? this._ruleIfLost(r, await this._ruleCommandOf(r)) : '';
        if (mode === 'armed' && !await this.confirmAction({
            title: t('rules.armTitle', 'Arm {name}', { name: title }),
            message: (r.enabled === false
                ? t('rules.armDisabledConfirm', 'It is disabled: it writes to {target} once enabled.', { target: this._ruleTargetText(r) })
                : t('rules.armConfirm', 'It will write to {target}.', { target: this._ruleTargetText(r) })) + '\n' + this._ruleDoes(r) + '\n\n' + lost,
            confirmLabel: t('rules.armGo', 'Arm'),
        })) return;
        if (mode !== 'armed' && r.mode === 'armed' && r.enabled !== false && !await this.confirmAction({
            title: t('rules.disarmTitle', 'Put {name} in shadow', { name: title }),
            message: t('rules.disarmConfirm', 'It stops writing.') + '\n' + this._ruleLeaveText(r),
            confirmLabel: t('rules.disarmGo', 'Shadow'),
        })) return;
        if (this._ruleBusy) return;                    // one change at a time: a second click is not a second request
        this._ruleBusy = true;
        try {
            const d = await this._ruleArmOp(`/api/rules/${encodeURIComponent(id)}/mode`, { mode });
            if (!d) return;
            this._toastReleasing(r, d.releasing, d.release_warning);
        } catch (e) { this._opError(t('nav.rules', 'Rules'), e); }
        finally { this._ruleBusy = false; }
        this._loadRules();
    },

    // Disable / Enable: an armed rule writes on both — disabling sends its safe
    // values (on_disable), enabling lets it command its target again
    async setRuleEnabled(id, enabled) {
        const t = (k, d, p) => this.t(k, d, p);
        const r = (this._rules || []).find(x => x.id === id);
        if (!r || this._ruleBusy) return;
        if (r.mode === 'armed' && !await this.confirmAction(enabled ? {
            title: t('rules.enableTitle', 'Enable {name}', { name: r.label || r.id }),
            message: t('rules.enableConfirm', 'It is armed: it will write to {target} again.', { target: this._ruleTargetText(r) }),
            confirmLabel: t('rules.enableGo', 'Enable'),
        } : {
            title: t('rules.disableTitle', 'Disable {name}', { name: r.label || r.id }),
            message: t('rules.disableConfirm', 'It is armed: it stops writing.') + '\n' + this._ruleLeaveText(r),
            confirmLabel: t('rules.disableGo', 'Disable'),
        })) return;
        if (this._ruleBusy) return;
        this._ruleBusy = true;
        try {
            const d = await this._ruleArmOp(`/api/rules/${encodeURIComponent(id)}/enable`, { enabled });
            if (!d) return;
            this._toastReleasing(r, d.releasing, d.release_warning);
        } catch (e) {
            this.showToast('error', this.t('nav.rules', 'Rules'), e.message);
        } finally { this._ruleBusy = false; }
        this._loadRules();
    },

    // leaving armed sends the safe values in the background: say so, and to
    // which units — and what could not be sent back (`release_warning`)
    _toastReleasing(r, units, warning = '') {
        if (units && units.length) this.showToast('info', r.label || r.id, this.t('rules.releasing',
            'Returning {units} to their safe values in the background; Status → Events says when each is done.',
            { units: units.join(', ') }), 8000);
        if (warning) this.showToast('warning', `${r.label || r.id} — ${this.t('rules.releaseWarnTitle', 'not returned to safe')}`,
            String(warning), 15000);
    },

    async deleteRule(id) {
        const t = (k, d, p) => this.t(k, d, p);
        const r = (this._rules || []).find(x => x.id === id);
        let releasing = null, warning = '';
        if (!r || !await this.confirmAction({
            title: t('rules.deleteTitle', 'Delete rule {target}', { target: r.label || id }),
            message: r.mode === 'armed' && r.enabled !== false ? t('rules.deleteArmed', 'It is armed.') + '\n' + this._ruleLeaveText(r) : '',
            confirmLabel: t('common.delete', 'Delete'), danger: true,
            submit: async () => {
                try {
                    const d = await this._ruleOp(`/api/rules/${encodeURIComponent(id)}`, null, 'DELETE');
                    releasing = d.releasing; warning = d.release_warning || '';
                    return null;
                } catch (e) { return e.message; }
            },
        })) return;
        this._toastReleasing(r, releasing, warning);
        this._loadRules();
    },

    // Clamp, Pause and Force send from the dialog: a value that is not a
    // number is refused there, and the server's refusal is said there
    _ruleSend(url, body, method) {
        return this._ruleOp(url, body, method).then(() => null, e => e.message);
    },

    async openRuleClamp(id) {
        const t = (k, d, p) => this.t(k, d, p);
        const r = (this._rules || []).find(x => x.id === id);
        const now = Object.values(r?.live?.units || {}).find(u => u.clamp)?.clamp;
        const url = `/api/rules/${encodeURIComponent(id)}/clamp`;
        await this.askValues({
            title: t('rules.clampTitle', 'Clamp {name}', { name: r?.label || id }),
            message: t('rules.clampHint', 'A ceiling on what the rule may ask for, for a stated time'),
            fields: [
                { name: 'max', label: t('rules.clampAsk', 'Ceiling'), initial: now ? now.max : '', required: false,
                  hint: t('rules.clampEmpty', 'Empty clears the clamp.') },
                { name: 'hours', label: t('rules.clampHours', 'For how many hours'), unit: 'h', min: 0, initial: 2, required: false,
                  hint: t('rules.clampForever', 'Empty = until cleared.') },
            ],
            confirmLabel: t('common.apply', 'Apply'),
            submit: v => v.max === null ? this._ruleSend(url, null, 'DELETE')
                : this._ruleSend(url, { max: v.max, expires_s: v.hours === null ? null : v.hours * 3600 }),
        });
        this._loadRules();
    },

    async openRuleOverride(id) {
        const t = (k, d, p) => this.t(k, d, p);
        const r = (this._rules || []).find(x => x.id === id);
        await this.askValue({
            title: t('rules.overrideTitle', 'Pause {name}', { name: r?.label || id }),
            message: t('rules.overrideHint', 'Pause the rule so you or another system can command its target'),
            label: t('rules.overrideAsk', 'For how many minutes'), unit: 'min', min: 0, max: 1440, initial: 15,
            hint: t('rules.overrideLift', '0 lifts the pause.'),
            confirmLabel: t('rules.overrideGo', 'Pause'),
            submit: m => this._ruleSend(`/api/rules/${encodeURIComponent(id)}/override`, { seconds: m * 60 }),
        });
        this._loadRules();
    },

    // ── the editor ──────────────────────────────────────────────────────────

    async _ruleTargets() {
        // every unit that offers an enabled command, and every group whose units do
        let devices = [];
        this._ruleTargetsErr = null;                    // a list not read is not an empty one
        try { devices = (await this._fetchDevices(true)) || []; } catch (e) { this._ruleTargetsErr = e; }
        const units = devices.filter(d => (d.commands || []).length).map(d => ({ key: `d:${d.id}`, label: `${d.name || d.id} (${d.id})`, commands: d.commands, target: { device: d.id } }));
        const groups = [];
        try {
            const eps = (await this._getJson('/api/endpoints')).endpoints || [];
            for (const p of eps) {
                let detail = null;
                try { detail = await this._getJson(`/api/endpoints/${encodeURIComponent(p.id)}`); } catch (e) { this._ruleTargetsErr = e; }
                for (const g of (detail?.groups || [])) {
                    const cmds = (g.commands || []).filter(c => c.enabled && !c.alias).map(c => c.name);
                    if (cmds.length) groups.push({ key: `g:${p.id}/${g.id}`, label: `${p.name || p.id} / ${g.id} (${g.total_units} ${this.t('rules.units', 'units')})`, commands: cmds, target: { endpoint: p.id, group: g.id } });
                }
            }
        } catch (e) { this._ruleTargetsErr = e; }
        return [...groups, ...units];
    },

    async openRuleModal(id, fromPreset = null) {
        const t = (k, d) => this.t(k, d);
        const r = id ? (this._rules || []).find(x => x.id === id) : null;
        // a new rule may start from an example a device's template ships
        let presets = [];
        if (!r) {
            try { presets = (await (await fetch('/api/rule-presets')).json()).presets || []; } catch (e) {}
        }
        this._rulePresets = presets;
        const raw = r ? (r.raw || r) : (fromPreset ? fromPreset.rule : null);
        // what the form starts from: the stored rule, or the preset's — the
        // keys the form does not show come from it
        this._ruleEdit = { id: r ? r.id : '', etag: (r && r.etag) || null, targets: await this._ruleTargets(),
                           base: raw ? JSON.parse(JSON.stringify(raw)) : {}, view: 'form' };
        // the rule's own target is listed even when nothing offers its command
        // now (kept and said) — before the "nothing offers a command" check
        this._ruleEnsureTarget(raw?.target || {});
        const saveBtn = document.querySelector('#ruleModal [data-rule-save]');
        if (saveBtn) saveBtn.style.display = '';            // .btn's display beats [hidden]
        if (this._ruleTargetsErr) {
            this.showToast('warning', t('rules.targetsFailed', 'Some targets could not be loaded'), this._loadWhy(this._ruleTargetsErr));
            if (!this._ruleEdit.targets.length) return;
        }
        if (!this._ruleEdit.targets.length) {
            // nothing here offers a command: a rule could not be saved, so the
            // form is not shown — only what to do about it
            document.getElementById('ruleModalTitle').textContent = t('rules.addTitle', 'Add rule');
            document.getElementById('ruleModalBody').innerHTML = `<div class="empty-state" data-rule-empty style="padding:18px 6px;text-align:center;">
                <i aria-hidden="true" class="bi bi-plug" style="font-size:28px;color:var(--text-secondary);"></i>
                <p style="margin:10px 0 6px;"><b>${t('rules.emptyTitle', 'Nothing here offers a command yet')}</b></p>
                <p class="field-hint" data-admin style="margin:0 0 12px;">${t('rules.emptyBody', 'A rule asks a device or a group for something through an enabled command. Enable one from the device\'s ⋯ → Commands & bindings… (or in an installation group\'s editor), then add the rule.')}</p>
                <button type="button" class="btn btn-secondary btn-sm" ${this._act('_ruleGoDevices', [])}><i aria-hidden="true" class="bi bi-hdd-network"></i> ${t('rules.emptyGo', 'Go to Devices')}</button>
            </div>`;
            document.getElementById('ruleFeedback').textContent = '';
            if (saveBtn) saveBtn.style.display = 'none';
            this.openModal('ruleModal');
            return;
        }
        document.getElementById('ruleModalTitle').textContent = r ? t('rules.editTitle', 'Edit rule') : t('rules.addTitle', 'Add rule');
        const presetPick = presets.length ? `
            <div class="form-group"><label class="form-label" for="rlPreset">${t('rules.fromPreset', 'Start from')}</label>
                <select id="rlPreset" class="input" ${this._act('_rulePresetPicked', [], { el: true, on: 'change' })}>
                    <option value="">${t('rules.blank', 'a blank rule')}</option>
                    ${presets.map((p, i) => `<option value="${i}" ${fromPreset && fromPreset.device === p.device && fromPreset.preset === p.preset ? 'selected' : ''}>${this._esc(`${p.device_name} · ${p.label}`)}</option>`).join('')}
                </select>
                <div class="field-hint">${this._esc(fromPreset?.description || t('rules.presetHint', 'Examples from the templates of your devices. A rule always starts in shadow: it decides and logs, it writes nothing until you arm it.'))}</div>
            </div>` : '';
        // two views of one rule (ADR-0051): the form, and the rule as YAML —
        // one footer, one save path
        document.getElementById('ruleModalBody').innerHTML = `
            <div class="st-tabs rl-views" id="rlViews" aria-label="${this._esc(t('rules.views', 'How to edit the rule'))}" style="margin:0 0 14px;">
                <button type="button" role="tab" class="st-tab active" id="rlViewForm" data-panel-id="rlFormPane" ${this._act('_ruleView', ['form'])}><i aria-hidden="true" class="bi bi-ui-checks"></i> ${t('rules.viewForm', 'Form')}</button>
                <button type="button" role="tab" class="st-tab" id="rlViewYaml" data-panel-id="rlYamlPane" ${this._act('_ruleView', ['yaml'])}><i aria-hidden="true" class="bi bi-code-slash"></i> ${t('rules.viewYaml', 'YAML (advanced)')}</button>
            </div>
            <div id="rlFormPane" role="tabpanel" aria-labelledby="rlViewForm">${presetPick}<div id="rlFormBody">${this._ruleFormHtml(raw, r)}</div></div>
            <div id="rlYamlPane" role="tabpanel" aria-labelledby="rlViewYaml" hidden>${this._ruleYamlPaneHtml(r)}</div>`;
        document.getElementById('ruleFeedback').textContent = '';
        this._tabAria('#rlViews');
        this._ruleWireForm(raw, r);
        const modal = document.getElementById('ruleModal');
        // unsaved = the rule the editor would send differs from what it opened
        // with (a YAML → Form redraw is not an edit by itself)
        if (modal) modal._dirty = () => this._ruleDirty();
        this.openModal('ruleModal');
        let last = '';
        try { last = localStorage.getItem('mbg.rules.view') || ''; } catch (e) { last = ''; }
        if (last === 'yaml') this._ruleView('yaml', { quiet: true });
    },

    // The rule's target in the picker list: a target that does not offer the
    // command now is kept and said, never silently swapped for the first one
    // listed. Idempotent (the form is redrawn from YAML with the same target).
    _ruleEnsureTarget(tg) {
        const t = (k, d) => this.t(k, d);
        const curKey = tg.device ? `d:${tg.device}` : tg.endpoint ? `g:${tg.endpoint}/${tg.group}` : '';
        const cur = this._ruleEdit.targets.find(x => x.key === curKey);
        let notOffered = '';
        if (curKey && (!cur || (tg.command && !cur.commands.includes(tg.command)))) {
            notOffered = tg.command || '';
            const label = `${tg.device || `${tg.endpoint} / ${tg.group}`} · ${tg.command || '?'} — ${t('rules.notOfferedNow', 'not offered now')}`;
            if (cur) { cur.commands = [...cur.commands, tg.command]; cur.notOffered = tg.command; }
            else this._ruleEdit.targets.unshift({ key: curKey, label, commands: tg.command ? [tg.command] : [], target: { ...tg }, stale: true, notOffered: tg.command });
        } else if (cur && cur.notOffered && cur.notOffered === tg.command) {
            notOffered = tg.command;
        }
        return { curKey, notOffered };
    },

    // the form for `raw` (the stored rule, a preset, or what the YAML view holds)
    _ruleFormHtml(raw, r) {
        const t = (k, d) => this.t(k, d);
        const tg = raw?.target || {};
        const { curKey, notOffered } = this._ruleEnsureTarget(tg);
        const kind = raw?.kind || 'steps';
        const tm = raw?.timing || {};
        const kv = o => Object.entries(o || {}).map(([k, v]) => `${k}=${v}`).join(', ');
        const staleLine = curKey && this._ruleEdit.targets.find(x => x.key === curKey)?.stale || notOffered
            ? `<p class="field-error" data-rule-not-offered style="margin:0 0 10px;">${this._esc(r
                ? this.t('rules.notOfferedLine',
                    'Its target no longer offers {command}: the rule cannot run until it does. Enable the command on the device, or pick another target.',
                    { command: tg.command || '?' })
                : this.t('rules.notOfferedNew',
                    'This example\'s target does not offer {command} here: enable the command on the device, or pick another target.',
                    { command: tg.command || '?' }))}</p>` : '';
        return `${staleLine}
            <h4 class="rl-section">${t('rules.sec.identity', 'Rule')}</h4>
            <div class="form-row">
                <div class="form-group"><label class="form-label" for="rlId">${t('rules.id', 'Rule ID')}</label>
                    <input id="rlId" class="input" value="${this._esc(raw?.id || '')}" ${r ? 'disabled' : ''} placeholder="ov-u1"></div>
                <div class="form-group"><label class="form-label" for="rlKind">${t('rules.kind', 'Kind')}</label>
                    <select id="rlKind" class="input" data-action="_ruleKindChanged" data-on="change">
                        <option value="steps" ${kind === 'steps' ? 'selected' : ''}>${t('rules.kindSteps', 'Steps (thresholds → value)')}</option>
                        <option value="condition" ${kind === 'condition' ? 'selected' : ''}>${t('rules.kindCondition', 'Condition (true / false)')}</option>
                        <option value="trim" ${kind === 'trim' ? 'selected' : ''}>${t('rules.kindTrim', 'Trim (nudge up / down)')}</option>
                        <option value="schedule" ${kind === 'schedule' ? 'selected' : ''}>${t('rules.kindSchedule', 'Schedule (days and times → value)')}</option>
                    </select></div>
            </div>
            <div class="form-group"><label class="form-label" for="rlLabel">${t('rules.label', 'Name')}</label>
                <input id="rlLabel" class="input" value="${this._esc(raw?.label || '')}" placeholder="${t('rules.labelPh', 'Over-voltage protection · inverter 1')}"></div>
            <h4 class="rl-section">${t('rules.sec.drives', 'What it drives')}</h4>
            <div class="form-row">
                <div class="form-group"><label class="form-label" for="rlLayer">${t('rules.layer', 'Layer')}</label>
                    <select id="rlLayer" class="input">${['safety', 'manual', 'schedule', 'optimize'].map(l => `<option value="${this._esc(l)}" ${(raw?.layer || 'schedule') === l ? 'selected' : ''}>${t('rules.layer_' + l, l)} (${{ safety: 90, manual: 70, schedule: 50, optimize: 30 }[l]})</option>`).join('')}</select>
                    <div class="field-hint">${t('rules.layerFieldHint', 'When several rules drive one target, the higher layer wins; a rule with no opinion lets the next one act.')}</div></div>
                <div class="form-group"><label class="form-label" for="rlPriority">${t('rules.priority', 'Priority (optional)')}</label>
                    <input id="rlPriority" class="input" type="number" min="0" max="100" value="${this._esc(raw?.priority ?? '')}" placeholder="${t('rules.priorityPh', 'the layer\'s')}"></div>
            </div>
            <div class="form-row">
                <div class="form-group flex-2"><label class="form-label" for="rlTarget">${t('rules.target', 'Target')}</label>
                    <select id="rlTarget" class="input" data-action="_ruleTargetChanged" data-on="change">
                        ${this._ruleEdit.targets.map(x => `<option value="${this._esc(x.key)}" ${x.key === curKey ? 'selected' : ''}${x.notOffered ? ' data-not-offered' : ''}>${this._esc(x.label)}${x.notOffered && !x.stale ? ` — ${this._esc(t('rules.cmdNotOffered', '{command} not offered now').replace('{command}', x.notOffered))}` : ''}</option>`).join('')}
                    </select>
                    <div class="field-hint">${t('rules.targetHint', 'A group applies the command to every unit; a unit, to that one. Only targets with an enabled command are listed.')}</div></div>
                <div class="form-group"><label class="form-label" for="rlCommand">${t('commands.which', 'Command')}</label>
                    <select id="rlCommand" class="input"></select></div>
            </div>
            <h4 class="rl-section">${t('rules.sec.logic', 'What it decides')}</h4>
            <div data-rl-kind="steps" ${kind === 'steps' ? '' : 'hidden'}>
                <div class="form-group"><label class="form-label" for="rlSignal">${t('rules.signal', 'Signal')}</label>
                    <textarea id="rlSignal" class="input rl-formula" rows="1" spellcheck="false" autocomplete="off" placeholder="max(pv-u1.voltage_l1_n, pv-u1.voltage_l2_n, pv-u1.voltage_l3_n)">${this._esc(raw?.signal || '')}</textarea>
                    <div class="field-hint">${t('rules.signalHint', 'An expression over live values, written device.register — the same grammar as calculated registers (min, max, avg, abs, + - * /).')} ${t('rules.timeHint', 'Time: hour(), weekday() (1 = Monday), between("10:00", "16:00"); counters: run_today_h("rule-id"), starts_today("rule-id").')}</div></div>
                <div class="form-group"><label class="form-label" for="rlSignalUnit">${t('rules.signalUnit', 'What the signal means')}</label>
                    <input id="rlSignalUnit" class="input" maxlength="40" value="${this._esc(kind === 'steps' ? (raw?.signal_unit || '') : '')}" placeholder="${t('rules.signalUnitPh', 'W under the cap')}">
                    <div class="field-hint">${t('rules.signalUnitHint', 'Shown next to the number on the card and in the decisions, so a sum such as 20000 + meter.power reads as what it is.')}</div></div>
                <div class="form-group"><label class="form-label">${t('rules.steps', 'Steps')}</label>
                    <div class="table-wrap"><table class="table" id="rlSteps"><thead><tr><th>${t('rules.stepAt', 'Signal at or above')}</th><th>${t('rules.stepValue', 'Ask for')}</th><th>${t('rules.stepLabel', 'Label')}</th><th>${t('rules.stepFast', 'Immediate')}</th><th></th></tr></thead>
                    <tbody>${(raw?.steps || [{ at: 250, value: 80, label: 'Warning' }]).map(s => this._ruleStepRow(s)).join('')}</tbody></table></div>
                    <button type="button" class="btn btn-ghost btn-sm" data-action="_ruleAddStep"><i aria-hidden="true" class="bi bi-plus-lg"></i> ${t('rules.addStep', 'Add step')}</button>
                    <div class="field-hint">${t('rules.stepsHint', 'The highest matching step wins. An immediate step skips the debounce — the emergency path.')}</div></div>
                <div class="form-row">
                    <div class="form-group"><label class="form-label" for="rlRelease">${t('rules.release', 'Normal again under')}</label>
                        <input id="rlRelease" class="input" type="number" step="any" value="${this._esc(raw?.release_below ?? '')}">
                        <div class="field-hint">${t('rules.releaseHint', 'Between this and the first step the rule holds what it has — the dead band.')}</div></div>
                    <div class="form-group"><label class="form-label" for="rlNormal">${t('rules.normal', 'Normal asks for')}</label>
                        <input id="rlNormal" class="input" value="${this._esc(raw && raw.normal === null ? '' : kv(raw?.normal || { value: 100 }))}" placeholder="value=100" ${raw && raw.normal === null ? 'disabled' : ''}>
                        <label class="field-hint" style="display:flex;align-items:center;gap:6px;margin-top:4px;">
                            <input type="checkbox" id="rlNormalNone" ${raw && raw.normal === null ? 'checked' : ''} ${this._act('_ruleNoOpinion', ['rlNormal'], { el: true, on: 'change' })}>
                            ${t('rules.noOpinion', 'No opinion — a lower layer decides')}</label></div>
                    <div class="form-group"><label class="form-label" for="rlValidMin">${t('rules.valid', 'Valid signal range')}</label>
                        <div style="display:flex;gap:6px;"><input id="rlValidMin" class="input" type="number" step="any" placeholder="min" value="${this._esc(kind === 'steps' ? (raw?.signal_valid?.min ?? '') : '')}" aria-label="${this._esc(this.t('rules.validMin', 'Lowest valid value'))}"><input id="rlValidMax" class="input" type="number" step="any" placeholder="max" value="${this._esc(kind === 'steps' ? (raw?.signal_valid?.max ?? '') : '')}" aria-label="${this._esc(this.t('rules.validMax', 'Highest valid value'))}"><input id="rlValidStep" class="input" type="number" step="any" min="0" placeholder="${t('rules.validStep', 'max step')}" value="${this._esc(kind === 'steps' ? (raw?.signal_valid?.max_step ?? '') : '')}" aria-label="${t('rules.validStepLabel', 'largest plausible change between two samples')}"></div>
                        <div class="field-hint">${t('rules.validHint', 'A sample outside it is ignored as sensor garbage. A change larger than the max step is held until the next sample confirms it — a one-sample artefact never reaches a step.')}</div></div>
                </div>
                <details class="form-group" data-admin data-rl-tuning ${this._ruleHasTuning(raw) ? 'open' : ''}>
                    <summary class="form-label" style="cursor:pointer;">${t('rules.adv.title', 'Advanced / tuning: restart, urgent sends, step-down')}</summary>
                    <div class="field-hint" style="margin-top:4px;">${t('rules.adv.intro', 'Opt-in keys of a steps rule. An empty box leaves the key out (the default behaviour); 0 is kept as typed and also means off.')}</div>
                    <div class="form-row" style="margin-top:8px;">
                        ${this._ruleTuneBox('rlBootWait', t('rules.adv.bootWait', 'After a restart, wait for the read-back up to (s)'), tm.boot_wait_s, { max: 600, step: 1 },
                            t('rules.adv.bootWaitHint', 'Before sending "Normal" after a restart, read what the device holds first — if it holds it already, nothing is sent. A step or an urgent want never waits. 0 to 600; empty = off.'))}
                        ${this._ruleTuneBox('rlUrgentRetries', t('rules.adv.urgentRetries', 'Send an urgent want again, at most (times)'), tm.urgent_retries, { max: 5, step: 1 },
                            t('rules.adv.urgentRetriesHint', 'An immediate step or a stale safe value that did not get through is sent again 5 s later instead of after "Min. between commands". The same want only. Whole number 0 to 5; empty = off.'))}
                    </div>
                    <div class="form-row">
                        ${this._ruleTuneBox('rlStepDownMargin', t('rules.adv.margin', 'Step-down margin (signal units)'), raw?.step_down_margin, { step: 'any' },
                            `${t('rules.adv.marginHint', 'A step is released only when the signal falls this far below its threshold (e.g. 0.5 V: a 251 V step lets go under 250.5 V). Release and the dead band are unchanged.')} ${t('rules.adv.marginMax', 'At most the highest step minus "Normal again under":')} <span id="rlMarginMax">—</span>. ${t('rules.adv.emptyOff', 'Empty = off.')}`)}
                        ${this._ruleTuneBox('rlStepDownHold', t('rules.adv.hold', 'Step-down hold (s)'), tm.step_down_hold_s, { max: 3600, step: 1 },
                            t('rules.adv.holdHint', 'After the debounce, a step down waits until the signal has stayed under the threshold minus the margin this long; one sample back over it restarts the wait. A step up never waits. 0 to 3600; empty = off.'))}
                    </div>
                    <label class="field-hint" style="display:flex;align-items:center;gap:6px;">
                        <input type="checkbox" id="rlResumeOnBoot" ${raw?.resume_on_boot === true ? 'checked' : ''} aria-describedby="rlResumeHint rlResumeOnBootErr">
                        ${t('rules.adv.resume', 'After a restart, resume the step the device holds')}</label>
                    <div class="field-hint" id="rlResumeHint">${t('rules.adv.resumeHint', 'A device already at a step\'s value starts there, and nothing is sent; the signal moves it as usual.')}</div>
                    <div class="field-error" id="rlResumeOnBootErr" data-rl-tune-err></div>
                </details>
            </div>
            <div data-rl-kind="condition" ${kind === 'condition' ? '' : 'hidden'}>
                <div class="form-group"><label class="form-label" for="rlWhen">${t('rules.when', 'When')}</label>
                    <textarea id="rlWhen" class="input rl-formula" rows="1" spellcheck="false" autocomplete="off" placeholder="pv-meter.frequency &lt; 45 or pv-meter.voltage_ln_avg &lt; 100">${this._esc(raw?.when || '')}</textarea>
                    <div class="field-hint">${t('rules.timeHint', 'Time: hour(), weekday() (1 = Monday), between("10:00", "16:00"); counters: run_today_h("rule-id"), starts_today("rule-id").')}</div></div>
                <div class="form-group"><label class="form-label" for="rlUntil">${t('rules.untilField', 'Until (optional)')}</label>
                    <textarea id="rlUntil" class="input rl-formula" rows="1" spellcheck="false" autocomplete="off" placeholder="heat-pump.iu0_water_in_temperature &gt; 35">${this._esc(raw?.release || '')}</textarea>
                    <div class="field-hint">${t('rules.untilHint', 'Hysteresis: once "When" holds, the rule stays on "True asks for" until this holds. Empty: "False asks for" follows as soon as "When" turns false.')}</div></div>
                <div class="form-row">
                    <div class="form-group"><label class="form-label" for="rlThen">${t('rules.then', 'True asks for')}</label>
                        <input id="rlThen" class="input" value="${this._esc(kv(raw?.then?.params))}" placeholder="value=100, revert_s=0"></div>
                    <div class="form-group"><label class="form-label" for="rlElse">${t('rules.else', 'False asks for')}</label>
                        <input id="rlElse" class="input" value="${this._esc(kv(raw?.else?.params))}" placeholder="${t('rules.elsePh', 'empty = nothing')}"></div>
                </div>
            </div>
            <div data-rl-kind="schedule" ${kind === 'schedule' ? '' : 'hidden'}>
                <div class="form-group"><label class="form-label">${t('rules.scheduleEntries', 'Entries')}</label>
                    <div class="table-wrap"><table class="table" id="rlSched"><thead><tr><th>${t('rules.schedDays', 'Days')}</th><th>${t('rules.schedAt', 'From')}</th><th>${t('rules.stepValue', 'Ask for')}</th><th title="${this._esc(t('rules.noOpinion', 'No opinion — a lower layer decides'))}">${t('rules.noOpinionShort', 'No opinion')}</th><th>${t('rules.stepLabel', 'Label')}</th><th></th></tr></thead>
                    <tbody>${(kind === 'schedule' && raw?.schedule ? raw.schedule : [{ days: 'Mon-Fri', at: '06:00', value: 25 }, { days: 'Mon-Fri', at: '22:00', value: 0 }]).map(e => this._ruleSchedRow(e)).join('')}</tbody></table></div>
                    <button type="button" class="btn btn-ghost btn-sm" data-action="_ruleAddSched"><i aria-hidden="true" class="bi bi-plus-lg"></i> ${t('rules.addEntry', 'Add entry')}</button>
                    <div class="field-hint">${t('rules.schedHint', 'Days: Mon-Fri, Sat,Sun, 1-5 (1 = Monday) or all. The last entry already reached is in force, looking back up to a week.')}</div></div>
                <div class="form-group"><label class="form-label" for="rlSchedWhen">${t('rules.schedWhen', 'Only when (optional)')}</label>
                    <textarea id="rlSchedWhen" class="input rl-formula" rows="1" spellcheck="false" autocomplete="off" placeholder="tank.temperature &lt; 60">${this._esc(kind === 'schedule' ? (raw?.when || '') : '')}</textarea>
                    <div class="field-hint">${t('rules.schedWhenHint', 'While it is false the rule asks for the off value (under Timers).')}</div></div>
            </div>
            <div data-rl-kind="trim" ${kind === 'trim' ? '' : 'hidden'}>
                <div class="form-group"><label class="form-label" for="rlTrimSignal">${t('rules.signal', 'Signal')}</label>
                    <textarea id="rlTrimSignal" class="input rl-formula" rows="1" spellcheck="false" autocomplete="off" placeholder="-site-meter.power_active_total">${this._esc(kind === 'trim' ? (raw?.signal || '') : '')}</textarea>
                    <div class="field-hint">${t('rules.trimSignalHint', 'Write it so that more means "more of the value": export as a positive number, for example.')}</div></div>
                <div class="form-group"><label class="form-label" for="rlTrimSignalUnit">${t('rules.signalUnit', 'What the signal means')}</label>
                    <input id="rlTrimSignalUnit" class="input" maxlength="40" value="${this._esc(kind === 'trim' ? (raw?.signal_unit || '') : '')}" placeholder="${t('rules.signalUnitPh', 'W under the cap')}">
                    <div class="field-hint">${t('rules.signalUnitHint', 'Shown next to the number on the card and in the decisions, so a sum such as 20000 + meter.power reads as what it is.')}</div></div>
                <div class="form-row">
                    <div class="form-group"><label class="form-label" for="rlTrimAbove">${t('rules.trimAbove', 'Raise while over')}</label>
                        <input id="rlTrimAbove" class="input" type="number" step="any" value="${this._esc(raw?.above ?? 500)}"></div>
                    <div class="form-group"><label class="form-label" for="rlTrimBelow">${t('rules.trimBelow', 'Lower while under')}</label>
                        <input id="rlTrimBelow" class="input" type="number" step="any" value="${this._esc(raw?.below ?? 100)}">
                        <div class="field-hint">${t('rules.trimBandHint', 'Between the two it holds.')}</div></div>
                    <div class="form-group"><label class="form-label" for="rlTrimStep">${t('rules.trimStep', 'Step')}</label>
                        <input id="rlTrimStep" class="input" type="number" step="any" min="0" value="${this._esc(raw?.step ?? 2)}"></div>
                    <div class="form-group"><label class="form-label" for="rlTrimGain">${t('rules.trimGain', 'Gain (optional)')}</label>
                        <input id="rlTrimGain" class="input" type="number" step="any" min="0" value="${this._esc(raw?.gain ?? '')}">
                        <div class="field-hint">${t('rules.trimGainHint', 'Proportional: gain × the distance past the threshold, at most the step. Empty = always the step.')}</div></div>
                </div>
                <div class="form-row">
                    <div class="form-group"><label class="form-label" for="rlTrimMin">${t('rules.trimMin', 'Min')}</label>
                        <input id="rlTrimMin" class="input" type="number" step="any" value="${this._esc(raw?.min ?? 15)}"></div>
                    <div class="form-group"><label class="form-label" for="rlTrimMax">${t('rules.trimMax', 'Max')}</label>
                        <input id="rlTrimMax" class="input" type="number" step="any" value="${this._esc(raw?.max ?? 50)}"></div>
                    <div class="form-group"><label class="form-label" for="rlTrimStart">${t('rules.trimStart', 'Start at')}</label>
                        <input id="rlTrimStart" class="input" type="number" step="any" value="${this._esc(raw?.start ?? '')}" placeholder="min"></div>
                    <div class="form-group"><label class="form-label" for="rlTrimOff">${t('rules.trimOff', 'Off value (optional)')}</label>
                        <input id="rlTrimOff" class="input" type="number" step="any" value="${this._esc(raw?.off_value ?? '')}">
                        <div class="field-hint">${t('rules.trimOffHint', 'Asked for under min (e.g. 0 = stop); from off it starts again at "Start at".')}</div></div>
                </div>
                <div class="form-group"><label class="form-label" for="rlTrimValidMin">${t('rules.valid', 'Valid signal range')}</label>
                    <div style="display:flex;gap:6px;"><input id="rlTrimValidMin" class="input" type="number" step="any" placeholder="min" value="${this._esc(kind === 'trim' ? (raw?.signal_valid?.min ?? '') : '')}" aria-label="${this._esc(this.t('rules.validMin', 'Lowest valid value'))}"><input id="rlTrimValidMax" class="input" type="number" step="any" placeholder="max" value="${this._esc(kind === 'trim' ? (raw?.signal_valid?.max ?? '') : '')}" aria-label="${this._esc(this.t('rules.validMax', 'Highest valid value'))}"><input id="rlTrimValidStep" class="input" type="number" step="any" min="0" placeholder="${t('rules.validStep', 'max step')}" value="${this._esc(kind === 'trim' ? (raw?.signal_valid?.max_step ?? '') : '')}" aria-label="${t('rules.validStepLabel', 'largest plausible change between two samples')}"></div>
                    <div class="field-hint">${t('rules.validHint', 'A sample outside it is ignored as sensor garbage. A change larger than the max step is held until the next sample confirms it — a one-sample artefact never reaches a step.')}</div></div>
            </div>
            <h4 class="rl-section">${t('rules.sec.sends', 'What it sends, and when its signal is stale')}</h4>
            <div class="form-row">
                <div class="form-group"><label class="form-label" for="rlParams">${t('rules.params', 'Sent with every want')}</label>
                    <input id="rlParams" class="input" value="${this._esc(kv(raw?.params))}" placeholder="${t('rules.paramsPh', 'empty = none')}">
                    <div class="field-hint">${t('rules.paramsHint2', 'Fixed parameters of the command, name=value, e.g. revert_s=0, ramp_s=10.')}</div></div>
                <div class="form-group"><label class="form-label" for="rlStale">${t('rules.staleAfter', 'Signal stale after (s)')}</label>
                    <input id="rlStale" class="input" type="number" min="1" value="${this._esc(raw?.stale_after_s ?? 60)}"></div>
                <div class="form-group"><label class="form-label" for="rlOnStale">${t('rules.onStale', 'When stale')}</label>
                    <select id="rlOnStale" class="input" ${this._act('_ruleOnStaleChanged', [], {value: true, on: 'change'})}><option value="hold" ${(this._ruleIsNum(raw?.on_stale) ? '' : (raw?.on_stale || 'hold')) === 'hold' ? 'selected' : ''}>${t('rules.hold', 'hold the last want')}</option><option value="safe" ${raw?.on_stale === 'safe' ? 'selected' : ''}>${t('rules.safe', 'ask for the safe values')}</option><option value="value" ${this._ruleIsNum(raw?.on_stale) ? 'selected' : ''}>${t('rules.staleValue', 'ask for a fixed value (fail closed)')}</option></select>
                    <span id="rlStaleValueWrap" ${this._ruleIsNum(raw?.on_stale) ? '' : 'hidden'}><input id="rlStaleValue" class="input" type="number" step="any" value="${this._esc(this._ruleIsNum(raw?.on_stale) ? raw.on_stale : 80)}" aria-label="${t('rules.staleValueLabel', 'value while stale')}"></span></div>
                <div class="form-group"><label class="form-label" for="rlOnDisable">${t('rules.onDisable', 'When disabled')}</label>
                    <select id="rlOnDisable" class="input"><option value="safe" ${(raw?.on_disable || 'safe') === 'safe' ? 'selected' : ''}>${t('rules.safe', 'ask for the safe values')}</option><option value="hold" ${raw?.on_disable === 'hold' ? 'selected' : ''}>${t('rules.holdLeave', 'leave the device as it is')}</option></select></div>
            </div>
            <h4 class="rl-section">${t('rules.sec.pace', 'Pace')}</h4>
            <div class="form-row">
                <div class="form-group"><label class="form-label" for="rlEvery">${t('rules.every', 'Evaluate every (s)')}</label><input id="rlEvery" class="input" type="number" step="any" min="0.5" value="${this._esc(tm.every_s ?? 2)}"></div>
                <div class="form-group"><label class="form-label" for="rlDebounce">${t('rules.debounce', 'Debounce (evaluations)')}</label><input id="rlDebounce" class="input" type="number" min="1" value="${this._esc(tm.debounce ?? 3)}"></div>
                <div class="form-group"><label class="form-label" for="rlMinInt">${t('rules.minInterval', 'Min. between commands (s)')}</label><input id="rlMinInt" class="input" type="number" min="0" value="${this._esc(tm.min_interval_s ?? 30)}"></div>
                <div class="form-group"><label class="form-label" for="rlReassert">${t('rules.reassert', 'Re-command after drift (s)')}</label><input id="rlReassert" class="input" type="number" min="0" value="${this._esc(tm.reassert_s ?? 120)}"><div class="field-hint">${t('rules.reassertHint', '0 = never')}</div></div>
            </div>
            <details class="form-group" ${tm.off_for_s != null || ['for_s', 'min_on_s', 'min_off_s', 'max_on_s', 'max_starts_per_h'].some(k => tm[k]) ? 'open' : ''}>
                <summary class="form-label" style="cursor:pointer;">${t('rules.timers', 'Timers: wait, minimum run and stop, maximum run, starts per hour')}</summary>
                <div class="form-row" style="margin-top:8px;">
                    <div class="form-group"><label class="form-label" for="rlForS">${t('rules.forS', 'Wait before acting (s)')}</label><input id="rlForS" class="input" type="number" min="0" value="${this._esc(tm.for_s ?? 0)}"><div class="field-hint">${t('rules.forSHint', 'A change must be wanted this long, e.g. 300 = "for 5 minutes".')}</div></div>
                    <div class="form-group" data-rl-notrim ${kind === 'trim' ? 'hidden' : ''}><label class="form-label" for="rlOffForS">${t('rules.offForS', 'Wait before switching off (s)')}</label><input id="rlOffForS" class="input" type="number" min="0" value="${this._esc(kind !== 'trim' ? (tm.off_for_s ?? '') : '')}" placeholder="${t('rules.offForSPh', 'empty = the same')}"><div class="field-hint">${t('rules.offForSHint', '0 = at once, while switching on still waits.')}</div></div>
                    <div class="form-group"><label class="form-label" for="rlMinOn">${t('rules.minOn', 'Minimum run (s)')}</label><input id="rlMinOn" class="input" type="number" min="0" value="${this._esc(tm.min_on_s ?? 0)}"></div>
                    <div class="form-group"><label class="form-label" for="rlMinOff">${t('rules.minOff', 'Minimum stop (s)')}</label><input id="rlMinOff" class="input" type="number" min="0" value="${this._esc(tm.min_off_s ?? 0)}"></div>
                    <div class="form-group"><label class="form-label" for="rlMaxOn">${t('rules.maxOn', 'Maximum run (s)')}</label><input id="rlMaxOn" class="input" type="number" min="0" value="${this._esc(tm.max_on_s ?? 0)}"><div class="field-hint">${t('rules.maxOnHint', 'Then it stops and rests for the minimum stop.')}</div></div>
                    <div class="form-group"><label class="form-label" for="rlMaxStarts">${t('rules.maxStarts', 'Starts per hour, at most')}</label><input id="rlMaxStarts" class="input" type="number" min="0" value="${this._esc(tm.max_starts_per_h ?? 0)}"></div>
                    <div class="form-group" data-rl-notrim ${kind === 'trim' ? 'hidden' : ''}><label class="form-label" for="rlOff">${t('rules.offValue', 'Off value')}</label><input id="rlOff" class="input" type="number" step="any" value="${this._esc(kind !== 'trim' ? (raw?.off_value ?? '') : '')}" placeholder="${t('rules.offPhAuto', 'empty = automatic')}"><div class="field-hint">${t('rules.offHint', 'What the command asks for when the target is stopped (e.g. 0). Empty: a condition takes "False asks for", steps take "Normal".')}</div></div>
                </div>
                <div class="field-hint">${t('rules.timersHint', '0 = off. A stale signal asking for the safe values never waits for a timer.')}</div>
            </details>
            <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
                <button type="button" class="btn btn-ghost btn-sm" data-action="previewRule"><i aria-hidden="true" class="bi bi-eye"></i> ${t('rules.preview', 'Preview now')}</button>
                <span id="rlPreview" class="field-hint" role="status" aria-live="polite">${t('rules.previewHint', 'What the rule would see and want right now, nothing kept.')}</span>
            </div>
            ${r ? '' : `<p class="field-hint" style="margin:10px 0 0;">${t('rules.newShadow', 'A new rule is saved in shadow: it decides and says so, but writes nothing until you arm it.')}</p>`}`;
    },

    // after the form is drawn: command list, pickers, tuning, auto-growing
    // formulas, and what an untouched form sends ("loaded")
    _ruleWireForm(raw, r) {
        this._ruleTargetChanged((raw?.target || {}).command || '');
        this._ruleWirePickers();
        this._ruleWireTuning();
        this._ruleWireFormulas();
        // what the form sends untouched, its defaults included: a Save that
        // sends the same is no change (no confirmation, no request)
        this._ruleEdit.loaded = this._ruleCanon(this._ruleFromForm());
        this._ruleEdit.isNew = !r;
        this._ruleFormErrors = [];
    },

    // a formula is one line of text, shown whole: the box grows with it (up
    // to 8 lines, then scrolls); Enter adds no line break (the pickers still
    // take Enter for a suggestion)
    _ruleWireFormulas() {
        document.querySelectorAll('#ruleModal textarea.rl-formula').forEach(el => {
            const fit = () => {
                el.style.height = 'auto';
                const line = parseFloat(getComputedStyle(el).lineHeight) || 20;
                const pad = el.offsetHeight - el.clientHeight + (parseFloat(getComputedStyle(el).paddingTop) || 0)
                    + (parseFloat(getComputedStyle(el).paddingBottom) || 0);
                el.style.height = `${Math.min(el.scrollHeight + (el.offsetHeight - el.clientHeight), line * 8 + pad)}px`;
                el.style.overflowY = el.scrollHeight > el.clientHeight ? 'auto' : 'hidden';
            };
            if (!el._rlFormula) {
                el._rlFormula = true;
                el.addEventListener('keydown', e => { if (e.key === 'Enter') e.preventDefault(); });
                el.addEventListener('input', fit);
                // drawn hidden (another kind of rule, a closed part) it has no
                // height yet: measured again when it shows or changes width
                let w = el.clientWidth;
                new ResizeObserver(() => { if (el.clientWidth !== w) { w = el.clientWidth; if (w) fit(); } }).observe(el);
            }
            fit();
        });
    },

    _ruleYamlPaneHtml(r) {
        const t = (k, d) => this.t(k, d);
        return `
            <div class="field-hint" style="margin:0 0 8px;">${t('rules.yamlIntro', 'The whole rule as YAML — every key it holds, the ones the form does not show too. Check runs the same checks as Save and shows what the rule would want now; nothing is stored until Save.')}</div>
            <p class="field-hint" data-rl-yaml-mode style="margin:0 0 8px;">${this._esc(r
                ? this.t('rules.yamlMode', 'Mode: {mode}. Arm, disarm, enable or disable it from the rule card — not here.', { mode: `${r.mode}${r.enabled === false ? ', ' + t('rules.disabled', 'disabled') : ''}` })
                : t('rules.newShadow', 'A new rule is saved in shadow: it decides and says so, but writes nothing until you arm it.'))}</p>
            <label class="form-label" for="rlYaml">${t('rules.yamlLabel', 'Rule (YAML)')}</label>
            <textarea id="rlYaml" class="input rl-yaml" rows="22" spellcheck="false" autocomplete="off" autocapitalize="off"
                aria-describedby="rlYamlHint rlYamlCheck"></textarea>
            <div class="field-hint" id="rlYamlHint">${t('rules.yamlHint', 'Indent with spaces. Times as 22:00 and words such as on are read as written. Tab moves to the next field.')}</div>
            <div style="display:flex;gap:8px;align-items:flex-start;flex-wrap:wrap;margin-top:8px;">
                <button type="button" class="btn btn-secondary btn-sm" data-rl-yaml-check ${this._act('checkRuleYaml', [])}><i aria-hidden="true" class="bi bi-check2-circle"></i> ${t('rules.yamlCheck', 'Check')}</button>
                <div id="rlYamlCheck" class="field-hint" role="status" aria-live="polite" style="flex:1;min-width:200px;"></div>
            </div>`;
    },

    // ── the two views ──────────────────────────────────────────────────────
    async _ruleView(which, { quiet = false } = {}) {
        const ed = this._ruleEdit;
        if (!ed || ed.view === which) return;
        const fb = document.getElementById('ruleFeedback');
        if (which === 'yaml') {
            // untouched: the stored rule as it is (a rule the form cannot show
            // faithfully is still reachable); edited: what the form says
            let rule;
            const prev = ed.id ? (this._rules || []).find(x => x.id === ed.id) : null;
            const body = this._ruleFromForm();
            ed.formEdited = this._ruleCanon(body) !== ed.loaded;
            if (prev && !ed.formEdited) rule = prev.raw || {};
            else {
                if (this._ruleFormErrors.length) {
                    if (!quiet) fb.textContent = this._ruleFormErrors.join(' · ');
                    return;
                }
                rule = body;
            }
            let text;
            try {
                text = (await this._ruleYamlCall('/api/rules/yaml/dump', { rule })).yaml;
            } catch (e) {
                if (!quiet) this._ruleFeedbackErrors(e.errors || [e.message]);
                return;
            }
            const box = document.getElementById('rlYaml');
            box.value = text;
            ed.yamlFrom = text;
            document.getElementById('rlYamlCheck').textContent = '';
        } else {
            // back to the form: only when the form can show this rule whole
            let rule;
            try { rule = await this._ruleYamlRule(); } catch (e) { return; }
            const pane = document.getElementById('rlFormBody');
            // the form as it is (live values, wiring) is set aside, not
            // re-rendered: a refused switch puts it back untouched
            const keep = document.createDocumentFragment();
            while (pane.firstChild) keep.appendChild(pane.firstChild);
            const baseBefore = ed.base, loaded = ed.loaded;
            const targetsBefore = JSON.parse(JSON.stringify(ed.targets));
            ed.base = JSON.parse(JSON.stringify(rule));
            pane.innerHTML = this._ruleFormHtml(rule, ed.id ? { id: ed.id } : null);
            this._ruleWireForm(rule, ed.id ? { id: ed.id } : null);
            ed.loaded = loaded;                     // "unchanged" still means: as it opened
            const back = this._ruleFromForm();
            const why = this._ruleFormErrors.length ? this._ruleFormErrors : this._ruleFormLosses(rule, back);
            if (why.length) {
                // the form would change what the YAML says: stay here
                pane.replaceChildren(keep);
                ed.base = baseBefore;
                ed.targets = targetsBefore;
                ed.loaded = loaded;
                this._ruleFormErrors = [];
                document.getElementById('rlYamlCheck').innerHTML = `<span style="color:var(--danger,#c0392b);">${this._esc(
                    this.t('rules.yamlFormCannot', 'The form cannot show this rule as it is ({why}) — keep editing it here, or change it so the form can.', { why: why.join(' · ') }))}</span>`;
                return;
            }
            ed.formEdited = false;
        }
        ed.view = which;
        try { localStorage.setItem('mbg.rules.view', which); } catch (e) { /* a private window */ }
        document.getElementById('rlFormPane').hidden = which !== 'form';
        document.getElementById('rlYamlPane').hidden = which !== 'yaml';
        document.getElementById('rlViewForm').classList.toggle('active', which === 'form');
        document.getElementById('rlViewYaml').classList.toggle('active', which === 'yaml');
        this._tabAria('#rlViews');
        fb.textContent = '';
    },

    async _ruleYamlCall(url, body) {
        const r = await fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
        const d = await r.json().catch(() => ({}));
        if (!r.ok) {
            const det = d.detail || {};
            const err = new Error((det.errors || [typeof det === 'string' ? det : r.statusText]).join(' · '));
            err.errors = det.errors; err.line = det.line; err.column = det.column; err.fields = det.fields;
            throw err;
        }
        return d;
    },

    // the YAML view's rule, or the refusal said under the box (and thrown)
    async _ruleYamlRule() {
        const box = document.getElementById('rlYaml');
        const out = document.getElementById('rlYamlCheck');
        try {
            return (await this._ruleYamlCall('/api/rules/yaml/load', { yaml: box.value, id: this._ruleEdit?.id || undefined })).rule;
        } catch (e) {
            out.innerHTML = `<span style="color:var(--danger,#c0392b);">${this._esc((e.errors || [e.message]).map(x => this._ruleErrText(x)).join(' · '))}</span>`;
            if (e.line && box.setSelectionRange) {
                // put the caret on the line the parser named
                const lines = box.value.split('\n');
                const at = lines.slice(0, e.line - 1).reduce((n, l) => n + l.length + 1, 0) + Math.max(0, (e.column || 1) - 1);
                box.focus();
                box.setSelectionRange(at, at);
            }
            throw e;
        }
    },

    // the rule the active view holds, for Save / Check (null: refused, said)
    async _ruleBodyFromView() {
        if (this._ruleEdit?.view === 'yaml') {
            try { return await this._ruleYamlRule(); } catch (e) { return null; }
        }
        const body = this._ruleFromForm();
        if (this._ruleFormErrors.length) {
            document.getElementById('ruleFeedback').textContent = this._ruleFormErrors.join(' · ');
            return null;
        }
        return body;
    },

    _ruleDirty() {
        const ed = this._ruleEdit;
        if (!ed) return false;
        if (ed.view === 'yaml') {
            const box = document.getElementById('rlYaml');
            return !!ed.formEdited || (!!box && box.value !== ed.yamlFrom);
        }
        return this._ruleCanon(this._ruleFromForm()) !== ed.loaded;
    },

    // What a form drawn from `rule` would lose when it is saved (`back` is
    // what it sends): a key the YAML sets that comes back empty, a timer, a
    // range bound, a step or entry. The default layer and an off flag are
    // not losses (the form writes them out by leaving them out).
    _ruleFormLosses(rule, back) {
        const none = v => v === undefined || v === null || v === '' || v === false;
        const lost = [];
        for (const [k, v] of Object.entries(rule || {})) {
            if (['mode', 'enabled', 'id'].includes(k) || none(v)) continue;
            if (k === 'layer' && v === 'schedule') continue;
            if (none(back[k])) { lost.push(k); continue; }
            if (Array.isArray(v) && (!Array.isArray(back[k]) || back[k].length !== v.length)) lost.push(k);
        }
        for (const grp of ['timing', 'signal_valid']) {
            for (const [k, v] of Object.entries((rule || {})[grp] || {})) {
                if (!none(v) && v !== 0 && none((back[grp] || {})[k])) lost.push(`${grp}.${k}`);
            }
        }
        return lost.length ? [this.t('rules.yamlFormLoses', 'the form would drop {keys}', { keys: lost.join(', ') })] : [];
    },

    // "7:00" → "07:00" (what an <input type=time> shows); anything else as it is
    _ruleHHMM(at) {
        const m = /^\s*(\d{1,2}):(\d{2})\s*$/.exec(String(at ?? ''));
        return m ? `${m[1].padStart(2, '0')}:${m[2]}` : String(at ?? '');
    },

    _ruleIsNum(v) {
        return typeof v === 'number' || (typeof v === 'string' && v.trim() !== '' && Number.isFinite(Number(v)));
    },

    // the target picked from a searchable list; the formulas complete
    // `device.field` as typed and say a name the gateway lacks
    _ruleWirePickers() {
        this._pickDevice('rlTarget');
        if (document.getElementById('rlPreset')) this._pickPlain('rlPreset');
        ['rlSignal', 'rlWhen', 'rlUntil', 'rlSchedWhen', 'rlTrimSignal'].forEach(id => this._pickFormula(id));
    },

    _ruleCanon(o) {
        // mode/enabled are never part of an editor's rule (ADR-0051): arming
        // is said on the rule card, and a save without them keeps them
        const { mode: _m, enabled: _e, ...rest } = o || {};
        return JSON.stringify(rest, (k, v) => (v && typeof v === 'object' && !Array.isArray(v))
            ? Object.fromEntries(Object.keys(v).sort().map(x => [x, v[x]])) : v);
    },

    _ruleGoDevices() {
        this.closeModal('ruleModal');
        this.navigateTo('devices');
    },

    // a server refusal, said with the form's own words: "target.param: …"
    // becomes "Target: …"
    _ruleErrText(msg) {
        const FIELD = { label: 'rlLabel', kind: 'rlKind', layer: 'rlLayer', priority: 'rlPriority', target: 'rlTarget',
                        signal: 'rlSignal', release_below: 'rlRelease', normal: 'rlNormal', when: 'rlWhen', release: 'rlUntil',
                        then: 'rlThen', else: 'rlElse', params: 'rlParams', stale_after_s: 'rlStale', on_stale: 'rlOnStale',
                        on_disable: 'rlOnDisable' };
        const m = /^([a-z_]+)(?:[.[][^:\s]*)?:\s*(.*)$/s.exec(String(msg));
        if (!m) return String(msg);
        // a tuning key is named whole (timing.boot_wait_s), not by its head
        const id = this._RULE_TUNE_FIELDS[String(msg).split(':')[0]] || FIELD[m[1]];
        const lbl = id && document.querySelector(`#ruleModal label[for="${id}"], #ruleModal label[data-for-select="${id}"]`)?.textContent.trim();
        return lbl ? `${lbl}: ${m[2]}` : String(msg);
    },

    _ruleFeedbackErrors(errs) {
        const fb = document.getElementById('ruleFeedback');
        if (!fb) return;
        fb.innerHTML = errs.map(e => `<span style="display:block;color:var(--danger,#c0392b);">${this._esc(this._ruleErrText(e))}</span>`).join('');
    },

    _rulePresetPicked(el) {
        const p = (this._rulePresets || [])[Number(el.value)];
        this.openRuleModal('', el.value === '' ? null : p);
    },

    _ruleStepRow(s = {}) {
        // what the row cannot show (a key a hand-written step carries) rides along
        const extra = Object.fromEntries(Object.entries(s).filter(([k]) => !['at', 'value', 'label', 'fast'].includes(k)));
        return `<tr data-extra="${this._esc(JSON.stringify(extra))}">
            <td><input class="input" type="number" step="any" value="${this._esc(s.at ?? '')}" data-st="at" aria-label="${this._esc(this.t('rules.stepAt', 'Signal at or above'))}"></td>
            <td><input class="input" type="number" step="any" value="${this._esc(s.value ?? '')}" data-st="value" aria-label="${this._esc(this.t('rules.stepValue', 'Ask for'))}"></td>
            <td><input class="input" value="${this._esc(s.label || '')}" data-st="label" aria-label="${this._esc(this.t('rules.stepLabel', 'Label'))}"></td>
            <td style="text-align:center;"><input type="checkbox" ${s.fast ? 'checked' : ''} data-st="fast" aria-label="${this._esc(this.t('rules.stepFast', 'Immediate'))}"></td>
            <td><button type="button" class="btn btn-ghost btn-sm" data-action="_removeRow" data-with-el aria-label="${this.t('common.delete', 'Delete')}"><i aria-hidden="true" class="bi bi-x-lg"></i></button></td></tr>`;
    },

    _ruleSchedRow(e = {}) {
        const days = Array.isArray(e.days) ? this._daysText(e.days.map(Number), true) : (e.days ?? 'all');
        const none = !e.params && 'value' in e && e.value === null;
        // what the row cannot show (a key a hand-written entry carries) rides along
        const extra = Object.fromEntries(Object.entries(e).filter(([k]) => !['days', 'at', 'value', 'params', 'label'].includes(k)));
        const shown = e.params ? Object.entries(e.params).map(([k, v]) => `${k}=${v}`).join(', ') : (none ? '' : (e.value ?? ''));
        return `<tr data-extra="${this._esc(JSON.stringify(extra))}">
            <td><input class="input" value="${this._esc(days)}" data-sc="days" aria-label="${this.t('rules.schedDays', 'Days')}" placeholder="Mon-Fri"></td>
            <td><input class="input" type="time" value="${this._esc(this._ruleHHMM(e.at))}" data-sc="at" aria-label="${this.t('rules.schedAt', 'From')}"></td>
            <td><input class="input" value="${this._esc(String(shown))}" data-sc="value" ${none ? 'disabled' : ''} aria-label="${this.t('rules.stepValue', 'Ask for')}" placeholder="25 ${this._esc(this.t('rules.orParams', 'or value=25, ramp_s=10'))}"></td>
            <td style="text-align:center;"><input type="checkbox" data-sc="none" ${none ? 'checked' : ''} ${this._act('_ruleRowNoOpinion', [], { el: true, on: 'change' })} aria-label="${this._esc(this.t('rules.noOpinion', 'No opinion — a lower layer decides'))}"></td>
            <td><input class="input" value="${this._esc(e.label || '')}" data-sc="label" aria-label="${this.t('rules.stepLabel', 'Label')}"></td>
            <td><button type="button" class="btn btn-ghost btn-sm" data-action="_removeRow" data-with-el aria-label="${this.t('common.delete', 'Delete')}"><i aria-hidden="true" class="bi bi-x-lg"></i></button></td></tr>`;
    },

    // "No opinion" is said, never inferred from an empty box
    _ruleNoOpinion(inputId, cb) {
        const el = document.getElementById(inputId);
        if (el) { el.disabled = cb.checked; if (!cb.checked && !el.value.trim()) el.value = 'value=100'; }
    },

    _ruleRowNoOpinion(cb) {
        const el = cb.closest('tr')?.querySelector('[data-sc="value"]');
        if (el) el.disabled = cb.checked;
    },

    _ruleAddSched() {
        document.querySelector('#rlSched tbody')?.insertAdjacentHTML('beforeend', this._ruleSchedRow());
    },

    async openRuleForce(id) {
        const t = (k, d, p) => this.t(k, d, p);
        const r = (this._rules || []).find(x => x.id === id);
        const url = `/api/rules/${encodeURIComponent(id)}/force`;
        await this.askValues({
            title: t('rules.forceTitle', 'Force {name}', { name: r?.label || id }),
            message: t('rules.forceHint', 'Ask for a value for a while (run for an hour), then the rule decides again'),
            fields: [
                { name: 'value', label: t('rules.forceAsk', 'Value'), required: false,
                  hint: t('rules.forceEmpty', 'Empty ends a force.') },
                { name: 'minutes', label: t('rules.forceMinutes', 'For how many minutes'), unit: 'min', min: 1, max: 1440, step: 1, initial: 60,
                  required: false, validate: (m, all) => (all.value !== null && m === null ? t('dialog.required', 'Required') : null) },
            ],
            confirmLabel: t('rules.forceGo', 'Force'),
            submit: v => v.value === null ? this._ruleSend(url, null, 'DELETE')
                : this._ruleSend(url, { value: v.value, seconds: v.minutes * 60 }),
        });
        this._loadRules();
    },

    _ruleOnStaleChanged(value) {
        const wrap = document.getElementById('rlStaleValueWrap');
        if (wrap) wrap.hidden = value !== 'value';
    },

    _ruleAddStep() {
        document.querySelector('#rlSteps tbody')?.insertAdjacentHTML('beforeend', this._ruleStepRow());
    },

    _ruleKindChanged() {
        const k = document.getElementById('rlKind').value;
        document.querySelectorAll('#ruleModal [data-rl-kind]').forEach(el => el.hidden = el.dataset.rlKind !== k);
        document.querySelectorAll('#ruleModal [data-rl-notrim]').forEach(el => el.hidden = k === 'trim');
    },

    _ruleTargetChanged(keep = '') {
        const key = document.getElementById('rlTarget')?.value;
        const tg = (this._ruleEdit?.targets || []).find(x => x.key === key);
        const sel = document.getElementById('rlCommand');
        if (!sel) return;
        // back on the rule's own target: its own command, not the first listed
        const own = this._ruleEdit?.base?.target || {};
        const ownKey = own.device ? `d:${own.device}` : own.endpoint ? `g:${own.endpoint}/${own.group}` : '';
        if (!keep && key === ownKey) keep = own.command || '';
        const cmds = tg ? tg.commands : [];
        sel.innerHTML = cmds.map(c => `<option value="${this._esc(c)}" ${c === keep ? 'selected' : ''}${tg.notOffered === c ? ' data-not-offered' : ''}>${this._esc(c)}${tg.notOffered === c ? ` — ${this._esc(this.t('rules.notOfferedNow', 'not offered now'))}` : ''}</option>`).join('');
    },

    // ── the opt-in tuning keys (ADR-0012) in the editor ───────────────────
    // where each key's server refusal is said (`fields` of a 422)
    _RULE_TUNE_FIELDS: { 'timing.boot_wait_s': 'rlBootWait', 'timing.urgent_retries': 'rlUrgentRetries',
                         'timing.step_down_hold_s': 'rlStepDownHold', step_down_margin: 'rlStepDownMargin',
                         resume_on_boot: 'rlResumeOnBoot' },

    _ruleHasTuning(raw) {
        const tm = (raw && typeof raw.timing === 'object' && raw.timing) || {};
        return ['boot_wait_s', 'urgent_retries', 'step_down_hold_s'].some(k => k in tm)
            || ['resume_on_boot', 'step_down_margin'].some(k => k in (raw || {}));
    },

    // a number box whose empty value means "key absent"; a stored 0 shows as 0
    _ruleTuneBox(id, label, value, { max, step = 1 } = {}, hint = '') {
        const shown = (typeof value === 'number' && Number.isFinite(value)) ? String(value) : '';
        return `<div class="form-group"><label class="form-label" for="${id}">${label}</label>
            <input id="${id}" class="input" type="number" min="0" ${max != null ? `max="${max}"` : ''} step="${step}" value="${this._esc(shown)}" placeholder="${this._esc(this.t('rules.adv.offPh', 'off'))}" aria-describedby="${id}Hint ${id}Err">
            <div class="field-hint" id="${id}Hint">${hint}</div>
            <div class="field-error" id="${id}Err" data-rl-tune-err></div></div>`;
    },

    // the largest margin the server takes: the highest step minus release_below
    _ruleMarginBound() {
        const box = document.getElementById('rlStepDownMargin');
        if (!box) return;
        const ats = [...document.querySelectorAll('#rlSteps tbody [data-st="at"]')]
            .map(x => x.value.trim()).filter(x => x !== '').map(Number).filter(Number.isFinite);
        const rbs = (document.getElementById('rlRelease')?.value || '').trim();
        const rb = rbs === '' ? NaN : Number(rbs);
        const out = document.getElementById('rlMarginMax');
        if (ats.length && Number.isFinite(rb)) {
            const m = String(Number(Math.max(0, Math.max(...ats) - rb).toFixed(6)));
            box.setAttribute('max', m);
            if (out) out.textContent = m;
        } else {
            box.removeAttribute('max');
            if (out) out.textContent = '—';
        }
    },

    _ruleWireTuning() {
        this._ruleMarginBound();
        const body = document.getElementById('ruleModalBody');
        if (!body || body._rlTuneWired) return;
        body._rlTuneWired = true;
        const on = ev => {
            const el = ev.target;
            if (el?.closest?.('#rlSteps') || el?.id === 'rlRelease') this._ruleMarginBound();
            // a refused box is cleared as soon as it is edited
            if (el?.getAttribute?.('aria-invalid') === 'true') {
                el.removeAttribute('aria-invalid');
                const err = document.getElementById(`${el.id}Err`);
                if (err) err.textContent = '';
            }
        };
        body.addEventListener('input', on);
        body.addEventListener('change', on);
        // a step row added or removed moves the bound too
        body.addEventListener('click', ev => {
            if (ev.target?.closest?.('#rlSteps, [data-action="_ruleAddStep"]')) setTimeout(() => this._ruleMarginBound(), 0);
        });
    },

    // the server's refusal of a tuning key, said under its box (null clears)
    _ruleTuneErrors(fields) {
        document.querySelectorAll('#ruleModal [data-rl-tune-err]').forEach(el => { el.textContent = ''; });
        document.querySelectorAll('#ruleModal [data-rl-tuning] [aria-invalid]').forEach(el => el.removeAttribute('aria-invalid'));
        let any = false;
        for (const [key, msg] of Object.entries(fields || {})) {
            const id = this._RULE_TUNE_FIELDS[key];
            const box = id && document.getElementById(id);
            if (!box) continue;
            any = true;
            box.setAttribute('aria-invalid', 'true');
            const err = document.getElementById(`${id}Err`);
            if (err) err.textContent = String(msg);
        }
        const det = any && document.querySelector('#ruleModal [data-rl-tuning]');
        if (det) det.open = true;
    },

    // the opt-in keys (ADR-0012) in words on the card, or nothing
    _ruleTuningLine(r) {
        const t = (k, d) => this.t(k, d), tm = r.timing || {}, out = [];
        if (tm.boot_wait_s) out.push(t('rules.adv.cardBootWait', 'after a restart waits up to {s} s for the read-back').replace('{s}', this._esc(tm.boot_wait_s)));
        if (r.resume_on_boot) out.push(t('rules.adv.cardResume', 'resumes the step the device holds'));
        if (tm.urgent_retries) out.push(t('rules.adv.cardRetries', 'urgent wants sent again up to {n}×').replace('{n}', this._esc(tm.urgent_retries)));
        if (r.step_down_margin) out.push(t('rules.adv.cardMargin', 'a step lets go {m} under its threshold').replace('{m}', this._esc(r.step_down_margin)));
        if (tm.step_down_hold_s) out.push(t('rules.adv.cardHold', 'a step down waits {s} s').replace('{s}', this._esc(tm.step_down_hold_s)));
        return out.length ? `<br>${out.join(' · ')}` : '';
    },

    // every key the editor renders — removed from the stored rule before the
    // form writes them back, so clearing a field clears it; the keys the form
    // never shows (target extras, a schedule row's extras) ride along
    _RULE_FORM_KEYS: ['label', 'kind', 'layer', 'priority', 'params', 'stale_after_s', 'on_stale', 'on_disable',
                      'off_value', 'signal', 'signal_unit', 'steps', 'release_below', 'normal', 'when', 'release',
                      'then', 'else', 'schedule', 'above', 'below', 'step', 'gain', 'min', 'max', 'start',
                      'resume_on_boot', 'step_down_margin'],
    _RULE_TIMING_KEYS: ['every_s', 'debounce', 'min_interval_s', 'reassert_s', 'for_s', 'off_for_s', 'min_on_s', 'min_off_s',
                        'max_on_s', 'max_starts_per_h', 'boot_wait_s', 'urgent_retries', 'step_down_hold_s'],
    // what belongs to one kind alone (signal_valid is shared by steps and trim)
    _RULE_KIND_KEYS: { steps: ['signal_valid'], trim: ['signal_valid'], schedule: [], condition: [] },

    // name=value, … → {name: number}; anything else is an error, never a null
    _ruleKv(text, field, errors) {
        const out = {};
        for (const part of String(text || '').split(',').map(x => x.trim()).filter(Boolean)) {
            const i = part.indexOf('=');
            const k = (i < 0 ? '' : part.slice(0, i)).trim(), raw = (i < 0 ? part : part.slice(i + 1)).trim();
            const n = raw === '' ? NaN : Number(raw);
            if (!k || !Number.isFinite(n)) {
                errors.push(this.t('rules.err.kv', '{field}: write name=number, separated by commas ("{part}")')
                    .replace('{field}', field).replace('{part}', part));
                continue;
            }
            out[k] = n;
        }
        return out;
    },

    _ruleNum(text, field, errors, { required = true } = {}) {
        const s = String(text ?? '').trim();
        if (s === '') {
            if (required) errors.push(this.t('rules.err.number', '{field}: a number is required').replace('{field}', field));
            return null;
        }
        const n = Number(s);
        if (!Number.isFinite(n)) {
            errors.push(this.t('rules.err.number', '{field}: a number is required').replace('{field}', field));
            return null;
        }
        return n;
    },

    // The rule the form describes: the stored rule, minus every key the form
    // renders, plus what the form says. Errors are collected in
    // this._ruleFormErrors (the caller shows them and sends nothing).
    _ruleFromForm() {
        const t = (k, d) => this.t(k, d);
        // a formula box may hold a pasted line break: a formula is one line
        const v = id => {
            const el = document.getElementById(id);
            if (!el) return undefined;
            return el.tagName === 'TEXTAREA' ? el.value.replace(/\s*[\r\n]+\s*/g, ' ') : el.value;
        };
        const errors = [];
        const lbl = id => (document.querySelector(`label[for="${id}"], label[data-for-select="${id}"]`)?.textContent || id).trim();
        const prev = this._ruleEdit?.id ? (this._rules || []).find(x => x.id === this._ruleEdit.id) : null;
        const raw = JSON.parse(JSON.stringify(this._ruleEdit?.base || prev?.raw || {}));
        const orig = this._ruleEdit?.base || prev?.raw || {};
        const kind = v('rlKind');
        // a kind change leaves the old kind's own keys behind
        if (raw.kind && raw.kind !== kind) {
            for (const k of this._RULE_KIND_KEYS[raw.kind] || []) {
                if (!(this._RULE_KIND_KEYS[kind] || []).includes(k)) delete raw[k];
            }
        }
        for (const k of this._RULE_FORM_KEYS) delete raw[k];
        if (kind === 'steps' || kind === 'trim') delete raw.signal_valid;   // the form shows it for both
        const timing = { ...(raw.timing || {}) };
        for (const k of this._RULE_TIMING_KEYS) delete timing[k];

        const tg = (this._ruleEdit?.targets || []).find(x => x.key === v('rlTarget'));
        const command = v('rlCommand');
        const oldT = raw.target || {};
        const sameKey = tg && (oldT.device ? `d:${oldT.device}` : oldT.endpoint ? `g:${oldT.endpoint}/${oldT.group}` : '') === tg.key;
        // the parameter belongs to the command: kept while the command is the same
        const target = { ...(sameKey ? oldT : {}), ...(tg ? tg.target : {}), command };
        if (oldT.param && oldT.command === command) target.param = oldT.param;
        else if (!sameKey || oldT.command !== command) delete target.param;

        // an empty field takes the default; a 0 is what was typed, and the server says why not
        const num = (id, dflt) => { const s = String(v(id) ?? '').trim(); return s === '' ? dflt : this._ruleNum(s, lbl(id), errors); };
        const out = {
            ...raw,
            id: (this._ruleEdit?.id || v('rlId') || '').trim().toLowerCase(),
            label: v('rlLabel') || '', kind, target,
            params: this._ruleKv(v('rlParams'), lbl('rlParams'), errors),
            stale_after_s: num('rlStale', 60),
            on_stale: v('rlOnStale') === 'value' ? this._ruleNum(v('rlStaleValue'), lbl('rlOnStale'), errors) : v('rlOnStale'),
            on_disable: v('rlOnDisable'),
            timing: { ...timing, every_s: num('rlEvery', 2), debounce: num('rlDebounce', 3),
                      min_interval_s: Number(v('rlMinInt')) || 0, reassert_s: Number(v('rlReassert')) || 0 },
        };
        if (v('rlLayer') && v('rlLayer') !== 'schedule') out.layer = v('rlLayer');
        if ((v('rlPriority') || '').trim() !== '') out.priority = this._ruleNum(v('rlPriority'), lbl('rlPriority'), errors);
        for (const [k, id] of [['for_s', 'rlForS'], ['min_on_s', 'rlMinOn'], ['min_off_s', 'rlMinOff'], ['max_on_s', 'rlMaxOn'], ['max_starts_per_h', 'rlMaxStarts']]) {
            const n = Number(v(id));
            if (n > 0) out.timing[k] = n;
        }
        if (kind !== 'trim' && (v('rlOffForS') || '').trim() !== '') out.timing.off_for_s = this._ruleNum(v('rlOffForS'), lbl('rlOffForS'), errors);
        if (kind !== 'trim' && (v('rlOff') || '').trim() !== '') out.off_value = this._ruleNum(v('rlOff'), lbl('rlOff'), errors);
        if (kind === 'steps') {
            out.signal = v('rlSignal');
            if ((v('rlSignalUnit') || '').trim()) out.signal_unit = v('rlSignalUnit').trim();
            out.steps = [...document.querySelectorAll('#rlSteps tbody tr')].map((tr, i) => {
                const row = `${t('rules.steps', 'Steps')} ${i + 1}`;
                let extra = {};
                try { extra = JSON.parse(tr.dataset.extra || '{}'); } catch (e) { extra = {}; }
                const st = { ...extra, at: this._ruleNum(tr.querySelector('[data-st="at"]').value, `${row} · ${t('rules.stepAt', 'Signal at or above')}`, errors),
                             value: this._ruleNum(tr.querySelector('[data-st="value"]').value, `${row} · ${t('rules.stepValue', 'Ask for')}`, errors) };
                const l = tr.querySelector('[data-st="label"]').value.trim();
                if (l) st.label = l;
                if (tr.querySelector('[data-st="fast"]').checked) st.fast = true;
                return st;
            });
            out.release_below = v('rlRelease') === '' ? null : this._ruleNum(v('rlRelease'), lbl('rlRelease'), errors);
            if (document.getElementById('rlNormalNone')?.checked) out.normal = null;
            else {
                out.normal = this._ruleKv(v('rlNormal'), lbl('rlNormal'), errors);
                if (!Object.keys(out.normal).length) errors.push(t('rules.err.normal', 'Normal asks for: give a value (value=100), or tick "No opinion".'));
            }
            // the opt-in keys (ADR-0012): an empty box leaves the key out, a
            // typed number (0 included) is written as typed; the server judges
            // the range (tuning_errors) and the editor says it under the box
            for (const [key, id, inTiming] of [['boot_wait_s', 'rlBootWait', true], ['urgent_retries', 'rlUrgentRetries', true],
                                               ['step_down_hold_s', 'rlStepDownHold', true], ['step_down_margin', 'rlStepDownMargin', false]]) {
                const s = (v(id) || '').trim();
                if (s !== '') (inTiming ? out.timing : out)[key] = this._ruleNum(s, lbl(id), errors);
            }
            if (document.getElementById('rlResumeOnBoot')?.checked) out.resume_on_boot = true;
            const vmin = v('rlValidMin'), vmax = v('rlValidMax'), vstep = v('rlValidStep');
            if (vmin !== '' || vmax !== '' || vstep !== '') out.signal_valid = {
                ...(vmin !== '' ? { min: Number(vmin) } : {}), ...(vmax !== '' ? { max: Number(vmax) } : {}),
                ...(vstep !== '' ? { max_step: Number(vstep) } : {}) };
        } else if (kind === 'schedule') {
            out.schedule = [...document.querySelectorAll('#rlSched tbody tr')].map((tr, i) => {
                let extra = {};
                try { extra = JSON.parse(tr.dataset.extra || '{}'); } catch (e) { extra = {}; }
                const e = { ...extra, days: tr.querySelector('[data-sc="days"]').value.trim() || 'all',
                            at: tr.querySelector('[data-sc="at"]').value };
                const row = `${t('rules.scheduleEntries', 'Entries')} ${i + 1}`;
                const val = tr.querySelector('[data-sc="value"]').value.trim();
                if (tr.querySelector('[data-sc="none"]').checked) e.value = null;
                else if (val.includes('=')) e.params = this._ruleKv(val, row, errors);
                else e.value = this._ruleNum(val, `${row} · ${t('rules.stepValue', 'Ask for')}`, errors);
                const l = tr.querySelector('[data-sc="label"]').value.trim();
                if (l) e.label = l;
                return e;
            });
            if ((v('rlSchedWhen') || '').trim()) out.when = v('rlSchedWhen').trim();
        } else if (kind === 'trim') {
            out.signal = v('rlTrimSignal');
            if ((v('rlTrimSignalUnit') || '').trim()) out.signal_unit = v('rlTrimSignalUnit').trim();
            for (const [k, id] of [['above', 'rlTrimAbove'], ['below', 'rlTrimBelow'], ['step', 'rlTrimStep'], ['min', 'rlTrimMin'], ['max', 'rlTrimMax']])
                out[k] = this._ruleNum(v(id), lbl(id), errors);
            for (const [k, id] of [['gain', 'rlTrimGain'], ['start', 'rlTrimStart'], ['off_value', 'rlTrimOff']])
                if ((v(id) || '').trim() !== '') out[k] = this._ruleNum(v(id), lbl(id), errors);
            const tmin = v('rlTrimValidMin'), tmax = v('rlTrimValidMax'), tstep = v('rlTrimValidStep');
            if (tmin !== '' || tmax !== '' || tstep !== '') out.signal_valid = {
                ...(tmin !== '' ? { min: Number(tmin) } : {}), ...(tmax !== '' ? { max: Number(tmax) } : {}),
                ...(tstep !== '' ? { max_step: Number(tstep) } : {}) };
        } else {
            out.when = v('rlWhen');
            if (v('rlUntil').trim()) out.release = v('rlUntil').trim();
            // a condition's empty side is its documented "nothing" (placeholder says so)
            // (an empty box over `{params: {}}` keeps it: "send with no
            // parameters" is not "nothing")
            const side = (id, key) => v(id).trim() ? { params: this._ruleKv(v(id), lbl(id), errors) }
                : (orig[key] && typeof orig[key] === 'object' && orig[key].params && !Object.keys(orig[key].params).length
                    ? JSON.parse(JSON.stringify(orig[key])) : null);
            out.then = side('rlThen', 'then');
            out.else = side('rlElse', 'else');
        }
        // never mode/enabled (ADR-0051): a save without them keeps what the
        // rule has (PUT), a new rule is created in shadow (POST) — a stale
        // list on this page can no longer arm or disarm a rule
        delete out.mode;
        delete out.enabled;
        this._ruleFormErrors = errors;
        return out;
    },

    async previewRule() {
        const out = document.getElementById('rlPreview');
        const body = this._ruleFromForm();
        if (this._ruleFormErrors.length) {
            out.innerHTML = `<span style="color:var(--danger,#c0392b);">${this._esc(this._ruleFormErrors.join(' · '))}</span>`;
            return;
        }
        await this._ruleCheckInto(out, body);
    },

    // the YAML view's Check: the same as the form's preview, on the YAML
    async checkRuleYaml() {
        const out = document.getElementById('rlYamlCheck');
        let body;
        try { body = await this._ruleYamlRule(); } catch (e) { return; }
        await this._ruleCheckInto(out, body);
    },

    // Check = the save's own checks with nothing stored (?dry_run=true: the
    // armed-target lock, the command's bounds, the tuning ranges — exactly
    // what Save would refuse), then what the rule would see and want now
    async _ruleCheckInto(out, body) {
        const t = (k, d) => this.t(k, d);
        const id = this._ruleEdit?.id;
        let would;
        try {
            would = id ? await this._ruleOp(`/api/rules/${encodeURIComponent(id)}?dry_run=true`, body, 'PUT')
                       : await this._ruleOp('/api/rules?dry_run=true', body);
        } catch (e) {
            const errs = Array.isArray(e.detail?.errors) ? e.detail.errors : [e.message];
            out.innerHTML = `<span style="color:var(--danger,#c0392b);">${this._esc(errs.map(x => this._ruleErrText(x)).join(' · '))}</span>`;
            return;
        }
        // an untouched editor is the saved rule, whatever defaults the form
        // writes out (Save sends nothing then)
        if (would && would.would === 'update' && this._ruleCanon(body) === this._ruleEdit?.loaded) would = { ...would, would: 'unchanged' };
        const verdict = { unchanged: t('rules.checkUnchanged', 'Valid — the same as the saved rule.'),
                          update: t('rules.checkUpdate', 'Valid — Save will change the rule.'),
                          create: t('rules.checkCreate', 'Valid — Save will add the rule (in shadow).') }[would?.would] || '';
        try {
            const p = await this._ruleOp('/api/rules/validate', body);
            if (p.errors) { out.innerHTML = `<span style="color:var(--danger,#c0392b);">${this._esc(p.errors.map(e => this._ruleErrText(e)).join(' · '))}</span>`; return; }
            const units = Object.entries(p.units || {}).map(([d, u]) => `${d}: ${u.actual ?? '—'}`).join(', ');
            const ins = p.inputs || [];
            // "no signal" says why when the formula names what is not here
            const sig = p.signal == null
                ? (ins.length ? `${t('rules.noSignal', 'no signal')}: ${this._ruleInputText(ins[0])}` : t('rules.noSignal', 'no signal'))
                : this._fmtSig(p.signal);
            out.innerHTML = (verdict ? `<span data-rl-check-ok style="display:block;color:var(--success-text,#1e7e34);">${this._esc(verdict)}</span>` : '')
                + this._ruleInputsHtml(ins, 'warn') + this._esc(`${t('rules.now', 'Now')}: ${sig} → ${p.state}, ${t('rules.want', 'Want')} ${this._fmtWant(p.want)}${units ? ` · ${t('rules.actual', 'Actual')} ${units}` : ''}${p.stale ? ` · ${t('rules.staleNow', 'stale')}` : ''}`);
        } catch (e) { out.innerHTML = `<span style="color:var(--danger,#c0392b);">${this._esc(this._ruleErrText(e.message))}</span>`; }
    },

    // Save, from either view: one path (ADR-0051) — the same "nothing
    // changed", armed confirmation, PUT/POST, release toast and inputs warning
    async saveRule() {
        const fb = document.getElementById('ruleFeedback');
        const body = await this._ruleBodyFromView();
        if (!body) return;                          // refused, said where it was typed
        if (!body.id) { fb.textContent = this.t('rules.needId', 'Rule ID is required.'); return; }
        this._ruleTuneErrors(null);
        const prev = this._ruleEdit?.id ? (this._rules || []).find(x => x.id === this._ruleEdit.id) : null;
        const canon = o => this._ruleCanon(o);
        // nothing changed: the stored rule, or what the untouched form sent
        if (prev && (canon(body) === canon(prev.raw || {}) || canon(body) === this._ruleEdit.loaded)) { this.closeModal('ruleModal'); return; }
        if (prev && prev.mode === 'armed' && prev.enabled !== false) {
            // an armed rule's new settings act at once: say so, and say it
            // louder when a value it asked for becomes "no opinion"
            const old = prev.raw || {};
            const lost = (old.normal && body.normal === null)
                || (old.schedule || []).some((e, i) => e.value !== null && body.schedule?.[i]?.value === null && !body.schedule?.[i]?.params);
            let msg = this.t('rules.armedSaveConfirm', 'This rule is armed: the new settings drive {target} at once.')
                .replace('{target}', this._ruleTargetText(prev));
            if (lost) msg += '\n\n' + this.t('rules.armedNoOpinionConfirm',
                'A value it asked for becomes "no opinion": nothing will ask for it any more, and the target keeps its last value until another rule or an operator sets it.');
            if (!await this.confirmAction({
                title: this.t('rules.armedSaveTitle', 'Save an armed rule'),
                message: msg, confirmLabel: this.t('common.save', 'Save'),
            })) return;
        }
        let d;
        try {
            if (this._ruleEdit?.id) d = await this._ruleArmOp(`/api/rules/${encodeURIComponent(this._ruleEdit.id)}`, body, 'PUT',
                                                                       this._ruleEdit.etag ? { 'If-Match': this._ruleEdit.etag } : {});
            else d = await this._ruleArmOp('/api/rules', body);
            if (!d) return;
        } catch (e) {
            if (e.status === 412) { await this._ruleConflict(e.detail || {}); return; }
            this._ruleFeedbackErrors(Array.isArray(e.detail?.errors) ? e.detail.errors : [e.message]);
            this._ruleTuneErrors(e.detail?.fields);
            return;
        }
        if (prev) this._toastReleasing(prev, d.releasing, d.release_warning);
        // advisory, never a refusal (ADR-0059): saved, and told what to watch
        if (Array.isArray(d.warnings) && d.warnings.length)
            this.showToast('warning', this.t('rules.savedWarnTitle', 'Saved — please check'), d.warnings.join('\n'));
        this._loadRules();
        const ins = d.rule?.inputs || [];
        this._ruleEdit.etag = null;                 // the stored version is this save's own now
        if (ins.length) {
            await this._ruleFreshTag(d.rule?.id);
            // saved, but it reads what is not here: it can only be stale —
            // said, and the editor stays open to fix it
            if (d.rule?.id && !this._ruleEdit.id) {
                // saved under this id: a later edit of the box would be ignored
                this._ruleEdit.id = d.rule.id;
                const idBox = document.getElementById('rlId');
                if (idBox) idBox.disabled = true;
            }
            fb.innerHTML = this._ruleInputsHtml(ins, 'warn');
            this.showToast('warning', this.t('rules.savedInputsTitle', 'Saved — it reads names this gateway does not have'),
                ins.map(p => this._ruleInputText(p)).join('\n'), 10000);
            return;
        }
        this.closeModal('ruleModal');
    },

    // the editor stays open after a save: the next one names the version stored now
    async _ruleFreshTag(id) {
        const ed = this._ruleEdit;
        try { const r = await fetch(`/api/rules/${encodeURIComponent(id)}`); if (r.ok) ed.etag = r.headers.get('ETag'); }
        catch (e) { /* no tag: the next save is not compared */ }
    },

    // someone else saved, armed or disarmed it meanwhile (412)
    async _ruleConflict(d) {
        const id = this._ruleEdit.id, held = this._ruleEdit.base;
        document.getElementById('ruleFeedback').textContent = '';
        await this._loadRules(true);               // the armed question is asked of the rule as it is now
        this._editConflict(document.getElementById('ruleModalBody'), {
            title: this.t('conflict.rule', 'This rule was changed elsewhere since you opened it.'),
            held, current: d.current?.raw || d.current || {},     // the rule as written, not its live state
            reload: () => this.openRuleModal(id),
            overwrite: () => { this._ruleEdit.etag = d.etag; return this.saveRule(); },
        });
    },

    // ── import: preview what would happen to each rule, then apply ────────
    openRulesImport() {
        const t = (k, d) => this.t(k, d);
        this._rulesImportText = '';
        document.getElementById('rulesImportText').value = '';
        document.getElementById('rulesImportReplace').checked = false;
        const file = document.getElementById('rulesImportFile');
        if (file && !file._wired) {
            file._wired = true;
            file.addEventListener('change', async () => {
                const f = file.files[0]; file.value = '';
                if (f) { document.getElementById('rulesImportText').value = await f.text(); this.rulesImportPreview(); }
            });
        }
        for (const [id, ev] of [['rulesImportText', 'input'], ['rulesImportReplace', 'change']]) {
            const e = document.getElementById(id);
            if (!e._wired) { e._wired = true; e.addEventListener(ev, () => this._rulesImportStale()); }
        }
        this._rulesImportStale();
        this.openModal('rulesImportModal');
    },

    // Import applies what was checked: text or a choice changed since needs a new check
    _rulesImportStale() {
        this._rulesImportSeq = (this._rulesImportSeq || 0) + 1;       // a check still on its way is of the old text
        document.getElementById('rulesImportResult').innerHTML = '';
        const apply = document.getElementById('rulesImportApply');
        apply.disabled = true;
        apply.textContent = this.t('common.import', 'Import');
    },

    async _rulesImportPost(apply) {
        const text = document.getElementById('rulesImportText').value;
        const replace = document.getElementById('rulesImportReplace').checked;
        const r = await fetch('/api/rules/import', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ yaml: text, apply, replace }) });
        const d = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error((d.detail?.errors || [r.statusText]).join(' · '));
        return d;
    },

    async rulesImportPreview() {
        const t = (k, d, p) => this.t(k, d, p);
        const box = document.getElementById('rulesImportResult');
        const apply = document.getElementById('rulesImportApply');
        if (!document.getElementById('rulesImportText').value.trim()) {
            box.innerHTML = `<p class="field-hint">${this._esc(t('rules.import.empty', 'Paste the YAML or open a file first.'))}</p>`;
            return;
        }
        this._rulesImportStale();
        const seq = this._rulesImportSeq;
        try {
            const d = await this._rulesImportPost(false);
            if (seq !== this._rulesImportSeq) return;
            box.innerHTML = this._rulesImportTable(d);
            apply.disabled = !d.ok;
            apply.textContent = this.tn('rules.import.applyN', d.ok, 'Import {n} rules in shadow');
        } catch (e) {
            if (seq !== this._rulesImportSeq) return;
            box.innerHTML = `<div class="field-error">${this._esc(String(e.message || e))}</div>`;
            apply.disabled = true;
        }
    },

    async rulesImportApply() {
        const t = (k, d, p) => this.t(k, d, p);
        try {
            const d = await this._rulesImportPost(true);
            document.getElementById('rulesImportResult').innerHTML = this._rulesImportTable(d);
            this.showToast('success', t('rules.import.done', 'Rules imported'),
                t('rules.import.doneDetail', '{n} of {m} imported — in shadow until you arm them', { n: d.ok, m: d.total }));
            // a rule from another installation names its devices: what is not
            // here is said now, before anyone arms it
            const unknown = (d.rules || []).filter(x => (x.inputs || []).length && ['created', 'replaced'].includes(x.status));
            if (unknown.length) this.showToast('warning', t('rules.import.inputsTitle', 'Some imported rules read names this gateway does not have'),
                unknown.map(x => `${x.id}: ${x.inputs.map(p => this._ruleInputText(p)).join('; ')}`).join('\n'), 15000);
            if (d.ok === d.total && !unknown.length) this.closeModal('rulesImportModal');
            this._loadRules(true);
        } catch (e) {
            this.showToast('error', t('rules.import.failed', 'Import failed'), String(e.message || e));
        }
    },

    _rulesImportTable(d) {
        const t = (k, def) => this.t(k, def);
        const WORD = {
            new: ['ok', t('rules.import.new', 'new')], replace: ['warn', t('rules.import.replace', 'replaces the one here')],
            created: ['ok', t('rules.import.created', 'imported')], replaced: ['ok', t('rules.import.replaced', 'replaced')],
            exists: ['warn', t('rules.import.exists', 'already here')], invalid: ['bad', t('rules.import.invalid', 'cannot import')],
        };
        return `<table class="tplu-table"><thead><tr>
            <th>${this._esc(t('rules.import.rule', 'Rule'))}</th><th>${this._esc(t('rules.import.what', 'What happens'))}</th><th></th></tr></thead><tbody>
            ${d.rules.map(x => {
                const [cls, word] = WORD[x.status] || ['', x.status];
                return `<tr><td style="white-space:nowrap;"><code>${this._esc(x.id)}</code>${x.label ? ' ' + this._esc(x.label) : ''}</td>
                    <td><span class="sink-pill ${cls}">${this._esc(word)}</span>${x.was_armed ? ` <span class="field-hint">${this._esc(t('rules.import.wasArmed', 'armed in the file — arrives in shadow'))}</span>` : ''}</td>
                    <td class="field-hint">${(x.errors || []).map(e => this._esc(e)).join('<br>')}${(x.inputs || []).length ? `<div data-rule-import-inputs style="color:var(--warning,#b7791f);">${(x.inputs || []).map(p => this._esc(this._ruleInputText(p))).join('<br>')}</div>` : ''}</td></tr>`;
            }).join('')}</tbody></table>`;
    },
});
