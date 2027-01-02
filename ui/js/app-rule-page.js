/* Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
 * Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>
 * SPDX-License-Identifier: AGPL-3.0-or-later
 */
/* One rule's page, #/rules/<id>[/<tab>] (ADR-0088).
 *
 * Now: what it asks for, what the device has, its value against its
 * thresholds, each condition with the value it reads, the last decisions, who
 * else commands the same thing. History: the values, what was asked, every
 * decision (from InfluxDB). Logic: the rule in words. Versions: what it was,
 * and the way back, which is an ordinary save.
 */
Object.assign(JanitzaMonitor.prototype, {

    _RULE_TABS: ['now', 'history', 'logic', 'versions'],

    // a rule from elsewhere: a new page. Its tabs are not (ruleTab)
    openRulePage(id, tab = '') { return this._ruleShow(id, tab); },

    async _ruleShow(id, tab = '') {
        const known = this._RULE_TABS.includes(tab);
        if (tab && !known) this.showToast('info', this.t('route.noTab', 'No such tab'), this.t('route.noPageTab', 'This page has no "{tab}" tab.', { tab }));
        const same = this._ruleOpen?.id === id && this.currentPage === 'rules';
        this._ruleOpen = { id, tab: known ? tab : 'now' };
        this._autoTab = 'rules';
        if (!same) this._rp = { id };
        const here = this.currentPage === 'rules';
        if (!here) this.navigateTo('rules', { _opening: true });
        if (!this._rules) await this._loadRules();
        else { this._drawRules(); if (here) this._loadRulePage(); }
    },

    ruleTab(tab) { if (this._ruleOpen) this._ruleShow(this._ruleOpen.id, tab); },

    // what the tab on screen needs beside the list; the last answer stays when one fails
    async _loadRulePage(quiet = false) {
        const v = this._ruleOpen, rp = this._rp;
        if (!v || !rp || !(this._rules || []).some(r => r.id === v.id)) return;
        const url = `/api/rules/${encodeURIComponent(v.id)}`, asks = [], tag = this._ruleOf(v.id)?.etag;
        // another definition by now: what was read of the old one is not of this one
        if (rp.tag && tag !== rp.tag) { rp.now = rp.vers = null; rp.yamlOn = false; }
        rp.tag = tag;
        const get = (key, path) => asks.push(this._getJson(url + path).then(d => { rp[key] = d; rp[key + 'Err'] = null; }, e => { rp[key + 'Err'] = e; }));
        if (v.tab === 'now') { get('now', '/now'); get('decs', '/decisions?limit=6'); }
        if (v.tab === 'logic' && !quiet) get('now', '/now');
        if (v.tab === 'versions') get('vers', '/versions');
        if (v.tab === 'history') {
            const h = this._ruleHours || 24, old = rp.hist;
            // one question at a time: a week of history may take longer than the page's own rhythm
            if (rp.asking !== h && (!quiet || !old || old.hours !== h || Date.now() - old.at > 60000)) asks.push(this._loadRuleHistory(rp, url, h));
        }
        await Promise.all(asks);
        if (this._rp === rp && this._ruleOpen) this._drawRulePage();
    },

    ruleHours(h) { this._ruleHours = h; this._drawRulePage(); this._loadRulePage(); },

    async _loadRuleHistory(rp, url, hours) {
        const out = { hours, at: Date.now(), units: [], series: [], err: null, held: false };
        rp.asking = hours;
        try { out.units = (await this._getJson(`${url}/history?hours=${hours}`)).units; }
        catch (e) {
            // no database: what this gateway still remembers, said as such
            out.err = e;
            try {
                const all = (await this._getJson(`${url}/decisions?limit=200`)).decisions || [], p = this._ruleOf(rp.id)?.asks?.param, by = {};
                const rows = all.filter(d => d.ts * 1000 >= out.at - hours * 3600e3);
                for (const d of rows) (by[d.device] = by[d.device] || []).push({ ...d, want_value: d.want?.[d.param || p] });
                // each with the parameter it had then
                out.units = Object.entries(by).map(([device, events]) => ({ device, events, before: null, more: false }));
                out.held = true;
            } catch (e2) { /* the first refusal is the one said */ }
        }
        try {
            if (!rp.now) rp.now = await this._getJson(`${url}/now`);
            const refs = this._ruleChartRefs(rp.now), every = { 6: '1m', 24: '5m', 168: '30m' }[hours] || '5m';
            const got = await Promise.all(refs.map(v => {
                const i = v.ref.indexOf('.');
                return this._getJson(`/api/history?${new URLSearchParams({ device: v.ref.slice(0, i), name: v.ref.slice(i + 1), start: `-${hours}h`, every })}`)
                    .then(d => ({ ...v, points: (d.series || []).filter(p => p.v != null).map(p => [typeof p.t === 'number' ? p.t : Date.parse(p.t), p.v]) }), () => null);
            }));
            out.series = got.filter(s => s && s.points.length > 1);
        } catch (e) { /* the decisions stand without the curve */ }
        if (rp.asking === hours) rp.asking = 0;
        if ((this._ruleHours || 24) === hours) rp.hist = out;         // not an answer for a range already left
    },

    _ruleOf(id) { return (this._rules || []).find(r => r.id === id); },

    // ── drawing ────────────────────────────────────────────────────────────
    _drawRulePage() {
        const box = document.getElementById('rulePage'), v = this._ruleOpen, rp = this._rp || {};
        if (!box || !v) return;
        const t = (k, d, p) => this.t(k, d, p);
        if (!this._rules) { this._morph(box, `<p class="field-hint" role="status">${t('common.loading', 'Loading…')}</p>`); return; }
        const r = this._ruleOf(v.id), back = `<a class="rp-back" href="#/rules"><i aria-hidden="true" class="bi bi-chevron-left"></i> ${t('rules.p.back', 'All rules')}</a>`;
        if (!r) {
            this._morph(box, `${back}<div class="section-header"><h2 tabindex="-1">${this._esc(t('rules.p.none', 'No rule "{id}" here', { id: v.id }))}</h2></div><p>${t('rules.p.noneHint', 'It may have been deleted or renamed, or the link is mistyped.')}</p>`);
            return;
        }
        const TABS = { now: t('rules.p.now', 'Now'), history: t('nav.history', 'History'), logic: t('rules.p.logic', 'Logic'), versions: t('rules.p.versions', 'Versions') };
        const old = ({ now: ['now', 'decs'], logic: ['now'], versions: ['vers'] }[v.tab] || []).map(k => rp[k] && rp[k + 'Err']).find(Boolean);
        const late = old ? `<p class="rp-holds" role="alert">${this._esc(t('rules.p.notFresh', 'Not refreshed; this is what was last read.'))} ${this._esc(this._loadWhy(old))}</p>` : '';
        const body = late + { now: () => this._rpNow(r, rp), history: () => this._rpHistory(r, rp), logic: () => this._rpLogic(r, rp), versions: () => this._rpVersions(r, rp) }[v.tab]();
        this._morph(box, `${back}
            <div data-rule="${this._esc(r.id)}" data-key="rp:${this._esc(r.id)}">
            <div class="section-header page-head rp-head"><div>
                <h2 tabindex="-1">${this._esc(r.label || r.id)}</h2> ${this._rulePill(r)}${this._helpBtn('rule')}
                <p class="page-lead">${this._esc(this._ruleTargetName(r))}, ${this._esc(this._ruleCommandName(r))} <span class="dev-chip">${this._esc(r.id)}</span></p></div>
                <div class="header-actions">${this._rpActions(r)}</div>${r.mode !== 'armed' && this._isAdminView() && this._cmdNoCredential() ? `<p class="field-hint rp-shut">${this._esc(t('rules.p.armShut', 'It cannot be armed now. {why}', { why: this._cmdNoCredential() }))}</p>` : ''}</div>
            <div class="st-tabs" role="tablist" aria-label="${this._esc(r.label || r.id)}">${this._RULE_TABS.map(k => `<button type="button" role="tab" class="st-tab" id="rpTab-${k}" aria-controls="rpBody" aria-selected="${v.tab === k}" tabindex="${v.tab === k ? 0 : -1}" ${this._act('ruleTab', [k])}>${TABS[k]}</button>`).join('')}</div>
            <div id="rpBody" role="tabpanel" aria-labelledby="rpTab-${v.tab}">${body}</div></div>`);
        if (v.tab === 'history') this._rpChart(r, rp);
    },

    // pause and edit at hand; what is rarer or weighs more in one menu
    _rpActions(r) {
        const t = (k, d) => this.t(k, d), armed = r.mode === 'armed', on = r.enabled !== false, shown = document.getElementById('rpMenu')?.hidden === false;
        const btn = (fn, args, icon, word, more = '') => `<button data-admin type="button" class="btn btn-secondary btn-sm" ${more} ${this._act(fn, args)}><i aria-hidden="true" class="bi ${icon}"></i> ${word}</button>`;
        const shut = this._cmdNoCredential(), arm = r.live?.error || shut ? `disabled title="${this._esc(shut)}"` : '', item = (fn, args, icon, word, more = '') => `<button role="menuitem" data-admin type="button" ${more} ${this._act(fn, args)}><i aria-hidden="true" class="bi ${icon}"></i> ${word}</button>`;
        // someone holds it: the way back is the first thing at hand, and what stood there is in the menu
        const held = this._ruleHeldBy(r), pause = ['openRuleOverride', [r.id], 'bi-pause-circle', t('rules.override', 'Pause…')], toArm = ['setRuleMode', [r.id, 'armed'], 'bi-shield-check', t('rules.arm', 'Arm…'), arm];
        const endForce = ['endRuleForce', [r.id], 'bi-arrow-counterclockwise', t('rules.forceEnd', 'End the force')], endPause = ['endRulePause', [r.id], 'bi-play-circle', t('rules.pauseEnd', 'End the pause')];
        return `${held.length ? held.map(k => btn(...(k === 'force' ? endForce : endPause))).join('') : armed || !on ? btn(...pause) : btn(...toArm)}
            ${btn('openRuleModal', [r.id], 'bi-pencil', t('common.edit', 'Edit'))}
            <div class="mbg-menu-wrap"><button type="button" class="btn btn-secondary btn-sm" aria-haspopup="menu" aria-expanded="${shown}" aria-controls="rpMenu" aria-label="${t('rules.p.more', 'More actions')}" title="${t('rules.p.more', 'More actions')}" ${this._act('_menuToggle', [], { el: true })}><i aria-hidden="true" class="bi bi-three-dots"></i></button>
            <div class="mbg-menu" role="menu" id="rpMenu"${shown ? '' : ' hidden'}>
                ${item('openRuleForce', [r.id], 'bi-lightning-charge', t('rules.force', 'Force…'))}
                ${item('openRuleClamp', [r.id], 'bi-arrow-down-square', t('rules.clamp', 'Clamp…'))}
                ${held.length || (!armed && on) ? item(...pause) : ''}
                <div class="mbg-menu-sep"></div>
                ${armed ? item('setRuleMode', [r.id, 'shadow'], 'bi-eye', t('rules.toShadow', 'To shadow')) : on && !held.length ? '' : item(...toArm)}
                ${item('setRuleEnabled', [r.id, !on], on ? 'bi-toggle-off' : 'bi-toggle-on', on ? t('rules.disable', 'Disable') : t('rules.enable', 'Enable'))}
                ${item('copyRule', [r.id], 'bi-copy', t('rules.p.copy', 'Copy as a new rule…'))}
                <a role="menuitem" class="mbg-menu-link" href="/api/rules/export?ids=${encodeURIComponent(r.id)}" download><i aria-hidden="true" class="bi bi-download"></i> ${t('rules.exportOne', 'Export this rule (YAML)')}</a>
                <div class="mbg-menu-sep"></div>
                ${item('deleteRule', [r.id], 'bi-trash', t('common.delete', 'Delete'), 'class="mbg-menu-danger"')}
            </div></div>`;
    },

    copyRule(id) {
        const raw = JSON.parse(JSON.stringify(this._ruleOf(id)?.raw || {}));
        delete raw.id;
        this.openRuleModal('', { rule: { ...raw, mode: 'shadow', enabled: true, label: this.t('rules.p.copyOf', '{name} (copy)', { name: raw.label || id }) },
                                 description: this.t('rules.p.copyHint', 'A copy of {id}. It starts in shadow: it decides and logs, and writes nothing until you arm it.', { id }) });
    },

    // ── Now ────────────────────────────────────────────────────────────────
    _rpNow(r, rp) {
        const t = (k, d, p) => this.t(k, d, p), lv = r.live || {}, idle = this._ruleIdle(r), now = rp.now;
        const turn = this._ruleTurn(r), units = Object.entries(lv.units || {}).map(([d, x]) => [d, idle ? { ...x, want: null, state: '', since: null } : this._ruleAsked(r, x)]);
        const all = f => units.length > 0 && units.every(([, x]) => f(x)), forced = x => this._ruleLeft(x, 'forced') > 0, paused = x => this._ruleLeft(x, 'paused') > 0;
        // a timer that is off is a sentence of its own, not a code after the value
        const stays = units.some(([, x]) => x.want && Number(x.want.revert_s) === 0 && 'revert_s' in x.want);
        const want = this._ruleEach({ ...r, live: { units: Object.fromEntries(units) } }, u => this._ruleAsks(r, u.want)), some = units.some(([, u]) => u.want), drives = this._ruleDrives(r);
        const said = r.enabled === false ? t('rules.p.saidOff', 'Switched off. It decides nothing.')
            : lv.error ? t('rules.p.saidError', 'It cannot run: {why}', { why: lv.error })
            : drives && some && all(x => forced(x) && paused(x)) ? t('rules.p.saidForcedPaused', 'Forced to {v}, and paused: nothing is sent while the pause lasts.', { v: want })
            : turn === 'end' && units.some(([, x]) => paused(x)) ? t('rules.turn.endPaused', 'The force has ended. The rule is still paused: it sends nothing.')
            : turn === 'force' && drives ? t('rules.turn.force', 'Forced to {v}. The gateway acts on it at its next evaluation, {when}.', { v: want, when: this._ruleNext(r) })
            : turn === 'end' ? t('rules.turn.end', 'The force has ended. It asks for {v} until the next evaluation, {when}; then the rule decides again.', { v: want, when: this._ruleNext(r) })
            : some && all(forced) ? (drives ? t('rules.p.saidForced', 'Someone forced it: it asks for {v}, whatever it reads.', { v: want }) : t('rules.p.saidForcedQuiet', 'Someone forced it to {v}, but it writes nothing now.', { v: want }))
            : drives && some && all(x => paused(x) || x.yielding_to || forced(x)) ? t('rules.p.saidHeld', 'It does not decide now. On its own, it would ask for {v}.', { v: want })
            : drives ? (some ? t('rules.p.saidArmed', 'It asks for {v}.', { v: want }) : t('rules.p.saidNothing', 'It asks for nothing now.'))
            : some ? t('rules.p.saidShadow', 'In shadow, it writes nothing. Armed, it would ask for {v}.', { v: want }) : t('rules.p.saidShadowNothing', 'In shadow, it writes nothing. Armed, it would ask for nothing now.');
        const u = units[0]?.[1] || {}, holds = this._ruleHolds(r), tm = r.timing || {};
        const pair = (word, value, hint) => `<div><span class="field-hint">${word}</span><b>${this._esc(value)}</b><span class="field-hint">${this._esc(hint || '')}</span></div>`;
        const counting = r.off_value != null || (r.kind === 'condition' && r.else) || ['min_on_s', 'min_off_s', 'max_on_s', 'max_starts_per_h'].some(k => tm[k]);
        const starts = x => this.tn('rules.p.starts', x.starts_today || 0, '{n} starts'), today = x => t('rules.p.today', '{run} on, {starts}', { run: this._fmtMinutes(x.run_today_min || 0), starts: starts(x) });
        const pairs = units.length === 1 ? `<div class="rp-pairs">
            ${idle ? '' : pair(t('rules.state', 'State'), this._ruleState(u.state), '')}
            ${pair(t('rules.want', 'Asks for'), this._ruleAsk1(r, u.want) || '—', u.since ? t('rules.now.since', 'since {at}', { at: this._ruleClock(u.since) }) : '')}
            ${pair(t('rules.actual', 'Device has'), u.actual == null ? '—' : this._ruleHas(r, u.actual), u.actual_age_s != null ? t('rules.readAgo', 'read {ago}', { ago: this._ago(u.actual_age_s) }) : t('rules.p.notRead', 'not read back'))}
            ${counting ? pair(t('rules.today', 'Today'), this._fmtMinutes(u.run_today_min || 0), starts(u)) : ''}</div>` : '';
        const table = units.length > 1 ? `<div class="table-wrap"><table class="table"><thead><tr><th>${t('rules.unit', 'Unit')}</th><th>${t('rules.state', 'State')}</th><th>${t('rules.want', 'Asks for')}</th><th>${t('rules.actual', 'Device has')}</th>${counting ? `<th>${t('rules.today', 'Today')}</th>` : ''}</tr></thead><tbody>
            ${units.map(([d, x]) => `<tr data-key="${this._esc(d)}"><td>${this._esc(this._devName(d))}</td><td>${this._esc(this._ruleState(x.state))}</td><td>${this._esc(x.want ? this._ruleAsks(r, x.want) : '—')}</td><td>${this._esc(x.actual == null ? '—' : this._ruleHas(r, x.actual))}${x.actual_age_s != null ? ` <span class="field-hint">${this._esc(this._ago(x.actual_age_s))}</span>` : ''}</td>${counting ? `<td>${this._esc(today(x))}</td>` : ''}</tr>`).join('')}</tbody></table></div>` : '';
        const old = lv.state === 'stale' && !idle ? (this._ruleAsleep(r) ? t('rules.now.asleep', 'What it reads is asleep; {what}', { what: this._ruleBlind(r) }) : t('rules.p.saidStale', 'What it reads is old. Until fresh readings come, {what}.', { what: this._ruleBlind(r) })) : '';
        const next = old || this._rpNext(r, now), last = lv.last, siblings = (this._rules || []).filter(x => x.id !== r.id && this._ruleTargetText(x) === this._ruleTargetText(r) && !(r.rivals || []).some(y => y.rule === x.id));
        const link = (id, name) => `<a href="#/rules/${encodeURIComponent(id)}">${this._esc(name)}</a>`;
        return `<div class="rp-two"><div>
            <section class="rp-panel"><p class="rp-said">${this._esc(said)}</p>${stays ? `<p class="rp-next">${this._esc(t('rules.p.timerOff', 'The device\'s own timer is off: the value stays until the next write.'))}</p>` : ''}${next ? `<p class="rp-next">${this._esc(next)}</p>` : ''}
                ${holds.length ? `<ul class="rp-holds">${holds.map(x => `<li>${this._esc(x)}</li>`).join('')}</ul>` : ''}
                ${this._ruleInputsHtml(r.inputs, this._ruleInputsSev(r))}
                ${last && last.reason && u.pending ? `<p class="field-hint">${this._esc(this._ruleWhy(last.reason, r))}</p>` : ''}
                ${pairs}${table}${this._rpGauge(r, now)}</section>
            <section class="rp-panel"><h3>${t('rules.p.lastDecisions', 'Last decisions')}</h3>${this._rpLast(r, rp)}</section></div>
            <div>${this._rpClauses(r, now, rp.nowErr)}<section class="rp-panel"><h3>${t('rules.p.others', 'Who else commands this')}</h3>
                ${(r.rivals || []).length ? `<ul class="rp-list">${r.rivals.map(x => `<li><span class="rp-grow">${link(x.rule, x.label)}</span><span class="field-hint">${t('rules.p.prio', 'priority {n}', { n: x.priority })}</span></li>`).join('')}</ul><p class="field-hint">${r.combine === 'min' ? t('rules.p.arbiterMin', 'Here the lowest value asked for is the one sent.') : r.combine === 'max' ? t('rules.p.arbiterMax', 'Here the highest value asked for is the one sent.') : t('rules.p.arbiter', 'Only one decides at a time: the higher priority. This one has {n}.', { n: r.prio ?? r.priority ?? '—' })}</p>` : `<p>${t('rules.p.noRival', 'No other armed rule.')}</p>`}
                ${siblings.length ? `<p class="field-hint">${t('rules.p.siblings', 'Writing nothing now:')} ${siblings.map(x => link(x.id, x.label || x.id)).join(', ')}</p>` : ''}</section></div></div>`;
    },

    // what a decision drove, named when it is not what the rule drives today (F09)
    _rpThen(r, e, many) {
        const other = e.command && e.command !== r.target?.command, units = r.live?.units || {};
        const gone = e.device && Object.keys(units).length > 0 && !(e.device in units);
        return [many || gone || other ? this._devName(e.device) : '', other || (gone && e.command) ? this._labelWord(e.command) : ''].filter(Boolean).join(', ');
    },

    _rpLast(r, rp) {
        const t = (k, d) => this.t(k, d), rows = rp.decs?.decisions;
        if (!rows) return rp.decsErr ? `<p class="field-hint" role="alert">${this._esc(t('rules.decisionsFailed', 'The decisions could not be loaded'))}: ${this._esc(this._loadWhy(rp.decsErr))} <button type="button" class="btn btn-ghost btn-sm" ${this._act('_loadRulePage', [])}>${t('common.retry', 'Try again')}</button></p>` : `<p class="field-hint">${t('common.loading', 'Loading…')}</p>`;
        if (!rows.length) return `<p class="field-hint">${t('rules.noDecision', 'No decision yet.')}</p>`;
        const many = Object.keys(r.live?.units || {}).length > 1;
        return `<ul class="rp-list">${rows.map(d => [d, this._ruleThen(r, d), this._rpThen(r, d, many)]).map(([d, was, of]) => `<li data-key="${this._esc(`${d.ts}:${d.device}`)}"><span class="rp-t">${this._esc(this._ruleClock(d.ts))}</span><span class="rp-grow">${of ? `${this._esc(of)}: ` : ''}<b>${this._esc(this._ruleAsk1(was, d.want) || t('rules.nothing', 'nothing'))}</b> <span class="field-hint">${this._esc(this._ruleWhy(d.reason, was))}${d.result ? `; ${this._esc(this._ruleResult(d.result))}` : ''}</span></span></li>`).join('')}</ul>
            <button type="button" class="btn btn-ghost btn-sm" ${this._act('ruleTab', ['history'])}>${t('rules.p.allDecisions', 'All decisions')}</button>`;
    },

    // a formula in the names of what it reads: its label where the device gives one
    _rpText(text, now) {
        const vals = (now?.values || []).filter(v => v.label), twice = l => vals.filter(v => v.label === l).length > 1;
        let s = String(text || '');
        // each name is set aside whole while the words around it are changed: "pump.t" is not in
        // "pump.t_out" or "big-pump.t", and an "and" inside a label is not the formula's
        const kept = [], hold = word => String.fromCharCode(57344 + kept.push(word) - 1);
        for (const v of [...vals].sort((a, b) => b.ref.length - a.ref.length)) {
            const said = this._labelWord(v.label, v.ref.split('.').slice(1).join('.'));
            s = s.replace(new RegExp(`(?<![\\w.-])${v.ref.replace(/[.*+?^${}()|[\]\\-]/g, '\\$&')}(?![\\w])`, 'g'), () => hold(twice(v.label) ? `${this._devName(v.ref.split('.')[0])} ${said}` : said));
        }
        return [...this._ruleWords(s)].map(c => kept[c.charCodeAt(0) - 57344] ?? c).join('');
    },

    // whether a formula keeps the quantity it reads: a mean does; a division, an age or a count does not
    _rpKeeps(refs, text) {
        let rest = String(text || '');
        for (const ref of [...(refs || [])].sort((a, b) => b.length - a.length)) rest = rest.split(ref).join('');
        return !/[^\s(),.\d]/.test(rest.replace(/\b(ema|min|max|mean|avg|abs|round|median)\b/g, ''));
    },

    // the unit of a formula: of what it reads, when what is done to that keeps it
    _rpUnit(refs, now, text) {
        if (!this._rpKeeps(refs, text)) return '';
        const units = new Set((refs || []).map(ref => (now?.values || []).find(v => v.ref === ref)?.unit || ''));
        return units.size === 1 ? [...units][0] : '';
    },

    // one condition: what is compared, then with what
    _rpClause(p, now) {
        const t = (k, d) => this.t(k, d), left = p.limit === 'left', flip = { '<': '>', '<=': '>=', '>': '<', '>=': '<=' };
        if (!p.limit) return this._rpText(p.text, now);
        const op = { '<': t('rules.op.lt', 'under'), '<=': t('rules.op.le', 'at most'), '>': t('rules.op.gt', 'over'), '>=': t('rules.op.ge', 'at least'), '==': '=', '!=': '≠' };
        const at = left ? p.left : p.right, unit = this._rpUnit(p.refs, now, left ? p.right_text : p.left_text);
        return `${this._rpText(left ? p.right_text : p.left_text, now)} ${op[left ? flip[p.op] || p.op : p.op]} ${this._ruleNum1(at)}${unit && typeof at === 'number' ? ' ' + unit : ''}`;
    },

    // what would change its mind, when it fits in a sentence; the list beside has it all
    _rpNext(r, now) {
        if (r.kind !== 'condition' || this._ruleIdle(r)) return '';
        const on = this._ruleOn(r), f = now?.formulas?.find(x => x.in === (on ? 'release' : 'when'));
        if (!f || f.parts.length > 2 || f.parts.some(p => p.parts)) return '';
        const text = f.parts.map(p => this._rpClause(p, now)).join(f.join === 'and' ? this.t('rules.w.and', ' and ') : this.t('rules.w.or', ' or '));
        return text.length > 130 ? '' : (on ? this.t('rules.p.nextEnds', 'It ends when {f}.', { f: text }) : this.t('rules.p.nextStarts', 'It starts when {f}.', { f: text }));
    },

    _rpClauses(r, now, err) {
        const t = (k, d, p) => this.t(k, d, p);
        if (!now) return err ? `<section class="rp-panel"><p class="field-hint" role="alert">${this._esc(this._loadWhy(err))}</p></section>` : '';
        const on = Array.isArray(r.live?.signal) ? r.live?.state === 'true' : !!r.live?.signal;
        const title = { when: r.kind === 'schedule' ? t('rules.p.onlyWhen', 'Only when') : t('rules.p.startsWhen', 'What starts it'), release: t('rules.p.endsWhen', 'What ends it'),
                        keep_on_while: t('rules.p.keeps', 'What a stop waits for'), signal: t('rules.p.reads', 'What it reads') };
        // what can happen next is first: a rule in effect waits for its end
        const order = on ? ['release', 'when', 'keep_on_while', 'signal'] : ['when', 'release', 'keep_on_while', 'signal'];
        const row = (p, yes) => {
            if (p.parts) return `<li class="rp-sub"><span class="rp-grow"><span class="field-hint">${p.join === 'and' ? t('rules.p.all', 'all of these') : t('rules.p.any', 'any of these')}</span><ul class="rp-list">${p.parts.map(x => row(x, yes)).join('')}</ul></span></li>`;
            const unit = p.limit ? this._rpUnit(p.refs, now, p.limit === 'left' ? p.right_text : p.left_text) : '', value = p.limit === 'left' ? p.right : p.limit ? p.left : /^state_is\(/.test(p.text) && p.value != null ? !!p.value : p.value;
            const shown = value == null ? t('rules.p.unknown', 'no reading') : typeof value === 'boolean' ? (value ? t('rules.yes', 'yes') : t('rules.no', 'no')) : `${this._ruleNum1(value)}${p.limit && unit ? ' ' + unit : ''}`;
            const holds = !!p.value;
            return `<li${holds ? ' class="rp-true"' : ''}>${yes ? `<i aria-hidden="true" class="bi ${p.value == null ? 'bi-question-circle' : holds ? 'bi-check-circle-fill' : 'bi-circle'}"></i><span class="sr-only">${p.value == null ? '' : holds ? t('rules.p.holds', 'holds now:') : t('rules.p.holdsNot', 'does not hold now:')}</span>` : ''}<span class="rp-grow" title="${this._esc(p.text)}">${this._esc(this._rpClause(p, now))}${p.refs.some(ref => now.values.find(x => x.ref === ref)?.stale) ? ` <span class="field-hint">${t('rules.p.oldValue', '(old reading)')}</span>` : ''}</span><b>${this._esc(shown)}</b></li>`;
        };
        return order.map(k => now.formulas.find(f => f.in === k)).filter(Boolean).map(f => {
            // the signal of steps: the values it is made of, not one line of formula
            const parts = f.in === 'signal' ? `<li><span class="rp-grow" title="${this._esc(f.text)}">${this._esc(this._rpText(f.text, now))}</span><b>${this._esc(f.value == null ? t('rules.p.unknown', 'no reading') : `${this._ruleNum1(f.value)}${r.signal_unit ? ' ' + r.signal_unit : ''}`)}</b></li>` : f.parts.map(p => row(p, true)).join('');
            const how = f.join ? (f.join === 'and' ? t('rules.p.all', 'all of these') : t('rules.p.any', 'any of these')) : '';
            return `<section class="rp-panel" data-formula="${f.in}"><h3>${title[f.in]}${how ? ` <span class="field-hint">${how}</span>` : ''}</h3><ul class="rp-list">${parts}</ul></section>`;
        }).join('');
    },

    // the thresholds of the value it watches: [{at, word}], and the value itself
    _ruleMarks(r, now) {
        const t = (k, d) => this.t(k, d), sig = now?.formulas?.find(f => f.in === 'signal')?.value;
        // beside "What it reads" the same sample, not the one of the last decision (UI-16)
        const value = typeof sig === 'number' ? sig : r.live?.signal;
        if (r.kind === 'steps') return { value, unit: r.signal_unit || '', text: r.signal, name: t('rules.signal', 'Signal'), refs: now?.formulas?.find(f => f.in === 'signal')?.parts.flatMap(p => p.refs) || [],
            marks: [{ at: r.release_below, word: t('rules.p.m.normal', 'back to normal') }, ...(r.steps || []).map(s => ({ at: s.at, word: s.label }))] };
        if (r.kind === 'trim') return { value, unit: r.signal_unit || '', text: r.signal, name: t('rules.signal', 'Signal'), refs: now?.formulas?.find(f => f.in === 'signal')?.parts.flatMap(p => p.refs) || [],
            marks: [{ at: r.below, word: t('rules.p.m.lower', 'lowers') }, { at: r.above, word: t('rules.p.m.raise', 'raises') }] };
        const flat = ps => (ps || []).flatMap(p => (p.parts ? flat(p.parts) : [p]));
        const side = (key, word) => flat(now?.formulas?.find(f => f.in === key)?.parts).filter(p => p.limit && typeof (p.limit === 'left' ? p.left : p.right) === 'number')
            .map(p => ({ text: p.limit === 'left' ? p.right_text : p.left_text, value: p.limit === 'left' ? p.right : p.left, at: p.limit === 'left' ? p.left : p.right, refs: p.refs, word }));
        const starts = side('when', t('rules.p.m.starts', 'starts')), ends = side('release', t('rules.p.m.stops', 'stops'));
        // the value both ends of the rule watch says the most; else the first one
        const main = starts.find(a => ends.some(b => b.text === a.text)) || starts[0];
        return main ? { value: main.value, unit: this._rpUnit(main.refs, now, main.text), text: main.text, name: this._rpText(main.text, now), refs: main.refs,
                        marks: [...starts, ...ends].filter(x => x.text === main.text).map(({ at, word }) => ({ at, word })) } : null;
    },

    _rpGauge(r, now) {
        const g = this._ruleMarks(r, now), marks = (g?.marks || []).filter(m => typeof m.at === 'number').sort((a, b) => a.at - b.at);
        if (!g || typeof g.value !== 'number' || !marks.length) return '';
        const all = [g.value, ...marks.map(m => m.at)], lo = Math.min(...all), hi = Math.max(...all), pad = (hi - lo || Math.abs(hi) || 1) * 0.18;
        const x = v => +((v - lo + pad) / (hi - lo + 2 * pad) * 100).toFixed(2), unit = g.unit ? ' ' + g.unit : '', edge = p => (p < 14 ? ' rp-l' : p > 86 ? ' rp-r' : '');
        const last = [-99, -99], need = window.innerWidth < 600 ? 38 : 22;
        const said = marks.map(m => {
            const p = x(m.at), row = last.findIndex(q => p - q >= need);     // two rows of words, never one on top of another; every one is in the title
            if (row >= 0) last[row] = p;
            return `<span class="rp-mark" style="left:${p}%" title="${this._esc(`${this._ruleNum1(m.at)}${unit} ${m.word}`)}"></span>${row >= 0 ? `<span class="rp-lab${row ? ' rp-low' : ''}${edge(p)}" style="left:${p}%">${this._esc(`${this._ruleNum1(m.at)} ${m.word}`)}</span>` : ''}`;
        }).join('');
        const at = x(g.value);
        return `<div class="rp-gauge" role="img" aria-label="${this._esc(`${g.name}: ${this._ruleNum1(g.value)}${unit}. ${marks.map(m => `${this._ruleNum1(m.at)}${unit} ${m.word}`).join(', ')}`)}">
            <h3>${this._esc(g.name)}</h3><div class="rp-track${said.includes('rp-low') ? ' rp-deep' : ''}"><span class="rp-at" style="left:${at}%"></span><span class="rp-lab rp-up${edge(at)}" style="left:${at}%">${this._esc(this._ruleNum1(g.value) + unit)}</span>${said}</div></div>`;
    },

    // ── History ────────────────────────────────────────────────────────────
    // the values the chart draws: those of the watched value, three at most, one unit
    _ruleChartRefs(now) {
        const r = this._ruleOf(this._rp?.id), g = r && this._ruleMarks(r, now), refs = g?.refs?.length ? g.refs : (now?.values || []).map(v => v.ref);
        const vals = refs.map(ref => (now?.values || []).find(v => v.ref === ref)).filter(v => v && typeof v.value === 'number');
        return vals.filter(v => (v.unit || '') === (vals[0]?.unit || '')).slice(0, 3);
    },

    _rpHistory(r, rp) {
        const t = (k, d, p) => this.t(k, d, p), h = this._ruleHours || 24, hist = rp.hist;
        const range = `<div class="st-seg" role="group" aria-label="${t('rules.p.range', 'Time shown')}">${[[6, t('rules.p.h6', '6 h')], [24, t('rules.p.h24', '24 h')], [168, t('rules.p.d7', '7 days')]].map(([n, w]) => `<button type="button" aria-pressed="${h === n}" ${this._act('ruleHours', [n])}>${w}</button>`).join('')}</div>`;
        const head = `<div class="rp-bar"><h3 class="rp-grow">${t('rules.p.histTitle', 'What it read and what it asked for')}</h3>${range}</div>`;
        if (!hist || hist.hours !== h) return `<section class="rp-panel">${head}<p class="field-hint" role="status">${t('common.loading', 'Loading…')}</p></section>`;
        const many = hist.units.length > 1, rows = hist.units.flatMap(u => u.events.map(e => ({ ...e, device: u.device, was: this._ruleThen(r, e) }))).sort((a, b) => b.ts - a.ts);
        const was = ['signal', 'actual'].filter(k => rows.some(e => typeof e[k] === 'number'));
        const val = (k, e) => (typeof e[k] !== 'number' ? '—' : k === 'actual' ? this._ruleHas(e.was, e[k]) : `${this._ruleNum1(e[k])}${e.was.signal_unit ? ' ' + e.was.signal_unit : ''}`);
        const ask = e => (e.want_value == null ? t('rules.nothing', 'nothing') : this._ruleVal(e.was, e.want_value)), bare = rows.some(e => !e.command && e.want_value != null);
        const note = hist.held ? `${t('rules.p.histHeld', 'The kept history could not be read; these are the decisions this gateway remembers since its last start.')} ${this._loadWhy(hist.err)}`
            : hist.err ? this._loadWhy(hist.err) : t('rules.p.histKept', 'Kept in InfluxDB: they stay after a restart.');
        return `<section class="rp-panel">${head}<div id="rpChart" class="rp-chart" data-chart></div></section>
            <section class="rp-panel"><h3>${t('rules.decisions', 'Decisions')}</h3><p class="field-hint">${this._esc(note)}${hist.units.some(u => u.more) ? ' ' + t('rules.p.histMore', 'Only the newest are listed.') : ''}${bare ? ' ' + t('rules.p.histNoUnit', 'A value without a unit comes from an earlier version, which did not note what the rule drove then.') : ''}</p>
            ${rows.length ? `<div class="table-wrap"><table class="table rp-dec"><thead><tr><th>${t('rules.h.when', 'When')}</th>${many ? `<th>${t('rules.unit', 'Unit')}</th>` : ''}${was.includes('signal') ? `<th>${t('rules.p.read', 'It read')}</th>` : ''}<th>${t('rules.want', 'Asks for')}</th>${was.includes('actual') ? `<th>${t('rules.p.had', 'Device had')}</th>` : ''}<th class="rp-why">${t('rules.h.why', 'Why')}</th><th>${t('rules.h.result', 'Result')}</th></tr></thead><tbody>
            ${rows.map(e => `<tr data-key="${this._esc(`${e.ts}:${e.device}:${e.result || ''}`)}"><td class="rp-nowrap">${this._esc(this._ruleClock(e.ts))}</td>${many ? `<td>${this._esc(this._devName(e.device))}</td>` : ''}${was.includes('signal') ? `<td class="rp-nowrap">${this._esc(val('signal', e))}</td>` : ''}<td class="rp-nowrap">${this._esc(ask(e))}${e.command && e.command !== r.target?.command ? ` <span class="field-hint">${this._esc(this._labelWord(e.command))}</span>` : ''}</td>${was.includes('actual') ? `<td class="rp-nowrap">${this._esc(val('actual', e))}</td>` : ''}<td>${this._esc(this._ruleWhy(e.reason, e.was))}</td><td>${this._esc(e.result ? this._ruleResult(e.result) : this._ruleAct(e.action))}${e.result_reason ? ` <span class="field-hint">${this._esc(e.result_reason)}</span>` : ''}</td></tr>`).join('')}</tbody></table></div>`
            : `<p>${t('rules.p.histNone', 'No decision in this time.')}</p>`}</section>`;
    },

    // One plot when what is asked has the unit of what is read, else two under
    // one time axis: never two scales on one plot.
    _rpChart(r, rp) {
        const box = document.getElementById('rpChart'), hist = rp.hist;
        if (!box || !hist || hist.hours !== (this._ruleHours || 24)) return;
        const W = Math.max(220, box.clientWidth || 700), sig = `${hist.at}:${W}:${document.documentElement.dataset.theme || ''}:${this._lang || ''}`;
        if (box._sig === sig && box.children.length) return;
        box._sig = sig;
        const t = (k, d, p) => this.t(k, d, p), end = hist.at, start = end - hist.hours * 3600e3;
        const asked = hist.units.slice(0, 1).flatMap(u => {
            // no value: it asked for nothing, and the line stops there; what came before the oldest listed is not known
            // and what it asked of another command, in another unit, or of one that was not recorded, is not on this line
            const of = e => (e.command !== r.target?.command || (e.unit || '') !== (r.asks?.unit || '') ? null : e.want_value ?? null);
            const ev = [...u.events].reverse().map(e => [e.ts * 1000, of(e)]), pts = u.before && !u.more ? [[start, of(u.before)], ...ev] : ev;
            return pts.some(q => q[1] != null) ? [{ name: t('rules.p.askedLine', 'Asked for') + (hist.units.length > 1 ? `, ${this._devName(u.device)}` : ''), unit: r.asks?.unit || '', points: [...pts, [end, pts[pts.length - 1][1]]], step: true, color: 'var(--rp-asked)', yes: (r.asks?.allowed || []).length === 2 }] : [];
        });
        const read = hist.series.map((s, i) => ({ name: this._rpText(s.ref, rp.now), unit: s.unit || '', points: s.points, color: `var(--rp-s${i + 1})` }));
        if (!read.length && !asked.length) { box.innerHTML = `<p class="field-hint">${this._esc(t('rules.p.noCurve', 'No values recorded in this time.'))}</p>`; return; }
        const g = this._ruleMarks(r, rp.now), marks = read.length && g && this._rpKeeps(g.refs, g.text) && !/\babs\b/.test(g.text) ? (g?.marks || []).filter(m => typeof m.at === 'number') : [];
        const one = read.length && asked.length && read[0].unit === asked[0].unit, plots = one ? [{ lines: [...asked, ...read], marks }] : [...(read.length ? [{ lines: read, marks }] : []), ...(asked.length ? [{ lines: asked, marks: [] }] : [])];
        const L = 52, R = 10, x = ms => L + (ms - start) / (end - start) * (W - L - R), clock = ms => new Date(ms).toLocaleTimeString(this._loc(), { hour: '2-digit', minute: '2-digit' });
        const day = ms => new Date(ms).toLocaleDateString(this._loc(), { weekday: 'short', day: 'numeric' });
        const drawn = plots.map((p, k) => {
            const low = k > 0 || (!one && !read.length), H = low ? 110 : (W < 500 ? 220 : 270), T = 10, B = 24;
            const v = [...p.lines.flatMap(l => l.points.map(q => q[1]).filter(n => n != null)), ...p.marks.map(m => m.at)], raw = [Math.min(...v), Math.max(...v)], pad = (raw[1] - raw[0] || Math.abs(raw[1]) || 1) * 0.08;
            const lo = raw[0] - pad, hi = raw[1] + pad, y = n => T + (hi - n) / (hi - lo) * (H - T - B), ticks = p.lines[0].yes ? [0, 1] : this._energyScale(lo, hi).ticks.filter(n => n >= lo && n <= hi);
            const unit = p.lines[0].unit, say = n => (p.lines[0].yes ? this._ruleVal(r, n) : this._ruleNum1(n));
            const steps = l => { let pen = false; return l.points.map(([ms, n]) => { const X = x(Math.max(ms, start)).toFixed(1); if (n == null) { const end1 = pen ? `H${X}` : ''; pen = false; return end1; } const s = pen ? `H${X}V${y(n).toFixed(1)}` : `M${X} ${y(n).toFixed(1)}`; pen = true; return s; }).join(''); };
            const path = l => (l.step ? steps(l) : l.points.map((q, i) => (i ? `L${x(q[0]).toFixed(1)} ${y(q[1]).toFixed(1)}` : `M${x(Math.max(q[0], start)).toFixed(1)} ${y(q[1]).toFixed(1)}`)).join(''));
            // whole hours, whole days
            const every = (hist.hours > 24 ? 24 : hist.hours > 6 ? 3 : 1) * (W < 500 && hist.hours <= 24 ? 2 : 1), first = new Date(start);
            first.setMinutes(0, 0, 0); first.setHours(hist.hours > 24 ? 24 : Math.ceil((first.getHours() + 1) / every) * every);
            const marksAt = []; for (const d = new Date(first); d.getTime() < end; d.setHours(d.getHours() + every)) marksAt.push(d.getTime());
            // a limit's word is over its line, or under it when another line passes there
            const ys = p.marks.map(m => y(m.at)), words = [];
            for (const m of p.marks) {
                const own = y(m.at), at = [own - 4, own + 12].find(b => !ys.some(o => o !== own && o > b - 12 && o < b + 3) && !words.some(([, o]) => Math.abs(o - b) < 13));
                if (at != null && !words.some(([o]) => o.at === m.at)) words.push([m, at]);
            }
            return { p, y, H, T, B, html: `<figure><figcaption class="graph-legend">${p.lines.map(l => `<span class="legend-item"><span class="legend-color" style="background:${l.color}"></span>${this._esc(l.name)}${unit ? ` (${this._esc(unit)})` : ''}</span>`).join('')}</figcaption>
                <svg width="${W}" height="${H}" role="img" aria-label="${this._esc(t('rules.p.chartAlt', '{list}, over the last {h} hours. The decisions are in the table below.', { list: p.lines.map(l => l.name).join(', '), h: hist.hours }))}">
                ${ticks.map(n => `<line x1="${L}" x2="${W - R}" y1="${y(n)}" y2="${y(n)}" class="rp-gridline"/><text x="${L - 6}" y="${y(n) + 4}" text-anchor="end">${this._esc(say(n))}</text>`).join('')}
                ${marksAt.filter(ms => x(ms) < W - 20).map(ms => `<text x="${x(ms)}" y="${H - 6}" text-anchor="middle">${this._esc(hist.hours > 24 ? day(ms) : clock(ms))}</text>`).join('')}
                ${p.lines.map(l => `<path d="${path(l)}" fill="none" stroke="${l.color}" stroke-width="2" stroke-linejoin="round"/>`).join('')}
                ${p.marks.filter((m, i) => p.marks.findIndex(o => o.at === m.at) === i).map(m => `<line x1="${L}" x2="${W - R}" y1="${y(m.at)}" y2="${y(m.at)}" class="rp-limit"/>`).join('')}
                ${words.map(([m, at]) => `<text x="${W - R - 2}" y="${at}" text-anchor="end">${this._esc(`${this._ruleNum1(m.at)} ${m.word}`)}</text>`).join('')}
                <line class="rp-cross" y1="${T}" y2="${H - B}" visibility="hidden"/></svg></figure>` };
        });
        box.innerHTML = drawn.map(d => d.html).join('') + '<div class="rp-tip" hidden></div>';
        const tip = box.querySelector('.rp-tip'), cross = [...box.querySelectorAll('.rp-cross')], lines = plots.flatMap(p => p.lines);
        const near = (l, ms) => { let a = 0, b = l.points.length - 1; while (a < b) { const m = (a + b + 1) >> 1; if (l.points[m][0] <= ms) a = m; else b = m - 1; } return l.points[a][0] <= ms ? l.points[a][1] : null; };
        box.onpointermove = e => {
            const px = Math.max(L, Math.min(W - R, e.clientX - box.getBoundingClientRect().left)), ms = start + (px - L) / (W - L - R) * (end - start);
            cross.forEach(c => { c.setAttribute('x1', px); c.setAttribute('x2', px); c.setAttribute('visibility', 'visible'); });
            tip.hidden = false;
            tip.innerHTML = `<b>${this._esc(this._ruleClock(ms / 1000))}</b>${lines.map(l => { const n = near(l, ms); return `<div><span class="legend-color" style="background:${l.color}"></span>${this._esc(l.name)}: ${this._esc(n == null ? '—' : l.step ? this._ruleVal(r, n) : `${this._ruleNum1(n)}${l.unit ? ' ' + l.unit : ''}`)}</div>`; }).join('')}`;
            tip.style.left = `${px + 14 + tip.offsetWidth > W ? Math.max(0, px - 14 - tip.offsetWidth) : px + 14}px`;
        };
        box.onpointerleave = () => { tip.hidden = true; cross.forEach(c => c.setAttribute('visibility', 'hidden')); };
        if (!this._rpSized) { this._rpSized = true; window.addEventListener('resize', () => { if (this._ruleOpen?.tab === 'history' && this._rp) { const o = this._ruleOf(this._rp.id); if (o) this._rpChart(o, this._rp); } }); }
    },

    // ── Logic ──────────────────────────────────────────────────────────────
    _rpProtections(r) {
        const t = (k, d, p) => this.t(k, d, p), tm = r.timing || {}, s = n => this._ruleSecs(n), out = [];
        const put = (v, key, en, x) => { if (v) out.push(t('rules.pr.' + key, en, x || { v: s(v) })); };
        put(tm.for_s, 'for', 'it must hold for {v} before it takes effect');
        put(tm.off_for_s, 'offFor', 'its end must hold for {v}');
        put(tm.debounce > 1 && tm.debounce, 'debounce', 'a change needs {n} readings in a row', { n: tm.debounce });
        put(tm.min_on_s, 'minOn', 'at least {v} on');
        put(tm.min_off_s, 'minOff', 'at least {v} of rest');
        put(tm.max_on_s, 'maxOn', 'at most {v} on');
        put(tm.max_starts_per_h, 'starts', 'at most {n} starts an hour', { n: tm.max_starts_per_h });
        put(tm.min_interval_s, 'interval', 'at least {v} between two commands');
        put(tm.step_down_hold_s, 'hold', 'a step down waits {v}');
        put(r.step_down_margin, 'margin', 'a step lets go {n} under its threshold', { n: r.step_down_margin });
        put(tm.boot_wait_s, 'boot', 'after a restart it waits up to {v} to read the device');
        put(r.resume_on_boot, 'resume', 'after a restart it goes on from what the device holds', {});
        put(tm.urgent_retries, 'retries', 'an urgent value is sent again up to {n} times', { n: tm.urgent_retries });
        put(tm.reassert_s, 'reassert', 'if the device still says another value after {v}, it sends its own again');
        return out;
    },

    _rpLogic(r, rp) {
        const t = (k, d, p) => this.t(k, d, p), now = rp.now, rows = [];
        const dl = (word, text, code) => rows.push(`<dt>${this._esc(word)}</dt><dd>${this._esc(text)}${code ? `<br><code>${this._esc(code)}</code>` : ''}</dd>`);
        const f = (word, expr, more = '') => { const said = this._rpText(expr, now); dl(word, said + more, said !== expr ? expr : ''); };
        if (r.kind === 'condition') {
            f(t('rules.p.l.starts', 'Starts when'), r.when);
            dl(t('rules.p.l.asks', 'Then it asks for'), r.then ? this._ruleAsks(r, r.then.params) : t('rules.nothing', 'nothing'));
            if (r.release) f(t('rules.p.l.ends', 'Ends when'), r.release);
            dl(r.release ? t('rules.p.l.asks', 'Then it asks for') : t('rules.p.l.else', 'Otherwise it asks for'), r.else ? this._ruleAsks(r, r.else.params) : t('rules.nothing', 'nothing'));
        } else if (r.kind === 'schedule') {
            for (const e of r.schedule || []) dl(`${this._daysText(e.days)} ${e.at}`, `${e.params ? this._ruleAsks(r, e.params) : this._ruleVal(r, e.value)}${e.label ? ` (${e.label})` : ''}`);
            if (r.when) { f(t('rules.p.onlyWhen', 'Only when'), r.when); if (r.off != null) dl(t('rules.p.l.else', 'Otherwise it asks for'), this._ruleVal(r, r.off)); }
        } else {
            f(t('rules.p.l.reads', 'Reads'), r.signal);
            if (r.kind === 'steps') {
                const u = r.signal_unit ? ' ' + r.signal_unit : '';
                for (const s of r.steps || []) dl(t('rules.p.l.from', 'From {at}', { at: this._ruleNum1(s.at) + u }), `${this._ruleVal(r, s.value)} (${s.label}${s.fast ? `, ${t('rules.fast', 'fast')}` : ''})`);
                dl(t('rules.p.l.under', 'Back under {at}', { at: this._ruleNum1(r.release_below) + u }), this._ruleAsks(r, r.normal));
            } else dl(t('rules.p.l.adjusts', 'Adjusts'), this._trimLine(r));
        }
        if (r.keep_on_while) f(t('rules.p.l.keep', 'A stop waits while'), r.keep_on_while, `, ${t('rules.p.l.keepMax', 'at most {v}', { v: this._ruleSecs(r.timing?.keep_on_max_s ?? 1200) })}`);
        const pr = this._rpProtections(r);
        dl(t('rules.p.l.protections', 'Protections'), pr.length ? pr.join('; ') : t('rules.p.l.noProtections', 'none set'));
        dl(t('rules.p.l.stale', 'Without fresh readings'), `${this._ruleBlind(r)}${r.stale_after_s ? `, ${t('rules.p.l.staleAfter', 'after {s} s', { s: r.stale_after_s })}` : ''}`);
        dl(t('rules.p.l.priority', 'Priority'), `${t('rules.layer_' + (r.layer || 'schedule'), r.layer || 'schedule')}${(r.prio ?? r.priority) != null ? `, ${r.prio ?? r.priority}` : ''}`);
        if ((r.mode === 'armed') && r.enabled !== false) dl(t('rules.p.l.leaving', 'When it is disarmed'), this._ruleLeaveText(r));
        return `<section class="rp-panel"><div class="rp-bar"><h3 class="rp-grow">${t('rules.p.logicTitle', 'What the rule does')}</h3>
            <button type="button" class="btn btn-ghost btn-sm" aria-expanded="${!!rp.yamlOn}" aria-controls="rpYaml" ${this._act('ruleYaml', [])}>${rp.yamlOn ? t('rules.p.hideYaml', 'Hide YAML') : t('rules.p.showYaml', 'Show YAML')}</button></div>
            <dl class="rp-logic">${rows.join('')}</dl><pre id="rpYaml" class="rp-yaml" tabindex="0"${rp.yamlOn ? '' : ' hidden'}>${this._esc(rp.yaml || '')}</pre></section>`;
    },

    async ruleYaml() {
        const rp = this._rp, r = rp && this._ruleOf(rp.id);
        if (!r) return;
        if (!rp.yamlOn) {
            try { 
                // the export: a reader may see it too
                const a = await fetch(`/api/rules/export?ids=${encodeURIComponent(r.id)}`);
                if (!a.ok) throw new Error(`HTTP ${a.status}`);
                rp.yaml = await a.text();
            }
            catch (e) { this._opError(this.t('rules.p.yamlFailed', 'The rule could not be shown as YAML'), e); return; }
        }
        rp.yamlOn = !rp.yamlOn;
        this._drawRulePage();
    },

    // ── Versions ───────────────────────────────────────────────────────────
    _rpVersions(r, rp) {
        const t = (k, d, p) => this.t(k, d, p), list = rp.vers?.versions;
        if (!list) return `<section class="rp-panel">${rp.versErr ? `<p role="alert">${this._esc(this._loadWhy(rp.versErr))}</p>` : `<p class="field-hint" role="status">${t('common.loading', 'Loading…')}</p>`}</section>`;
        const via = v => ({ api: t('rules.v.api', 'from the page or the API'), file: t('rules.v.file', 'from the file: an import, a restore or an edit by hand'), first: t('rules.v.first', 'the first one known here'), import: t('rules.v.import', 'from an import') }[v.via] || v.via);
        const mode = x => (x.enabled === false ? t('rules.off', 'Switched off') : x.mode === 'armed' ? t('rules.armed', 'Armed') : t('rules.shadow', 'Shadow'));
        const same = (a, b) => this._ruleChanges({ ...a, asks: r.asks }, { ...b, asks: r.asks }).length === 0;
        const rows = list.map((v, i) => {
            const prev = list[i + 1], what = prev ? this._ruleChanges({ ...prev.rule, asks: r.asks }, { ...v.rule, asks: r.asks }) : [];
            if (prev && mode(prev.rule) !== mode(v.rule)) what.unshift(`${t('rules.h.mode', 'Mode')}: ${mode(prev.rule)} → ${mode(v.rule)}`);
            if (v.again) what.unshift(t('rules.v.again', 'Made again, after a rule with this id was deleted.'));
            const said = !prev ? [t('rules.v.start', 'The oldest version kept here.')] : what.length ? what : [t('rules.changedOther', 'The change is in the way the rule is written.')];
            return `<li data-key="v:${v.ts}"><span class="rp-t">${this._esc(this._ruleClock(v.ts))}</span><span class="rp-grow">${said.map(x => `<span class="rp-chg">${this._esc(x)}</span>`).join('')}<span class="field-hint">${this._esc(v.by ? `${v.by}, ${via(v)}` : via(v))}</span></span>${i === 0 ? `<span class="field-hint">${t('rules.v.now', 'in use')}</span>` : same(v.rule, list[0].rule) ? `<span class="field-hint">${t('rules.v.same', 'as now')}</span>` : `<button data-admin type="button" class="btn btn-secondary btn-sm" ${this._act('revertRule', [v.ts])}>${t('rules.v.back', 'Go back to this')}</button>`}</li>`;
        }).join('');
        return `<section class="rp-panel"><h3>${t('rules.p.versions', 'Versions')}</h3><ul class="rp-list rp-vers">${rows || `<li>${t('rules.v.none', 'No version kept yet.')}</li>`}</ul>
            <p class="field-hint">${t('rules.v.how', 'Going back shows the differences first and asks, as any save does. It does not arm, disarm, or switch the rule on or off.')}</p></section>`;
    },

    // an ordinary save of what it was: judged by the gateway, compared, confirmed
    async revertRule(ts) {
        const rp = this._rp, r = rp && this._ruleOf(rp.id), v = (rp?.vers?.versions || []).find(x => x.ts === ts);
        if (!r || !v) return;
        const t = (k, d, p) => this.t(k, d, p), cur = r.raw || {}, body = { ...v.rule, id: r.id }, url = `/api/rules/${encodeURIComponent(r.id)}`;
        // not said: the gateway keeps what the rule HAS, which for one that could not be loaded is not what its text says
        delete body.mode; delete body.enabled;
        try {
            const dry = await this._ruleOp(`${url}?dry_run=true`, body, 'PUT'), next = { ...body, asks: dry.asks || {} };
            const changes = this._ruleChanges({ ...cur, asks: r.asks }, next);
            if (!await this.confirmAction({ title: t('rules.v.title', 'Go back to the version of {at}', { at: this._ruleClock(v.ts) }),
                message: this._ruleDrives(r) ? [this._ruleArmedSays(next, dry, body), this._ruleLost(cur, body)].filter(Boolean).join('\n\n') : t('rules.v.quiet', 'The rule writes nothing now; its definition is replaced.'),
                details: changes.length ? changes : [t('rules.changedOther', 'The change is in the way the rule is written.')], confirmLabel: t('rules.v.go', 'Go back'), careful: true })) return;
            const d = await this._ruleArmOp(url, body, 'PUT', r.etag ? { 'If-Match': r.etag } : {});
            if (!d) return;
            this._toastReleasing(r, d.releasing, d.release_warning, false, d.release_why);
            this.showToast('success', t('rules.v.done', 'The earlier version is in use'), r.label || r.id);
            if (d.warnings?.length) this.showToast('warning', t('rules.savedWarnTitle', 'Saved — please check'), d.warnings.join('\n'));
            const ins = d.rule?.inputs || [];
            if (ins.length) this.showToast('warning', t('rules.savedInputsTitle', 'Saved — it reads names this gateway does not have'), ins.map(p => this._ruleInputText(p)).join('\n'), 10000);
        } catch (e) {
            this._opError(t('rules.v.failed', 'The version was not brought back'), e.status === 412 ? new Error(t('conflict.rule', 'This rule was changed elsewhere since you opened it.')) : e);
        }
        this._loadRules();
    },
});
