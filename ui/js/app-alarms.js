// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
/*
 * The Alarms page (ADR-0073): what is wrong now or nobody has seen yet, with
 * Acknowledge; below it, what was. The header counts what waits to be seen.
 */
Object.assign(JanitzaMonitor.prototype, {

    renderAlarmsPage() {
        this._stopAlarmsPoll();
        this._loadAlarms();
        this._alarmsTimer = setInterval(() => this._loadAlarms(), 5000);
    },

    _stopAlarmsPoll() { clearInterval(this._alarmsTimer); this._alarmsTimer = null; },

    async _loadAlarms() {
        const el = document.getElementById('alarmsContent');
        if (!el) return;
        // what the Dashboard counts, from its own source: the list is filled by
        // the alerts, which wait before they speak and may be turned off
        const soft = url => this._getJson(url, 8000).catch(() => null);
        const around = Promise.all([soft('/api/status/resources'), soft('/api/fleet')]);
        let d;
        try { d = await this._getJson('/api/alarms?history=100'); }
        catch (e) {
            if (this._alarms && el.children.length && !el.querySelector(':scope > [role="alert"]')) this._markOld(el, e);
            else el.innerHTML = this._loadFailed(this.t('alarms.loadFailed', 'The alarms could not be loaded'), e,
                `<button type="button" class="btn btn-ghost btn-sm" ${this._act('_loadAlarms', [])}>${this._esc(this.t('common.retry', 'Try again'))}</button>`);
            return;
        }
        const [res, fleet] = await around;
        d.starting = res && res.uptime_s < this.ALARM_START_S;
        d.fleet = fleet;
        this._alarms = d;
        this._paintAlarmPill(d.counts);
        this._paintAlarms(el, d);
    },

    // a device that never answered is announced only 120 s after it is first
    // looked at (link_alerts.py FIRST_DOWN_GRACE_S), and that is a little after the start
    ALARM_START_S: 150,

    // the Dashboard's problem devices (its own ranking) this list does not hold
    // yet: [{d, link, active}]
    _alarmsMissing(d) {
        const held = d.alarms.filter(a => !a.cleared);
        return ((d.fleet || {}).devices || []).filter(x => x.enabled !== false && this._fleetRank(x) < 50).map(x => {
            const mine = held.filter(a => a.device === x.id);
            const level = DeviceState.level(DeviceState.of(x));
            return { d: x,
                link: ['critical', 'warning'].includes(level) && !mine.some(a => a.key === `dev:${x.id}:down`),
                active: ((x.alarms || {}).active || []).filter(v => !mine.some(a => a.key === `alarm:${x.id}:${v.field}`
                    || (String(a.key).startsWith(`thr:${x.id}:`) && String(a.message).startsWith(`${v.label} = `)))) };
        }).filter(m => m.link || m.active.length);
    },

    _alarmsMissingHtml(missing, starting) {
        const t = (k, d, p) => this._esc(this.t(k, d, p));
        return `<section class="st-attn alarms-missing"><div class="st-attn-box"><h3 class="st-attn-title">${t('alarms.notListed', 'On the Dashboard, not in this list')} · ${missing.length}</h3>
            <p class="field-hint">${starting ? t('alarms.notListedStart', 'The gateway has just started: a fault enters the list after it has lasted a while.')
                : t('alarms.notListedWhy', 'A device that stops answering enters the list after a short wait. A value over its limit enters it only while its signal is on.')}
                <a href="#" class="ub-inline" ${this._act('openSettingsTab', ['alerts'])}>${t('alarms.toSignals', 'Settings → Alerts')}</a></p>
            <ul>${missing.map(m => `<li class="st-issue" data-missing="${this._esc(m.d.id)}"><b><a class="ub-inline" href="#/devices/${encodeURIComponent(m.d.id)}">${this._esc(m.d.name || m.d.id)}</a></b>
                ${m.link ? this._verdictChip(m.d, DeviceState.of(m.d)) : ''} ${m.active.length ? this._esc(this._alarmsSaid(m.active)) : ''}</li>`).join('')}</ul></div></section>`;
    },

    _alarmsEmpty(d, missing) {
        if (d.starting) return this._emptyState({ icon: 'bi-hourglass-split', title: this.t('alarms.checking', 'The check is still running'),
            body: this.t('alarms.checkingBody', 'The gateway has just started. A device that does not answer is announced only after about two minutes.') });
        if (missing.length) return this._emptyState({ icon: 'bi-info-circle', title: this.t('alarms.none', 'No alarms'),
            body: this.t('alarms.noneButBody', 'Nothing waits to be acknowledged, but the devices above need attention.') });
        if (!d.fleet) return this._emptyState({ icon: 'bi-info-circle', title: this.t('alarms.none', 'No alarms'),
            body: this.t('alarms.noneUnsureBody', 'Nothing waits to be acknowledged. The state of the devices could not be read.') });
        return this._emptyState({ icon: 'bi-check-circle', title: this.t('alarms.none', 'No alarms'),
            body: this.t('alarms.noneBody', 'Nothing is wrong, and nothing waits to be acknowledged.') });
    },

    // An alarm's text in the page's language. The gateway sends an English
    // sentence; its key says which one it is. A sentence not known here is
    // shown as it came: [key, sentence, name of the text, its default]
    _ALARM_TEXTS: [
        [/^(dev:.*|mqtt|influx):down$/, /^down — not responding$/, 'down', 'not responding'],
        [/^(dev:.*|mqtt|influx):down$/, /^down — (?<why>.*)$/, 'downWhy', 'not responding — {why}'],
        [/^thr:/, /^(?<what>.*) = (?<value>\S+)(?<u> .*)? — above (?:warning|danger) limit (?<limit>.*)$/, 'above', '{what} = {value}{u}, above the limit of {limit}'],
        [/^thr:/, /^(?<what>.*) = (?<value>\S+)(?<u> .*)? — below (?:warning|danger) limit (?<limit>.*)$/, 'below', '{what} = {value}{u}, below the limit of {limit}'],
        [/^thr:/, /^(?<what>.*) = (?<value>\S+)(?<u> .*)? — back to normal$/, 'normal', '{what} = {value}{u}, back to normal'],
        [/^lat:/, /^read latency (?<n>\S+) ms exceeds (?<max>\S+) ms$/, 'latency', 'a read takes {n} ms, over the limit of {max} ms'],
        [/^influx-auth$/, /^InfluxDB rejects writes/, 'influxAuth', 'InfluxDB refuses the writes: the token was changed or the bucket is missing. Points wait in the gateway until this is fixed.'],
        [/^archive:/, /^the archive did not run: (?<why>.*)$/, 'archiveRun', 'the archive did not run: {why}'],
        [/^archive:/, /^(?<bucket>.*): (?<n>\d+) rows of the archive were refused by InfluxDB$/, 'archiveRefused', '{bucket}: {n} rows of the archive were refused by InfluxDB. Check the archive.'],
        [/^archive:/, /^(?<bucket>.*): points not in the 5-minute archive yet expire in less than 30 days$/, 'archiveExpire', '{bucket}: points not in the 5-minute archive yet expire in less than 30 days'],
        [/^archive:/, /^(?<bucket>.*): no 5-minute archive: a bucket with the name of its archive exists and is not ours$/, 'archiveTaken', '{bucket}: no 5-minute archive: a bucket with the name of its archive exists and is not ours'],
        [/^archive:/, /^(?<bucket>.*): no 5-minute archive: its archive bucket has an expiry$/, 'archiveExpires', '{bucket}: no 5-minute archive: its archive bucket has an expiry'],
        [/^archive:/, /^(?<bucket>.*): no 5-minute archive: it is itself the archive/, 'archiveIs', '{bucket}: no 5-minute archive: it is itself the archive of another bucket. Give the device a bucket of its own.'],
        [/^archive:/, /^(?<bucket>.*): no 5-minute archive: the bucket does not exist/, 'archiveNone', '{bucket}: no 5-minute archive: the bucket does not exist, or the token may not see it'],
        [/^buffer$/, /^store-and-forward buffer (?<n>\S+) points exceeds (?<max>\S+)$/, 'buffer', '{n} points wait to be written, over the limit of {max}'],
        [/^dropped-schema$/, /^(?<n>\d+) point\(s\) rejected/, 'dropSchema', '{n} points refused by InfluxDB: the type of a field does not match. Check the types, not the buffer.'],
        [/^dropped-buffer$/, /^(?<n>\d+) point\(s\) dropped/, 'dropBuffer', '{n} points lost: the buffer was full, or they were too old. Raise the size or the retention of the buffer.'],
        [/^vmeter:.*:not_serving$/, /for (?<s>\d+) s/, 'vmNot', 'its consumers have had no live answer for {s} s: the source is too old'],
        [/^vmeter:.*:held$/, /for (?<s>\d+) s/, 'vmHeld', 'it has served held values for {s} s: its source is too old'],
        [/^vmeter:.*:consumer$/, /for (?<s>\d+) s/, 'vmConsumer', 'no request from its consumer for {s} s'],
        [/^bridge:.*:line$/, /^line errors (?<n>\S+)\/min .* over (?<max>\S+)\/min$/, 'busLine', '{n} line errors a minute, over the limit of {max}'],
        [/^bridge:.*:reconnects$/, /^(?<n>\S+) TCP reconnects in (?<s>\S+) s \(limit (?<max>\S+) per 10 min\)$/, 'busReconnects', '{n} TCP reconnects in {s} s (limit {max} in 10 min)'],
        [/^bridge:.*:silent$/, /^bus silent for (?<s>\S+) s while asked \(limit (?<max>\S+) s\)$/, 'busSilent', 'nothing answered on the bus for {s} s (limit {max} s)'],
    ],
    _alarmText(a) {
        const key = String(a.key || ''), msg = String(a.message || '');
        if (key.startsWith('alarm:')) {              // "<its template's name>: <the word it says>"
            const at = msg.lastIndexOf(': ');
            return at < 0 ? msg : this._alarmWords(msg.slice(0, at), msg.slice(at + 2), key.split(':').slice(2).join(':').split('@')[0]);
        }
        for (const [k, re, name, def] of this._ALARM_TEXTS) {
            const m = k.test(key) && re.exec(msg);
            if (!m) continue;
            const p = { u: '', ...m.groups };
            p.u = p.u || '';
            if (p.what) {                            // the message names it by its label; the device says which field that is
                const dev = key.split(':')[1], fleet = [this._alarms?.fleet, this._st?.data?.fleet].flatMap(f => (f || {}).devices || []);
                const at = fleet.filter(x => x.id === dev).flatMap(x => (x.alarms || {}).active || []).find(x => x.label === p.what);
                p.what = this._labelWord(p.what, at && at.field);
            }
            if (p.why) {                             // the device's own reason, while it is the same one
                const d = (this.status?.devices || []).find(x => x.id === a.device && x.health_reason === p.why);
                if (d) p.why = DeviceState.why(d, this.t.bind(this));
            }
            return this.t('alarmtx.' + name, def, p);
        }
        return msg;
    },

    _alarmWhen(ts) {
        if (!ts) return '';
        const at = new Date(ts * 1000), today = at.toDateString() === new Date().toDateString();
        return at.toLocaleString(this._loc(), today ? { timeStyle: 'medium' } : { dateStyle: 'short', timeStyle: 'short' });
    },

    _alarmSev(s) {
        return s === 'error'
            ? `<span class="st-badge st-error"><i aria-hidden="true" class="bi bi-x-octagon-fill"></i> ${this._esc(this.t('alarms.error', 'Alarm'))}</span>`
            : `<span class="st-badge st-warn"><i aria-hidden="true" class="bi bi-exclamation-triangle-fill"></i> ${this._esc(this.t('alarms.warn', 'Warning'))}</span>`;
    },

    _alarmState(a) {
        const t = (k, d, p) => this._esc(this.t(k, d, p));
        const over = a.event ? t('alarms.once', 'happened once')
            : a.cleared ? t('alarms.over', 'over since {t}', { t: this._alarmWhen(a.cleared) }) : t('alarms.active', 'active');
        const seen = a.ack ? t('alarms.seen', 'acknowledged by {who}, {t}', { who: a.ack.by, t: this._alarmWhen(a.ack.ts) })
            + (a.ack.note ? `: “${this._esc(a.ack.note)}”` : '') : '';
        return `${a.cleared || a.event ? over : `<b>${over}</b>`}${seen ? `<div class="field-hint">${seen}</div>` : ''}`;
    },

    // the source, as the way to what the alarm is about
    _alarmSource(a) {
        const name = this._esc(a.source || a.about?.id || ''), at = a.about;
        if (!at) return name;
        const open = { device: this.t('alarms.toDevice', 'open the device'), bridge: this.t('alarms.toBridge', 'open the bridge'),
            rule: this.t('alarms.toRule', 'open the rule'), rules: this.t('alarms.toRules', 'open the rules'),
            sequence: this.t('alarms.toSequence', 'open the sequence'), virtual_meter: this.t('alarms.toVmeter', 'open the virtual meter'),
            settings: this.t('alarms.toSettings', 'open its settings'), status: this.t('alarms.toStatus', 'open the Status page') }[at.type];
        if (!open) return name;
        const to = at.type === 'device' ? `href="#/devices/${encodeURIComponent(at.id)}"` : `href="#" ${this._act('openAlarmTarget', [at.type, at.id])}`;
        return `<a ${to} class="ub-inline" title="${this._esc(open)}">${name}<span class="sr-only">, ${this._esc(open)}</span></a>`;
    },

    openAlarmTarget(type, id) {
        const seek = (sel, page) => {
            this._pendingFocus = { sel, until: Date.now() + 60000, done: false };
            this.navigateTo(page);
            this._applyPendingFocus();
        };
        if (type === 'rule') this.openRule(id);
        else if (type === 'bridge') this.openBridge(id);
        else if (type === 'sequence') seek(`[data-sequence="${CSS.escape(id)}"]`, 'rules');
        else if (type === 'virtual_meter') this.usedByOpen(type, id);
        else if (type === 'settings') this.openSettingsTab(id);
        else if (type === 'status') { this.navigateTo('status'); this.statusTab(id); }
        else if (type === 'rules') this.navigateTo('rules');
    },

    _alarmRows(list, past) {
        const t = (k, d, p) => this._esc(this.t(k, d, p));
        return `<div class="st-scroll"><table class="st-table alarms-table"><thead><tr>
            <th scope="col">${t('alarms.level', 'Level')}</th><th scope="col">${t('alarms.what', 'What')}</th>
            <th scope="col">${t('alarms.since', 'Raised')}</th><th scope="col">${t('alarms.state', 'State')}</th>
            ${past ? '' : `<th scope="col" data-live><span class="sr-only">${t('alarms.ack', 'Acknowledge')}</span></th>`}</tr></thead><tbody>${list.map(a => `
            <tr data-alarm="${this._esc(a.id)}"><td>${this._alarmSev(a.severity)}</td>
                <td><b>${this._alarmSource(a)}</b><div>${this._esc(this._alarmText(a))}</div></td>
                <td class="num">${this._esc(this._alarmWhen(a.raised))}${a.count > 1 ? `<div class="field-hint">${t('alarms.times', '{n} times since {t}', { n: a.count, t: this._alarmWhen(a.first) })}</div>` : ''}</td>
                <td>${this._alarmState(a)}</td>
                ${past ? '' : `<td data-live>${a.ack ? '' : `<button type="button" class="btn btn-ghost btn-sm" ${this._act('ackAlarm', [a.id])}
                    aria-label="${t('alarms.ackOne', 'Acknowledge: {what}', { what: `${a.source}, ${a.message}` })}"><i aria-hidden="true" class="bi bi-check2"></i> ${t('alarms.ack', 'Acknowledge')}</button>`}</td>`}
            </tr>`).join('')}</tbody></table></div>`;
    },

    _paintAlarms(el, d) {
        const t = (k, def, p) => this._esc(this.t(k, def, p));
        const waiting = d.alarms.filter(a => !a.ack);
        const all = document.getElementById('alarmsAckAll');
        if (all) { all.hidden = waiting.length < 2; all.lastElementChild.textContent = this.t('alarms.ackAll', 'Acknowledge all ({n})', { n: waiting.length }); }
        // the button under the finger keeps the focus across a refresh
        const focused = document.activeElement?.closest?.('[data-alarm]')?.dataset.alarm;
        const open = el.querySelector('details')?.open, onPast = document.activeElement?.matches?.('.alarms-past > summary');
        const onLink = document.activeElement?.tagName === 'A';
        const at = focused ? [...el.querySelectorAll('[data-alarm] button')].indexOf(document.activeElement) : -1;
        const missing = this._alarmsMissing(d);
        el.innerHTML = (missing.length ? this._alarmsMissingHtml(missing, d.starting) : '') + (d.alarms.length ? this._alarmRows(d.alarms, false)
            : this._alarmsEmpty(d, missing))
            + (d.history.length ? `<details class="alarms-past" ${open ? 'open' : ''}><summary>${t('alarms.past', 'What was ({n})', { n: d.history.length })}</summary>${this._alarmRows(d.history, true)}</details>` : '');
        if (onPast) el.querySelector('.alarms-past > summary')?.focus({ preventScroll: true });
        if (focused) {      // its button went with the acknowledge: the next one, else the page's title
            const left = el.querySelectorAll('[data-alarm] button');
            (el.querySelector(`[data-alarm="${CSS.escape(focused)}"] ${onLink ? 'a' : 'button'}`) || left[Math.min(Math.max(at, 0), left.length - 1)]
                || document.querySelector('#alarmsPage h2'))?.focus({ preventScroll: true });
        }
    },

    async ackAlarm(id) { await this._ackAlarms([id], '', this._alarms?.rev); },

    // what is on the screen, not what came meanwhile
    async ackAllAlarms() {
        const rev = this._alarms?.rev;
        const ids = (this._alarms?.alarms || []).filter(a => !a.ack).map(a => a.id);
        if (!ids.length) return;
        const note = await this.askValue({
            title: this.t('alarms.ackAllTitle', 'Acknowledge {n} alarms', { n: ids.length }),
            message: this.t('alarms.ackAllBody', 'What is still true stays in the list, as seen. Nothing is switched off or repaired by this.'),
            kind: 'text', initial: '', required: false, label: this.t('alarms.note', 'Note (optional)'),
            confirmLabel: this.t('alarms.ack', 'Acknowledge'),
        });
        if (note == null) return;
        await this._ackAlarms(ids, note, rev);
    },

    async _ackAlarms(ids, note, rev) {
        try {
            const r = await fetch('/api/alarms/ack', { method: 'POST', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ ids, note: String(note).slice(0, 300), ...(rev != null ? { rev } : {}) }) });
            const d = await r.json().catch(() => ({}));
            if (!r.ok) throw new Error(this._respError(r, d));
            if ((d.acknowledged || []).length < ids.length) {
                this.showToast('warning', this.t('alarms.changed', 'Changed meanwhile'), this.t('alarms.changedBody', 'An alarm got worse, came again or was already acknowledged after you saw it: look at the list once more.'));
            }
        } catch (e) {
            this.showToast('error', this.t('alarms.ackFailed', 'Not acknowledged'), e.message);
        }
        await this._loadAlarms();
    },

    // the phone's one status sign (M11): the worst of what the pills say; it
    // opens the Status page
    _paintStatusAll() {
        const b = document.getElementById('statusAll');
        if (!b) return;
        const on = ['statusDevices', 'statusMqtt', 'statusInflux', 'statusVmeter'].map(id => document.getElementById(id))
            .filter(p => p && !p.hidden && !p.classList.contains('disabled'));
        const bad = on.filter(p => p.classList.contains('disconnected')), some = on.filter(p => p.classList.contains('partial'));
        b.classList.toggle('disconnected', !!bad.length);
        b.classList.toggle('partial', !bad.length && !!some.length);
        b.classList.toggle('connected', !bad.length && !some.length);
        const list = [...bad, ...some].map(p => p.getAttribute('aria-label'));
        const say = list.length ? this.t('status.allBad', 'Status: {list}', { list: list.join('; ') }) : this.t('status.allFine', 'Status: everything works');
        b.setAttribute('aria-label', say);
        b.title = say;
    },

    _paintAlarmPill(c) {
        const pill = document.getElementById('statusAlarms');
        if (!pill || !c) return;
        const n = c.unacknowledged || 0;
        pill.hidden = !n && !c.active;
        pill.classList.toggle('disconnected', c.worst === 'error');
        pill.classList.toggle('partial', c.worst === 'warn');
        pill.querySelector('#alarmsCount').textContent = String(n || c.active);
        const say = this.t('alarms.pill', 'Alarms: {n} not acknowledged, {m} active', { n, m: c.active || 0 });
        pill.title = say;
        pill.setAttribute('aria-label', say);
    },
});
