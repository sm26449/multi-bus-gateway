/* Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
 * Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>
 * SPDX-License-Identifier: AGPL-3.0-or-later
 */
// quick actions — augments JanitzaMonitor.prototype (ADR-0080 B)
//
// Named presses on the Actions page, and the window that defines them. The dashboard has the
// tiles that ask to be there too, and one line for each action that is active. What is shown is
// what the gateway knows (/api/quick-actions): the lease or the sequence that runs, never "it
// was pressed".
Object.assign(JanitzaMonitor.prototype, {

    _QA_COLORS: ['teal', 'green', 'blue', 'violet', 'amber', 'orange', 'red', 'slate'],
    // shown before anything is searched: what a plant is usually told
    _QA_ICONS: ['lightning', 'lightning-charge', 'battery-charging', 'battery-full', 'battery-half', 'battery', 'plug', 'ev-station',
        'sun', 'moon-stars', 'slash-circle', 'power', 'play-circle', 'pause-circle', 'stop-circle', 'arrow-repeat',
        'thermometer-half', 'thermometer-high', 'snow', 'fire', 'fan', 'droplet', 'water', 'moisture',
        'house', 'building', 'lightbulb', 'speedometer2', 'sliders', 'graph-up-arrow', 'graph-down-arrow', 'arrow-down-circle',
        'arrow-up-circle', 'box-arrow-up', 'box-arrow-in-down', 'shield-check', 'alarm', 'clock', 'calendar-check', 'tools'],

    _qaColorName(c) {
        return { teal: this.t('qa.c.teal', 'Teal'), green: this.t('qa.c.green', 'Green'), blue: this.t('qa.c.blue', 'Blue'),
                 violet: this.t('qa.c.violet', 'Violet'), amber: this.t('qa.c.amber', 'Amber'), orange: this.t('qa.c.orange', 'Orange'),
                 red: this.t('qa.c.red', 'Red'), slate: this.t('qa.c.slate', 'Grey') }[c] || c;
    },

    initQuick() {
        if (!document.getElementById('quickActions') || this._qaTimer) return;
        this.refreshQuick();
        this._qaTimer = setInterval(() => { if (document.visibilityState === 'visible') this.refreshQuick(); }, 4000);
        // the time left goes on between two readings
        this._qaTick = setInterval(() => {
            if (document.visibilityState === 'visible' && (this._qa || []).some(a => a.state === 'active' || a.holding)) this.renderQuick();
        }, 1000);
    },

    renderActionsPage() {
        this.renderQuick();
        this.refreshQuick();
    },

    async refreshQuick() {
        if (!['actions', 'dashboard'].includes(this.currentPage) && !this._qaOpen()) return;
        if (this._qaBusy) return;
        this._qaBusy = true;
        try {
            const d = await this._getJson('/api/quick-actions', 8000);
            this._qaSayChanges(this._qa, d.quick_actions);
            this._qa = d.quick_actions;
            this._qaError = d.error || '';
            this._qaAt = Date.now();
            this._qaLost = false;
        } catch (e) { this._qaLost = true; } finally { this._qaBusy = false; }
        this.renderQuick();
    },

    _qaOpen() { return !!document.getElementById('quickModal')?.classList.contains('active') && !!this._qm && !this._qe; },

    // what changed since the last reading, for who does not see the tiles
    _qaSayChanges(was, now) {
        if (!was) return;
        const old = new Map(was.map(a => [a.id, a.state])), held = new Set(was.filter(a => a.holding).map(a => a.id)), said = [];
        now.forEach(a => {
            if (held.has(a.id) && !a.holding) said.push(this.t('qa.say.resumed', '{name}: the rules decide again', { name: a.label }));
            if (!old.has(a.id) || old.get(a.id) === a.state) return;
            said.push(a.state === 'idle' ? (a.readback ? `${a.label}: ${this._qaLine(a)}` : this.t('qa.say.ended', '{name}: ended', { name: a.label })) : `${a.label}: ${this._qaLine(a)}`);
        });
        if (said.length) document.getElementById('quickLive').textContent = said.join('. ');
    },

    _qaIcon(name) {
        // a name this version's icon set does not have draws nothing: the bolt instead
        return this._qaIconNames().has(name) ? name : 'lightning';
    },

    _qaIconNames() {
        if (this._qaIcons?.size) return this._qaIcons;
        const names = new Set();
        for (const sheet of document.styleSheets) {
            if (!(sheet.href || '').includes('bootstrap-icons')) continue;
            try {
                for (const rule of sheet.cssRules) {
                    const m = /^\.bi-([a-z0-9-]+)::?before$/.exec(rule.selectorText || '');
                    if (m) names.add(m[1]);
                }
            } catch (e) { /* not readable yet */ }
        }
        return (this._qaIcons = names.size ? names : new Set(this._QA_ICONS));
    },

    // what an icon is called in the page's language, and every word it is found by (UI-24): the
    // dictionary lists them by the parts of its English name, "sun soare solar; battery …"
    _qaIconWords(name) {
        if (this._qaWordsOf !== this._lang) {
            this._qaWordsOf = this._lang;
            this._qaWordMap = Object.fromEntries(this.t('qa.f.iconWords', '').split(';').map(x => x.trim().split(/\s+/)).map(([k, ...w]) => [k, w]));
        }
        const parts = name.split('-'), of = p => this._qaWordMap[p] || [];
        return { said: parts.map(p => (this._lang && this._lang !== 'en' && of(p)[0]) || p).join(' '),
                 find: this._foldText([name, ...parts.flatMap(of)].join(' ')) };
    },
    _foldText(s) { return String(s).toLowerCase().normalize('NFD').replace(/\p{M}/gu, ''); },

    _qaValue(p) { return this._cmdValueText(p, p.value); },
    // the values with their words, as the command's own form has them: "Forward (1)", never a bare 1
    _qaWords(list, label, name) {
        const params = Object.fromEntries((list || []).map(p => [p.name, { ...p }]));
        this._cmdExplain([{ name, label, params }], []);
        return Object.values(params);
    },
    // every part of a safe value, named; the device's own timer is said in a line of its own
    _qaSafe(safe, params) {
        const said = this._qaWords(params), of = k => said.find(p => p.name === k), keys = Object.keys(safe || {}).filter((k, i, l) => k !== 'revert_s' || l.length === 1);
        return keys.map(k => { const v = this._qaValue({ ...of(k), value: safe[k] }); return k === 'value' ? v : `${this._labelWord(of(k)?.label || k, k)} ${v}`; }).join(', ');
    },

    // what it does, in one line: "Set point: 3000 W for 1 h, on GX". A bare number says nothing
    _qaDoes(a) {
        if (a.kind === 'sequence') return this.t('qa.sequence', 'Sequence');
        const vals = this._qaWords(a.writes, a.command_label, a.command).filter((p, i) => i === 0 || p.name === 'value').map(p => this._qaValue(p));
        const name = a.command_label ? this._labelWord(a.command_label, a.command) : '', v = a.type === 'switch' ? '' : vals[vals.length - 1] || '';
        const what = [name, v].filter(Boolean).join(': '), on = a.devices || [];
        const timed = a.lease_s ? this.t('qa.for', '{what} for {time}', { what, time: this._span(a.lease_s) }).trim() : what;
        return !on.length ? timed : this.t('qa.on', '{what}, on {where}', { what: timed, where: on.length > 2 ? this.tn('qa.nDevices', on.length, '{n} devices') : on.join(', ') });
    },

    // a switch: what its device says, or why that is not known
    _qaSwitch(a) {
        const s = a.switch || {};
        return s.on === true ? this.t('qa.sw.on', 'On') : s.on === false ? this.t('qa.sw.off', 'Off')
            : { stale: this.t('qa.sw.stale', 'Not known: the last reading is too old'), mixed: this.t('qa.sw.mixed', 'Some devices are on, some are off'),
                other: this.t('qa.sw.other', 'Not known: the device reads something else than on or off') }[s.why] || this.t('qa.sw.none', 'Not known: the device has not been read');
    },

    _qaLeft(a) {
        if (a.active?.remaining_s == null) return null;
        return Math.max(0, a.active.remaining_s - (Date.now() - (this._qaAt || Date.now())) / 1000);
    },

    _qaProblem(p) {
        const n = { name: p.name || '', device: p.device || '' };
        return { broken: this.t('qa.p.broken', 'Its saved definition has an error: edit it'),
                 params: this.t('qa.p.params', 'Its values are no longer accepted: edit it'),
                 no_safe: this.t('qa.p.noSafe', 'The command has no safe value now, so nothing could end it'),
                 is_safe: this.t('qa.p.isSafe', 'Its value is the safe value now, so there is nothing to end'),
                 device_timer: this.t('qa.p.deviceTimer', 'The device drops the value before the time is over'),
                 no_device: this.t('qa.p.noDevice', 'The device {name} no longer exists', n),
                 no_group: this.t('qa.p.noGroup', 'The group {name} no longer exists', n),
                 no_sequence: this.t('qa.p.noSequence', 'The sequence {name} no longer exists', n),
                 no_command: this.t('qa.p.noCommand', '{device} no longer offers the command {name}', n),
                 command_off: this.t('qa.p.commandOff', 'The command {name} is not enabled on {device}', n),
                 device_off: this.t('qa.p.deviceOff', 'The device {name} is disabled', n) }[p.code] || p.text;
    },

    _qaUnits(ids) { return (ids || []).map(id => (this._devices || []).find(d => d.id === id)?.name || id).join(', '); },

    // why it was not done, short and in the page's language; the technical text is in the question
    // before the next press
    _qaWhy(l) {
        const w = { no_answer: this.t('qa.w.no_answer', 'the device does not answer'), write_failed: this.t('qa.w.write_failed', 'the write did not go through'),
            unsure: this.t('qa.w.unsure', 'sent, but the device did not confirm it'), mismatch: this.t('commands.v.mismatch', 'written, but the device holds another value'),
            safety: this.t('qa.w.safety', 'a safety rule holds the setting now'), owned: this.t('qa.w.owned', 'a rule controls the setting now'),
            hold: this.t('qa.w.hold', 'changed too recently: try again in a moment'), guard: this.t('qa.w.guard', 'the device is not in a state that allows it'),
            locked: this.t('qa.w.locked', 'writing to this device is locked'), writes_off: this.t('qa.w.writes_off', 'writing is off in the settings'),
            not_running: this.t('qa.w.not_running', 'the device is not connected'), no_return: this.t('qa.w.no_return', 'written, but its return could not be set'),
            sequence: this.t('qa.w.sequence', 'the sequence stopped at a step'), busy: this.t('qa.w.busy', 'the sequence or its device is busy'),
            changed: this.t('qa.w.changed', 'what it does changed meanwhile: nothing was sent, look again'), changing: this.t('qa.w.changing', 'it is being changed now'), bus_busy: this.t('qa.w.bus_busy', 'its line was busy, so nothing was sent'),
            mixed: this.t('qa.w.mixed', 'each device for a reason of its own'), gone: this.t('qa.w.gone', 'its target is no longer available') }[l.code]
            || this.t('qa.w.other', 'the command was not carried out');
        return l.of > 1 ? `${w} (${this.t('qa.w.units', '{n} of {of} devices', { n: l.failed, of: l.of })})` : w;
    },

    // sent is not the same as not done: the device may hold the value
    _qaMaybe(l) { return ['unsure', 'mismatch', 'no_return'].includes(l?.code); },
    _qaFailed(l) {
        return this._qaMaybe(l) ? this.t('qa.unsure', 'Not confirmed: {why}', { why: this._qaWhy(l) }) : this.t('qa.failed', 'Failed: {why}', { why: this._qaWhy(l) });
    },

    // between a press or a Stop here and what the gateway says after it. A group is active as soon as
    // one device is: its Stop does not wait for the one that does not answer
    _qaIsSending(a) {
        const s = (this._qaSent || {})[a.id];
        return s ? !(s.press && a.state === 'active' && this._qaAt > s.at) : a.state === 'sending';
    },

    // what the device was read to have since, and how long ago, never what was sent: "the device has 0 Hz (read 4 s ago)".
    // What was confirmed at the press is said with the time of the press
    _qaHas(rb) {
        const rows = rb?.units || [], n = rows.length, late = (Date.now() - (this._qaAt || Date.now())) / 1000;
        const num = u => {
            const p = this._qaWords(u.params).find((x, i, l) => x.name === 'value' || l.length === 1) || (u.params || [])[0];
            return u.plain && p ? this._qaValue({ ...p, value: +u.value.toFixed(3) }) : `${this._labelWord(u.field, u.field)} ${this._fmtNum(u.value, 2)}`;
        };
        const aged = (v, s) => `${v} (${this.t('rules.readAgo', 'read {ago}', { ago: this._ago(Math.max(0, s + late)) })})`, val = u => aged(num(u), u.age_s);
        if (!n) return '';
        const bad = rows.filter(u => u.ok === false), open = rows.filter(u => u.ok == null);
        if (bad.length && ['stopped', 'ended'].includes(rb.what)) return this.t('qa.rb.notSafe', 'not the safe value: {list}', { list: bad.map(u => `${this._qaUnits([u.device])} ${val(u)}`).join(', ') });
        if (bad.length) return n === 1 ? this.t('qa.rb.other', 'the device has {v}, not what was sent', { v: val(bad[0]) })
            : this.t('qa.rb.others', 'not what was sent: {list}', { list: bad.map(u => `${this._qaUnits([u.device])} ${val(u)}`).join(', ') });
        if (n === 1 && open.length && rows[0].why !== 'none' && rows[0].value != null) return this.t('qa.rb.part', 'the device has {v}, the rest of the check is not known', { v: val(rows[0]) });
        if (open.length) {
            const unsaid = open.filter(u => !u.confirmed_at), on = n > 1 ? ` (${this._qaUnits((unsaid.length ? unsaid : open).map(u => u.device))})` : '';
            if (!unsaid.length) {
                const t = { t: this._ruleClock(open[0].confirmed_at) };
                return (open.some(u => u.why === 'silent') ? this.t('qa.rb.confirmedOld', 'confirmed at {t}, no recent reading', t) : this.t('qa.rb.confirmed', 'confirmed at {t}', t)) + on;
            }
            return ({ wait: this.t('qa.rb.wait', 'waiting for the device to be read'), silent: this.t('qa.rb.silent', 'the device did not confirm it') }[unsaid[0].why]
                || this.t('qa.rb.none', 'this command is not read back')) + on;
        }
        const said = aged([...new Set(rows.map(num))].join(' / '), Math.max(...rows.map(u => u.age_s)));
        return n === 1 ? this.t('qa.rb.has', 'the device has {v}', { v: said }) : this.t('qa.rb.have', 'the {n} devices have {v}', { n, v: said });
    },

    // once it is over, for a while: when, and what the device has
    _qaOver(a) {
        const rb = a.readback, p = { t: this._ruleClock(rb.at) };
        const head = rb.what === 'stopped' ? this.t('qa.rb.stopped', 'Stopped at {t}', p) : rb.what === 'sent' ? this.t('qa.rb.sent', 'Sent at {t}', p) : this.t('qa.rb.ended', 'Ended at {t}', p);
        return [head, this._qaHas(rb)].filter(Boolean).join(', ');
    },

    // the state, in words
    _qaLine(a) {
        if (this._qaIsSending(a)) return this.t('qa.sending', 'Sending…');
        if (a.state === 'active') {
            if (a.active.returning) return this.t('qa.returning', 'Ending: the safe value is not confirmed yet');
            const left = this._qaLeft(a);
            const s = left == null ? this.t('qa.running', 'Running, step {n} of {of}', { n: a.active.step, of: a.active.steps })
                : this.t('qa.active', 'Active, {time} left', { time: this._span(left) });
            if (a.sending) return a.kind === 'group' ? `${s}. ${this.t('qa.sendingRest', 'Still sending to the other devices')}` : s;
            return a.last?.status === 'failed' ? `${s}. ${this._qaFailed(a.last)}`
                : a.last?.status === 'taken_over' ? `${s}. ${this.t('qa.takenUnits', 'Ended early on {list}', { list: this._qaUnits(a.last.taken) })}` : s;
        }
        if (a.problem) return this._qaProblem(a.problem);
        if (a.type === 'switch') return [this._qaSwitch(a), a.state === 'failed' ? this._qaFailed(a.last) : '', this._qaHeld(a)].filter(Boolean).join('. ');
        if (a.state === 'failed') return this._qaFailed(a.last);
        if (a.last?.status === 'taken_over') return this.t('qa.takenOver', 'Ended early: something else wrote this');
        if (a.readback && a.state === 'idle') return this._qaOver(a);
        return this._qaDoes(a);
    },

    // the rules a switch paused, and for how long still
    _qaHeld(a) {
        if (!a.holding) return '';
        const left = Math.max(0, a.holding.remaining_s - (Date.now() - (this._qaAt || Date.now())) / 1000);
        return this.t('qa.held', 'Rules paused for {time} more: {list}', { time: this._span(left), list: a.holding.rules.join(', ') });
    },

    _qaTile(a, preview) {
        const sending = !preview && this._qaIsSending(a), on = a.state === 'active' && !sending, sw = a.type === 'switch';
        const state = sending ? 'sending' : a.problem && !on ? 'gone' : a.state;
        const looks = !preview && document.body.classList.contains('role-viewer');
        const off = preview || looks || !!a.problem || !!this._cmdNoCredential(), wait = sending || (!preview && a.sending);     // wait: it keeps the keyboard's place
        const mark = sending ? '<span class="qa-spin" aria-hidden="true"></span>'
            : `<i aria-hidden="true" class="bi bi-${this._esc(this._qaIcon(a.icon))}"></i>`;
        const sign = state === 'failed' || state === 'gone' ? '<i aria-hidden="true" class="bi bi-exclamation-triangle"></i> ' : '';
        const line = this._qaLine(a), known = sw && typeof a.switch?.on === 'boolean', isOn = known && a.switch.on;
        // beside the state: what Stop will write, or what the button or the switch acts on
        const safe = on && !sw && !a.active?.returning && a.safe ? this._qaSafe(a.safe, a.writes) : '';
        const has = on && !a.active?.returning && a.readback ? this._qaHas(a.readback) : '';
        const more = preview && !a.command_label ? '' : safe || has ? [has && has[0].toLocaleUpperCase() + has.slice(1), safe && this.t('qa.stopWrites', 'Stop writes {safe}', { safe })].filter(Boolean).join('. ') : line !== this._qaDoes(a) && !a.problem ? this._qaDoes(a) : '';
        const title = this._esc([line, a.last?.status === 'failed' ? a.last.reason : ''].filter(Boolean).join('\n'));
        const inner = `<span class="qa-chip">${mark}</span>
                <span class="qa-text"><span class="qa-name">${this._esc(a.label)}</span><span class="qa-line">${sign}${this._esc(line)}</span>${more ? `<span class="qa-more">${this._esc(more)}</span>` : ''}</span>`;
        const go = (attrs, extra = '') => `<button type="button" class="qa-go" ${attrs}${off ? ' disabled' : wait ? ' aria-disabled="true"' : ''} title="${title}">${inner}${extra}</button>`;
        const still = `<div class="qa-go qa-still" title="${title}">${inner}</div>`;
        const press = d => (preview ? 'tabindex="-1"' : this._act('quickPress', d ? [a.id, d] : [a.id]));
        const one = (d, word) => `<button type="button" class="btn btn-ghost btn-sm" data-key="${d}" ${press(d)}${off || wait ? ' disabled' : ''} aria-label="${this._esc(`${word}: ${a.label}`)}">${this._esc(word)}</button>`;
        // active: the only thing to press is Stop. A switch whose state is not known is told which way, never "the other"
        const held = sw && !preview && a.holding;
        const body = (sw ? (known || a.problem || preview ? go(`role="switch" aria-checked="${isOn}" ${press(isOn ? 'off' : 'on')}`, `<span class="qa-rail${isOn ? ' on' : ''}" aria-hidden="true"></span>`)
                : `${still}<div class="qa-two">${one('on', this.t('qa.sw.turnOn', 'Turn on'))}${one('off', this.t('qa.sw.turnOff', 'Turn off'))}</div>`)
            : on && !preview ? still + (this.currentPage === 'actions' ? this._qaStopBtn(a, looks || this._cmdNoCredential()) : '') : go(press()))
            + (held && !looks ? `<div class="qa-two"><button type="button" class="btn btn-ghost btn-sm" data-key="resume" ${this._act('quickStop', [a.id])}${wait ? ' disabled' : ''} aria-label="${this._esc(`${this.t('qa.resume', 'Resume the rules now')}: ${a.label}`)}"><i aria-hidden="true" class="bi bi-play-fill"></i> ${this._esc(this.t('qa.resume', 'Resume the rules now'))}</button></div>` : '');
        return `<div class="qa-tile qa-c-${this._esc(a.color)} qa-${state}${isOn ? ' qa-ison' : ''}${sw && !known && !a.problem && !preview || held ? ' qa-ask' : ''}${!preview && this._cmdNoCredential() ? ' qa-shut' : ''}" data-key="${this._esc(a.id)}" data-qa="${this._esc(a.id)}">
            ${body}
        </div>`;
    },

    // one line on the dashboard while it is active or its end is not confirmed, whatever its option says
    _qaNow(a) {
        const looks = document.body.classList.contains('role-viewer'), sending = this._qaIsSending(a), ending = a.active?.returning;
        return `<div class="qa-now qa-c-${this._esc(a.color)}${ending ? ' qa-ending' : ''}" data-key="now-${this._esc(a.id)}" data-now="${this._esc(a.id)}">
            <span class="qa-chip"><i aria-hidden="true" class="bi bi-${ending ? 'exclamation-triangle' : this._esc(this._qaIcon(a.icon))}"></i></span>
            <span class="qa-text"><a class="qa-name" href="#/actions">${this._esc(a.label)}</a><span class="qa-line">${this._esc([this._qaLine(a), !sending && !ending && a.readback ? this._qaHas(a.readback) : ''].filter(Boolean).join(', '))}</span></span>
            ${looks ? '' : this._qaStopBtn(a, sending || this._cmdNoCredential())}
        </div>`;
    },

    _qaStopBtn(a, off) {
        return `<button type="button" class="btn btn-ghost btn-sm qa-stop" ${this._act('quickStop', [a.id])}${off ? ' disabled' : ''} aria-label="${this._esc(this.t('qa.stopName', 'Stop {name}', { name: a.label }))}"><i aria-hidden="true" class="bi bi-stop-fill"></i> ${this._esc(this.t('qa.stop', 'Stop'))}</button>`;
    },

    _qaGroups(rows) {
        // those without a group come first: under another group they would read as part of it
        const groups = new Map(rows.some(a => !a.group) ? [['', []]] : []);
        rows.forEach(a => groups.set(a.group || '', [...(groups.get(a.group || '') || []), a]));
        return [...groups].map(([g, list]) => `<div class="qa-set" data-key="g-${this._esc(g)}">${g ? `<h3 class="qa-group">${this._esc(g)}</h3>` : ''}<div class="qa-grid">${list.map(a => this._qaTile(a)).join('')}</div></div>`).join('');
    },

    // what the reader must know about what is shown
    _qaNotes() {
        // nobody can press without it: said before the press, as the device's own Write button says it (F16)
        const shut = this._qa?.length && !document.body.classList.contains('role-viewer') ? this._cmdNoCredential() : '';
        const late = this._qaLost && this._qa && Date.now() - (this._qaAt || 0) > 15000;
        return (shut ? `<div class="eo-note eo-warn" data-key="shut">${this._isAdminView() ? `<a href="#/config/security">${this._esc(shut)}</a>` : this._esc(shut)}</div>` : '') + (late ? `<div class="eo-note eo-warn">${this._esc(this.t('qa.late', 'The gateway does not answer: this is the last known state.'))}</div>` : '')
            + (this._qaError ? `<div class="eo-note eo-warn">${this._esc(this.t('qa.fileBad', 'The saved actions cannot be read: {why}', { why: this._qaError }))}</div>` : '');
    },

    renderQuick() {
        if (this._qaOpen()) this._qmPaintList();
        if (this.currentPage === 'actions') this._qaPaintPage();
        else if (this.currentPage === 'dashboard') this._qaPaintDash();
    },

    _qaPaintDash() {
        const box = document.getElementById('quickDash'), all = this._qa || [], now = all.filter(a => a.state === 'active');
        const rows = this._ovVisible() ? all.filter(a => a.dashboard && a.state !== 'active') : [];      // an active one is a line already
        box.hidden = !now.length && !rows.length;
        this._morph(box, box.hidden ? '' : now.map(a => this._qaNow(a)).join('') + (rows.length && document.body.classList.contains('role-viewer') ? this._qaLooks() : '')
            + this._qaNotes() + this._qaGroups(rows));               // why they cannot be pressed is read before them, as on their page
    },

    _qaLooks() { return `<div class="eo-note" data-key="looks">${this._esc(this.t('qa.viewer', 'Your account can only look: an operator can press these.'))}</div>`; },

    _qaPaintPage() {
        const box = document.getElementById('quickActions'), admin = this._isAdminView(), all = this._qa;
        document.getElementById('actionsManage').hidden = document.getElementById('actionsAdd').hidden = !admin || !all?.length;
        document.getElementById('actionsLead').hidden = !!all && !all.length;         // the empty page says it once
        if (!all) {
            this._morph(box, this._stateBlock(this._qaLost ? { kind: 'error', reason: this.t('qa.lost', 'The gateway does not answer, so the actions are not known.') }
                : { kind: 'loading', reason: this.t('common.loading', 'Loading…') }));
            return;
        }
        if (!all.length) {
            this._morph(box, this._stateBlock({ kind: 'empty', icon: 'bi-hand-index-thumb', title: this.t('qa.empty', 'No actions yet'),
                reason: this.t('qa.what', 'An action is a button that sends one command, or runs one sequence, with the values and the duration you chose.')
                    + (admin ? '' : ' ' + this.t('qa.whoAdds', 'An administrator adds them.')),
                actionHtml: admin ? `<button type="button" class="btn btn-primary" id="actionsFirst" ${this._act('openQuickActions', [true])}><i aria-hidden="true" class="bi bi-plus-lg"></i> ${this._esc(this.t('qa.add', 'Add action'))}</button>` : '' }) + this._qaNotes());
            return;
        }
        this._morph(box, (document.body.classList.contains('role-viewer') ? this._qaLooks() : '') + this._qaNotes() + this._qaGroups(all));
    },

    // ── a press ──────────────────────────────────────────────────────────────
    async quickPress(id, way) {
        this._qaSent = this._qaSent || {};
        const a = (this._qa || []).find(x => x.id === id);
        if (!a || a.sending || this._qaSent[id] || this._qaAsking) return;           // a double tap is one press
        // names this press: sent twice, it is still one run
        let version = a.version;                    // what was seen is what is sent
        const press = Array.from(crypto.getRandomValues(new Uint8Array(12)), b => b.toString(16).padStart(2, '0')).join('');
        if (a.confirm) {
            this._qaAsking = true;
            try {
                const d = await this._getJson('/api/quick-actions/' + encodeURIComponent(id), 10000);
                if (!d.plan) throw new Error(d.problem ? this._qaProblem(d.problem) : '');
                version = d.version;
                const said = way === 'on' ? this.t('qa.sw.askOn', 'Turn on {name}?', { name: d.label }) : way === 'off' ? this.t('qa.sw.askOff', 'Turn off {name}?', { name: d.label }) : d.label;
                const plan = way === 'off' ? d.plan_off : d.plan, blocked = this._qaRefused(plan);
                if (!await this.confirmAction({ title: said, careful: true, blocked, details: [...this._qaPlanLines({ ...d, plan }).filter(x => x !== blocked),
                    d.state === 'failed' ? this.t('qa.ask.last', 'Last time it failed: {why}', { why: `${this._qaWhy(d.last)}. ${this.t('qa.ask.tech', 'Technical text')}: ${d.last.reason || '–'}` }) : ''], confirmLabel: way === 'on' ? this.t('qa.sw.turnOn', 'Turn on') : way === 'off' ? this.t('qa.sw.turnOff', 'Turn off') : this.t('qa.send', 'Send now') })) return;
            } catch (e) { this.showToast('error', a.label, this._loadWhy(e)); return; } finally { this._qaAsking = false; }
        }
        const mine = this._qaSent[id] = { press: true, at: Date.now() };
        this.renderQuick();
        // a device that does not answer holds this for half a minute: what the others do is shown meanwhile
        const look = setInterval(() => this.refreshQuick(), 1000);
        let failed = null;
        const live = document.getElementById('quickLive');
        live.textContent = `${a.label}: ${this.t('qa.sending', 'Sending…')}`;
        try {
            const res = await this._ruleArmOp(`/api/quick-actions/${encodeURIComponent(id)}/run`, { press, version, ...(way ? { do: way } : {}) });
            if (res?.status === 'failed') throw Object.assign(new Error(res.reason), { status: 200 });
        } catch (e) { failed = e; } finally {
            clearInterval(look);
            const stopped = this._qaSent[id] !== mine;           // Stop came meanwhile, and said its own
            if (!stopped) delete this._qaSent[id];
            this._qaBusy = false;
            await this.refreshQuick();
            if (stopped) return;
            const now = (this._qa || []).find(x => x.id === id);
            // what this press came to, if the gateway kept it; else (a role, a lost line) what the request said
            if (failed && now?.last?.status === 'failed' && now.last.at !== a.last?.at) failed.message = this._qaWhy(now.last);
            else if (failed?.problem) failed.message = this._qaProblem(failed.problem);
            else if (failed?.code) failed.message = this._qaWhy(failed);
            if (failed) this._opError(this._qaMaybe(now?.last?.at !== a.last?.at ? now?.last : failed) ? this.t('qa.unsureTitle', '{name}: sent, not confirmed', { name: a.label })
                : this.t('qa.failedTitle', '{name}: not done', { name: a.label }), failed);
            if (now) live.textContent = `${now.label}: ${this._qaLine(now)}`;
            this._qaFocus(id);
        }
    },

    async quickStop(id) {
        const a = (this._qa || []).find(x => x.id === id);
        this._qaSent = this._qaSent || {};
        if (!a || (this._qaSent[id] && this._qaIsSending(a))) return;
        const mine = this._qaSent[id] = { stop: true };
        this.renderQuick();
        try {
            await this._ruleOp(`/api/quick-actions/${encodeURIComponent(id)}/stop`, {});
        } catch (e) { this._opError(a.type === 'switch' ? this.t('qa.resumeFailed', '{name}: the rules are still paused', { name: a.label }) : this.t('qa.stopFailed', '{name}: not stopped', { name: a.label }), e); } finally {
            if (this._qaSent[id] === mine) delete this._qaSent[id];
            this._qaBusy = false;
            await this.refreshQuick();
            this._qaFocus(id);
        }
    },

    // the button that was pressed is gone or was off: the keyboard stays with its action, or on the page
    _qaFocus(id) {
        if (document.activeElement && document.activeElement !== document.body) return;
        const page = document.getElementById(`${this.currentPage}Page`);
        (page?.querySelector(`[data-qa="${CSS.escape(id)}"] button:not(:disabled), [data-now="${CSS.escape(id)}"] .qa-stop:not(:disabled)`) || page)?.focus({ preventScroll: true });
    },

    // every device of it is held by a rule this press does not pause: the gateway will refuse it
    _qaRefused(p) {
        if (!p || p.kind === 'sequence' || !p.units.length || !p.units.every(x => x.owner && (x.safety_holder || !(p.pause_s || p.pause_rules)))) return '';
        const held = [...new Set(p.units.map(x => x.safety_holder).filter(Boolean))];
        return held.length ? this.t('qa.ask.safetyHolds', 'The safety rule {list} holds this now: this press will be refused. Nothing pauses a safety rule.', { list: held.join(', ') })
            : this.t('qa.ask.owned', 'The rule {list} controls this now: this press will be refused. An administrator can let this action pause it.', { list: [...new Set(p.units.map(x => x.owner))].join(', ') });
    },

    // the confirmation: what is written, for how long, what comes after, who else is there
    _qaPlanLines(d) {
        const p = d.plan, names = l => [...new Set(l)].join(', ');
        if (p.kind === 'sequence') {
            return [this.t('qa.ask.seq', 'Runs the sequence {name}: {n} steps.', { name: p.label, n: p.steps }),
                p.devices.length ? this.t('qa.ask.seqDevices', 'It writes to: {list}.', { list: names(p.devices) }) : '',
                p.on_abort ? this.t('qa.ask.seqUndo', 'If it fails or is stopped, it runs its undo steps ({n}).', { n: p.on_abort }) : ''];
        }
        // units that are written the same are one line; the others each say their own values, time and end
        const alike = new Map(), key = x => JSON.stringify([x.label, x.params, x.lease_s, x.safe, x.device_reverts_s]);
        p.units.forEach(x => alike.set(key(x), [...(alike.get(key(x)) || []), x]));
        const vals = x => {
            const l = this._qaWords(x.params, x.label, x.command).filter(v => !(x.lease_s && v.name === 'revert_s')), of = this._labelWord(x.label, x.command);
            return l.map(v => { const w = this._paramWord(v, v.name); return w === of ? this._qaValue(v) : `${w} ${this._qaValue(v)}`; }).join(', ') || '–';
        };
        const each = [...alike.values()].map(l => {
            const u = l[0];
            return [this.t('qa.ask.writes', 'Writes {what} to {where}: {values}.', { what: this._labelWord(u.label, u.command), where: names(l.map(x => x.name)), values: vals(u) }),
                u.lease_s ? this.t('qa.ask.time', 'For {time}. Then the gateway writes the safe value: {safe}.', { time: this._span(u.lease_s), safe: this._qaSafe(u.safe, u.params) })
                    : u.device_reverts_s ? this.t('qa.ask.device', 'The device itself drops it after {time}.', { time: this._span(u.device_reverts_s) })
                        : this.t('qa.ask.stays', 'It has no end: the value stays until something else is written.'),
                u.lease_s && u.device_reverts_s > u.lease_s ? this.t('qa.ask.backup', 'If the gateway is down then, the device itself drops it {time} later.', { time: this._span(u.device_reverts_s - u.lease_s) }) : ''].filter(Boolean);
        });
        const over = p.units.some(x => x.lease_s) ? this.t('qa.ask.over', 'It writes it even if another controller wrote directly to the device meanwhile.') : '';
        const rules = p.units.flatMap(x => x.rules), other = rules.filter(r => r.pausable), safety = rules.filter(r => !r.pausable);
        const holds = p.units.map(x => x.owner).filter(Boolean), out = [...(each.length === 1 ? each[0] : each.map(l => l.join(' '))), over];
        if (other.length && p.pause_s) out.push(this.t('qa.ask.hold', 'Pauses the rules {list} for {time}. Then they decide again, and may change it back.', { list: names(other.map(r => r.rule)), time: this._span(p.pause_s) }));
        else if (other.length && p.pause_rules) out.push(this.t('qa.ask.pause', 'Paused for that time: the rules {list}.', { list: names(other.map(r => r.rule)) }));
        else if (holds.length) out.push(this.t('qa.ask.owned', 'The rule {list} controls this now: this press will be refused. An administrator can let this action pause it.', { list: names(holds) }));
        else if (other.length) out.push(this.t('qa.ask.rules', 'Armed rules on the same setting, which can write over it: {list}.', { list: names(other.map(r => r.rule)) }));
        if (safety.length) out.push(this.t('qa.ask.safety', 'Safety rules are never paused and can refuse or replace it: {list}.', { list: names(safety.map(r => r.rule)) }));
        const held = Math.max(0, ...p.units.map(x => x.other_lease_s || 0));
        if (held) out.push(this.t('qa.ask.replaces', 'Another command holds this setting for {time} more: this replaces it.', { time: this._span(held) }));
        if (p.units.some(x => x.controller)) out.push(this.t('qa.ask.controller', 'An outside controller (EMS, Node-RED) that writes this too can change it back. The gateway cannot see that.'));
        return out;
    },

    // ── the window: list ─────────────────────────────────────────────────────
    openQuickActions(adding) {
        const body = document.getElementById('quickBody'), modal = document.getElementById('quickModal');
        this._qe = null;
        this._qm = { adding: adding === true };           // one new action, then back to the page
        this._qaWire(body);
        modal._dirty = () => !!this._qe && this._qeSaid() !== this._qe.was;
        modal._onClose = () => { this._qm = this._qe = null; };
        this.openModal('quickModal');
        if (!this._qm.adding && (this._qa || []).length) this._qmShowList(); else {
            this._qmSay('');
            this._qmFoot(false);                                            // its Add tries again, should the list of targets not load
            body.innerHTML = '';
            this.quickEdit(null);
        }
    },

    closeQuickActions() { this.closeModal('quickModal'); },

    _qaWire(body) {
        if (body._wired) return;
        body._wired = true;
        const row = e => e.target.closest?.('.qm-row');
        body.addEventListener('dragstart', e => {
            const r = row(e);
            if (!r) return;
            this._qm.drag = r.dataset.id;
            e.dataTransfer.effectAllowed = 'move';
            e.dataTransfer.setData('text/plain', r.dataset.id);
            r.classList.add('qm-drag');
        });
        body.addEventListener('dragover', e => {
            const r = row(e);
            if (!r || !this._qm?.drag) return;
            e.preventDefault();
            body.querySelectorAll('.qm-over').forEach(x => x !== r && x.classList.remove('qm-over'));
            r.classList.add('qm-over');
        });
        body.addEventListener('drop', e => {
            const r = row(e), id = this._qm?.drag;
            if (!r || !id) return;
            e.preventDefault();
            const ids = this._qa.map(a => a.id), to = ids.indexOf(r.dataset.id);
            this._qmOrder(id, to);
        });
        body.addEventListener('dragend', () => {
            if (this._qm) this._qm.drag = null;
            body.querySelectorAll('.qm-over, .qm-drag').forEach(x => x.classList.remove('qm-over', 'qm-drag'));
        });
        body.addEventListener('input', e => { if (this._qe) this._qeInput(e.target); });
        body.addEventListener('change', e => { if (this._qe) this._qeInput(e.target); });
    },

    _qmSay(text, kind = '') {
        const f = document.getElementById('quickFeedback');
        f.textContent = text;
        f.className = 'eo-say' + (kind ? ' ' + kind : '');
    },

    _qmFoot(editing) {
        const show = (id, on) => { document.getElementById(id).hidden = !on; };
        show('quickAdd', !editing);
        show('quickBack', editing && !this._qm?.adding && (this._qa || []).length);
        show('quickDelete', editing && this._qe?.id);
        show('quickSave', editing);
        document.getElementById('quickModalTitle').textContent = !editing ? this.t('nav.actions', 'Actions')
            : this._qe?.id ? this.t('qa.editTitle', 'Edit action') : this.t('qa.newTitle', 'New action');
    },

    _qmShowList() {
        this._qe = null;
        this._qmSay('');
        this._qmFoot(false);
        const body = document.getElementById('quickBody');
        body.innerHTML = `<p class="field-hint">${this._esc(this.t('qa.listHint', 'Drag a row or use its arrows to change the order. Nothing here writes to a device.'))}</p><div id="quickList" class="qm-list"></div>`;
        this._qmPaintList();
    },

    _qmPaintList() {
        const box = document.getElementById('quickList');
        if (!box || this._qm?.drag) return;
        const rows = this._qa || [];
        this._morph(box, rows.map((a, i) => `<div class="qm-row qa-c-${this._esc(a.color)}" draggable="true" data-key="${this._esc(a.id)}" data-id="${this._esc(a.id)}">
            <i aria-hidden="true" class="bi bi-grip-vertical qm-grip"></i>
            <span class="qa-chip"><i aria-hidden="true" class="bi bi-${this._esc(this._qaIcon(a.icon))}"></i></span>
            <span class="qa-text"><span class="qa-name">${this._esc(a.label)}</span><span class="qa-line">${this._esc([a.group, a.dashboard ? this.t('qa.shown', 'also on the dashboard') : '', a.mqtt ? 'MQTT' : '', this._qaLine(a)].filter(Boolean).join(' · '))}</span></span>
            <span class="qm-btns">
                <button type="button" class="btn btn-ghost btn-sm" data-key="up" ${this._act('quickMove', [a.id, -1])} ${this._ib(this.t('common.moveUp', 'Move up'), a.label)}${i ? '' : ' disabled'}><i aria-hidden="true" class="bi bi-arrow-up"></i></button>
                <button type="button" class="btn btn-ghost btn-sm" data-key="down" ${this._act('quickMove', [a.id, 1])} ${this._ib(this.t('common.moveDown', 'Move down'), a.label)}${i < rows.length - 1 ? '' : ' disabled'}><i aria-hidden="true" class="bi bi-arrow-down"></i></button>
                <button type="button" class="btn btn-ghost btn-sm" data-key="edit" ${this._act('quickEdit', [a.id])} ${this._ib(this.t('common.edit', 'Edit'), a.label)}><i aria-hidden="true" class="bi bi-pencil"></i></button>
                <button type="button" class="btn btn-ghost btn-sm" data-key="del" ${this._act('deleteQuickAction', [a.id])} ${this._ib(this.t('common.delete', 'Delete'), a.label)}><i aria-hidden="true" class="bi bi-trash"></i></button>
            </span></div>`).join(''));
    },

    quickMove(id, by) { return this._qmOrder(id, this._qa.findIndex(a => a.id === id) + by, by); },

    async _qmOrder(id, to, by) {
        const list = [...this._qa], from = list.findIndex(a => a.id === id);
        if (from < 0 || to < 0 || to >= list.length || from === to || this._qm.moving) return;
        this._qm.moving = true;
        this._qm.drag = null;
        list.splice(to, 0, list.splice(from, 1)[0]);
        try {
            await this._ruleOp('/api/quick-actions/order', { ids: list.map(a => a.id) }, 'PUT');
            this._qa = list;
            this._qmSay('');
            document.getElementById('quickLive').textContent = this.t('qa.moved', '{name}: place {n} of {of}', { name: list[to].label, n: to + 1, of: list.length });
        } catch (e) { this._qmSay(e.message, 'error'); } finally { this._qm.moving = false; }
        this.renderQuick();
        if (!by) return;
        // the arrow just pressed may be the last one: the keyboard stays on the row
        const btns = document.querySelectorAll(`#quickList [data-id="${CSS.escape(id)}"] .qm-btns button`);
        (btns[by < 0 ? 0 : 1]?.disabled ? btns[by < 0 ? 1 : 0] : btns[by < 0 ? 0 : 1])?.focus();
    },

    // ── the window: one action ───────────────────────────────────────────────
    async quickEdit(id) {
        const a = id ? (this._qa || []).find(x => x.id === id) : null;
        const body = document.getElementById('quickBody');
        let targets;
        const mine = this._turn('quickModal');
        try { targets = await this._getJson('/api/quick-actions/targets', 15000); }
        catch (e) { if (mine()) this._qmSay(this._loadWhy(e), 'error'); return; }
        if (!mine() || !this._qm) return;                                             // closed meanwhile
        for (const x of [...targets.devices, ...targets.groups]) this._cmdExplain(x.commands, []);
        const t = a?.target || {};
        this._qe = { id: a?.id || null, targets, order: a?.order,
            icon: a?.icon || 'lightning', color: a?.color || 'teal',
            place: t.sequence ? 's:' + t.sequence : t.endpoint ? `g:${t.endpoint}/${t.group}` : t.device ? 'd:' + t.device : '', command: t.command || '', params: t.params || {},
            type: a?.type || 'button', offCommand: a?.off?.command || '', offParams: a?.off?.params || {}, reads: a?.reads || null };      // `state` is the live one
        this._qmSay('');
        this._qmFoot(true);
        const opt = (v, text) => `<option value="${this._esc(v)}"${v === this._qe.place ? ' selected' : ''}>${this._esc(text)}</option>`;
        const list = (label, rows) => (rows.length ? `<optgroup label="${this._esc(label)}">${rows.join('')}</optgroup>` : '');
        const known = [...targets.devices.map(d => 'd:' + d.device), ...targets.groups.map(g => `g:${g.endpoint}/${g.group}`), ...targets.sequences.map(s => 's:' + s.sequence)];
        const groups = [...new Set((this._qa || []).map(x => x.group).filter(Boolean))];
        const dur = a?.duration_s || 0, per = dur && dur % 3600 === 0 ? 3600 : dur && dur % 60 ? 1 : 60;
        const hold = a?.pause_s || 0, holdPer = hold && hold % 3600 ? 60 : 3600;
        const e = v => this._esc(v), check = (key, text, on, hint) => `<label class="checkbox-label"><input type="checkbox" id="qe-${key}"${on ? ' checked' : ''}> <span>${e(text)}${hint ? `<span class="field-hint qe-sub" id="qe-${key}-hint">${e(hint)}</span>` : ''}</span></label>`;
        const where = this.t('qa.f.onlyEnabled', 'Only enabled commands are listed. Enable others from ⋯ → Commands & bindings… of the device, or in the group of an installation.');      // admin: only an administrator opens this window
        body.innerHTML = `<div class="qe-preview" aria-hidden="true" id="qe-preview"></div>
            <div class="form-group"><label class="form-label" for="qe-label">${e(this.t('qa.f.name', 'Name'))} *</label>
                <input class="input" id="qe-label" maxlength="40" required aria-required="true" autocomplete="off" value="${e(a?.label || '')}"></div>
            <fieldset class="qe-set qe-type"><legend>${e(this.t('qa.f.type', 'Type'))}</legend>${[['button', this.t('qa.f.button', 'Button'), this.t('qa.f.buttonHint', 'Each press sends the same thing. It can end by itself after a while.')],
                ['switch', this.t('qa.f.switch', 'On / off switch'), this.t('qa.f.switchHint', 'One control that shows whether the device is on and changes it.')]].map(([v, w, h]) => `<label class="qe-kind"><input type="radio" name="qe-type" value="${v}"${v === this._qe.type ? ' checked' : ''}> <span><b>${e(w)}</b><span class="field-hint qe-sub">${e(h)}</span></span></label>`).join('')}</fieldset>
            <fieldset class="qe-set"><legend>${e(this.t('qa.f.does', 'What it does'))}</legend>
                <div class="form-row"><div class="form-group"><label class="form-label" for="qe-place">${e(this.t('qa.f.target', 'Device, group or sequence'))} *</label>
                    <select class="input" id="qe-place" required aria-required="true">${opt('', this.t('commands.choose', '— choose —'))}${
                        this._qe.place && !known.includes(this._qe.place) ? opt(this._qe.place, `${this._qe.place.slice(2)} ?`) : ''}${
                        list(this.t('qa.f.devices', 'Devices'), targets.devices.map(d => opt('d:' + d.device, d.name)))}${
                        list(this.t('qa.f.groups', 'Groups'), targets.groups.map(g => opt(`g:${g.endpoint}/${g.group}`, `${g.name} (${g.units})`)))}${
                        list(this.t('seq.title', 'Sequences'), targets.sequences.map(s => opt('s:' + s.sequence, s.name)))}</select>
                    <div class="field-hint">${e(where)}</div></div>
                    <div class="form-group" id="qe-command-box"></div></div>
                <h4 class="qe-way" data-sw hidden>${e(this.t('qa.f.whenOn', 'To turn on, it writes'))}</h4>
                <div id="qe-params"></div>
                <div data-sw hidden><h4 class="qe-way">${e(this.t('qa.f.whenOff', 'To turn off, it writes'))}</h4>
                    <div class="form-group" id="qe-off-box"></div><div id="qe-off-params"></div>
                    <h4 class="qe-way">${e(this.t('qa.f.reads', 'Whether it is on is read from'))}</h4><div id="qe-reads"></div>
                    <div class="field-hint" id="qe-now" role="status"></div>
                    <h4 class="qe-way">${e(this.t('qa.f.rules', 'Rules on the same setting'))}</h4>
                    ${check('hold', this.t('qa.f.hold', 'Pause them after each press'), !!hold, this.t('qa.f.holdHint', 'Then they decide again. Without it, a press is refused while a rule controls the setting. Safety rules are never paused.'))}
                    <div class="qe-dur" id="qe-hold-box"><input class="input" id="qe-hold-n" type="number" inputmode="decimal" min="0" step="any" value="${e((hold || 3600) / holdPer)}" aria-label="${e(this.t('qa.f.holdFor', 'For how long the rules are paused'))}">
                    <select class="input" id="qe-hold-per" aria-label="${e(this.t('qa.f.unit', 'Unit of the duration'))}">${[[60, this.t('qa.u.min', 'minutes')], [3600, this.t('qa.u.h', 'hours')]].map(([v, w]) => `<option value="${v}"${v === holdPer ? ' selected' : ''}>${e(w)}</option>`).join('')}</select></div>
                    <div class="field-hint" id="qe-rules" role="status"></div></div>
                <div id="qe-time"><div class="form-group"><label class="form-label" for="qe-dur">${e(this.t('qa.f.duration', 'Duration'))}</label>
                    <div class="qe-dur"><input class="input" id="qe-dur" type="number" min="0" step="any" value="${dur ? e(dur / per) : ''}" aria-describedby="qe-dur-hint">
                    <select class="input" id="qe-per" aria-label="${e(this.t('qa.f.unit', 'Unit of the duration'))}">${[[1, this.t('qa.u.s', 'seconds')], [60, this.t('qa.u.min', 'minutes')], [3600, this.t('qa.u.h', 'hours')]].map(([v, w]) => `<option value="${v}"${v === per ? ' selected' : ''}>${e(w)}</option>`).join('')}</select></div>
                    <div class="field-hint" id="qe-dur-hint"></div></div>
                ${check('pause', this.t('qa.f.pause', 'Pause the rules on the same setting for that time'), a?.pause_rules, this.t('qa.f.pauseHint', 'Without it, a press is refused while a rule controls the setting. Safety rules are never paused.'))}</div></fieldset>
            <fieldset class="qe-set"><legend>${e(this.t('qa.f.look', 'How it looks'))}</legend>
                <div class="qe-colors" role="radiogroup" aria-label="${e(this.t('qa.f.color', 'Colour'))}">${this._QA_COLORS.map(c => `<label class="qe-color qa-c-${c}" title="${e(this._qaColorName(c))}"><input type="radio" name="qe-color" value="${c}" aria-label="${e(this._qaColorName(c))}"${c === this._qe.color ? ' checked' : ''}><span aria-hidden="true"><i class="bi bi-check-lg"></i></span></label>`).join('')}</div>
                <div class="form-group"><label class="form-label" for="qe-find">${e(this.t('qa.f.icon', 'Icon'))}</label>
                    <input class="input" id="qe-find" type="search" autocomplete="off" placeholder="${e(this.t('qa.f.find', 'Search: battery, sun, fan'))}">
                    <div id="qe-icons" class="qe-icons" role="radiogroup" aria-label="${e(this.t('qa.f.icon', 'Icon'))}"></div><div class="field-hint" id="qe-found" role="status"></div></div>
                <div class="form-group"><label class="form-label" for="qe-group">${e(this.t('qa.f.group', 'Group'))}</label>
                    <input class="input" id="qe-group" maxlength="30" autocomplete="off" list="qe-groups" value="${e(a?.group || '')}"><datalist id="qe-groups">${groups.map(g => `<option value="${e(g)}"></option>`).join('')}</datalist></div>
                ${check('dashboard', this.t('qa.f.dashboard', 'Show on the dashboard too'), !!a?.dashboard)}
                ${check('mqtt', this.t('qa.f.mqtt', 'Also over MQTT (Home Assistant, Node-RED)'), !!a?.mqtt, this.t('qa.f.mqttHint', 'Other programs press it by its name, without access to the device. They are not asked anything first, and every program that can write to the broker can press it.'))}
                <div class="field-hint" id="qe-topics"></div>
                ${check('confirm', this.t('qa.f.confirm', 'Ask before sending'), a ? a.confirm : true, this.t('qa.f.confirmHint', 'Says what is written, for how long and what comes after.'))}</fieldset>`;
        this._qeTarget(true);
        this._qeHold();
        this._qeMqtt();
        this._qeIcons();
        this._qePreview();
        this._qe.was = this._qeSaid();
        body.scrollTop = 0;
        const box = document.querySelector('#quickModal .modal-content');
        this._modalFirstFocus(document.getElementById('quickModal'), box, box.querySelector('h1, h2, h3'), document.getElementById('qe-label')).focus();
    },

    _qePlace() {
        const p = this._qe.place, T = this._qe.targets;
        if (p.startsWith('d:')) return T.devices.find(d => 'd:' + d.device === p);
        if (p.startsWith('g:')) return T.groups.find(g => `g:${g.endpoint}/${g.group}` === p);
        return null;
    },
    _qeCmd() { return this._qePlace()?.commands.find(c => c.name === this._qe.command) || null; },
    // what it stands for, when it is a preset of another command
    _qeReal(c) { return c?.alias ? this._qePlace().commands.find(x => x.name === c.alias.command) || c : c; },

    // the command, its values and the time: what depends on the chosen target
    _qeTarget(first) {
        const q = this._qe, place = this._qePlace(), seq = q.place.startsWith('s:'), e = v => this._esc(v);
        const box = document.getElementById('qe-command-box'), params = document.getElementById('qe-params');
        box.hidden = !place && !q.command;
        box.innerHTML = `<label class="form-label" for="qe-command">${e(this.t('qa.f.command', 'Command'))} *</label><select class="input" id="qe-command" required aria-required="true"><option value="">${e(this.t('commands.choose', '— choose —'))}</option>${
            q.command && !this._qeCmd() ? `<option value="${e(q.command)}" selected>${e(q.command)} ?</option>` : ''}${
            (place?.commands || []).map(c => `<option value="${e(c.name)}"${c.name === q.command ? ' selected' : ''}>${e(this._labelWord(c.label || c.name, c.name))}</option>`).join('')}</select>`;
        const s = seq && q.targets.sequences.find(x => 's:' + x.sequence === q.place);
        const form = this._qeCmd() || (s && Object.keys(s.params).length ? { params: s.params } : null);
        // no value is proposed: what a plant is told is chosen by a person
        params.innerHTML = form && Object.keys(form.params || {}).length ? this._cmdFormHtml(form, 'qep') : '';
        params.querySelectorAll('.cmd-now').forEach(x => x.remove());
        if (form && first) for (const [k, v] of Object.entries(q.params)) { const el = document.getElementById('qep_' + k); if (el) el.value = v; }
        this._qeTime();
        this._qeOff(first);
        this._qeReads();
    },

    // ── a switch: how it is turned off, and what says that it is on ──
    _qeIsSwitch() { return this._qe.type === 'switch' && !this._qe.place.startsWith('s:'); },
    _qeOffCmd() { const n = this._qe.offCommand || this._qe.command; return this._qePlace()?.commands.find(c => c.name === n) || null; },

    _qeOff(first) {
        const q = this._qe, e = v => this._esc(v), place = this._qePlace(), sw = this._qeIsSwitch() && !!place && !!q.command;
        document.querySelectorAll('#quickBody [data-sw]').forEach(x => { x.hidden = !sw; });
        const box = document.getElementById('qe-off-params');
        if (!sw) { box.innerHTML = ''; return; }
        const now = q.offCommand || q.command;
        document.getElementById('qe-off-box').innerHTML = `<label class="form-label" for="qe-off-command">${e(this.t('qa.f.command', 'Command'))}</label><select class="input" id="qe-off-command">${
            place.commands.some(c => c.name === now) ? '' : `<option value="${e(now)}" selected>${e(now)} ?</option>`}${
            place.commands.map(c => `<option value="${e(c.name)}"${c.name === now ? ' selected' : ''}>${e(this._labelWord(c.label || c.name, c.name))}</option>`).join('')}</select>`;
        const c = this._qeOffCmd();
        box.innerHTML = c && Object.keys(c.params || {}).length ? this._cmdFormHtml(c, 'qeo') : '';
        box.querySelectorAll('.cmd-now').forEach(x => x.remove());
        if (first) for (const [k, v] of Object.entries(q.offParams)) { const el = document.getElementById('qeo_' + k); if (el) el.value = v; }
        else this._qeOther('qep_value');
    },

    // of two allowed values, choosing one for on or off leaves the other for the other way
    _qeOther(id) {
        const to = document.getElementById(id === 'qep_value' ? 'qeo_value' : 'qep_value'), from = document.getElementById(id);
        const two = [...(from?.options || [])].map(o => o.value).filter(Boolean);
        if (!this._qeIsSwitch() || !to?.options || two.length !== 2 || !from.value || to.value && to.value !== from.value || (this._qe.offCommand && this._qe.offCommand !== this._qe.command)) return;
        to.value = two.find(v => v !== from.value);
    },

    async _qeReads() {
        const q = this._qe, box = document.getElementById('qe-reads'), place = this._qePlace(), dev = place?.device || place?.first;
        if (!this._qeIsSwitch() || !dev) { box.innerHTML = ''; return; }
        if (q.readsOf !== dev) {
            q.readsOf = dev;
            q.fields = null;
            box.textContent = this.t('common.loading', 'Loading…');
            let rows = [];
            try { rows = Object.values((await this._getJson('/api/values?device=' + encodeURIComponent(dev), 10000)).values || {}); } catch (e) { /* the automatic one is left */ }
            if (this._qe !== q || q.readsOf !== dev) return;
            q.fields = rows.filter(v => v.name).map(v => ({ name: v.name, label: this._labelWord(v.label || v.name, v.name) })).sort((x, y) => x.label.localeCompare(y.label));
        }
        if (!q.fields) return;
        const e = v => this._esc(v), r = q.reads, num = (id, text, v) => `<div class="form-group"><label class="form-label" for="${id}">${e(text)}</label><input class="input" id="${id}" type="number" step="any" value="${e(v ?? '')}"></div>`;
        box.innerHTML = `<div class="form-row"><div class="form-group flex-2"><label class="form-label" for="qe-field">${e(this.t('qa.f.field', 'Reading'))}</label><select class="input" id="qe-field">
            <option value="">${e(this.t('qa.f.auto', 'What the command itself checks after writing'))}</option>${r?.field && !q.fields.some(f => f.name === r.field) ? `<option value="${e(r.field)}" selected>${e(r.field)} ?</option>` : ''}${
            q.fields.map(f => `<option value="${e(f.name)}"${f.name === r?.field ? ' selected' : ''}>${e(f.label === f.name ? f.name : `${f.label} (${f.name})`)}</option>`).join('')}</select></div>${
            r?.field ? num('qe-on', this.t('qa.f.numOn', 'Its number when on'), r.on) + num('qe-off', this.t('qa.f.numOff', 'Its number when off (empty: any other)'), r.off) : ''}</div>`;
        this._qeCheck();
    },

    // what the gateway makes of it now: the reading, on or off, or what a save would refuse
    _qeCheck() {
        clearTimeout(this._qeAsk);
        if (!this._qe || !this._qeIsSwitch() || !document.getElementById('qe-now')) return;
        this._qeAsk = setTimeout(async () => {
            const q = this._qe, el = document.getElementById('qe-now');
            if (!q || !el || !q.command) return;
            const { body, error } = this._qeBody();
            if (error) { el.textContent = ''; return; }
            let d;
            try { d = await this._ruleOp('/api/quick-actions/check', body, 'POST'); } catch (e) { return; }
            if (this._qe !== q || !el.isConnected) return;
            const reads = body.state && d.reading != null ? this.t('qa.f.readsNow', 'It reads {v} now.', { v: d.reading }) : '';
            document.getElementById('qe-rules').textContent = !d.rules?.length ? '' : body.pause_s
                ? this.t('qa.f.rulesPaused', 'Now it would pause: {list}.', { list: d.rules.join(', ') }) : this.t('qa.f.rulesHold', 'Armed now: {list}. A press may be refused.', { list: d.rules.join(', ') });
            el.textContent = [reads, d.switch ? this.t('qa.f.isNow', 'Now: {state}', { state: this._qaSwitch(d) }) : this._qeWhy(d.errors.join(' · '))].filter(Boolean).join(' ');
        }, 400);
    },

    _qeMqtt() {
        const on = document.getElementById('qe-mqtt').checked, el = document.getElementById('qe-topics'), m = this._qe.targets.mqtt || {}, e = v => this._esc(v);
        el.hidden = !on;
        if (!on) return;
        const root = `${m.root || 'mbg/actions'}/${this._qe.id || '…'}`, sw = this._qeIsSwitch();
        el.innerHTML = `${e(this.t('qa.f.topicSet', 'Write {words} to', { words: sw ? 'ON / OFF' : 'PRESS / STOP' }))} <code>${e(root)}/set</code><br>${e(this.t('qa.f.topicState', 'Its state is on'))} <code>${e(root)}/state</code>${
            this._qe.id ? '' : '<br>' + e(this.t('qa.f.topicNew', 'The address is completed when you save.'))}${
            m.ha ? '<br>' + e(this.t('qa.f.ha', 'Home Assistant finds it by itself.')) : ''}${
            m.standby ? '<br>' + e(this.t('qa.f.mqttStandby', 'This gateway is on standby now: its partner answers.')) : m.refused ? `<br><span class="qe-warn"><i aria-hidden="true" class="bi bi-exclamation-triangle"></i> ${e(this.t('qa.f.mqttOff', 'Not allowed now, so a press over MQTT is refused: turn on Writes over MQTT in Settings → Security, with a user and password for the broker.'))}</span>` : ''}`;
    },

    _qeTime() {
        const c = this._qeCmd(), real = this._qeReal(c), seq = this._qe.place.startsWith('s:');
        const safe = real && Object.keys(real.safe || {}).length ? real.safe : null, dur = document.getElementById('qe-dur');
        document.getElementById('qe-time').hidden = seq || !c || this._qeIsSwitch();
        document.querySelector('#quickBody .qe-type').disabled = seq;
        dur.disabled = document.getElementById('qe-per').disabled = !!c && !safe;
        if (dur.disabled) dur.value = '';
        // the device's own timer follows the duration (the gateway sets it): two times could contradict each other
        const secs = this._qeSecs(), own = !c?.alias && real?.params?.revert_s, field = document.getElementById('qep_revert_s')?.closest('.form-group');
        if (field) field.hidden = secs > 0;
        const late = secs + 60, backup = !own || !secs ? '' : own.max != null && late > own.max
            ? this.t('qa.f.noBackup', 'This is longer than the timer of the device itself allows, so only the gateway ends it.')
            : this.t('qa.f.backup', 'The device’s own return is set with it, one minute later, in case the gateway is down then.');
        const text = safe && this._qaSafe(safe, Object.entries(real.params || {}).map(([name, x]) => ({ name, ...x })));
        document.getElementById('qe-dur-hint').textContent = !c ? '' : !safe
            ? this.t('qa.f.noSafe', 'This command has no safe value, so nothing could end it. To use a duration, set one from ⋯ → Commands & bindings… of the device, or in the group of an installation.')     // admin: only an administrator opens this window
           
            : [this.t('qa.f.after', 'After it, or when you press Stop, the gateway writes the safe value: {safe}.', { safe: text }),
                real.lease_s ? this.t('qa.f.own', 'Empty: the time of the command itself, {time}.', { time: this._span(real.lease_s) }) : this.t('qa.f.empty', 'Empty: the value stays.'), backup].filter(Boolean).join(' ');
        const pause = document.getElementById('qe-pause');
        pause.disabled = !(Number(dur.value) > 0);
        if (pause.disabled) pause.checked = false;
    },

    _qeIcons() {
        const find = this._foldText(document.getElementById('qe-find').value.trim()), words = find.split(/[\s-]+/).filter(Boolean);
        const all = this._qaIconNames(), q = this._qe;
        let hits = words.length ? [...all].filter(n => { const all1 = this._qaIconWords(n).find; return words.every(w => all1.includes(w)); }) : this._QA_ICONS.filter(n => all.has(n));
        const n = hits.length;
        hits = hits.slice(0, 80);
        if (!words.length && !hits.includes(q.icon)) hits.unshift(q.icon);
        document.getElementById('qe-icons').innerHTML = hits.map(x => `<label class="qe-icon" title="${this._esc(x)}"><input type="radio" name="qe-icon" value="${this._esc(x)}" aria-label="${this._esc(this._qaIconWords(x).said)}"${x === q.icon ? ' checked' : ''}><i aria-hidden="true" class="bi bi-${this._esc(x)}"></i></label>`).join('');
        document.getElementById('qe-found').textContent = !words.length ? this.t('qa.f.more', 'Search to choose from all {n} icons.', { n: all.size })
            : !n ? this.t('qa.f.noIcon', 'No icon has that name.') : n > 80 ? this.t('qa.f.first', 'The first {k} of {n}: write more to narrow it.', { k: 80, n }) : this.t('qa.f.found', 'Found: {n}', { n });
    },

    _qeInput(el) {
        const q = this._qe, id = el.id;
        // leaving the field fires a change too: drawn again under the pointer, the icon's click was lost
        if (id === 'qe-find') { if (q.find !== el.value) { q.find = el.value; this._qeIcons(); } return; }
        this._qmSay('');
        if (el.name === 'qe-icon') q.icon = el.value;
        else if (el.name === 'qe-color') q.color = el.value;
        else if (el.name === 'qe-type') { if (q.type === el.value) return; q.type = el.value; this._qeTime(); this._qeOff(); this._qeReads(); this._qeMqtt(); }
        else if (id === 'qe-place') { if (q.place !== el.value) { q.place = el.value; if (!this._qeCmd()) q.command = ''; q.params = {}; q.offCommand = ''; q.offParams = {}; q.reads = null; this._qeTarget(); this._qeMqtt(); } }
        else if (id === 'qe-command') { if (q.command !== el.value) { q.command = el.value; q.params = {}; q.offCommand = ''; q.offParams = {}; q.reads = null; this._qeTarget(); } }
        else if (id === 'qe-off-command') { if ((q.offCommand || q.command) !== el.value) { q.offCommand = el.value === q.command ? '' : el.value; q.offParams = {}; this._qeOff(); } }
        else if (id === 'qe-field') { if ((q.reads?.field || '') !== el.value) { q.reads = el.value ? { field: el.value, on: null, off: null } : null; this._qeReads(); document.getElementById('qe-field').focus(); } }
        else if (id === 'qe-on' || id === 'qe-off') q.reads[id.slice(3)] = el.value.trim() === '' ? null : Number(el.value);
        else if (id === 'qep_value' || id === 'qeo_value') this._qeOther(id);
        else if (id === 'qe-mqtt') this._qeMqtt();
        else if (id === 'qe-hold') this._qeHold();
        else if (id === 'qe-dur' || id === 'qe-per') this._qeTime();
        this._qePreview();
        this._qeCheck();
    },

    _qeHold() { document.getElementById('qe-hold-box').hidden = !document.getElementById('qe-hold').checked; },
    _qeHoldSecs() { return !document.getElementById('qe-hold').checked ? 0 : Math.round((Number(document.getElementById('qe-hold-n').value) || 0) * Number(document.getElementById('qe-hold-per').value)); },

    _qeSecs() { return Math.round((Number(document.getElementById('qe-dur').value) || 0) * Number(document.getElementById('qe-per').value)); },

    // what the form says, sent as it is: the gateway judges it
    _qeBody() {
        const q = this._qe, v = id => document.getElementById(id), form = this._qeCmd()
            || { params: q.targets.sequences.find(s => 's:' + s.sequence === q.place)?.params || {} };
        const read = this._cmdReadParams(form, 'qep'), t = q.place.slice(2), cut = t.lastIndexOf('/');
        const params = read.params || {};
        if (document.getElementById('qep_revert_s')?.closest('.form-group').hidden) delete params.revert_s;      // follows the duration
        const target = q.place.startsWith('s:') ? { sequence: t, params } : q.place.startsWith('g:')
            ? { endpoint: t.slice(0, cut), group: t.slice(cut + 1), command: q.command, params } : { device: t, command: q.command, params };
        // a target that is gone keeps what it was given: only its look is edited
        if (!q.place.startsWith('s:') && !this._qeCmd()) target.params = q.params;
        let sw = {}, wrong = read.error;
        if (this._qeIsSwitch()) {
            const c = this._qeOffCmd(), off = c ? this._cmdReadParams(c, 'qeo') : { params: q.offParams };
            wrong = wrong || (off.error && `${this.t('qa.f.whenOff', 'To turn off, it writes')}: ${off.error}`)
                || (q.reads && q.reads.on == null && this.t('qa.f.needOn', 'Its number when on: required'));
            const hold = this._qeHoldSecs();
            wrong = wrong || (v('qe-hold').checked && (hold < 60 || hold > 86400) && this.t('qa.f.holdRange', 'The pause of the rules: from 1 minute to 24 hours'));
            sw = { type: 'switch', pause_s: hold, off: { ...(q.offCommand ? { command: q.offCommand } : {}), params: off.params || {} },
                ...(q.reads ? { state: { field: q.reads.field, on: q.reads.on, ...(q.reads.off == null ? {} : { off: q.reads.off }) } } : {}) };
        }
        return { error: wrong, body: { ...sw, mqtt: v('qe-mqtt').checked, label: v('qe-label').value.trim(), icon: q.icon, color: q.color, group: v('qe-group').value.trim(),
            dashboard: v('qe-dashboard').checked, confirm: v('qe-confirm').checked, pause_rules: !sw.type && v('qe-pause').checked,
            duration_s: q.place.startsWith('s:') || sw.type ? 0 : this._qeSecs(), target } };
    },
    _qeSaid() { return document.getElementById('qe-label') ? JSON.stringify(this._qeBody()) : this._qe.was; },

    _qePreview() {
        const { body } = this._qeBody(), real = this._qeReal(this._qeCmd()), params = this._qeCmd()?.alias?.params || body.target.params;
        const first = Object.entries(params).map(([name, value]) => ({ name, ...real?.params?.[name], value }));
        const place = this._qePlace();
        document.getElementById('qe-preview').innerHTML = this._qaTile({ ...body, id: '-', state: 'idle', kind: this._qe.place.startsWith('s:') ? 'sequence' : 'device',
            label: body.label || this.t('qa.f.name', 'Name'), writes: first, lease_s: body.type ? 0 : body.duration_s || real?.lease_s || 0,
            command: real?.name, command_label: real?.label || real?.name, devices: place ? [place.name] : [], switch: { on: true } }, true);
    },

    async quickBack() {
        if (this._qeSaid() !== this._qe.was && !await this.confirmAction({ title: this.t('qa.leave', 'Leave without saving?'),
            message: this.t('qa.leaveMsg', 'What you changed is lost.'), confirmLabel: this.t('qa.leaveGo', 'Leave'), danger: true })) return;
        this._qmShowList();
        document.getElementById('quickAdd').focus();
    },

    async saveQuickAction() {
        const { body, error } = this._qeBody(), q = this._qe;
        const need = !body.label ? ['qe-label', this.t('qa.f.name', 'Name')] : !q.place ? ['qe-place', this.t('qa.f.target', 'Device, group or sequence')]
            : !q.place.startsWith('s:') && !q.command ? ['qe-command', this.t('qa.f.command', 'Command')] : null;
        if (need) { this._qmSay(`${need[1]}: ${this.t('commands.required', 'required')}`, 'error'); document.getElementById(need[0]).focus(); return; }
        if (error) { this._qmSay(error, 'error'); return; }
        const btn = document.getElementById('quickSave');
        btn.disabled = true;
        try {
            const saved = await this._ruleOp('/api/quick-actions' + (q.id ? '/' + encodeURIComponent(q.id) : ''), body, q.id ? 'PUT' : 'POST');
            this._qe = null;
            this._qaBusy = false;
            await this.refreshQuick();
            this.showToast('success', body.label, this.t('common.saved', 'Saved'));
            if (this._qm?.adding) {
                document.getElementById('quickModal')._returnFocus = null;       // its button may be gone: the new action instead
                this.closeQuickActions();
                document.querySelector(`#quickActions [data-qa="${CSS.escape(saved.quick_action.id)}"] .qa-go`)?.focus();
                return;
            }
            this._qmShowList();
            document.getElementById('quickAdd').focus();
        } catch (e) { this._qmSay(this._qeWhy(e.message), 'error'); } finally { btn.disabled = false; }
    },

    // a refusal starts with the API's name of the field: here the words are enough
    _qeWhy(text) { return text.split(' · ').map(s => s.replace(/^[a-z_.]+: /, '')).map(s => s.charAt(0).toUpperCase() + s.slice(1)).join(' · '); },

    async deleteQuickAction(id) {
        const find = () => (this._qa || []).find(x => x.id === (this._qe?.id || id)), a = find();
        const active = x => { const is = !!x && ['active', 'sending'].includes(x.state); if (is) this._qmSay(this.t('qa.activeFirst', '{name} is active: stop it first.', { name: x.label }), 'error'); return is; };
        if (active(a)) return;
        if (!a || !await this.confirmAction({ title: this.t('qa.delete', 'Delete {name}?', { name: a.label }), danger: true,
            message: this.t('qa.deleteMsg', 'The action goes away. Its device, command or sequence stays as it is.'), confirmLabel: this.t('common.delete', 'Delete') })) return;
        try {
            await this._ruleOp('/api/quick-actions/' + encodeURIComponent(a.id), null, 'DELETE');
            this._qe = null;
            this._qaBusy = false;
            await this.refreshQuick();
            if ((this._qa || []).length) this._qmShowList(); else this.closeQuickActions();
        } catch (e) {
            // somebody started it since the last reading: said as the page says it
            this._qaBusy = false;
            await this.refreshQuick();
            if (!active(find())) this._qmSay(e.message, 'error');
        }
    },
});
