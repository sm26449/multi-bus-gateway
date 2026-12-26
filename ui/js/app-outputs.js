/* Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
 * Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>
 * SPDX-License-Identifier: AGPL-3.0-or-later
 */
// A device's Outputs tab: where its values go. On the left, every output with
// its state and a one-line summary (which is also the answer to "where does
// this device publish?"); on the right, the chosen one's settings.
//
// Each output is described ONCE in _outputDefs(): its switch, its state, its
// summary and its settings. The list, the header, the switch and the
// remembered choice are built from that description, so an output added
// later is one entry, not another card to copy.
//
// One way to save: the Edit device modal (this._outStage set). Every switch
// and setting changes the modal's draft ({draft, set(path, v)}); nothing is
// sent until the modal's one Save. Each input names its draft path
// (data-draft-path, data-draft-kind), the modal reads it back.
// A lock the modal holds (the primary's MQTT, InfluxDB and the gateway's HA
// switch) is said beside its control with its way there (_outLock).
Object.assign(JanitzaMonitor.prototype, {

    // a value of the draft (staged) or the page's (at once)
    _outVal(path, now) {
        const st = this._outStage;
        return st ? st.draft.cur[path] : now;
    },

    _outputDefs() {
        const s = this._devDetail, d = s.data, id = s.id;
        const t = (k, f) => this.t(k, f);
        const primary = !!s.primary, unit = !!s.endpoint_id;
        const st = this._outStage;
        const rp = st ? { ...(s.entry?.rest_push || {}), enabled: st.draft.cur['outputs.rest_push.enabled'],
                          url: st.draft.cur['outputs.rest_push.url'] } : (s.entry?.rest_push || {});
        const opcuaOn = this._outVal('outputs.opcua.enabled', !!d.opcua_enabled);
        const installation = t('devices.sink.endpointLevel', 'Set on the installation — applies to every unit');
        const endpointWide = unit ? t('devices.endpointUnit.sinkShared', 'Declared on the installation — switching this applies to every unit of') + ` <code>${this._esc(s.endpoint_id)}</code>.` : '';
        const opcuaFields = this._outVal('outputs.opcua.fields', d.opcua_fields || []) || [];
        let restHost = '';
        try { restHost = rp.url ? new URL(rp.url).host : ''; } catch (e) { restHost = rp.url || ''; }
        // a switch changes the draft (the modal saves it)
        const stage = path => on => st.set(path, on);
        return [
            { key: 'mqtt', icon: 'broadcast', title: 'MQTT',
              on: !!this._outVal('outputs.mqtt.enabled', d.mqtt_enabled), sink: s.sinks?.mqtt, summary: d.topic_prefix,
              lock: primary ? t('devices.sink.lockedPrimary', 'Always on for device #1') : unit ? installation : '',
              held: this._outLock('outputs.mqtt'),
              body: () => this._outMqttBody(d, primary, unit),
              set: stage('outputs.mqtt.enabled') },
            { key: 'influxdb', icon: 'database', title: 'InfluxDB',
              on: !!this._outVal('outputs.influxdb.enabled', d.influxdb_enabled), sink: s.sinks?.influxdb, summary: d.bucket,
              lock: primary ? t('devices.sink.lockedPrimary', 'Always on for device #1') : unit ? installation : '',
              held: this._outLock('outputs.influxdb'),
              body: () => this._outInfluxBody(d, primary, unit),
              set: stage('outputs.influxdb.enabled') },
            { key: 'http', icon: 'braces', title: t('devices.sink.httpTitle', 'HTTP / JSON output'),
              on: !!this._outVal('outputs.http_output', d.http_output_enabled), sink: s.sinks?.http, summary: `/api/meters/${id}`, scope: endpointWide,
              body: () => this._outHttpBody(d, id),
              set: stage('outputs.http_output'),
              shown: () => d.http_output_enabled && this._loadHttpFeed(id) },
            { key: 'opcua', icon: 'hdd-network', title: 'OPC UA',
              on: !!opcuaOn, sink: s.sinks?.opcua,
              summary: opcuaFields.length ? t('devices.sink.opcuaCount', '{n} chosen').replace('{n}', opcuaFields.length)
                                          : t('devices.sink.opcuaAll', 'Every value'),
              scope: unit ? t('devices.sink.opcuaGroup', 'Set for every unit of its group — they share a template, so they share the choice.') : '',
              body: () => this._outOpcuaBody(d),
              set: stage('outputs.opcua.enabled'),
              shown: () => opcuaOn && (opcuaFields.length || this._outOpcuaChosen) && this._loadOpcuaFields(id) },
            { key: 'rest', icon: 'cloud-upload', title: t('rest.title', 'REST push'),
              on: !!rp.enabled, sink: s.sinks?.rest, summary: restHost, scope: endpointWide,
              body: () => this._outRestBody(rp),
              set: stage('outputs.rest_push.enabled') },
        ];
    },

    // a lock the Edit modal holds for an output (the server's, e.g. the
    // primary's): its words and its way there are said beside the switch
    _outLock(field) {
        const st = this._outStage;
        return (st && (st.locks || []).find(l => l.field === field)) || null;
    },

    // a staged input: the draft path it edits and how its value reads
    // (bool | num | mode | text | headers | fields)
    _outIn(path, kind) {
        return this._outStage ? ` data-draft-path="${path}" data-draft-kind="${kind}"` : '';
    },

    // ── the frame: list + chosen output ──
    _outputsHtml() {
        const defs = this._outputDefs();
        const cur = defs.find(o => o.key === this._outputKey()) || defs[0];
        const t = (k, f) => this.t(k, f);
        const unit = this._devDetail.endpoint_id;
        return `
        ${unit ? `<div class="field-hint outputs-unit-note">
            <span><i aria-hidden="true" class="bi bi-diagram-3"></i> ${t('devices.endpointUnit.outputs', 'Where this unit publishes is set on its installation, per group, and applies to every unit of the group.')}</span>
            <button class="btn btn-secondary btn-sm" ${this._act('openEndpointDetail', [unit])}><i aria-hidden="true" class="bi bi-diagram-3"></i> ${t('devices.openInstallation', 'Open installation')}</button>
        </div>` : ''}
        <div class="outputs-layout">
            <div class="outputs-nav" role="tablist" aria-orientation="vertical" aria-label="${t('devices.outputs.where', 'Where the values go')}">
                ${defs.map(o => this._outputNavItem(o, o === cur)).join('')}
            </div>
            <section class="outputs-detail settings-card" role="tabpanel" id="outDetail" aria-labelledby="outTab-${cur.key}">
                ${this._outputDetailHtml(cur)}
            </section>
        </div>`;
    },

    _outputNavItem(o, selected) {
        const st = this._sinkState(o.sink, o.on, this._devDetail?.entry?.connected);
        return `
        <button type="button" role="tab" class="outputs-nav-item${selected ? ' active' : ''}" id="outTab-${o.key}"
                aria-selected="${selected}" aria-controls="outDetail" tabindex="${selected ? 0 : -1}"
                ${this._act('selectOutput', [o.key])}>
            <i aria-hidden="true" class="bi bi-${o.icon}"></i>
            <span class="o-main">
                <span class="o-title">${this._esc(o.title)}</span>
                ${o.on && o.summary ? `<span class="o-summary">${this._esc(o.summary)}</span>` : ''}
            </span>
            <span class="o-state ${st.cls}"><span class="o-dot" aria-hidden="true"></span>${this._esc(st.label)}</span>
        </button>`;
    },

    _outputDetailHtml(o) {
        const t = (k, f) => this.t(k, f);
        return `
        <div class="settings-card-header">
            <h3><i aria-hidden="true" class="bi bi-${o.icon}"></i> ${this._esc(o.title)} ${this._sinkStatusPill(o.sink, o.on, this._devDetail?.entry?.connected)}</h3>
            <label class="switch-label" ${o.lock && !o.held ? `title="${this._esc(o.lock)}"` : ''}>
                <input data-admin type="checkbox" id="outEnabled" ${o.on ? 'checked' : ''}
                       ${o.held ? 'aria-disabled="true" data-de-locked="1" aria-describedby="outEnabledLock"' : o.lock ? 'disabled' : ''}
                       ${this._act('toggleOutput', [o.key], {el: true, on: 'change'})}>
                <span>${t('devices.sink.enable', 'Enable')}</span>
            </label>
        </div>
        <div class="settings-card-body">
            ${o.body()}
            ${o.held ? this._deLockHtml(o.held, 'outEnabledLock')
                : o.lock ? `<p class="field-hint"><i aria-hidden="true" class="bi bi-lock"></i> ${this._esc(o.lock)}</p>` : ''}
            ${o.scope ? `<p class="field-hint"><i aria-hidden="true" class="bi bi-diagram-3"></i> ${o.scope}</p>` : ''}
        </div>`;
    },

    // which output is open: the last one chosen (any device), else the first
    _outputKey() {
        if (this._outputSel) return this._outputSel;
        try { return localStorage.getItem('mbg-output') || ''; } catch (e) { return ''; }
    },

    selectOutput(key) {
        this._outputSel = key;
        try { localStorage.setItem('mbg-output', key); } catch (e) { /* remembered for this page only */ }
        this._renderOutputs(true);
    },

    _renderOutputs(focus = false) {
        // the modal's Outputs section while it stages, else the page's editor
        const host = document.getElementById(this._outStage?.host || '');
        if (!host || !this._devDetail) return;
        host.innerHTML = this._outputsHtml();
        const nav = host.querySelector('.outputs-nav');
        if (nav) nav.addEventListener('keydown', ev => this._outputsKey(ev, nav));
        const active = host.querySelector('.outputs-nav-item.active');
        this._outNavInView(host);
        if (focus) active?.focus({ preventScroll: true });
        this._outputShown();
    },

    // a phone shows the list as a row: bring the open one into view, sideways
    // only (again when a hidden list is shown: the Edit modal's section)
    _outNavInView(host) {
        const nav = host && host.querySelector('.outputs-nav');
        const active = host && host.querySelector('.outputs-nav-item.active');
        if (nav && active && nav.scrollWidth > nav.clientWidth) {
            nav.scrollLeft = Math.max(0, active.offsetLeft - nav.offsetLeft - 8);
        }
    },

    // the arrows move along the list (either way: it is a row on a phone)
    _outputsKey(ev, nav) {
        const items = [...nav.querySelectorAll('.outputs-nav-item')];
        const i = items.indexOf(document.activeElement);
        if (i < 0) return;
        const step = { ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1 }[ev.key];
        const to = ev.key === 'Home' ? 0 : ev.key === 'End' ? items.length - 1
                 : step ? (i + step + items.length) % items.length : null;
        if (to === null) return;
        ev.preventDefault();
        this.selectOutput(items[to].id.replace('outTab-', ''));
    },

    // what an output loads when it is shown (the JSON feed, the chosen values)
    _outputShown() {
        const cur = this._outputDefs().find(o => o.key === this._outputKey()) || this._outputDefs()[0];
        if (cur.shown) cur.shown();
    },

    // the draft, saved with the modal
    toggleOutput(key, el) {
        const o = this._outputDefs().find(x => x.key === key);
        if (!o) return;
        o.set(!!el.checked);
        this._renderOutputs();
        document.getElementById('outEnabled')?.focus();
    },

    // state shared by the list, the header pill and the device overview
    _sinkState(sink, enabled, deviceLive) {
        const t = (k, f) => this.t(k, f);
        if (!enabled) return { cls: 'off', label: t('devices.sink.off', 'off here'),
            tip: this._roleHint('devices.sink.offTip', 'Turned off for this device (its ⋯ → Outputs…).', 'devices.sink.offTipOther', 'Turned off for this device.') };
        if (!sink?.available) return { cls: 'off', label: t('devices.sink.noService', 'off in Settings'),
            tip: t('devices.sink.noServiceTip', 'The service is off for the whole gateway (Settings).') };
        if (!sink.connected) return { cls: 'warn', label: t('devices.sink.down', 'not connected') };
        if (deviceLive === false) return { cls: 'warn', label: t('devices.sink.idle', 'idle · no data') };
        return { cls: 'ok', label: t('devices.sink.active', 'active') };
    },

    _sinkStatusPill(sink, enabled, deviceLive) {
        const st = this._sinkState(sink, enabled, deviceLive);
        return `<span class="sink-pill ${st.cls}"${st.tip ? ` title="${this._esc(st.tip)}"` : ''}>${this._esc(st.label)}</span>`;
    },

    _outMqttBody(d, primary, unit) {
        const t = (k, f) => this.t(k, f);
        // the gateway's own HA switch, held for the primary: said, with Settings → MQTT
        const haLock = this._outLock('outputs.ha_discovery');
        return `
        <div class="form-group"><label class="form-label" for="ddvTopic">${t('devices.wizard.topicPrefix', 'MQTT topic prefix')}</label>
            <input type="text" id="ddvTopic" class="input" value="${this._esc(d.topic_prefix)}" disabled></div>
        <label style="display:flex;align-items:center;gap:8px;margin-top:6px;font-size:13px;">
            <input data-admin type="checkbox" id="ddvHaDisc" ${this._outVal('outputs.ha_discovery', d.ha_discovery_enabled) ? 'checked' : ''}
                   ${haLock ? 'aria-disabled="true" data-de-locked="1" aria-describedby="ddvHaDiscLock"' : unit || primary ? 'disabled' : ''}
                   ${this._outIn('outputs.ha_discovery', 'bool')}>
            ${t('devices.wizard.haDiscovery', 'Publish Home Assistant MQTT discovery for this device')}</label>
        ${haLock ? this._deLockHtml(haLock, 'ddvHaDiscLock') : ''}
        ${unit ? '' : `<p class="field-hint"><i aria-hidden="true" class="bi bi-lock"></i> ${primary
            ? t('devices.sink.mqttLockNote', 'Topic and MQTT output are fixed for device #1 (protects existing history & Home Assistant).')
            : t('devices.sink.routeLockNote', 'Topic prefix is fixed after creation — changing it would orphan existing history & HA entities.')}</p>`}
        ${this._outPublishingHtml('mqtt')}`;
    },

    _outInfluxBody(d, primary, unit) {
        const t = (k, f) => this.t(k, f);
        return `
        <div class="form-row">
            <div class="form-group"><label class="form-label" for="ddvBucket">${t('devices.wizard.bucket', 'InfluxDB bucket')}</label>
                <input type="text" id="ddvBucket" class="input" value="${this._esc(d.bucket)}" disabled></div>
            <div class="form-group"><label class="form-label" for="ddvTag">${t('devices.wizard.deviceTag', 'Influx device tag')}</label>
                <input type="text" id="ddvTag" class="input" value="${this._esc(d.device_tag)}" disabled></div>
        </div>
        ${unit ? '' : `<p class="field-hint"><i aria-hidden="true" class="bi bi-lock"></i> ${primary
            ? t('devices.sink.influxLockNote', 'Bucket and tag are fixed for device #1 (protects existing history).')
            : t('devices.sink.influxLockNoteEdit', 'Bucket and tag are fixed after creation — changing them would orphan existing history.')}</p>`}
        ${this._outPublishingHtml('influxdb')}`;
    },

    // ── publishing: when a value goes out (on change or every reading, how
    //    often an unchanged one is resent / at most how often a point is
    //    written) — the device's own, or the gateway's (Settings) ──
    _pubWords(sect, mode, secs, hb) {
        const t = (k, f) => this.t(k, f);
        const n = v => String(Number(v));
        if (sect === 'mqtt') {
            if (mode === 'all') return t('devices.pub.mqttAll', 'every reading');
            return Number(secs) > 0
                ? t('devices.pub.mqttChanged', 'on change · an unchanged value resent every {s} s').replace('{s}', n(secs))
                : t('devices.pub.mqttChangedOnly', 'on change only');
        }
        // ADR-0029: in `changed` mode an unchanged value is rewritten every hb s
        const rewrite = mode !== 'all' && Number(hb) > 0
            ? ' · ' + t('devices.pub.influxRewrite', 'an unchanged value rewritten every {s} s').replace('{s}', n(hb)) : '';
        return (mode === 'all' ? t('devices.pub.influxAll', 'every reading') : t('devices.pub.influxChanged', 'on change'))
            + ' · ' + t('devices.pub.influxAtMost', 'at most one point every {s} s').replace('{s}', n(secs)) + rewrite;
    },

    // the words for one section's publishing ({publish_mode, write_interval, heartbeat_interval})
    _pubSaid(sect, p) {
        const key = sect === 'mqtt' ? 'heartbeat_interval' : 'write_interval';
        return this._pubWords(sect, p.publish_mode, p[key], p.heartbeat_interval);
    },

    _outPublishingHtml(sect) {
        const p = this._devDetail.entry?.publishing;
        if (!p) return '';
        const t = (k, f) => this.t(k, f);
        const key = sect === 'mqtt' ? 'heartbeat_interval' : 'write_interval';
        const own = p.own[sect], set = p.settings[sect], eff = p.effective[sect];
        const settingsLink = `<a href="#" ${this._act('openSettingsTab', [sect])}>${t('devices.pub.settingsLink', 'Settings')} → ${sect === 'mqtt' ? 'MQTT' : 'InfluxDB'}</a>`;
        const head = `<h4 class="outputs-sub">${t('devices.pub.title', 'Publishing')}</h4>`;
        if (!p.editable) {
            return `${head}<p class="field-hint">${this._esc(this._pubSaid(sect, eff))} — ${t('devices.pub.primary', 'the gateway\'s own device follows')} ${settingsLink}.</p>`;
        }
        const asSettings = t('devices.pub.asSettings', 'As in Settings') + ` (${this._pubSaid(sect, set)})`;
        // staged (the Edit modal): the draft's values, read back by the modal
        const st = this._outStage;
        const val = k => (st ? st.draft.cur[`outputs.${sect}.${k}`] : own[k]);
        const mode = val('publish_mode') || '';
        const opt = (v, label) => `<option value="${v}" ${mode === v ? 'selected' : ''}>${this._esc(label)}</option>`;
        const unit = this._devDetail.endpoint_id;
        return `
        ${head}
        <div class="form-row">
            <div class="form-group flex-2"><label class="form-label" for="pubMode-${sect}">${t('devices.pub.when', 'Send a value')}</label>
                <select id="pubMode-${sect}" class="input" data-admin${this._outIn(`outputs.${sect}.publish_mode`, 'mode')}>
                    ${opt('', asSettings)}${opt('changed', t('devices.pub.onChange', 'On change'))}${opt('all', t('devices.pub.every', 'At every reading'))}
                </select></div>
            <div class="form-group"><label class="form-label" for="pubSecs-${sect}">${sect === 'mqtt'
                    ? t('devices.pub.heartbeat', 'Resend an unchanged value every (s)')
                    : t('devices.pub.interval', 'At most one point every (s)')}</label>
                <input type="number" id="pubSecs-${sect}" class="input" data-admin min="0" max="86400" step="1"${this._outIn(`outputs.${sect}.${key}`, 'num')}
                       value="${this._esc(val(key) ?? '')}" placeholder="${this._esc(String(set[key]))}"></div>
            ${sect === 'influxdb' ? `<div class="form-group"><label class="form-label" for="pubHb-influxdb">${t('influx.heartbeat', 'Rewrite an unchanged value every (s)')}</label>
                <input type="number" id="pubHb-influxdb" class="input" data-admin min="0" max="86400" step="1"${this._outIn('outputs.influxdb.heartbeat_interval', 'num')}
                       value="${this._esc(val('heartbeat_interval') ?? '')}" placeholder="${this._esc(String(set.heartbeat_interval))}"
                       aria-describedby="pubHbGw-influxdb pubHbZero-influxdb">
                <span class="field-hint"><span id="pubHbGw-influxdb">${this._esc(t('devices.pub.gateway', 'gateway: {s} s').replace('{s}', String(set.heartbeat_interval)))}</span>
                    · <span id="pubHbZero-influxdb">${this._esc(t('devices.pub.zeroRewrite', '0 = never rewrite'))}</span></span></div>` : ''}
        </div>
        <p class="field-hint">${t('devices.pub.blank', 'Blank = as in')} ${settingsLink}${sect === 'mqtt' ? ` · ${t('devices.pub.zero', '0 = never resend')}` : ''}.
            ${t('devices.pub.now', 'Now')}: <strong id="pubNow-${sect}">${this._esc(this._pubSaid(sect, eff))}</strong>.</p>
        ${unit ? `<p class="field-hint"><i aria-hidden="true" class="bi bi-diagram-3"></i> ${t('devices.pub.group', 'Set for every unit of its group.')}</p>` : ''}`;
    },

    async openSettingsTab(tab) {
        if (this._deLeave && !await this._deLeave()) return;     // the Edit modal closes first (asks when unsaved)
        this.navigateTo('config');
        this.switchConfigTab(tab);
    },

    _outHttpBody(d, id) {
        const t = (k, f) => this.t(k, f);
        const url = `${location.origin}/api/meters/${id}`;
        if (!this._outVal('outputs.http_output', d.http_output_enabled)) {
            return `<p class="field-hint">${t('devices.sink.httpNote', 'Serves this device\'s live values as read-only JSON, keyed by measurement name (Solar-API style) — pull it from any HTTP client without MQTT or InfluxDB. Guarded by the same IP allowlist / auth as the UI.')}</p>`;
        }
        if (!d.http_output_enabled) {                     // switched on in the draft: served once saved
            return `<p class="field-hint">${this._esc(t('devices.sink.httpAfterSave', 'Served at {url} once saved.').replace('{url}', url))}</p>`;
        }
        return `
        <div class="form-group">
            <label class="form-label" for="ddvHttpUrl">${t('devices.sink.httpUrl', 'JSON feed URL')}</label>
            <div style="display:flex;gap:6px;align-items:center;">
                <input type="text" id="ddvHttpUrl" class="input" value="${this._esc(url)}" readonly data-action="_selectEl" data-with-el>
                <button type="button" class="btn btn-sm btn-secondary" ${this._act('copyText', [url], {el: true})} title="${t('common.copy', 'Copy')}" aria-label="${t('common.copy', 'Copy')}"><i aria-hidden="true" class="bi bi-clipboard"></i></button>
                <a class="btn btn-sm btn-secondary" href="${this._esc(url)}" target="_blank" rel="noopener"><i aria-hidden="true" class="bi bi-box-arrow-up-right"></i> ${t('common.open', 'Open')}</a>
            </div>
        </div>
        <div id="ddvHttpFeed" class="http-feed">
            <div class="http-feed-head">
                <span id="ddvHttpStats" class="http-feed-stats">${t('common.loading', 'Loading…')}</span>
                <button type="button" class="btn btn-sm btn-secondary" ${this._act('_loadHttpFeed', [id])}><i aria-hidden="true" class="bi bi-arrow-clockwise"></i> ${t('common.refresh', 'Refresh')}</button>
            </div>
            <pre id="ddvHttpPreview" class="http-feed-preview" aria-live="polite"></pre>
        </div>`;
    },

    // a live snapshot of what the JSON feed serves (count · freshness · a preview)
    async _loadHttpFeed(id) {
        const stats = document.getElementById('ddvHttpStats');
        const pre = document.getElementById('ddvHttpPreview');
        if (!stats && !pre) return;
        if (stats) stats.textContent = this.t('common.loading', 'Loading…');
        try {
            const r = await fetch(`/api/meters/${encodeURIComponent(id)}`);
            if (!r.ok) throw new Error('HTTP ' + r.status);
            const d = await r.json();
            const n = Object.keys(d.values || {}).length;
            const fresh = !d.stale;
            const badge = `<span class="sink-pill ${fresh ? 'ok' : 'warn'}">${fresh
                ? this.t('devices.sink.freshBadge', 'fresh') : this.t('devices.sink.staleBadge', 'stale')}</span>`;
            if (stats) stats.innerHTML =
                `<strong>${n}</strong> ${this.t('devices.sink.httpValues', 'values')} · `
                + `${this.t('devices.sink.updated', 'updated')} ${this._esc(this._fmtFeedTime(d.ts))} ${badge}`;
            if (pre) pre.textContent = JSON.stringify(d, null, 2);
        } catch (e) {
            if (stats) stats.textContent = this.t('devices.sink.httpFetchErr', 'Could not load feed') + ': ' + e.message;
            if (pre) pre.textContent = '';
        }
    },

    _fmtFeedTime(ts) { return this._gatewayTime(ts); },

    // ── OPC UA ──
    _outOpcuaBody(d) {
        const s = this._devDetail.sinks?.opcua || {};
        const id = this._devDetail.id;
        const t = (k, f) => this.t(k, f);
        const st = this._outStage;
        const fields = this._outVal('outputs.opcua.fields', d.opcua_fields || []) || [];
        // staged: "only the values I choose" stays picked while none is ticked yet
        const chosen = fields.length > 0 || (!!st && !!this._outOpcuaChosen);
        const server = s.available
            ? `<code>${this._esc((s.endpoint || '').replace('0.0.0.0', location.hostname))}</code>`
            : t('devices.sink.opcuaServerOff', 'The OPC UA server is off — Settings → OPC UA.');
        return `
        <p class="field-hint">${this._esc(t('devices.sink.opcuaNote', 'Serves this device on the gateway\'s OPC UA server, for SCADA systems and HMI panels: each value with its quality and read time, under Devices/<device>/<value>.'))} ${server}</p>
        ${this._outVal('outputs.opcua.enabled', d.opcua_enabled) ? `
        <fieldset class="outputs-choice">
            <legend class="form-label">${t('devices.sink.opcuaWhich', 'Values served')}</legend>
            <label><input data-admin type="radio" name="ddvOpcuaMode" value="all" ${chosen ? '' : 'checked'} ${this._act('_opcuaMode', [id], {el: true, on: 'change'})}> ${t('devices.sink.opcuaAll', 'Every value')}</label>
            <label><input data-admin type="radio" name="ddvOpcuaMode" value="chosen" ${chosen ? 'checked' : ''} ${this._act('_opcuaMode', [id], {el: true, on: 'change'})}> ${t('devices.sink.opcuaChosen', 'Only the values I choose')}</label>
        </fieldset>
        <div id="ddvOpcuaPick" ${chosen ? '' : 'hidden'}>
            <input type="search" id="ddvOpcuaFilter" class="input" placeholder="${t('common.filter', 'Filter')}" aria-label="${t('common.filter', 'Filter')}" ${this._act('_opcuaFilter', [], {el: true, on: 'input'})}>
            <div id="ddvOpcuaList" class="outputs-pick-list"${this._outIn('outputs.opcua.fields', 'fields')}>${t('common.loading', 'Loading…')}</div>
            <div class="outputs-actions">
                <span id="ddvOpcuaCount" class="field-hint"></span>
            </div>
        </div>` : ''}`;
    },

    _opcuaMode(id, el) {
        const chosen = el.value === 'chosen';
        const pick = document.getElementById('ddvOpcuaPick');
        if (pick) pick.hidden = !chosen;
        this._outOpcuaChosen = chosen;                   // the draft (every value = no list)
        if (chosen) this._loadOpcuaFields(id);
        else this._outStage.set('outputs.opcua.fields', []);
    },

    async _loadOpcuaFields(id) {
        const list = document.getElementById('ddvOpcuaList');
        if (!list) return;
        let rows = [];
        try {
            rows = (await this._getJson(`/api/registers/selected?device=${encodeURIComponent(id)}`)).registers || [];
        } catch (e) {
            list.innerHTML = this._loadFailed(this.t('devices.sink.opcuaLoadFailed', 'The values could not be loaded'), e,
                `<button type="button" class="btn btn-ghost btn-sm" ${this._act('_loadOpcuaFields', [id])}>${this._esc(this.t('common.retry', 'Try again'))}</button>`);
            return;
        }
        const picked = new Set(this._outVal('outputs.opcua.fields', this._devDetail?.data?.opcua_fields || []) || []);
        const seen = new Set();
        rows = rows.filter(r => r.name && !seen.has(r.name) && seen.add(r.name));
        // a chosen value the device no longer declares stays visible, so it can be unticked
        for (const n of picked) if (!seen.has(n)) rows.push({ name: n, label: '' });
        list.innerHTML = rows.length ? rows.map(r => `
            <label class="opcua-pick" data-name="${this._esc((r.name + ' ' + (r.label || '')).toLowerCase())}">
                <input data-admin type="checkbox" value="${this._esc(r.name)}" ${picked.has(r.name) ? 'checked' : ''} ${this._act('_opcuaCount', [], {on: 'change'})}>
                <span>${this._esc(r.label || r.name)}</span> <code class="field-hint">${this._esc(r.name)}</code>${r.unit ? ` <span class="field-hint">${this._esc(r.unit)}</span>` : ''}
            </label>`).join('')
            : `<p class="field-hint">${this.t('devices.sink.opcuaNoValues', 'This device declares no values yet — choose its registers first (Measurements).')}</p>`;
        this._opcuaCount();
    },

    _opcuaFilter(el) {
        const q = (el.value || '').trim().toLowerCase();
        document.querySelectorAll('#ddvOpcuaList .opcua-pick').forEach(row => {
            row.hidden = !!q && !row.dataset.name.includes(q);
        });
    },

    _opcuaCount() {
        const n = document.querySelectorAll('#ddvOpcuaList input[type=checkbox]:checked').length;
        const c = document.getElementById('ddvOpcuaCount');
        if (c) c.textContent = this.t('devices.sink.opcuaCount', '{n} chosen').replace('{n}', n);
    },

    // ── REST push ──
    _outRestBody(rp) {
        const t = (k, f) => this.t(k, f);
        const id = this._devDetail.id;
        const last = rp.last || {};
        const st = this._outStage;
        // staged: the draft's values (the modal's Save sends them)
        const v = (k, now) => (st ? st.draft.cur[`outputs.rest_push.${k}`] : now);
        const hdrText = Object.entries(v('headers', rp.headers) || {}).map(([k, x]) => `${k}: ${x}`).join('\n');
        const statusLine = last.ts
            ? (last.ok ? `✓ ${t('rest.ok', 'push OK')} ${last.code ? '(' + last.code + ')' : ''}` : `✕ ${last.error || t('rest.failed', 'push failed')}`)
            : '';
        const fmt = v('format', rp.format);
        return `
        <div class="form-row">
            <div class="form-group flex-2"><label class="form-label" for="ddvRestUrl">${t('rest.url', 'POST URL')}</label>
                <input type="text" id="ddvRestUrl" class="input" value="${this._esc(v('url', rp.url) || '')}" placeholder="https://my-cloud/api/telemetry"${this._outIn('outputs.rest_push.url', 'text')}></div>
            <div class="form-group" style="max-width:110px"><label class="form-label" for="ddvRestInterval">${t('rest.interval', 'Interval (s)')}</label>
                <input type="number" id="ddvRestInterval" class="input" min="5" value="${this._esc(v('interval_s', rp.interval_s) || 30)}"${this._outIn('outputs.rest_push.interval_s', 'num')}></div>
            <div class="form-group" style="max-width:120px"><label class="form-label" for="ddvRestFormat">${t('rest.format', 'Format')}</label>
                <select id="ddvRestFormat" class="input"${this._outIn('outputs.rest_push.format', 'text')}><option value="native" ${fmt !== 'flat' ? 'selected' : ''}>native</option><option value="flat" ${fmt === 'flat' ? 'selected' : ''}>flat</option></select></div>
        </div>
        <div class="form-group"><label class="form-label" for="ddvRestHeaders">${t('rest.headers', 'Headers (Name: Value per line)')}</label>
            <textarea id="ddvRestHeaders" class="input" rows="2" spellcheck="false" placeholder="Authorization: Bearer …"${this._outIn('outputs.rest_push.headers', 'headers')}>${this._esc(hdrText)}</textarea></div>
        <label style="display:flex;align-items:center;gap:8px;margin-top:6px;">
            <input type="checkbox" id="ddvRestVerify" ${v('verify_tls', rp.verify_tls) !== false ? 'checked' : ''}${this._outIn('outputs.rest_push.verify_tls', 'bool')}> ${t('rest.verifyTls', 'Verify TLS certificate')}</label>
        <div class="rest-status" id="ddvRestStatus" aria-live="polite">${this._esc(statusLine)}</div>
        <div class="outputs-actions">
            <button type="button" data-live class="btn btn-ghost btn-sm" ${this._act('testRestPush', [id], { el: true })} ${rp.url ? '' : 'disabled'} aria-describedby="ddvRestTestHint"><i aria-hidden="true" class="bi bi-send"></i> ${t('rest.test', 'Test push')}</button>
        </div>
        <p class="field-hint" id="ddvRestTestHint">${this._esc(rp.url
            ? t('rest.testSaved', 'The test sends one push now, with the saved settings. What is changed here and not saved is not tested.')
            : t('rest.testNoUrl', 'To test it, save a URL first.'))}</p>
        <p class="field-hint"><i aria-hidden="true" class="bi bi-info-circle"></i> ${t('rest.note', 'POSTs the live values of this device as JSON to the URL every interval. External URLs are allowed. Put a Bearer / API key in Headers (stored masked).')}</p>`;
    },

    // one push with the SAVED settings; it stores nothing
    async testRestPush(id, el) {
        if (el) el.disabled = true;
        const say = (ok, text) => {
            const box = document.getElementById('ddvRestStatus');
            if (box) box.textContent = `${ok ? '✓' : '✕'} ${text}`;
            this.showToast(ok ? 'success' : 'error', this.t('rest.title', 'REST push'), text);
        };
        try {
            const r = await window.DeviceStore.devWrite(id, 'POST', `/api/devices/${encodeURIComponent(id)}/rest-push/test`);
            const d = await r.json().catch(() => ({}));
            if (!r.ok) say(false, this._respError(r, d));
            else if (d.ok) say(true, `${this.t('rest.ok', 'push OK')}${d.code ? ` (${d.code})` : ''}`);
            else say(false, d.error || this.t('rest.failed', 'push failed'));
        } catch (e) { say(false, this._loadWhy(e)); }
        finally { if (el) el.disabled = false; }
    },
});
