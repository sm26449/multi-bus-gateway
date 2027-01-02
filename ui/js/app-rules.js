/* Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
 * Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>
 * SPDX-License-Identifier: AGPL-3.0-or-later
 */
/* Rules — the declarative controller's list and editor (docs/rules-design.md §6).
 *
 * The list: a row per rule, grouped by what they drive — what it asks for, what
 * the device has, why (ADR-0088). A rule's own page is in app-rule-page.js. The
 * editor builds a rule from its parts with a live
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

    // The engine writes its reasons in English (the log, MQTT and the API carry
    // them as they are); the page says the known ones in its own language and
    // leaves the rest as written. Longest first: one is a part of another.
    _RULE_WHYS: [
        [/read-back already matches, nothing to send/g, 'matches', 'the device already holds it, nothing to send'],
        [/read-back missing or old — asking for a sweep/g, 'askRead', 'no fresh reading from the device: reading it again'],
        [/read-back missing or old/g, 'noRead', 'no fresh reading from the device'],
        [/after a restart: asking for the read-back/g, 'boot', 'after a restart: reading the device first'],
        [/after a restart: waiting up to (\S+) s for the read-back/g, 'bootWait', 'after a restart: waiting up to {1} s to read the device'],
        [/resting after the maximum run time — (\d+) s to go/g, 'restMax', 'resting after the longest run allowed: {1} s more'],
        [/on for (\d+) s — resting (\d+) s/g, 'restStart', 'it ran for {1} s, the longest allowed: resting {2} s'],
        [/writes are disabled \(security\.allow_writes\)/g, 'noWrites', 'writing to devices is switched off'],
        [/the last command to this device is still running/g, 'busy', 'the last command to this device is still under way'],
        [/implausible jump (\S+) against (\S+) \(max step (\S+)\) — waiting for the next sample/g, 'jump', 'a jump of {1} from {2} is not believed (at most {3}): waiting for the next reading'],
        [/waiting for the read-back to start from/g, 'firstRead', 'waiting to read what the device holds'],
        [/read-back (\S+?), not in force ≠ want (\S+) for (\d+) s/g, 'notInForceFor', 'the device holds {1} but not in force, asked {2}, for {3} s'],
        [/read-back (\S+?) ≠ want (\S+) for (\d+) s/g, 'driftFor', 'the device says {1}, asked {2}, for {3} s'],
        [/read-back (\S+?), not in force ≠ want (\S+), watching/g, 'notInForce', 'the device holds {1} but not in force, asked {2}: checking again'],
        [/read-back (\S+?) ≠ want (\S+), watching/g, 'drift', 'the device says {1}, asked {2}: checking again'],
        [/read-back matches/g, 'ok', 'the device holds what was asked'],
        [/drift seen, rate limit/g, 'driftRate', 'the device holds another value; too soon to send again'],
        [/drift seen/g, 'driftSeen', 'the device holds another value'],
        [/nothing to ask/g, 'nothing', 'it asks for nothing now'],
        [/step-down hold (\d+)\/(\d+) s towards ([^—]+?)(?= —|$)/g, 'stepDown', 'waiting to step down to {3}: {1} of {2} s', 3],
        [/debounce (\d+)\/(\d+) towards ([^—]+?)(?= —|$)/g, 'debounce', 'confirming the change to {3}: {1} of {2} readings', 3],
        [/for (\d+)\/(\d+) s towards ([^—]+?)(?= —|$)/g, 'forS', 'waiting before the change to {3}: {1} of {2} s', 3],
        [/minimum run time — (\d+) s to go before stopping/g, 'minOn', 'minimum run time: {1} s more before it may stop'],
        [/minimum stop time — (\d+) s to go before starting/g, 'minOff', 'minimum rest: {1} s more before it may start'],
        [/(\d+) starts in the last hour \(max (\d+)\) — (\d+) s to go/g, 'starts', '{1} starts in the last hour, at most {2}: {3} s more'],
        [/(\d+) s to go before the next write \(min_interval_s\)/g, 'nextWrite', '{1} s more before the next command'],
        [/kept on: keep_on_while holds — (\d+) s to go at most before stopping/g, 'kept', 'kept running until what is under way ends, {1} s at most'],
        [/rate limit — (-?\d+) s to go/g, 'rate', 'too soon for another command: {1} s more'],
        [/urgent: sending again in (\d+) s/g, 'urgent', 'urgent: sending again in {1} s'],
        [/off \(when is false\)/g, 'offWhen', 'off: its condition is not met'],
        [/resting — (\d+) s to go/g, 'rest', 'resting: {1} s more'],
        [/paused by an override for (\d+) s/g, 'paused', 'paused by a command from outside the rule: {1} s more'],
        [/forced for (\d+) s more/g, 'forced', 'forced from outside the rule: {1} s more'],
        [/yields to (\S+) on \S+: /g, 'yields', 'the rule {1} decides here: '],
        [/it asks the same \S+ (\S+)/g, 'same', 'it asks for the same value, {1}'],
        [/priority (\d+) \(forced\) over (\d+)/g, 'prioForced', 'it is forced (priority {1} over {2})'],
        [/priority (\d+) over (\d+)/g, 'prio', 'priority {1} over {2}'],
        [/(\S+) (-?[\d.]+) is lower/g, 'lower', 'it asks for less, {2}'],
        [/(\S+) (-?[\d.]+) is higher/g, 'higher', 'it asks for more, {2}'],
        [/signal stale — holding the last want/g, 'staleHold', 'no fresh input: it keeps its last value'],
        [/signal stale — asking for safe/g, 'staleSafe', 'no fresh input: it asks for the safe values'],
        [/signal stale — asking for \S+ (\S+)/g, 'staleValue', 'no fresh input: it asks for {1}'],
        [/signal stale for (\d+) s/g, 'staleFor', 'no fresh input for {1} s'],
        [/sample outside the valid range/g, 'range', 'a reading out of its valid range was left out'],
        [/the stop that waited is taken back/g, 'stopBack', 'the stop that waited is no longer needed'],
        [/([\w ]+): next adjustment in (\d+) s/g, 'trimNext', '{1}: next adjustment in {2} s', 1],
        [/([^:—\s][^:—]*): want /g, 'want', '{1}: asks for ', 1],
        [/^would \w+ — /g, 'would', 'if it were armed: '],
    ],

    _ruleWhy(reason, r) {
        // all that was asked for, as the engine lists it ("want revert_s 0, value 80"), in the rule's own words
        let s = String(reason || '').replace(/: want ([a-z_]\w* -?\d+(?:\.\d+)?(?:, [a-z_]\w* -?\d+(?:\.\d+)?)*)(?![\w.])/gi, (_m, list) =>
            ': want ' + this._ruleAsks(r, Object.fromEntries(list.split(', ').map(x => x.split(' ')).map(([k, v]) => [k, Number(v)]))));
        for (const [re, key, en, state] of this._RULE_WHYS) {
            s = s.replace(re, (...m) => {
                const v = {};
                for (let i = 1; i < m.length && (typeof m[i] === 'string' || m[i] === undefined); i++) v[i] = i === state ? this._ruleState(m[i].trim()) : m[i];
                return this.t('rules.why.' + key, en, v);
            });
        }
        const p = r?.asks?.param;
        return p ? s.replace(new RegExp(`\\b${p} (-?\\d+(?:\\.\\d+)?)`, 'g'), (_m, v) => this._ruleVal(r, Number(v))) : s;
    },

    // the engine's own state words in the page's language; a step's label is
    // the person's and stays
    _ruleState(st) {
        const words = { true: 'in effect', false: 'at rest', normal: 'normal', stale: 'stale', off: 'off', holding: 'holding', raising: 'raising',
                        lowering: 'lowering', 'at max': 'at maximum', 'at min': 'at minimum', resting: 'resting', forced: 'forced', unbound: 'no target' };
        if (st === 'off (when is false)') return this.t('rules.why.offWhen', 'off: its condition is not met');
        return Object.hasOwn(words, st) ? this.t('rules.st.' + st.replace(' ', '_'), words[st]) : (st || '');
    },

    // a value the rule asks for, as its command names it: 44 °C, 100 %, Off
    _ruleVal(r, v) {
        const a = r?.asks || {};
        if (typeof v !== 'number') return String(v ?? '—');
        if ((a.allowed || []).length === 2 && a.allowed.includes(0) && a.allowed.includes(1) && (v === 0 || v === 1))
            return v ? this.t('common.on', 'on') : this.t('common.off', 'off');
        return `${v}${a.unit ? ' ' + a.unit : ''}`;
    },

    // a decision in the words of what the rule drove then. What it drives today may be another command with
    // another unit (F09); one recorded before the command was kept with it has no unit, not today's
    _ruleThen(r, e) {
        const a = r.asks || {}, same = e.command === r.target?.command && (e.unit || '') === (a.unit || '') && (!e.param || e.param === a.param);
        return { ...r, signal_unit: e.command ? e.signal_unit || '' : '', asks: same ? a : { param: e.param || a.param, unit: e.command ? e.unit || '' : '' } };
    },

    // what the device holds: outside what the command may send it is the device's own number, without the command's unit
    _ruleHas(r, v) {
        const a = r?.asks || {};
        return typeof v === 'number' && ((a.max != null && v > a.max) || (a.min != null && v < a.min))
            ? this.t('rules.outside', '{v} (outside what the command sends)', { v: this._ruleNum1(v) }) : this._ruleVal(r, v);
    },

    // what it does without fresh readings, as it is set
    _ruleBlind(r) {
        return r.on_stale === 'safe' ? this.t('rules.p.l.staleSafe', 'it asks for the safe values')
            : r.on_stale == null || r.on_stale === 'hold' ? this.t('rules.p.l.staleHold', 'it keeps its last value')
                : this.t('rules.p.l.staleValue', 'it asks for {v}', { v: typeof r.on_stale === 'object' ? this._fmtWant(r.on_stale, true) : this._ruleVal(r, Number(r.on_stale)) });
    },

    // everything it sends: the value first, the command's other parameters after
    // (`all`: a timer that is off is said too, where the sentence is about what then happens)
    _ruleAsks(r, w, all) {
        const p = r?.asks?.param;
        if (!w || !p || !(p in w)) return this._fmtWant(w, all);
        const { [p]: v, ...rest } = w, set = Object.entries(rest).some(([k, x]) => all || !['revert_s', 'ramp_s'].includes(k) || Number(x) !== 0);
        return this._ruleVal(r, v) + (set ? ` (${this._fmtWant(rest, all)})` : '');
    },

    // a decision's time: with its day when that is not today
    _ruleAt(ts) {
        const d = new Date(ts * 1000), time = d.toLocaleTimeString(this._loc());
        return d.toDateString() === new Date().toDateString() ? time
            : `${d.toLocaleDateString(this._loc(), { day: 'numeric', month: 'short' })}, ${time}`;
    },

    // ── the page: the list of rules, the sequences, or one rule (ADR-0088) ──
    async renderRulesPage({ list = false } = {}) {
        const el = document.getElementById('rulesContent');
        if (!el) return;
        this._stopRulesPolls();
        if (list) { this._ruleOpen = null; this._autoTab = 'rules'; }
        for (const [id, fn] of [['rulesAddBtn', () => this.openRuleModal('')], ['rulesImportBtn', () => this.openRulesImport()],
                                ['seqAddBtn', () => this.openSequenceModal('')]]) {
            const b = document.getElementById(id);
            if (b && !b._wired) { b._wired = true; b.addEventListener('click', fn); }
        }
        const q = document.getElementById('rulesSearch');
        if (q && !q._wired) { q._wired = true; q.addEventListener('input', () => { this._rulesQ = q.value; this._drawRules(); }); }
        this._automationsShow();
        // the names of the devices, and which of them only sleep
        const names = this._fetchDevices ? this._fetchDevices(true).then(() => this._rules && this._drawRules()).catch(() => {}) : null;
        await this._loadRules();
        if (this._loadSequences) await this._loadSequences();
        await names;
        if (this.currentPage !== 'rules') return;
        this._stopRulesPolls();
        this._rulesTimer = setInterval(() => { this._loadRules(true); if (this._loadSequences) this._loadSequences(true); }, 5000);
    },

    // which of the three is on screen, and the counts on the tabs
    _automationsShow() {
        const one = !!this._ruleOpen, tab = this._autoTab || 'rules';
        const show = (id, on) => { const el = document.getElementById(id); if (el) el.hidden = !on; };
        show('automationsHead', !one);
        show('rulesListView', !one && tab === 'rules');
        show('sequencesView', !one && tab === 'sequences');
        show('rulePageView', one);
        show('rulesAddBtn', tab === 'rules'); show('seqAddBtn', tab === 'sequences'); show('rulesMoreWrap', tab === 'rules');
        const tabs = document.getElementById('automationTabs');
        this._tabKeys(tabs); this._tabKeys(document.getElementById('rulePage'));
        if (tabs) {
            const n = list => Array.isArray(list) ? ` <span class="st-seg-n">${list.length}</span>` : '';
            this._morph(tabs, [['rules', this.t('nav.rules', 'Rules'), this._rules, 'rulesListView'], ['sequences', this.t('seq.title', 'Sequences'), this._sequences, 'sequencesView']]
                .map(([k, word, list, view]) => `<button type="button" role="tab" class="st-tab" id="autoTab-${k}" aria-controls="${view}" aria-selected="${tab === k}" tabindex="${tab === k ? 0 : -1}" ${this._act('showAutomations', [k])}>${word}${n(list)}</button>`).join(''));
        }
        if (!one) { const p = document.getElementById('rulePage'); if (p && p.children.length) this._morph(p, ''); }
    },

    showAutomations(tab) {
        this._autoCame = !!this._ruleOpen || this.currentPage !== 'rules';
        this._ruleOpen = null;
        this._autoTab = tab === 'sequences' ? 'sequences' : 'rules';
        if (this.currentPage !== 'rules') this.navigateTo('rules', { _opening: true });
        else { this._automationsShow(); if (this._rules) this._drawRules(); }
    },

    async _loadRules(quiet = false) {
        const el = document.getElementById('rulesContent');
        if (!el) return;
        const t = (k, d) => this.t(k, d), n = this._rulesAsked = (this._rulesAsked || 0) + 1;
        let rules;
        try { rules = (await this._getJson('/api/rules')).rules || []; }
        catch (e) {
            if (n < (this._rulesTaken || 0)) return;
            // a page that shows a rule says it on that page
            const box = this._ruleOpen ? document.getElementById('rulePage') : el;
            if (this._rules && box.children.length && !box.querySelector(':scope > [role="alert"]')) this._markOld(box, e);
            else this._morph(box, this._loadFailed(t('rules.loadFailed', 'The rules could not be loaded'), e,
                `<button type="button" class="btn btn-ghost btn-sm" ${this._act('_loadRules', [])}>${t('common.retry', 'Try again')}</button>`));
            return;
        }
        if (n < (this._rulesTaken || 0)) return;       // asked before the one shown: older than it
        this._rulesTaken = n;
        this._rules = rules;
        this._rulesAt = this._mono();                  // what the ages and the times left in it count from
        for (const id of ['rulesContent', 'rulePage']) document.getElementById(id)?.querySelector(':scope > .load-old')?.remove();
        this._drawRules();
        if (this._ruleOpen) await this._loadRulePage(quiet);
        // a rule opened from the Status page keeps its highlight across a redraw
        if (this._applyPendingFocus) this._applyPendingFocus();
    },

    _drawRules() {
        const el = document.getElementById('rulesContent'), rules = this._rules || [];
        if (!el) return;
        this._automationsShow();
        if (this._ruleOpen) { this._drawRulePage(); if (el.children.length) this._morph(el, ''); return; }
        const tools = document.getElementById('rulesTools');
        if (tools) tools.hidden = !rules.length;
        if (!rules.length) {
            this._morph(el, this._emptyState({ icon: 'bi-sliders2', title: this.t('rules.noneTitle', 'No rules yet'),
                body: this.t('rules.noneBody', 'A rule watches live values and asks a device for what it wants — an over-voltage limit, a restore when the grid is gone. A new rule starts in shadow: it decides and says so, but writes nothing until you arm it.') }));
            return;
        }
        const f = this._rulesF || 'all', count = k => rules.filter(r => this._ruleIn(r, k)).length;
        this._morph(document.getElementById('rulesFilter'), [['all', this.t('rules.f.all', 'All')], ['armed', this.t('rules.f.armed', 'Armed')],
            ['shadow', this.t('rules.f.shadow', 'In shadow')], ['check', this.t('rules.f.check', 'To check')]]
            .map(([k, word]) => `<button type="button" aria-pressed="${f === k}" ${this._act('filterRules', [k])}>${word} <span class="st-seg-n">${count(k)}</span></button>`).join(''));
        // only what changed is touched: the focus and a selection survive the refresh
        this._morph(el, this._rulesListHtml(rules));
    },

    filterRules(k) { this._rulesF = k; this._drawRules(); },

    toggleRuleGroup(key) {
        const open = this._rulesOpen = this._rulesOpen || new Set();
        if (!open.delete(key)) open.add(key);
        this._drawRules();
    },

    _ruleDrives(r) { return r.mode === 'armed' && r.enabled !== false; },

    _ruleIn(r, k) {
        return k === 'armed' ? r.mode === 'armed' : k === 'shadow' ? r.mode !== 'armed' : k === 'check' ? this._ruleMark(r).check : true;
    },

    _devName(id) { return (this._devices || []).find(d => d.id === id)?.name || id; },

    _ruleTargetName(r) {
        const tg = r.target || {};
        return tg.device ? this._devName(tg.device) : `${tg.endpoint} / ${tg.group}`;
    },

    _ruleCommandName(r) {
        const what = r.asks?.command || r.target?.command || '';
        return this._labelWord ? this._labelWord(what, r.target?.command) : what;
    },

    // everything it reads (or drives, when it reads nothing) only sleeps: quiet by night, not broken
    _ruleAsleep(r) {
        const ids = (r.reads || []).length ? r.reads : Object.keys(r.live?.units || {});
        return ids.length > 0 && ids.every(id => { const d = (this._devices || []).find(x => x.id === id); return !!d && DeviceState.of(d) === 'asleep'; });
    },

    // One mark for a rule. An armed badge is a configured mode, not proof that it
    // protects (UX-02): one that cannot act now says so, and is among "To check".
    _ruleMark(r) {
        const t = (k, d, p) => this.t(k, d, p), lv = r.live || {}, armed = r.mode === 'armed', inSev = this._ruleInputsSev(r);
        if (r.enabled === false) return { cls: 'off', word: t('rules.off', 'Switched off'), check: false };
        if (lv.error) return { cls: 'bad', word: t('rules.cannotRun', 'cannot run'), tip: lv.error, check: true };
        // it reads a name this gateway does not have: that is what to look at first
        if (inSev) return { cls: inSev, word: `${armed ? t('rules.armed', 'Armed') : t('rules.shadow', 'Shadow')}, ${t('rules.inputsUnknown', 'inputs unknown')}`, inputs: true, check: true,
                            tip: (r.inputs || []).map(p => this._ruleInputText(p)).join('\n') };
        if (!armed) return { cls: 'off', word: t('rules.shadow', 'Shadow'), check: false };
        const reads = r.kind === 'steps' || r.kind === 'trim' || (r.reads || []).length;
        if (reads && (lv.signal == null || lv.state === 'stale')) {
            const night = this._ruleAsleep(r);
            return { cls: night ? 'off' : 'warn', check: !night,
                     word: night ? t('rules.armedAsleep', 'Armed, asleep') : t('rules.armedNoInput', 'Armed, no input'),
                     tip: t('rules.armedNoInput.tip', 'The rule is armed, but it has no current input value right now (the source may be asleep or unreachable): {what}.', { what: this._ruleBlind(r) }) };
        }
        const fails = Object.values(lv.units || {}).some(u => u.failures);
        return { cls: fails ? 'warn' : 'ok', word: t('rules.armed', 'Armed'), check: fails };
    },

    _rulePill(r) {
        const m = this._ruleMark(r);
        return `<span class="sink-pill ${m.cls}"${m.inputs ? ' data-rule-inputs' : ''}${m.tip ? ` title="${this._esc(m.tip)}"` : ''}>${this._esc(m.word)}</span>`;
    },

    // the value alone, without the command's other parameters
    _ruleAsk1(r, w) {
        const p = r.asks?.param;
        return w && p && p in w ? this._ruleVal(r, w[p]) : w ? this._fmtWant(w) : '';
    },

    // one value for all its units, or each different one once
    // switched off, or it cannot run: what it last asked for no longer stands
    _ruleIdle(r) { return r.enabled === false || !!r.live?.error; },

    // is it in effect: what was decided, not what the formula says (it may still wait for its time)
    _ruleOn(r) { return r.live?.state === 'true'; },

    // How long a force, a pause or a ceiling still lasts: the gateway says it with each answer, and the page counts on from
    // there by the time that passed here. Its clock and the gateway's are never compared: a phone may be minutes off (R05).
    _mono() { return performance.now() / 1000; },
    _rulesAge() { return Math.max(0, this._mono() - (this._rulesAt ?? Infinity)); },
    _ruleLeft(u, what) { const s = u?.[`${what}_left_s`]; return s == null ? null : Math.max(0, s - this._rulesAge()); },
    _ruleUntil(ts, left) { return `${this._ruleClock(ts)} (${this.t('rules.left', '{time} left', { time: this._span(left) })})`; },

    // what a person holds it with now: a force, a pause, or both
    _rulePaused(r) { return Object.values(r?.live?.units || {}).some(u => this._ruleLeft(u, 'paused') > 0); },
    _ruleHeldBy(r) { return [this._ruleForced(r) ? 'force' : '', this._rulePaused(r) ? 'pause' : ''].filter(Boolean); },

    // a force set or ended, and no evaluation since: what it asks for is then not what it last decided
    _ruleTurn(r) {
        if (this._ruleIdle(r)) return '';
        if (this._ruleForced(r)) return r.turn === 'force' || Object.values(r.live.units).some(u => u.forced && !['forced', 'resting'].includes(u.state)) ? 'force' : '';
        return r.turn === 'end_force' ? 'end' : '';
    },
    _ruleAsked(r, u) {
        if (this._ruleTurn(r) !== 'force' || !(this._ruleLeft(u, 'forced') > 0)) return u;
        const k = r.asks?.param, top = this._ruleCeiling(r)?.max, want = { ...u.want, ...u.forced.params };
        if (typeof top === 'number' && want[k] > top) want[k] = top;
        return { ...u, want, state: 'forced', since: null };
    },
    // when that is: "in 2 s"
    _ruleNext(r) {
        const s = r.next_in_s == null ? null : Math.ceil(r.next_in_s - this._rulesAge());
        return s == null || s < 1 ? this.t('rules.turn.now', 'in a moment') : this.t('rules.turn.in', 'in {n} s', { n: s });
    },
    // read once more right after it
    _ruleAfterTurn(id) {
        if (this._turnTimer) { clearTimeout(this._turnTimer); this._turnTimer = null; }
        const r = (this._rules || []).find(x => x.id === id);
        if (r && this._ruleTurn(r)) this._turnTimer = setTimeout(() => { if (this.currentPage === 'rules') this._loadRules(true); }, ((r.next_in_s || 1) + 0.7) * 1000);
    },

    _ruleEach(r, say) {
        return [...new Set(Object.values(r.live?.units || {}).map(say).filter(Boolean))].join(' / ') || '—';
    },

    _ruleClock(ts) {
        const d = new Date(ts * 1000), hm = d.toLocaleTimeString(this._loc(), { hour: '2-digit', minute: '2-digit' });
        return d.toDateString() === new Date().toDateString() ? hm : `${d.toLocaleDateString(this._loc(), { day: 'numeric', month: 'short' })}, ${hm}`;
    },

    _ruleNum1(v) { return typeof v === 'number' ? v.toLocaleString(this._loc(), { maximumFractionDigits: 2 }) : String(v ?? '—'); },

    // a person's force and pause on one unit, each with its end: under a pause a force sends nothing (R04)
    _ruleStands(r, u) {
        const t = (k, d, p) => this.t(k, d, p), forced = this._ruleLeft(u, 'forced'), paused = this._ruleLeft(u, 'paused'), out = [];
        if (forced > 0) {
            const top = this._ruleForceCut(r, u), p = { v: this._ruleAsk1(r, u.forced.params), at: this._ruleUntil(u.forced.until, forced), top };
            out.push(top ? t('rules.now.forcedCut', 'forced to {v} until {at}, but its ceiling cuts it to {top}', p) : t('rules.now.forced', 'forced to {v} until {at}', p));
        }
        if (paused > 0) out.push(t(...(forced > 0 ? ['rules.now.pausedToo', 'paused until {at}: nothing is sent while the pause lasts'] : ['rules.now.paused', 'paused until {at}']), { at: this._ruleUntil(u.paused_until, paused) }));
        return out;
    },

    // what holds a unit from what the rule wants: someone's pause, a forced value, another rule
    _ruleHolds(r) {
        const t = (k, d, p) => this.t(k, d, p), out = [];
        for (const [dev, u] of Object.entries(r.live?.units || {})) {
            const on = Object.keys(r.live.units).length > 1 ? `${this._devName(dev)}: ` : '', stands = this._ruleStands(r, u);
            if (stands.length) out.push(...stands.map(x => on + x));
            else if (u.yielding_to) out.push(on + t('rules.now.yields', 'the rule {rule} decides here now', { rule: (this._rules || []).find(x => x.id === u.yielding_to)?.label || u.yielding_to }));
            if (u.kept_on) out.push(on + (r.keep_on_while ? t('rules.now.keptWhile', 'its stop waits while {f}', { f: this._rpText ? this._rpText(r.keep_on_while, this._rp?.id === r.id ? this._rp.now : null) : r.keep_on_while }) : t('rules.now.kept', 'its stop waits for what is under way')));
            if (u.refused) out.push(on + this._ruleRefused(r, u.refused));
            if (u.failures) out.push(on + t('rules.now.failures', '{n} commands failed in a row', { n: u.failures }));
            if (u.clamp) out.push(on + t('rules.now.clamp', 'limited to {v} at most', { v: this._ruleVal(r, u.clamp.max) }) + (u.clamp.expires_at ? ` ${t('rules.until', 'until')} ${this._ruleUntil(u.clamp.expires_at, this._ruleLeft(u, 'clamp'))}` : ''));
        }
        return out;
    },

    // a value its command does not take: said with those it takes, and that nothing goes out
    _ruleRefused(r, no) {
        const takes = no.allowed ? no.allowed.map(v => this._ruleVal(r, v)).join(', ') : `${no.min ?? '−∞'} … ${no.max ?? '+∞'}`;
        return typeof no.value === 'number' ? this.t('rules.now.refused', 'the command does not take {v}, only {list}: nothing is sent', { v: this._ruleVal(r, no.value), list: takes })
            : this.t('rules.now.refusedWhy', 'the command refuses it: {why}. Nothing is sent', { why: no.why });
    },

    _ruleSecs(n) { return n && n % 3600 === 0 ? `${n / 3600} h` : n >= 60 && n % 60 === 0 ? this._fmtMinutes(n / 60) : `${n} s`; },

    // a formula closer to words: the functions a person need not know, and / or
    _ruleWords(s) {
        const t = (k, d, p) => this.t(k, d, p), secs = n => this._ruleSecs(n);
        const arg = '((?:[^(),]|\\([^()]*\\))+)';
        return String(s || '')
            .replace(/\bstate_is\(([^(),]+), *([^()]+)\)/g, (_m, a, b) => t('rules.w.stateIs', '{a} is {b}', { a: a.trim(), b: b.replace(/["']/g, '').replace(/, */g, t('rules.w.or', ' or ')) }))
            .replace(/\bmean\(([^()]+)\)/g, (_m, a) => t('rules.w.mean', 'the mean of ({a})', { a }))
            .replace(/\bmax\(([^()]+)\)/g, (_m, a) => t('rules.w.max', 'the highest of ({a})', { a }))
            .replace(/\bmin\(([^()]+)\)/g, (_m, a) => t('rules.w.min', 'the lowest of ({a})', { a }))
            .replace(new RegExp(`\\bema\\(${arg}, *(\\d+)\\)`, 'g'), (_m, a, n) => t('rules.w.ema', '{a} (smoothed, {n})', { a: a.trim(), n: secs(+n) }))
            .replace(/ and /g, t('rules.w.and', ' and ')).replace(/ or /g, t('rules.w.or', ' or '));
    },

    // why it asks for that, in one line
    _ruleNow(r) {
        const t = (k, d, p) => this.t(k, d, p), lv = r.live || {}, u = Object.values(lv.units || {})[0] || {};
        if (r.enabled === false) return t('rules.now.off', 'Switched off: it decides nothing');
        if (lv.error) return lv.error;
        if ((r.inputs || []).length) return this._ruleInputText(r.inputs[0]);
        const holds = this._ruleHolds(r);
        if (this._ruleTurn(r) === 'end' && !this._rulePaused(r)) holds.unshift(t('rules.turn.ended', 'the force has ended; the rule decides again {when}', { when: this._ruleNext(r) }));
        if (holds.length) return holds.join('; ');
        if (lv.state === 'stale') return this._ruleAsleep(r) ? t('rules.now.asleep', 'What it reads is asleep; {what}', { what: this._ruleBlind(r) }) : t('rules.now.noInput', 'No fresh input: {what}', { what: this._ruleBlind(r) });
        const since = u.since ? ` (${t('rules.now.since', 'since {at}', { at: this._ruleClock(u.since) })})` : '';
        const sig = typeof lv.signal === 'number' ? `${this._ruleNum1(lv.signal)}${r.signal_unit ? ' ' + r.signal_unit : ''}` : '';
        if (r.kind === 'steps') {
            const first = Math.min(...(r.steps || []).map(s => s.at));
            return !sig ? this._ruleState(lv.state) : lv.state === 'normal' ? t('rules.now.stepsIdle', 'It reads {v}; it acts from {at}', { v: sig, at: this._ruleNum1(first) })
                : t('rules.now.stepsOn', '{state}: it reads {v}; back to normal under {at}', { state: this._ruleState(lv.state), v: sig, at: this._ruleNum1(r.release_below) });
        }
        if (r.kind === 'trim') return `${this._ruleState(lv.state)}: ${t('rules.now.trim', 'it reads {v}; it raises over {above}, lowers under {below}', { v: sig || '—', above: this._ruleNum1(r.above), below: this._ruleNum1(r.below) })}`;
        if (r.kind === 'schedule') return this._scheduleLine(r);
        return this._ruleOn(r) ? `${t('rules.now.on', 'In effect')}${since}. ${r.release ? t('rules.now.ends', 'It ends when {f}', { f: this._ruleWords(r.release) }) : t('rules.now.while', 'It holds while {f}', { f: this._ruleWords(r.when) })}`
            : `${t('rules.now.atRest', 'At rest')}${since}. ${t('rules.now.starts', 'It starts when {f}', { f: this._ruleWords(r.when) })}`;
    },

    _ruleRowHtml(r) {
        const t = (k, d) => this.t(k, d), why = this._ruleNow(r), age = Object.values(r.live?.units || {}).map(u => u.actual_age_s).filter(x => x != null);
        const want = this._ruleIdle(r) ? '—' : this._ruleEach(r, u => this._ruleAsk1(r, this._ruleAsked(r, u).want)), lit = !!this._pendingFocus?.done && this._pendingFocus.sel === `[data-rule="${CSS.escape(String(r.id))}"]`;
        return `<a class="rl-row rl-grid${lit ? ' st-highlight' : ''}" href="#/rules/${encodeURIComponent(r.id)}" data-key="r:${this._esc(r.id)}" data-rule="${this._esc(r.id)}">
            <span class="rl-name">${this._esc(r.label || r.id)}</span>
            <span class="rl-mode">${this._rulePill(r)}</span>
            <span class="rl-want" title="${this._esc(this._tipWant())}"><span class="rl-lab">${t('rules.want', 'Asks for')}</span> ${this._esc(want)}</span>
            <span class="rl-has" title="${this._esc(this._tipActual())}"><span class="rl-lab">${t('rules.actual', 'Device has')}</span> ${this._esc(this._ruleEach(r, u => u.actual == null ? '' : this._ruleHas(r, u.actual)))}${age.length ? ` <span class="field-hint">${this._esc(this._ago(Math.max(...age)))}</span>` : ''}</span>
            <span class="rl-why" title="${this._esc(why)}">${this._esc(why)}</span>
            <i aria-hidden="true" class="bi bi-chevron-right rl-chev"></i></a>`;
    },

    // beside the link, not in it: the way out of a force or a pause
    _ruleRowEnd(r) {
        const held = this._ruleHeldBy(r), btn = (fn, icon, word) => `<button type="button" class="btn btn-secondary btn-sm" data-key="${fn}" aria-label="${this._esc(`${word}: ${r.label || r.id}`)}" ${this._act(fn, [r.id])}><i aria-hidden="true" class="bi ${icon}"></i> ${this._esc(word)}</button>`;
        return !held.length ? '' : `<div class="rl-end" data-admin>${held.map(k => (k === 'force' ? btn('endRuleForce', 'bi-arrow-counterclockwise', this.t('rules.forceEnd', 'End the force'))
            : btn('endRulePause', 'bi-play-circle', this.t('rules.pauseEnd', 'End the pause')))).join(' ')}</div>`;
    },

    // grouped by what they drive; the rules that drive nothing are one line
    _rulesListHtml(rules) {
        const t = (k, d, p) => this.t(k, d, p), f = this._rulesF || 'all', q = (this._rulesQ || '').trim().toLowerCase(), groups = new Map();
        for (const r of rules) {
            const key = this._ruleTargetText(r);
            if (!groups.has(key)) groups.set(key, { key, name: this._ruleTargetName(r), cmd: this._ruleCommandName(r), all: [] });
            groups.get(key).all.push(r);
        }
        const text = (g, r) => [g.key, g.name, g.cmd, r.id, r.label, ...(r.reads || []).flatMap(d => [d, this._devName(d)])].join(' ').toLowerCase();
        // the item is around the link: a link that is a list item is no longer said as a link
        const item = r => `<div role="listitem" data-key="i:${this._esc(r.id)}">${this._ruleRowHtml(r)}${this._ruleRowEnd(r)}</div>`;
        let html = '';
        for (const g of [...groups.values()].sort((a, b) => a.name.localeCompare(b.name) || a.cmd.localeCompare(b.cmd))) {
            const hit = g.all.filter(r => this._ruleIn(r, f) && (!q || text(g, r).includes(q)));
            if (!hit.length) continue;
            const live = hit.filter(r => this._ruleDrives(r)), rest = hit.filter(r => !this._ruleDrives(r));
            // folded only in the whole list: what was searched or filtered for is shown
            const fold = f === 'all' && !q && rest.length > 0, open = !fold || (this._rulesOpen || new Set()).has(g.key), id = 'rg-' + g.key.replace(/[^\w-]/g, '_');
            const shadow = rest.filter(r => r.enabled !== false).length, off = rest.length - shadow;
            const what = [shadow ? (shadow === 1 ? t('rules.g.shadow1', '1 rule in shadow') : t('rules.g.shadowN', '{n} rules in shadow', { n: shadow })) : '',
                          off ? (off === 1 ? t('rules.g.off1', '1 switched off') : t('rules.g.offN', '{n} switched off', { n: off })) : ''].filter(Boolean).join(', ');
            // armed on the same setting through another target (a group, another command of it)
            const others = [...new Set(rest.flatMap(r => (r.rivals || []).map(x => x.label)))];
            html += `<section class="rl-group" data-key="g:${this._esc(g.key)}" aria-labelledby="${id}">
                <h3 class="rl-gh" id="${id}">${this._esc(g.name)} <span class="rl-cmd">${this._esc(g.cmd)}</span></h3>
                <div role="list" aria-labelledby="${id}">${live.map(item).join('')}</div>
                ${fold ? `<button type="button" class="rl-fold" aria-expanded="${open}" aria-controls="${id}-rest" ${this._act('toggleRuleGroup', [g.key])}><i aria-hidden="true" class="bi bi-chevron-${open ? 'down' : 'right'}"></i> ${this._esc(what)}${live.length ? '' : `; ${this._esc(others.length ? t('rules.g.elsewhere', 'also driven by {list}', { list: others.join(', ') }) : t('rules.g.noneArmed', 'no armed rule drives this'))}`}</button>` : ''}
                <div role="list" id="${id}-rest" aria-labelledby="${id}"${open ? '' : ' hidden'}>${rest.map(item).join('')}</div></section>`;
        }
        if (!html) return `<p class="field-hint" role="status">${t('rules.noMatch', 'No rule matches.')} <button type="button" class="btn btn-ghost btn-sm" ${this._act('clearRulesFind', [])}>${t('rules.showAll', 'Show all')}</button></p>`;
        return `<div class="rl-list"><div class="rl-grid rl-head" aria-hidden="true"><span>${t('rules.h.rule', 'Rule')}</span><span>${t('rules.h.mode', 'Mode')}</span><span>${t('rules.want', 'Asks for')}</span><span>${t('rules.actual', 'Device has')}</span><span>${t('rules.h.why', 'Why')}</span><span></span></div>${html}</div>`;
    },

    clearRulesFind() {
        this._rulesQ = ''; this._rulesF = 'all';
        const q = document.getElementById('rulesSearch');
        if (q) { q.value = ''; q.focus(); }
        this._drawRules();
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
        return typeof sig === 'number' ? this._fmtNum(sig, 1) : String(sig);
    },

    // days as people read them on the card (translated), or as the field
    // takes them back (`raw`: Mon-Fri, `all`) whatever the page language
    // [1..7] from numbers, names, "1-5", "Mon-Fri" or "all", as control/rules.py reads them
    _dayNums(v) {
        if (v == null || v === 'all') return [1, 2, 3, 4, 5, 6, 7];
        const names = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'];
        const day = x => names.indexOf(String(x).trim().toLowerCase().slice(0, 3)) + 1 || (/^[1-7]$/.test(String(x).trim()) ? Number(x) : 0);
        const out = (Array.isArray(v) ? v : String(v).split(',')).flatMap(x => {
            const [a, b] = Array.isArray(v) ? [day(x)] : String(x).split('-').map(day);
            return b === undefined ? [a] : Array.from({ length: Math.max(0, b - a + 1) }, (_x, i) => a + i);
        });
        return [...new Set(out)].filter(d => d >= 1).sort((a, b) => a - b);
    },

    _daysText(days, raw = false) {
        days = this._dayNums(days);
        const names = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].map(d => raw ? d : this.t(`rules.day${d}`, d));
        if (days.length === 7) return raw ? 'all' : this.t('rules.everyDay', 'every day');
        const runs = []; let start = null;
        days.forEach((d, i) => {
            if (start === null) start = d;
            if (i + 1 === days.length || days[i + 1] !== d + 1) { runs.push(start === d ? names[d - 1] : `${names[start - 1]}-${names[d - 1]}`); start = null; }
        });
        return runs.join(',');
    },

    _scheduleLine(r) {
        return (r.schedule || []).map(e => `${e.label ? e.label + ': ' : ''}${this._daysText(e.days)} ${e.at} → ${e.params ? this._ruleAsks(r, e.params) : this._ruleVal(r, e.value)}`).join(' · ')
            + (r.when ? ` · ${this.t('rules.onlyWhen', 'only when')} ${r.when}${r.off != null ? ` · ${this.t('rules.otherwise', 'otherwise')} ${this._ruleVal(r, r.off)}` : ''}` : '');
    },

    _trimLine(r) {
        const t = (k, d) => this.t(k, d);
        const by = r.gain != null ? `${t('rules.trimGainShort', 'gain')} ${r.gain} (≤ ${r.step})` : `± ${r.step}`;
        return `${t('rules.trimAbove', 'Raise while over')} ${r.above} · ${t('rules.trimBelow', 'Lower while under')} ${r.below} · ${by} · ${r.min}…${this._ruleVal(r, r.max)}`
            + (r.off_value != null ? ` · ${t('rules.trimOffShort', 'off')} ${this._ruleVal(r, r.off_value)}` : '');
    },

    _fmtMinutes(m) {
        return m >= 60 ? `${Math.floor(m / 60)} h ${m % 60} min` : `${m} min`;
    },

    // the device's own timer and its ramp are said in words, and only when they are set; the rest by its name
    _fmtWant(w, all) {
        if (!w) return '—';
        const said = Object.entries(w).filter(([k, v]) => all || !(['revert_s', 'ramp_s'].includes(k) && Number(v) === 0)).map(([k, v]) =>
            (k === 'revert_s' && Number(v) > 0 ? this.t('rules.timerOn', 'device timer {time}', { time: this._ruleSecs(Number(v)) })
                : k === 'revert_s' ? this.t('rules.timerOff', 'device timer off')
                : k === 'ramp_s' && Number(v) ? `${this._labelWord('Ramp', k).toLowerCase()} ${this._ruleSecs(Number(v))}` : `${k} ${v}`));
        return said.join(', ') || ('revert_s' in w ? this.t('rules.timerOff', 'device timer off') : '—');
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

    async _ruleOp(url, body, method = 'POST', headers = {}) {
        const r = await fetch(url, { method, headers: { 'Content-Type': 'application/json', ...headers }, body: body ? JSON.stringify(body) : undefined });
        const d = await r.json().catch(() => ({}));
        if (!r.ok) {
            const e = new Error((d.detail?.errors || [d.detail || d.reason || r.statusText || `HTTP ${r.status}`]).join(' · '));
            e.status = r.status;            // a role's 403 is already explained (_roleSpeaks)
            e.detail = d.detail;
            e.code = d.code;                // a quick action's: why, in one word
            e.problem = d.problem;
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
        const target = this._ruleTargetText(r);
        if (!this._ruleGoesSafe(r)) return t('rules.disarmHold', '{target} keeps the values it has now.', { target });
        const rivals = r.rivals || [], many = Object.keys(r.live?.units || {}).length > 1;
        return [t('rules.disarmSafe', '{target} is sent its safe values now: {safe}.', { target, safe: this._ruleAsks(r, r.safe_params, true) }),
                t('rules.disarmEnds', 'What the rule asked for until now ends with that.'),
                // the engine leaves the setting to them: a promise of a write would be false there (F15)
                rivals.length ? t('rules.disarmLeft', 'Not where another armed rule asks for something on the same setting: {list}. There nothing is written and that rule keeps it.',
                    { list: rivals.map(x => `${x.label || x.rule}${many && x.units?.length ? ` (${x.units.map(d => this._devName(d)).join(', ')})` : ''}`).join('; ') }) : ''].filter(Boolean).join('\n');
    },

    _ruleGoesSafe(r) { return (r.on_disable || (r.raw || {}).on_disable || 'safe') !== 'hold' && Object.keys(r.safe_params || {}).length > 0; },

    // what a rule writes and when, in full: read before it is armed
    _ruleDoes(r) {
        const t = (k, d, p) => this.t(k, d, p);
        const sig = `${t('rules.signal', 'Signal')}: ${r.signal || '—'}`;
        if (r.kind === 'schedule') return this._scheduleLine(r);
        if (r.kind === 'trim') return `${sig}\n${this._trimLine(r)}`;
        if (r.kind === 'steps') {
            return `${sig}\n${(r.steps || []).map(s => `${s.label} ≥ ${s.at} → ${this._ruleVal(r, s.value)}`).join('\n')}\n${
                t('rules.releaseLine', 'normal under')} ${r.release_below} → ${this._ruleAsks(r, r.normal)}`;
        }
        return this._ruleLogic(r).join('\n');
    },

    // a condition in full: what starts it, what ends it, what it asks for in each
    _ruleLogic(r) {
        const t = (k, d, p) => this.t(k, d, p), nothing = t('rules.nothing', 'nothing');
        const no = r.else ? this._ruleAsks(r, r.else.params) : nothing;
        return [t('rules.does.when', 'When {when}: {value}', { when: r.when || '—', value: r.then ? this._ruleAsks(r, r.then.params) : nothing }),
                r.release ? t('rules.does.until', 'Until {until}: then {value}', { until: r.release, value: no })
                    : t('rules.does.else', 'Otherwise: {value}', { value: no }),
                r.keep_on_while ? t('rules.does.keep', 'A stop waits while {keep}, {s} s at most', { keep: r.keep_on_while, s: r.timing?.keep_on_max_s ?? 1200 }) : ''].filter(Boolean);
    },

    // the target in a person's words, with the command's own name
    _ruleTargetSaid(r) {
        const what = r?.asks?.command;
        return this._ruleTargetText(r) + (what ? ` (${this._labelWord ? this._labelWord(what) : what})` : '');
    },

    // who else is armed on what this rule drives: a person decides knowing it
    _ruleRivals(rivals) {
        return !(rivals || []).length ? '' : this.t('rules.rivals', 'Also armed on the same setting: {list}. Only one of them decides at a time.',
            { list: rivals.map(x => `${x.label} (${x.rule}, ${x.priority})`).join('; ') });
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
            const safe = this._ruleAsks(r, r.safe_params, true), p = { s: r.stale_after_s, safe, value: this._ruleIsNum(r.on_stale) ? this._ruleVal(r, Number(r.on_stale)) : r.on_stale };
            out.push(r.on_stale === 'safe' ? t('rules.lost.safe', 'Signal lost for {s} s: it asks for the safe values ({safe}).', p)
                : this._ruleIsNum(r.on_stale) ? t('rules.lost.value', 'Signal lost for {s} s: it asks for {value}.', p)
                    : t('rules.lost.hold', 'Signal lost for {s} s: it keeps asking for its last value.', p));
        }
        const timers = cmd?.params?.revert_s ? this._ruleTimers(r, cmd) : [], n = Math.max(0, ...timers);
        out.push(!cmd ? t('rules.dead.unknown', 'Gateway stopped: not known what the device does; the command could not be read.')
            : n > 0 && timers.length === 1 ? t('rules.dead.timer', 'Gateway stopped: the device\'s own timer is set to end the value {n} s after the last write.', { n })
                : n > 0 ? t('rules.dead.mixed', 'Gateway stopped: the device\'s own timer depends on the value asked for: {list} s after the last write (0 = no timer, the value stays).', { list: timers.join(' / ') })
                    : timers.length ? t('rules.dead.off', 'Gateway stopped: the device\'s own timer is off, so the last value stays until something else writes it.')
                        : cmd.refresh_s ? t('rules.dead.refresh', 'Gateway stopped: the value is no longer written again every {n} s; the device drops it in its own time.', { n: cmd.refresh_s })
                            : t('rules.dead.none', 'Gateway stopped: the command sets no timer in the device, so the last value stays until something else writes it.'));
        const units = Object.entries(r.live?.units || {}), blind = units.filter(([, u]) => u.actual == null).map(([d]) => d);
        if (!units.length || blind.length) out.push(t('rules.noReadback', 'No read-back seen yet ({units}): nothing shows that the device takes the value.',
            { units: blind.join(', ') || this._ruleTargetText(r) }));
        return out.join('\n');
    },

    // the version on screen: the gateway refuses when the rule is another by now
    _ruleSeen(r) { return r?.etag ? { 'If-Match': r.etag } : {}; },

    async setRuleMode(id, mode) {
        const t = (k, d, p) => this.t(k, d, p);
        const r = (this._rules || []).find(x => x.id === id);
        if (!r) return;
        const title = `${r.label || r.id}`, seen = this._ruleSeen(r), held = this._ruleForceEnds(r), top = this._ruleCeiling(r)?.max ?? null;      // what is confirmed is this version, with this force and this ceiling
        const lost = mode === 'armed' ? this._ruleIfLost(r, await this._ruleCommandOf(r)) : '';
        if (mode === 'armed' && !await this.confirmAction({
            title: t('rules.armTitle', 'Arm {name}', { name: title }),
            message: (r.enabled === false
                ? t('rules.armDisabledConfirm', 'It is disabled: it writes to {target} once enabled.', { target: this._ruleTargetSaid(r) })
                : t('rules.armConfirm', 'It will write to {target}.', { target: this._ruleTargetSaid(r) })) + '\n' + this._ruleDoes(r)
                + '\n\n' + [this._ruleForcedSays(r), this._ruleCeilingSays(r), this._ruleRivals(r.rivals), lost].filter(Boolean).join('\n'),
            careful: true,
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
            const d = await this._ruleArmOp(`/api/rules/${encodeURIComponent(id)}/mode`, mode === 'armed' ? { mode, forced_until: held, ceiling: top } : { mode }, 'POST', mode === 'armed' ? seen : {});
            if (!d) return;
            this._toastReleasing(r, d.releasing, d.release_warning, mode !== 'armed', d.release_why);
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
        const seen = this._ruleSeen(r), held = this._ruleForceEnds(r), top = this._ruleCeiling(r)?.max ?? null;
        if (r.mode === 'armed' && !await this.confirmAction(enabled ? {
            title: t('rules.enableTitle', 'Enable {name}', { name: r.label || r.id }),
            message: t('rules.enableConfirm', 'It is armed: it will write to {target} again.', { target: this._ruleTargetSaid(r) })
                + ['\n' + this._ruleDoes(r), this._ruleForcedSays(r), this._ruleCeilingSays(r), this._ruleRivals(r.rivals)].filter(Boolean).join('\n\n'),
            confirmLabel: t('rules.enableGo', 'Enable'), careful: true,
        } : {
            title: t('rules.disableTitle', 'Disable {name}', { name: r.label || r.id }),
            message: t('rules.disableConfirm', 'It is armed: it stops writing.') + '\n' + this._ruleLeaveText(r),
            confirmLabel: t('rules.disableGo', 'Disable'),
        })) return;
        if (this._ruleBusy) return;
        this._ruleBusy = true;
        try {
            const d = await this._ruleArmOp(`/api/rules/${encodeURIComponent(id)}/enable`, enabled ? { enabled, forced_until: held, ceiling: top } : { enabled }, 'POST', enabled ? seen : {});
            if (!d) return;
            this._toastReleasing(r, d.releasing, d.release_warning, !enabled, d.release_why);
        } catch (e) {
            this.showToast('error', this.t('nav.rules', 'Rules'), e.message);
        } finally { this._ruleBusy = false; }
        this._loadRules();
    },

    // leaving armed sends the safe values in the background: say so, and to
    // which units — and what could not be sent back (`release_warning`)
    _toastReleasing(r, units, warning = '', left = false, why = null) {
        // nothing queued and nothing to warn about: the promise of the question did not need a write
        if (left && r.mode === 'armed' && r.enabled !== false && !warning && !(units || []).length && this._ruleGoesSafe(r))
            this.showToast('info', r.label || r.id, this.t('rules.releaseNone', 'No safe value was sent: the device already holds it, or the rule had not changed anything.'), 8000);
        if (units && units.length) this.showToast('info', r.label || r.id, this.t('rules.releasing',
            'Returning {units} to their safe values in the background; Status → Events says when each is done.',
            { units: units.join(', ') }), 8000);
        if (warning) this.showToast('warning', `${r.label || r.id} — ${this.t('rules.releaseWarnTitle', 'not returned to safe')}`,
            why && why.length ? this._codedSaid(why.map(() => String(warning)), why).join('; ') : String(warning), 15000);
    },

    async deleteRule(id) {
        const t = (k, d, p) => this.t(k, d, p);
        const r = (this._rules || []).find(x => x.id === id);
        let releasing = null, warning = '', why = null;
        if (!r || !await this.confirmAction({
            title: t('rules.deleteTitle', 'Delete rule {target}', { target: r.label || id }),
            message: r.mode === 'armed' && r.enabled !== false ? t('rules.deleteArmed', 'It is armed.') + '\n' + this._ruleLeaveText(r) : '',
            confirmLabel: t('common.delete', 'Delete'), danger: true,
            submit: async () => {
                try {
                    const d = await this._ruleOp(`/api/rules/${encodeURIComponent(id)}`, null, 'DELETE', this._ruleSeen(r));
                    releasing = d.releasing; warning = d.release_warning || ''; why = d.release_why;
                    return null;
                } catch (e) { return e.message; }
            },
        })) return;
        this._toastReleasing(r, releasing, warning, false, why);
        if (this._ruleOpen?.id === id) this.showAutomations('rules');      // its page is gone with it
        this._loadRules();
    },

    // Clamp, Pause and Force send from the dialog: a value that is not a
    // number is refused there, and the server's refusal is said there
    _ruleSend(url, body, method, headers) {
        return this._ruleOp(url, body, method, headers).then(() => null, e => e.message);
    },

    // why what is set here writes nothing yet
    _ruleQuiet(r) {
        return r.mode !== 'armed' ? this.t('rules.forceShadow', 'The rule is in shadow: it will write nothing.')
            : r.enabled === false ? this.t('rules.forceDisabled', 'The rule is disabled: it will write nothing until it is enabled.') : '';
    },

    async openRuleClamp(id) {
        const t = (k, d, p) => this.t(k, d, p);
        const r = (this._rules || []).find(x => x.id === id);
        const a = r?.asks || {}, now = Object.values(r?.live?.units || {}).find(u => u.clamp)?.clamp, takes = a.allowed || [];
        // in force, but not in the list any more: shown as it is, and not a choice (UI-CLAMP-1)
        const gone = now && takes.length && !takes.some(v => String(v) === String(now.max)) ? String(now.max) : null;
        const url = `/api/rules/${encodeURIComponent(id)}/clamp`;
        await this.askValues({
            title: t('rules.clampTitle', 'Clamp {name}', { name: r?.label || id }),
            message: t('rules.clampHint', 'A ceiling on what the rule may ask for, for a stated time'),
            details: [r ? t('rules.clampOn', 'It caps what the rule asks of {target}', { target: this._ruleTargetSaid(r) }) : '', this._ruleCeilingSays(r), r ? this._ruleQuiet(r) : ''],
            fields: [
                { name: 'max', label: t('rules.clampAsk', 'Ceiling'), required: false,
                  // a command with a list: a ceiling is one of its values
                  ...(takes.length ? { kind: 'select', initial: now ? String(now.max) : '', validate: v => (gone !== null && v === gone ? t('rules.clampGoneAsk', 'The command does not take this ceiling any more. Pick another one, or — to remove it.') : ''),
                      options: [{ value: '', label: '—' }, ...(gone !== null ? [{ value: gone, label: t('rules.clampGone', '{v} (no longer accepted)', { v: this._ruleVal(r, now.max) }) }] : []),
                          ...takes.map(v => ({ value: String(v), label: this._ruleVal(r, v) }))] } : { unit: a.unit, min: a.min, max: now && now.max > a.max ? undefined : a.max, initial: now ? now.max : '' }),
                  hint: [takes.length ? '' : this._dialogRangeHint({ kind: 'number', unit: a.unit, min: a.min, max: a.max }), t('rules.clampEmpty', 'Empty clears the clamp.')].filter(Boolean).join('. ') },
                { name: 'hours', label: t('rules.clampHours', 'For how many hours'), unit: 'h', min: 0, initial: 2, required: false,
                  hint: t('rules.clampForever', 'Empty = until cleared.') },
            ],
            confirmLabel: t('common.apply', 'Apply'),
            submit: v => v.max === null || v.max === '' ? this._ruleSend(url, null, 'DELETE')
                : this._ruleSend(url, { max: Number(v.max), expires_s: v.hours === null ? null : v.hours * 3600 }),
        });
        this._loadRules();
    },

    async openRuleOverride(id) {
        const t = (k, d, p) => this.t(k, d, p), find = () => (this._rules || []).find(x => x.id === id);
        let r = find();
        await this.askValue({
            title: t('rules.overrideTitle', 'Pause {name}', { name: r?.label || id }),
            message: t('rules.overrideHint', 'Pause the rule so you or another system can command its target'),
            label: t('rules.overrideAsk', 'For how many minutes'), unit: 'min', min: 0, max: 1440, initial: 15,
            hint: t('rules.overrideLift', '0 lifts the pause.'),
            confirmLabel: t('rules.overrideGo', 'Pause'),
            submit: async m => {
                // 0 lifts the pause this form was opened on; another one by now is said, and lifted by a second press
                try { await this._ruleOp(`/api/rules/${encodeURIComponent(id)}/override`, { seconds: m * 60, ...(m ? {} : { seen: r?.live?.pause_id || '' }) }); return null; }
                catch (e) {
                    const said = await this._ruleNotEnded(id, e);
                    r = find();
                    return said;
                }
            },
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
        const mine = this._turn('ruleModal');
        // a new rule may start from an example a device's template ships
        let presets = [];
        if (!r) {
            try { presets = (await (await fetch('/api/rule-presets')).json()).presets || []; } catch (e) {}
        }
        const targets = await this._ruleTargets();
        if (!mine()) return;
        this._rulePresets = presets;
        const raw = r ? (r.raw || r) : (fromPreset ? fromPreset.rule : null);
        // what the form starts from: the stored rule, or the preset's — the
        // keys the form does not show come from it
        this._ruleEdit = { id: r ? r.id : '', etag: (r && r.etag) || null, targets,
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
                    ${presets.map((p, i) => `<option value="${i}" ${fromPreset && fromPreset.device === p.device && fromPreset.preset === p.preset ? 'selected' : ''}>${this._esc(`${p.device_name} · ${this._labelWord(p.label, p.preset)}`)}</option>`).join('')}
                </select>
                <div class="field-hint">${this._esc(this._saidText(fromPreset?.description) || t('rules.presetHint', 'Examples from the templates of your devices. A rule always starts in shadow: it decides and logs, it writes nothing until you arm it.'))}</div>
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
        if (modal && !modal._rlVerdict) {
            modal._rlVerdict = true;
            modal.addEventListener('input', () => this._ruleVerdictCheck());
            modal.addEventListener('change', () => this._ruleVerdictCheck());
            modal.addEventListener('click', () => setTimeout(() => this._ruleVerdictCheck()));      // a row added or taken out
        }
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
                    <input id="rlId" class="input" value="${this._esc(raw?.id || '')}" ${r ? 'disabled' : ''} placeholder="ov-inv1"></div>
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
                    <div class="table-wrap"><table class="table table-stack" id="rlSteps"><thead><tr><th>${t('rules.stepAt', 'Signal at or above')}</th><th>${t('rules.stepValue', 'Ask for')}</th><th>${t('rules.stepLabel', 'Label')}</th><th>${t('rules.stepFast', 'Immediate')}</th><th></th></tr></thead>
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
                    <div class="table-wrap"><table class="table table-stack" id="rlSched"><thead><tr><th>${t('rules.schedDays', 'Days')}</th><th>${t('rules.schedAt', 'From')}</th><th>${t('rules.stepValue', 'Ask for')}</th><th title="${this._esc(t('rules.noOpinion', 'No opinion — a lower layer decides'))}">${t('rules.noOpinionShort', 'No opinion')}</th><th>${t('rules.stepLabel', 'Label')}</th><th></th></tr></thead>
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
            <details class="form-group" ${raw?.keep_on_while || tm.off_for_s != null || ['for_s', 'min_on_s', 'min_off_s', 'max_on_s', 'max_starts_per_h'].some(k => tm[k]) ? 'open' : ''}>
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
                <div class="form-group"><label class="form-label" for="rlKeepOn">${t('rules.keepOn', 'Do not stop while (optional)')}</label>
                    <textarea id="rlKeepOn" class="input rl-formula" rows="1" spellcheck="false" autocomplete="off" placeholder="state_is(heat-pump.outdoor_operation, &quot;De-ice&quot;)">${this._esc(raw?.keep_on_while || '')}</textarea>
                    <div class="field-hint">${t('rules.keepOnHint', 'While this holds, the rule does not stop its target, not even after the maximum run: a heat pump finishes its defrost. A lost signal that asks for the safe values, a fast step and what you force or pause are not held.')}</div></div>
                <div class="form-row">
                    <div class="form-group"><label class="form-label" for="rlKeepMax">${t('rules.keepMax', 'Hold the stop at most (s)')}</label><input id="rlKeepMax" class="input" type="number" min="60" max="7200" value="${this._esc(tm.keep_on_max_s ?? '')}" placeholder="1200"><div class="field-hint">${t('rules.keepMaxHint', '60 to 7200; empty = 1200. Then it stops, whatever the condition says.')}</div></div>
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
        this._ruleMarkRequired(document.getElementById('rlKind').value);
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
                ? this.t('rules.yamlMode', 'Mode: {mode}. Arm, disarm, enable or disable it on the rule\'s page — not here.', { mode: `${r.mode}${r.enabled === false ? ', ' + t('rules.disabled', 'disabled') : ''}` })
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
                document.getElementById('rlYamlCheck').innerHTML = `<span style="color:var(--danger-text);">${this._esc(
                    this.t('rules.yamlFormCannot', 'The form cannot show this rule as it is ({why}) — keep editing it here, or change it so the form can.', { why: why.join(' · ') }))}</span>`;
                return;
            }
            ed.formEdited = false;
        }
        ed.view = which;
        this._ruleVerdictGone();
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
            out.innerHTML = `<span style="color:var(--danger-text);">${this._esc((e.errors || [e.message]).map(x => this._ruleErrText(x)).join(' · '))}</span>`;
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
        ['rlSignal', 'rlWhen', 'rlUntil', 'rlSchedWhen', 'rlTrimSignal', 'rlKeepOn'].forEach(id => this._pickFormula(id));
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
                        on_disable: 'rlOnDisable', keep_on_while: 'rlKeepOn' };
        const m = /^([a-z_]+)(?:[.[][^:\s]*)?:\s*(.*)$/s.exec(String(msg));
        if (!m) return String(msg);
        // a tuning key is named whole (timing.boot_wait_s), not by its head
        const id = this._RULE_TUNE_FIELDS[String(msg).split(':')[0]] || (String(msg).startsWith('timing.keep_on_max_s') ? 'rlKeepMax' : '') || FIELD[m[1]];
        const lbl = id && document.querySelector(`#ruleModal label[for="${id}"], #ruleModal label[data-for-select="${id}"]`)?.textContent.trim();
        return lbl ? `${lbl}: ${m[2]}` : String(msg);
    },

    _ruleFeedbackErrors(errs) {
        const fb = document.getElementById('ruleFeedback');
        if (!fb) return;
        fb.innerHTML = errs.map(e => `<span style="display:block;color:var(--danger-text);">${this._esc(this._ruleErrText(e))}</span>`).join('');
    },

    _rulePresetPicked(el) {
        const p = (this._rulePresets || [])[Number(el.value)];
        this.openRuleModal('', el.value === '' ? null : p);
    },

    _ruleStepRow(s = {}) {
        // what the row cannot show (a key a hand-written step carries) rides along
        const extra = Object.fromEntries(Object.entries(s).filter(([k]) => !['at', 'value', 'label', 'fast'].includes(k)));
        return `<tr data-extra="${this._esc(JSON.stringify(extra))}">
            <td data-l="${this._esc(this.t('rules.stepAt', 'Signal at or above'))}"><input class="input" type="number" step="any" value="${this._esc(s.at ?? '')}" data-st="at" aria-label="${this._esc(this.t('rules.stepAt', 'Signal at or above'))}"></td>
            <td data-l="${this._esc(this.t('rules.stepValue', 'Ask for'))}"><input class="input" type="number" step="any" value="${this._esc(s.value ?? '')}" data-st="value" aria-label="${this._esc(this.t('rules.stepValue', 'Ask for'))}"></td>
            <td data-l="${this._esc(this.t('rules.stepLabel', 'Label'))}"><input class="input" value="${this._esc(s.label || '')}" data-st="label" aria-label="${this._esc(this.t('rules.stepLabel', 'Label'))}"></td>
            <td data-l="${this._esc(this.t('rules.stepFast', 'Immediate'))}" style="text-align:center;"><input type="checkbox" ${s.fast ? 'checked' : ''} data-st="fast" aria-label="${this._esc(this.t('rules.stepFast', 'Immediate'))}"></td>
            <td><button type="button" class="btn btn-ghost btn-sm" data-action="_removeRow" data-with-el aria-label="${this.t('common.delete', 'Delete')}"><i aria-hidden="true" class="bi bi-x-lg"></i></button></td></tr>`;
    },

    _ruleSchedRow(e = {}) {
        const days = Array.isArray(e.days) ? this._daysText(e.days.map(Number), true) : (e.days ?? 'all');
        const none = !e.params && 'value' in e && e.value === null;
        // what the row cannot show (a key a hand-written entry carries) rides along
        const extra = Object.fromEntries(Object.entries(e).filter(([k]) => !['days', 'at', 'value', 'params', 'label'].includes(k)));
        const shown = e.params ? Object.entries(e.params).map(([k, v]) => `${k}=${v}`).join(', ') : (none ? '' : (e.value ?? ''));
        return `<tr data-extra="${this._esc(JSON.stringify(extra))}">
            <td data-l="${this._esc(this.t('rules.schedDays', 'Days'))}"><input class="input" value="${this._esc(days)}" data-sc="days" aria-label="${this.t('rules.schedDays', 'Days')}" placeholder="Mon-Fri"></td>
            <td data-l="${this._esc(this.t('rules.schedAt', 'From'))}"><input class="input" type="time" value="${this._esc(this._ruleHHMM(e.at))}" data-sc="at" aria-label="${this.t('rules.schedAt', 'From')}"></td>
            <td data-l="${this._esc(this.t('rules.stepValue', 'Ask for'))}"><input class="input" value="${this._esc(String(shown))}" data-sc="value" ${none ? 'disabled' : ''} aria-label="${this.t('rules.stepValue', 'Ask for')}" placeholder="25 ${this._esc(this.t('rules.orParams', 'or value=25, ramp_s=10'))}"></td>
            <td data-l="${this._esc(this.t('rules.noOpinionShort', 'No opinion'))}" style="text-align:center;"><input type="checkbox" data-sc="none" ${none ? 'checked' : ''} ${this._act('_ruleRowNoOpinion', [], { el: true, on: 'change' })} aria-label="${this._esc(this.t('rules.noOpinion', 'No opinion — a lower layer decides'))}"></td>
            <td data-l="${this._esc(this.t('rules.stepLabel', 'Label'))}"><input class="input" value="${this._esc(e.label || '')}" data-sc="label" aria-label="${this.t('rules.stepLabel', 'Label')}"></td>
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
        // named before it is sent: what it writes, on which units, what was last read
        // of them and when, in which unit and between which bounds
        await this._loadRules(true);
        const r = (this._rules || []).find(x => x.id === id), a = r?.asks || {}, at = this._rulesAt ?? this._mono(), cut = t('rules.forceCut', 'A higher value is cut to it.');
        // the ceiling this form shows goes with the value: with another one by now nothing is sent, and it is asked again (R02)
        let top = this._ruleCeiling(r)?.max ?? null, says = top === null ? '' : `${this._ruleCeilingSays(r)} ${cut}`;
        const url = `/api/rules/${encodeURIComponent(id)}/force`;
        const units = Object.entries(r?.live?.units || {});
        const read = ([dev, u]) => (u.actual == null || u.actual_age_s == null
            ? t('rules.forceNotRead', '{unit}: what it holds is not known', { unit: this._devName(dev) })
            : () => t('rules.forceRead', '{unit}: last read {value}, {ago}', { unit: this._devName(dev), value: this._ruleHas(r, u.actual), ago: this._ago(u.actual_age_s + Math.max(0, this._mono() - at)) }));
        await this.askValues({
            title: t('rules.forceTitle', 'Force {name}', { name: r?.label || id }),
            message: t('rules.forceHint', 'Ask for a value for a while (run for an hour), then the rule decides again'),
            details: [r ? t('rules.forceOn', 'It writes to {target}', { target: this._ruleTargetSaid(r) }) : '',
                ...units.map(read),
                r ? () => says || t('rules.forceNoCeiling', 'No ceiling is set: the value goes out as typed.') : '',
                r ? this._ruleQuiet(r) : ''].filter(Boolean),
            fields: [
                (a.allowed || []).length ? { name: 'value', kind: 'select', label: t('rules.forceAsk', 'Value'), options: [{ value: '', label: '—' }, ...a.allowed.map(v => ({ value: String(v), label: this._ruleVal(r, v) }))] }
                    : { name: 'value', label: t('rules.forceAsk', 'Value'), unit: a.unit, min: a.min, max: a.max },
                { name: 'minutes', label: t('rules.forceMinutes', 'For how many minutes'), unit: 'min', min: 1, max: 1440, step: 1, initial: 60,
                },
            ],
            confirmLabel: t('rules.forceGo', 'Force'),
            submit: async v => {
                try { await this._ruleOp(url, { value: Number(v.value), seconds: v.minutes * 60, ceiling: top }, 'POST', this._ruleSeen(r)); return null; }
                catch (e) {
                    if (e.status !== 409 || e.detail?.ceiling === undefined) return e.message;
                    top = e.detail.ceiling;
                    says = top === null ? '' : `${t('rules.ceilingNow', 'Ceiling in force now: {v} at most.', { v: this._ruleVal(r, top) })} ${cut}`;
                    const p = { v: this._ruleVal(r, e.detail.effective), top: top === null ? '' : this._ruleVal(r, top) };
                    return top === null ? t('rules.forceTopGone', 'Not sent: the ceiling was removed meanwhile. Now {v} would go out. Press again to force it.', p)
                        : t('rules.forceTopNew', 'Not sent: the ceiling is {top} now, so {v} would go out. Press again to force it.', p);
                }
            },
        });
        await this._loadRules();
        this._ruleAfterTurn(id);
    },

    _ruleForced(r) { return Object.values(r?.live?.units || {}).some(u => this._ruleLeft(u, 'forced') > 0); },

    _ruleForceEnds(r) { return Math.max(0, ...Object.values(r?.live?.units || {}).filter(u => this._ruleLeft(u, 'forced') > 0).map(u => u.forced.until)); },

    // a force set earlier goes out as soon as the rule may write
    _ruleForcedSays(r) {
        const u = Object.values(r?.live?.units || {}).find(x => this._ruleLeft(x, 'forced') > 0);
        if (!u) return '';
        const p = { at: this._ruleClock(u.forced.until), v: this._ruleAsk1(r, u.forced.params), top: this._ruleForceCut(r, u) };
        if (this._ruleLeft(u, 'paused') > 0) return this.t('rules.forcedPaused', 'It is forced to {v} until {at}, and paused until {end}: nothing is sent while the pause lasts.', { ...p, end: this._ruleClock(u.paused_until) });
        return p.top ? this.t('rules.forcedCut', 'It is forced to {v} until {at}, but its ceiling cuts that: it sends {top}, not what it decides.', p)
            : this.t('rules.forcedFirst', 'It is forced: until {at} it sends {v}, not what it decides.', p);
    },

    // the operator's ceiling in force, as the engine judges it: on a rule with steps it outlives its time
    // until the signal is under the release
    _ruleCeiling(r) {
        const u = Object.values(r?.live?.units || {}).find(x => x.clamp);
        return u && (!u.clamp.expires_at || this._ruleLeft(u, 'clamp') > 0 || r.kind === 'steps') ? u.clamp : null;
    },

    _ruleCeilingSays(r) {
        const c = this._ruleCeiling(r);
        return !c ? '' : c.expires_at ? this.t('rules.ceilingUntil', 'Ceiling in force until {at}: {v} at most.', { v: this._ruleVal(r, c.max), at: this._ruleClock(c.expires_at) })
            : this.t('rules.ceilingOpen', 'Ceiling in force until it is cleared: {v} at most.', { v: this._ruleVal(r, c.max) });
    },

    // what a force comes to under that ceiling; '' when it is not cut (F05)
    _ruleForceCut(r, u) {
        const v = u.forced?.params?.[r.asks?.param], top = u.clamp && this._ruleCeiling(r)?.max;
        return typeof v === 'number' && typeof top === 'number' && v > top ? this._ruleVal(r, top) : '';
    },

    // the force and the pause that stand on its units now, in words
    _ruleStanding(r) { return [...new Set(Object.values(r?.live?.units || {}).flatMap(u => this._ruleStands(r, u)))].join('; '); },

    // the gateway ended nothing, because another one stands there by now: read again, and said
    async _ruleNotEnded(id, e) {
        if (e.status !== 409 || !e.detail?.now) return e.message;
        const was = this._rules;
        await this._loadRules();
        const now = this._rules === was ? '' : this._ruleStanding((this._rules || []).find(x => x.id === id));
        return now ? this.t('rules.endOther', 'Not ended: it changed meanwhile. Now it is {what}.', { what: now }) : e.message;
    },

    // It ends the force or the pause this page shows, and no other (R01). What is left of the two is said.
    async _ruleEnd(id, kind, send, said) {
        const r = (this._rules || []).find(x => x.id === id), name = r?.label || id;
        try { await send(r?.live?.[`${kind}_id`] || ''); } catch (e) {
            this.showToast(e.detail?.now ? 'warning' : 'error', name, await this._ruleNotEnded(id, e));
            return;
        }
        await this._loadRules();
        const left = this._ruleStanding((this._rules || []).find(x => x.id === id));
        this.showToast('success', name, left ? said(left) : said());
    },

    async endRuleForce(id) {
        await this._ruleEnd(id, 'force', seen => this._ruleOp(`/api/rules/${encodeURIComponent(id)}/force?seen=${encodeURIComponent(seen)}`, null, 'DELETE'),
            what => (what ? this.t('rules.forceEndedStill', 'The force has ended. Now it is {what}.', { what }) : this.t('rules.forceEnded', 'The force has ended: the rule decides again.')));
        this._ruleAfterTurn(id);
    },

    async endRulePause(id) {
        await this._ruleEnd(id, 'pause', seen => this._ruleOp(`/api/rules/${encodeURIComponent(id)}/override`, { seconds: 0, seen }),
            what => (what ? this.t('rules.pauseEndedStill', 'The pause has ended. Now it is {what}.', { what }) : this.t('rules.pauseEnded', 'The pause has ended: the rule decides again.')));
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
        this._ruleMarkRequired(k);
    },

    // what each kind of rule is refused without (control/rules.py)
    _ruleMarkRequired(kind) {
        const own = { steps: ['rlSignal', 'rlRelease'], condition: ['rlWhen', 'rlThen'], schedule: [],
                      trim: ['rlTrimSignal', 'rlTrimAbove', 'rlTrimBelow', 'rlTrimStep', 'rlTrimMin', 'rlTrimMax'] };
        this._markRequired(Object.values(own).flat(), false);
        this._markRequired(['rlId', 'rlKind', 'rlTarget', 'rlCommand', ...(own[kind] || [])]);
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
    // every key the editor renders — removed from the stored rule before the
    // form writes them back, so clearing a field clears it; the keys the form
    // never shows (target extras, a schedule row's extras) ride along
    _RULE_FORM_KEYS: ['label', 'kind', 'layer', 'priority', 'params', 'stale_after_s', 'on_stale', 'on_disable',
                      'off_value', 'signal', 'signal_unit', 'steps', 'release_below', 'normal', 'when', 'release',
                      'then', 'else', 'schedule', 'above', 'below', 'step', 'gain', 'min', 'max', 'start',
                      'resume_on_boot', 'step_down_margin', 'keep_on_while'],
    _RULE_TIMING_KEYS: ['every_s', 'debounce', 'min_interval_s', 'reassert_s', 'for_s', 'off_for_s', 'min_on_s', 'min_off_s',
                        'max_on_s', 'max_starts_per_h', 'boot_wait_s', 'urgent_retries', 'step_down_hold_s', 'keep_on_max_s'],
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
        if ((v('rlKeepOn') || '').trim()) out.keep_on_while = v('rlKeepOn').trim();
        if ((v('rlKeepMax') || '').trim() !== '') out.timing.keep_on_max_s = this._ruleNum(v('rlKeepMax'), lbl('rlKeepMax'), errors);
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

    // what the active view holds, as one text
    _ruleDraft() {
        if (this._ruleEdit?.view === 'yaml') return document.getElementById('rlYaml')?.value ?? '';
        const errs = this._ruleFormErrors, draft = this._ruleCanon(this._ruleFromForm());
        this._ruleFormErrors = errs;
        return draft;
    },

    // a verdict is of the draft it was asked for: it goes with the first change, and the
    // answer to an older question is not painted (F14)
    _ruleVerdictGone() {
        const ed = this._ruleEdit;
        if (!ed) return;
        ed.checked = null;
        for (const id of ['rlPreview', 'rlYamlCheck']) { const out = document.getElementById(id); if (out) out.textContent = ''; }
    },

    _ruleVerdictCheck() {
        if (this._ruleEdit?.checked != null && this._ruleDraft() !== this._ruleEdit.checked) this._ruleVerdictGone();
    },

    async previewRule() {
        this._ruleVerdictGone();
        const out = document.getElementById('rlPreview');
        const body = this._ruleFromForm();
        if (this._ruleFormErrors.length) {
            out.innerHTML = `<span style="color:var(--danger-text);">${this._esc(this._ruleFormErrors.join(' · '))}</span>`;
            return;
        }
        await this._ruleCheckInto(out, body);
    },

    // the YAML view's Check: the same as the form's preview, on the YAML
    async checkRuleYaml() {
        this._ruleVerdictGone();
        const out = document.getElementById('rlYamlCheck'), ed = this._ruleEdit || {}, asked = ed.checked = this._ruleDraft();
        let body = null;
        try { body = await this._ruleYamlRule(); } catch (e) { if (ed.checked !== asked) out.textContent = ''; }
        if (!body || ed.checked !== asked) return;       // refused, said there; or typed in meanwhile
        await this._ruleCheckInto(out, body);
    },

    // Check = the save's own checks with nothing stored (?dry_run=true: the
    // armed-target lock, the command's bounds, the tuning ranges — exactly
    // what Save would refuse), then what the rule would see and want now
    async _ruleCheckInto(out, body) {
        const t = (k, d) => this.t(k, d);
        const ed = this._ruleEdit || {}, id = ed.id, asked = ed.checked = this._ruleDraft(), old = () => this._ruleEdit !== ed || ed.checked !== asked;
        let would;
        try {
            would = id ? await this._ruleOp(`/api/rules/${encodeURIComponent(id)}?dry_run=true`, body, 'PUT')
                       : await this._ruleOp('/api/rules?dry_run=true', body);
        } catch (e) {
            if (old()) return;
            const errs = Array.isArray(e.detail?.errors) ? e.detail.errors : [e.message];
            out.innerHTML = `<span style="color:var(--danger-text);">${this._esc(errs.map(x => this._ruleErrText(x)).join(' · '))}</span>`;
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
            if (old()) return;
            if (p.errors) { out.innerHTML = `<span style="color:var(--danger-text);">${this._esc(p.errors.map(e => this._ruleErrText(e)).join(' · '))}</span>`; return; }
            const units = Object.entries(p.units || {}).map(([d, u]) => `${d}: ${u.actual ?? '—'}`).join(', ');
            const ins = p.inputs || [];
            // "no signal" says why when the formula names what is not here
            const sig = p.signal == null
                ? (ins.length ? `${t('rules.noSignal', 'no signal')}: ${this._ruleInputText(ins[0])}` : t('rules.noSignal', 'no signal'))
                : this._fmtSig(p.signal);
            out.innerHTML = (verdict ? `<span data-rl-check-ok style="display:block;color:var(--success-text,#1e7e34);">${this._esc(verdict)}</span>` : '')
                + this._ruleInputsHtml(ins, 'warn') + this._esc(`${t('rules.now', 'Now')}: ${sig} → ${this._ruleState(p.state)}, ${t('rules.want', 'Want')} ${this._ruleAsks(would, p.want)}${units ? ` · ${t('rules.actual', 'Actual')} ${units}` : ''}${p.stale ? ` · ${t('rules.staleNow', 'stale')}` : ''}`);
        } catch (e) { if (!old()) out.innerHTML = `<span style="color:var(--danger-text);">${this._esc(this._ruleErrText(e.message))}</span>`; }
    },

    // Save, from either view: one path (ADR-0051) — the same "nothing
    // changed", armed confirmation, PUT/POST, release toast and inputs warning
    async saveRule() {
        const fb = document.getElementById('ruleFeedback');
        // the editor this save began in: closed, or opened on another rule while the gateway answers, it saves nothing
        const ed = this._ruleEdit || {}, left = () => (this._ruleEdit || ed) !== ed || document.getElementById('ruleModal')?.classList.contains('active') === false;
        const body = await this._ruleBodyFromView();
        if (!body || left()) return;                          // refused, said where it was typed
        if (!body.id) { fb.textContent = this.t('rules.needId', 'Rule ID is required.'); return; }
        this._ruleTuneErrors(null);
        const prev = ed.id ? (this._rules || []).find(x => x.id === ed.id) : null;
        const canon = o => this._ruleCanon(o);
        // nothing changed: the stored rule, or what the untouched form sent
        if (prev && (canon(body) === canon(prev.raw || {}) || canon(body) === ed.loaded)) { this.closeModal('ruleModal'); return; }
        if (prev && prev.mode === 'armed' && prev.enabled !== false) {
            // an armed rule's new settings act at once: say so, and say it
            // louder when a value it asked for becomes "no opinion"
            const old = prev.raw || {};
            const lost = this._ruleLost(old, body);
            // the draft is judged first, and it is the draft that is named: the
            // stored rule may drive another device (ADR-0087)
            let dry;
            try { dry = await this._ruleOp(`/api/rules/${encodeURIComponent(prev.id)}?dry_run=true`, body, 'PUT',
                                                 ed.etag ? { 'If-Match': ed.etag } : {}); }
            catch (e) {
                if (left()) return;
                if (e.status === 412) { await this._ruleConflict(e.detail || {}); return; }
                this._ruleFeedbackErrors(Array.isArray(e.detail?.errors) ? e.detail.errors : [e.message]);
                this._ruleTuneErrors(e.detail?.fields);
                return;
            }
            if (left()) return;
            const next = { ...body, asks: dry.asks };
            // compared with the stored rule and with what the untouched form
            // sends (its defaults written out): the shorter list is the person's
            const changes = [old, JSON.parse(ed.loaded || 'null')].filter(Boolean)
                .map(o => this._ruleChanges(o, next)).sort((x, y) => x.length - y.length)[0];
            let msg = this._ruleArmedSays(next, dry, body);
            if (lost) msg += '\n\n' + lost;
            if (!await this.confirmAction({
                title: this.t('rules.armedSaveTitle', 'Save an armed rule'),
                message: msg, details: changes.length ? changes : [this.t('rules.changedOther', 'The change is in the way the rule is written.')], confirmLabel: this.t('common.save', 'Save'), careful: true,
            }) || left()) return;
        }
        let d;
        try {
            if (ed.id) d = await this._ruleArmOp(`/api/rules/${encodeURIComponent(ed.id)}`, body, 'PUT',
                                                                       ed.etag ? { 'If-Match': ed.etag } : {});
            else d = await this._ruleArmOp('/api/rules', body);
            if (!d) return;
        } catch (e) {
            if (left()) { this._opError(this.t('nav.rules', 'Rules'), e); return; }
            if (e.status === 412) { await this._ruleConflict(e.detail || {}); return; }
            this._ruleFeedbackErrors(Array.isArray(e.detail?.errors) ? e.detail.errors : [e.message]);
            this._ruleTuneErrors(e.detail?.fields);
            return;
        }
        if (prev) this._toastReleasing(prev, d.releasing, d.release_warning, false, d.release_why);
        // advisory, never a refusal (ADR-0059): saved, and told what to watch
        if (Array.isArray(d.warnings) && d.warnings.length)
            this.showToast('warning', this.t('rules.savedWarnTitle', 'Saved — please check'), d.warnings.join('\n'));
        // a new rule starts in shadow, and those are folded: the one just made is in sight
        if (!ed.id && d.rule?.target) (this._rulesOpen = this._rulesOpen || new Set()).add(this._ruleTargetText(d.rule));
        this._loadRules();
        if (left()) return;
        const ins = d.rule?.inputs || [];
        // the editor may stay open: what it holds now is this save's own version, never one
        // read afterwards, which may be someone else's (RULE-PAGE-25)
        ed.etag = d.etag || null;
        ed.loaded = canon(body);
        if (d.rule?.raw) ed.base = JSON.parse(JSON.stringify(d.rule.raw));
        if (ins.length) {
            // saved, but it reads what is not here: it can only be stale —
            // said, and the editor stays open to fix it
            if (d.rule?.id && !ed.id) {
                // saved under this id: a later edit of the box would be ignored
                ed.id = d.rule.id;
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

    // a value it asked for that nothing will ask for any more: said before the save
    _ruleLost(old, body) {
        return (old.normal && body.normal === null)
            || (old.schedule || []).some((e, i) => e.value !== null && body.schedule?.[i]?.value === null && !body.schedule?.[i]?.params)
            ? this.t('rules.armedNoOpinionConfirm',
                'A value it asked for becomes "no opinion": nothing will ask for it any more, and the target keeps its last value until another rule or an operator sets it.') : '';
    },

    // what saving an armed rule does, from the gateway's own judgement of the draft
    _ruleArmedSays(next, dry, body) {
        return [this.t('rules.armedSaveConfirm', 'This rule is armed: the new settings drive {target} at once.', { target: this._ruleTargetSaid(next) }),
                this._ruleRivals(dry.rivals),
                dry.starts_over ? this.t('rules.startsOver', 'It starts over from the present readings: what it had decided until now is forgotten.') : '',
                dry.starts_over && (body.kind === 'steps' || (body.kind === 'condition' && body.release))
                    ? this.t('rules.startsBetween', 'While they are between its thresholds, it waits for one of them to be crossed.') : '']
            .filter(Boolean).join('\n');
    },

    // two long formulas that differ in one place: that place, with what is around it
    _ruleApart(a, b) {
        a = String(a ?? ''); b = String(b ?? '');
        if (Math.max(a.length, b.length) < 60 || !a || !b) return [a, b];
        let i = 0, j = 0;
        while (i < a.length && a[i] === b[i]) i++;
        while (j < Math.min(a.length, b.length) - i && a[a.length - 1 - j] === b[b.length - 1 - j]) j++;
        // whole words, two of them on each side
        const from = (a.slice(0, i).match(/(?:\S+\s+){0,2}\S*$/) || [''])[0].length, to = (a.slice(a.length - j).match(/^\S*(?:\s+\S+){0,2}/) || [''])[0].length;
        const cut = s => `${i - from > 0 ? '… ' : ''}${s.slice(i - from, s.length - j + to)}${j - to > 0 ? ' …' : ''}`;
        return [cut(a), cut(b)];
    },

    // a key of the stored rule, as the editor calls it
    _ruleKey(k) {
        const words = { 'timing.min_on_s': 'minimum run time (s)', 'timing.min_off_s': 'minimum rest (s)', 'timing.max_on_s': 'longest run (s)', 'timing.max_starts_per_h': 'starts an hour, at most',
                        'timing.keep_on_max_s': 'a stop waits at most (s)', keep_on_while: 'a stop waits while', 'timing.min_interval_s': 'pause between commands (s)', 'timing.for_s': 'must hold for (s)',
                        'timing.off_for_s': 'its end must hold for (s)', 'timing.debounce': 'readings in a row', 'timing.every_s': 'decides every (s)', on_stale: 'without fresh readings',
                        stale_after_s: 'readings are old after (s)', label: 'name', priority: 'priority', layer: 'layer', release_below: 'back to normal under' };
        return Object.hasOwn(words, k) ? this.t('rules.k.' + k.replace('timing.', ''), words[k]) : k;
    },

    // what a save changes, old → new: the main fields in words, any other by its key — never left out
    _ruleChanges(old, next) {
        const t = (k, d) => this.t(k, d), r = next, line = (a, b) => `${a} → ${b}`, out = [];
        const put = (label, a, b) => { if (a !== b) { const [x, y] = this._ruleApart(a, b); out.push(`${label}: ${line(x || '—', y || '—')}`); } };
        const steps = x => (x.steps || []).map(s => `${s.label ? s.label + ' ' : ''}≥ ${s.at}: ${this._ruleVal(r, s.value)}${s.fast ? ` (${t('rules.fast', 'fast')})` : ''}`).join(', ');
        const want = x => x ? this._ruleAsks(r, x.params || x) : '';
        put(t('rules.target', 'Target'), this._ruleTargetText(old), this._ruleTargetText(next));
        put(t('rules.when', 'When'), old.when || '', next.when || '');
        put(t('rules.until', 'until'), old.release || '', next.release || '');
        put(t('rules.whenTrue', 'when true'), want(old.then), want(next.then));
        put(t('rules.whenFalse', 'when false'), want(old.else), want(next.else));
        put(t('rules.signal', 'Signal'), old.signal || '', next.signal || '');
        put(t('rules.stepsLine', 'Steps'), steps(old), steps(next));
        put(t('rules.schedule', 'Schedule'), old.schedule ? this._scheduleLine({ ...old, asks: r.asks, when: '' }) : '', next.schedule ? this._scheduleLine({ ...next, when: '' }) : '');
        const said = /^(id|mode|enabled|when|release|signal|asks\..*|target\.(device|endpoint|group|command)|(then|else)\..*|(steps|schedule)\.\d+\.(label|at|value|fast|days|params\..*))$/;
        const flat = (o, pre = '') => Object.entries(o || {}).flatMap(([k, v]) => v && typeof v === 'object' && (!Array.isArray(v) || v.some(x => x && typeof x === 'object')) ? flat(v, `${pre}${k}.`) : [[pre + k, v]]);
        const a = new Map(flat(old)), b = new Map(flat(next));
        for (const k of new Set([...a.keys(), ...b.keys()])) {
            if (said.test(k)) continue;
            const x = JSON.stringify(a.get(k)) ?? '', y = JSON.stringify(b.get(k)) ?? '';
            if (x !== y) { const [p, q] = this._ruleApart(x, y); out.push(`${this._ruleKey(k)}: ${line(p || '—', q || '—')}`); }
        }
        return out;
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
                    <td class="field-hint">${(x.errors || []).map(e => this._esc(e)).join('<br>')}${(x.inputs || []).length ? `<div data-rule-import-inputs style="color:var(--warning-text);">${(x.inputs || []).map(p => this._esc(this._ruleInputText(p))).join('<br>')}</div>` : ''}</td></tr>`;
            }).join('')}</tbody></table>`;
    },
});
