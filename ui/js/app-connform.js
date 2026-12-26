/* Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
 * Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>
 * SPDX-License-Identifier: AGPL-3.0-or-later
 */
// The connection form — augments JanitzaMonitor.prototype. The form object
// (_cfForm) under the connection step (conn-step.js: Add, prefix csAdd; the
// Edit modal, prefix ddv), which draws the questions and reads them back. Here:
// what a form holds and sends (ConnformModel's, connform-model.js), the parts
// the step takes as they are (the serial ports, MQTT, the timeout), the
// gateway's refusals placed at their fields, and Test.
//
//   _cfForm(host, px, M, opts) → the form; this._cf[px] is the live one
//   opts: { context: 'add'|'edit', primary, deviceId, template: () => id, onChange }
Object.assign(JanitzaMonitor.prototype, {

    // the form object of the connection step (conn-step.js): its model, what
    // it sends, its Test. The step gives it how it is drawn (form.html), read
    // back (form.inputs) and its fields named (form.fieldId), what more it
    // judges (form.moreErrors) and what the serial picker judges ports for
    // (form.pickerRole).
    _cfForm(host, px, M, opts = {}) {
        const CM = window.ConnformModel;
        const form = {
            px, opts, host,
            M: JSON.parse(JSON.stringify(M)),
            orig: JSON.parse(JSON.stringify(M)),
            shown: null,
        };
        form.M.keepalive = M.keepalive;
        form.orig.keepalive = M.keepalive;
        form.read = () => {
            const inputs = form.inputs();
            form.M = CM.apply(form.M, inputs, form.shown);
            // what was read is in M now: the next read counts what changed
            // since — a field cleared, refused and typed back to the value
            // the form first showed is read again (FINDINGS CAN-20)
            if (form.shown) form.shown = Object.assign({}, form.shown, inputs);
            let errors = CM.errors(form.M, (k, d) => this.t(k, d));
            // on a saved device only what is being changed can block a
            // save: a stored value the form would judge differently never
            // stops a rename (a value changed, not merely sent: the primary
            // sends its whole address, and a stored sub-second timeout must
            // not block a new host)
            const changed = opts.context === 'edit' ? new Set(CM.changed(form.M, form.orig)) : null;
            if (changed) {
                errors = Object.fromEntries(Object.entries(errors)
                    .filter(([p]) => changed.has(p.replace(/^connection\./, '').split('.')[0])));
            }
            if (form.moreErrors) Object.assign(errors, form.moreErrors(changed));
            return { model: form.M, errors };
        };
        form.payload = () => CM.payload(form.M, form.orig, { context: opts.context, primary: !!opts.primary });
        form.wire = () => CM.wire(form.M);
        form.testConnection = () => CM.testConnection(form.M, opts.context === 'edit' ? form.orig : null);
        form.dirty = () => Object.keys(CM.payload(form.M, form.orig, { context: 'edit', primary: !!opts.primary })).length > 0;
        form.showErrors = fields => {
            // a refusal at the path field is never hidden in a closed "Advanced"
            for (const p of Object.keys(fields || {})) {
                const id = form.fieldId(p);
                const adv = id ? document.getElementById(id)?.closest('details') : null;
                if (adv) adv.open = true;
            }
            return this._placeFieldErrors(host, fields, p => form.fieldId(p));
        };
        this._cf = this._cf || {};
        this._cf[px] = form;
        return form;
    },

    // a connection about to be sent: the adapter its bus is bound to is cleared
    // (null) when an edit moves the device to another address by hand — the
    // bus guard then learns the new one on the first connect
    _cfWithAdapter(form, conn) {
        if (!form || !conn || conn.bridge || !('host' in conn || 'port' in conn)) return conn;
        if (form.opts.context === 'edit') return { ...conn, adapter: null };
        return conn;
    },

    // `now` drawn again as `next`, around the field in use: that element (and
    // what holds it) stays in the page, so its focus, its selection and a
    // double click under way are never lost. false: it has no place in `next`
    // (`self`: its own attributes too)
    _cfSwap(now, next, self = false) {
        const path = (el, root) => { const out = []; for (let n = el; n && n !== root; n = n.parentElement) out.unshift(n); return out; };
        const attrs = (a, b) => {
            for (const { name } of [...a.attributes]) if (!b.hasAttribute(name)) a.removeAttribute(name);
            for (const { name, value } of [...b.attributes]) if (a.getAttribute(name) !== value) a.setAttribute(name, value);
        };
        if (self) attrs(now, next);
        const live = document.activeElement;
        const twin = live && live.id && live !== now && now.contains(live) && /^(INPUT|SELECT|TEXTAREA|BUTTON)$/.test(live.tagName)
            ? next.querySelector(`#${CSS.escape(live.id)}`) : null;
        const A = twin ? path(live, now) : [], B = twin ? path(twin, next) : [];
        if (!twin || live.type !== twin.type || A.length !== B.length || A.some((n, i) => n.tagName !== B[i].tagName)) {
            now.replaceChildren(...next.childNodes);
            return false;
        }
        // (its value now: a new value attribute alone changes an untouched field)
        const want = twin.value, checked = twin.checked, had = live.value;
        let p = now, q = next;
        A.forEach((a, i) => {
            const b = B[i], kids = [...q.childNodes], at = kids.indexOf(b);
            for (const n of [...p.childNodes]) if (n !== a) n.remove();
            a.before(...kids.slice(0, at));
            a.after(...kids.slice(at + 1));
            attrs(a, b);
            p = a; q = b;
        });
        const relisted = live.tagName === 'SELECT' && live.innerHTML !== twin.innerHTML;
        if (live.tagName === 'BUTTON' || relisted) live.replaceChildren(...twin.childNodes);
        // (options that move in one by one leave the first of them chosen)
        if (relisted) live.value = want;
        else if (/^(radio|checkbox)$/.test(live.type)) live.checked = checked;
        else if (live.tagName !== 'BUTTON' && had.trim() !== want && !(live.inputMode === 'numeric' && had !== '' && +had === +want)) {
            live.value = want;
            // another suggestion in the field just entered: typing replaces it
            if (live.tagName === 'INPUT') live.select();
        }
        return true;
    },

    // a redraw waits for a press under way to end: what is pressed is still
    // there when it is let go, so the click counts
    _cfAfterPress(fn) {
        if (!this._cfPress) {
            const s = this._cfPress = { down: false, todo: [] };
            const run = () => { clearTimeout(s.t); s.down = false; s.todo.splice(0).forEach(f => f()); };
            document.addEventListener('pointerdown', () => { s.down = true; clearTimeout(s.t); s.t = setTimeout(run, 1500); }, true);
            // in a field the first press may be half of a double click: what
            // is under the pointer stays put until the second one had its time
            const up = ev => { clearTimeout(s.t); s.t = setTimeout(run, ev.target?.matches?.('input:not([type=radio]):not([type=checkbox]), textarea') ? 400 : 0); };
            for (const ev of ['pointerup', 'pointercancel']) document.addEventListener(ev, up, true);
            document.addEventListener('keydown', run, true);       // before the key is typed: it lands in what is shown
        }
        if (this._cfPress.down) this._cfPress.todo.push(fn); else fn();
    },

    // draw (or redraw after a change of mode or bridge) and remember what it
    // shows: a field counts as edited only when it differs from that
    _cfRender(form, focusId) {
        // a field that loses focus as it is drawn over fires its change: a
        // form drawing itself ignores it (form.rendering), never draws twice at once
        form.rendering = true;
        const next = document.createElement('div');
        next.innerHTML = form.html();
        try {
            this._cfSwap(form.host, next);
        } finally {
            form.rendering = false;
        }
        form.shown = form.inputs();
        // on a saved device, a change of how it is reached (UDP, framing, a
        // bridge left) is said beside it as soon as it is made
        if (form.opts.context === 'edit' && !form.host._cfWatch) {
            form.host._cfWatch = true;
            form.host.addEventListener('change', () => {
                const f = (this._cf || {})[form.px];
                const hint = document.getElementById(form.px + 'RouteHint');
                if (!f || !hint) return;
                const M = window.ConnformModel.apply(f.M, f.inputs(), f.shown);
                const note = this._cfRouteNote(M, f.orig);
                hint.hidden = !note;
                const txt = hint.querySelector('span');
                if (txt && note) txt.textContent = note;
            });
        }
        if (focusId && document.activeElement?.id !== focusId) document.getElementById(focusId)?.focus();
        form.opts.onChange?.(form);
    },

    // what a save of M would do to how it is reached, said beside the choice:
    // another protocol starts afresh; onto or off a bridge keeps the rest
    _cfRouteNote(M, orig) {
        const CM = window.ConnformModel;
        const t = (k, d) => this.t(k, d);
        if (CM.routeChanged(M, orig)) return t('cf.routeChanged', 'Changing how it is reached starts its connection settings afresh: what this form does not show (retries, tuning) goes back to the defaults.');
        if (CM.bridgeMoved(M, orig)) {
            return CM.bridgeOf(M)
                ? t('cf.ontoBridge', 'It will be reached through the bridge: its own address and line settings are cleared (the bridge has them); everything else is kept.')
                : t('cf.offBridge', 'It leaves the bridge and gets an address of its own; everything else is kept.');
        }
        return '';
    },

    // what the serial picker judges a port for (an unanswered role is
    // 'unknown', L3-F4)
    _cfPickerRole(form) {
        return form.pickerRole();
    },

    // Test's action: the names the forms always had (e2e and docs refer to
    // them), else the form's own Test by its prefix
    _cfTestAttr(px) {
        if (px === 'ddv') return 'data-action="deviceDetailTest" data-with-el';
        return this._act('_cfTest', [px], { el: true });
    },

    _cfTestHtml(form) {
        if (form.M.mode === 'none') return '';
        return `<div class="cf-test"><button type="button" data-live class="btn btn-secondary btn-sm" id="${form.px}TestBtn" ${this._cfTestAttr(form.px)}>
                <i aria-hidden="true" class="bi bi-activity"></i> ${this.t('devices.wizard.testConn', 'Test connection')}</button>
            <span class="wiz-test-result" id="${form.px}TestResult" role="status" aria-live="polite"></span></div>`;
    },

    // a text field: a number field hands a word it cannot read back as empty,
    // and empty means the default (FE-07). The model judges the range.
    _cfNum(px, id, label, value, hint) {
        return `<div class="form-group"><label class="form-label" for="${px}${id}">${label}</label>
            <input type="text" id="${px}${id}" class="input" value="${this._esc(value ?? '')}" inputmode="numeric" autocomplete="off" spellcheck="false">
            ${hint ? `<div class="field-hint">${hint}</div>` : ''}</div>`;
    },
    _cfTimeout(px, id, M) {
        return this._cfNum(px, id, this.t('lbl.timeoutS', 'Timeout (s)'), M.timeout ?? 3, `1–30 · ${this.t('common.default', 'default')} 3`);
    },

    // ── the serial port of this host (ADR-0028) ──────────────────────────
    // A list of the ports GET /api/serial-ports names, each with its kind and
    // state; picking one fills the path field (a USB adapter's by-id link),
    // which stays under "Advanced" for a path the list cannot see. What the
    // form reads and sends is that field, as before. A port the form may not
    // use is still a button — focusable, aria-disabled, its reason beside it.
    _cfSerialHtml(form) {
        const { px } = form;
        const t = (k, d) => this.t(k, d);
        const sp = this._serialPorts;
        // the list is read once per page and again on Refresh (or when stale)
        if (!sp || (!sp.loading && Date.now() - (sp.at || 0) > 30000)) setTimeout(() => this._cfSerialLoad(), 0);
        const open = this._cfSerialWantsPath(form);
        return `<div class="form-group cf-serial" id="${px}SerialPick">
            <div class="cf-serial-head">
                <span class="form-label" id="${px}SerialLbl">${t('devices.wizard.serialPort', 'Serial port')}</span>
                <button type="button" class="btn btn-secondary btn-sm" id="${px}SerialRefresh" ${this._act('_cfSerialRefresh', [px])}>
                    <i aria-hidden="true" class="bi bi-arrow-repeat"></i> ${t('cf.portsRefresh', 'Refresh')}</button>
                <span class="field-hint cf-serial-status" id="${px}SerialStatus" role="status"></span>
            </div>
            <div id="${px}SerialList" class="cf-ports" role="group" aria-labelledby="${px}SerialLbl">${this._cfSerialListHtml(form)}</div>
            <details class="cf-serial-adv" id="${px}SerialAdv" ${open ? 'open' : ''}>
                <summary>${t('cf.portAdvanced', 'Advanced: type a path')}</summary>
                <label class="form-label" for="${px}Serial">${t('cf.portPath', 'Serial port path')}</label>
                <input type="text" id="${px}Serial" class="input" value="${this._esc(form.M.serial_port)}" placeholder="/dev/ttyUSB0" spellcheck="false" autocomplete="off" ${this._act('_cfSerialTyped', [px], { on: 'input' })}>
                <div class="field-hint">${t('cf.portPathHint', 'For a path the list cannot show: a udev alias, or a port mapped into the container under another name.')}</div>
            </details></div>`;
    },

    // what the form will store now: the path field once drawn, else the model
    _cfSerialCurrent(form) {
        const el = document.getElementById(form.px + 'Serial');
        return el ? el.value : String(form.M.serial_port || '');
    },

    // the path field is opened when the stored path is none of the listed
    // ports, or when no listed port can be picked
    _cfSerialWantsPath(form) {
        const sp = this._serialPorts;
        if (!sp || !sp.ports) return false;
        const cur = this._cfSerialCurrent(form).trim();
        const role = this._cfPickerRole(form);
        const self = form.opts.context === 'edit' ? form.opts.deviceId : null;
        if (cur && !sp.ports.some(p => SerialPorts.matches(p, cur))) return true;
        return !sp.ports.some(p => SerialPorts.choice(p, { role, self }).pickable);
    },

    _cfSerialListHtml(form) {
        const { px, M } = form;
        const t = (k, d, p) => this.t(k, d, p);
        const sp = this._serialPorts;
        if (!sp || !sp.ports) return `<div class="field-hint">${t('cf.portsLoading', 'Looking for the serial ports of this host…')}</div>`;
        const role = this._cfPickerRole(form);
        const self = form.opts.context === 'edit' ? form.opts.deviceId : null;
        const cur = this._cfSerialCurrent(form).trim();
        const items = sp.ports.map((p, i) => {
            const c = SerialPorts.choice(p, { role, self });
            const on = SerialPorts.matches(p, cur);
            const why = this._cfPortWhy(c);
            const stPill = { '': 'ok', unknown: 'off', console: 'off', polled: c.pickable ? 'info' : 'warn',
                             listened: c.pickable ? 'info' : 'warn' }[c.why] || 'warn';
            return `<div class="cf-port-row" data-port="${this._esc(p.name || '')}" data-state="${this._esc(c.why || 'free')}">
                <button type="button" class="cf-port ${on ? 'on' : ''}" id="${px}Port-${i}" aria-pressed="${on}"
                    ${c.pickable ? '' : 'aria-disabled="true"'} ${why ? `aria-describedby="${px}PortWhy-${i}"` : ''}
                    ${this._act('_cfSerialPick', [px, i])}>
                    <i aria-hidden="true" class="bi ${on ? 'bi-check-circle-fill' : 'bi-circle'}"></i>
                    <span class="cf-port-name">${this._esc(SerialPorts.label(p))}</span>
                    <span class="sink-pill off">${this._esc(this._cfPortKindText(p))}</span>
                    <span class="sink-pill ${stPill}">${this._esc(this._cfPortStateText(c.why))}</span>
                    <code class="cf-port-path">${this._esc(SerialPorts.value(p))}</code></button>
                ${why ? `<div class="field-hint cf-port-why" id="${px}PortWhy-${i}">${why}</div>` : ''}</div>`;
        });
        const none = !sp.ports.length
            ? `<div class="field-hint">${sp.error ? this._esc(sp.error) : t('cf.portsNone', 'No serial port was found on this host. Type its path under Advanced.')}</div>` : '';
        const hidden = sp.hidden ? `<div class="field-hint">${this._esc(this.tn('cf.portsHidden', sp.hidden, '{n} console ports not shown: the system uses them.'))}</div>` : '';
        return items.join('') + none + hidden;
    },

    _cfPortKindText(p) {
        const t = (k, d) => this.t(k, d);
        return ({
            usb: t('cf.portKind.usb', 'USB'),
            hat: t('cf.portKind.hat', 'RS-485 HAT'),
            board_uart: t('cf.portKind.board_uart', 'Board UART'),
        })[SerialPorts.kind(p)] || t('cf.portKind.other', 'Other');
    },

    _cfPortStateText(why) {
        const t = (k, d) => this.t(k, d);
        return ({
            '': t('cf.portState.free', 'Free'),
            polled: t('cf.portState.polled', 'Polled'),
            listened: t('cf.portState.listened', 'Listened to'),
            busy: t('cf.portState.busy', 'In use'),
            not_mapped: t('cf.portState.not_mapped', 'Not mapped'),
            unknown: t('cf.portState.unknown', 'Unknown'),
            console: t('cf.portState.console', 'Console'),
        })[why] || t('cf.portState.unknown', 'Unknown');
    },

    // why a port is shown as it is, and for one not mapped the lines to add
    _cfPortWhy(c) {
        const t = (k, d, p) => this.t(k, d, p);
        const who = (c.who || []).join(', ');
        const fixLine = s => `<span class="br-fix"><code class="br-fix-cmd">${this._esc(s)}</code>
            <button type="button" class="btn btn-secondary btn-sm" ${this._act('copyText', [s], { el: true })}
              title="${this._esc(t('bridges.copyFix', 'Copy the command'))}" aria-label="${this._esc(t('bridges.copyFix', 'Copy the command'))}"><i aria-hidden="true" class="bi bi-clipboard"></i></button></span>`;
        switch (c.why) {
        case 'listened': return c.pickable
            ? this._esc(t('cf.portListenedJoin', 'Listened to by {who}; another listener may join.', { who }))
            : this._esc(t('cf.portListened', 'Listened to by {who}: another master owns this bus, so nothing may poll on it. Choose “Listen only”, or another port.', { who }));
        case 'polled': return c.pickable
            ? this._esc(t('cf.portPolledShare', 'Polled by {who}; another unit on the same bus may be polled too.', { who }))
            : this._esc(t('cf.portPolled', 'Polled by {who}: a bus is either polled or listened to, never both.', { who }));
        case 'busy': return this._esc(t('cf.portBusy', 'Open in another program: {who}.', { who }));
        case 'unknown': return this._esc(t('cf.portUnknown', 'Whether another program uses it cannot be read from here.'));
        case 'console': return this._esc(t('cf.portConsole', 'The system console: never used for a bus.'));
        case 'not_mapped': return `${this._esc(t('cf.portNotMapped', 'Not mapped into the gateway’s container. Add it under the gateway service’s devices: in docker-compose, then recreate the container:'))}
            ${c.fix ? fixLine(c.fix.compose) + ` ${this._esc(t('cf.portNotMappedRun', 'or, with docker run:'))} ` + fixLine(c.fix.docker_run) : ''}
            ${c.fix && c.fix.taken ? `<span class="cf-port-note">${this._esc(t('cf.portNameTaken', 'Its name in this container is already another device (a renamed mapping), so the line above maps it under another path.'))}</span>`
            : c.fix && c.fix.note ? `<span class="cf-port-note">${this._esc(t('cf.portNotMappedUsb', 'A USB adapter’s ttyUSB name can change when it is replugged: map its /dev/serial/by-id/… link (ls -l /dev/serial/by-id on the host) or a udev alias instead, as the same path inside.'))}</span>` : ''}`;
        default: return '';
        }
    },

    async _cfSerialLoad() {
        if (this._serialPortsLoading) return this._serialPortsLoading;
        this._serialPorts = Object.assign({}, this._serialPorts || {}, { loading: true });
        this._serialPortsLoading = (async () => {
            try {
                const r = await fetch('/api/serial-ports');
                const d = await r.json();
                if (!r.ok) throw new Error((d.detail?.errors || [d.detail || r.statusText]).join('; '));
                this._serialPorts = { ports: d.ports || [], hidden: d.hidden || 0, error: d.error || '', at: Date.now() };
            } catch (e) {
                this._serialPorts = { ports: [], hidden: 0, error: String(e.message || e), at: Date.now() };
            }
        })();
        try { await this._serialPortsLoading; } finally { this._serialPortsLoading = null; }
        for (const px of Object.keys(this._cf || {})) this._cfSerialFill(px);
    },

    // redraw one form's list (after a load, a pick, a path typed)
    _cfSerialFill(px, focusId = null) {
        const form = (this._cf || {})[px];
        const list = document.getElementById(px + 'SerialList');
        if (!form || !list) return;
        list.innerHTML = this._cfSerialListHtml(form);
        const adv = document.getElementById(px + 'SerialAdv');
        if (adv && !adv.open && this._cfSerialWantsPath(form)) adv.open = true;
        if (focusId) document.getElementById(focusId)?.focus();
    },

    async _cfSerialRefresh(px) {
        this._serialPorts = Object.assign({}, this._serialPorts || {}, { at: 0 });
        await this._cfSerialLoad();
        const sp = this._serialPorts || {};
        const st = document.getElementById(px + 'SerialStatus');
        if (st) st.textContent = sp.error ? sp.error : this.tn('cf.portsFound', (sp.ports || []).length, '{n} serial port(s) found.');
    },

    _cfSerialPick(px, i) {
        const form = (this._cf || {})[px];
        const p = ((this._serialPorts || {}).ports || [])[i];
        const el = document.getElementById(px + 'Serial');
        if (!form || !p || !el) return;
        const role = this._cfPickerRole(form);
        const self = form.opts.context === 'edit' ? form.opts.deviceId : null;
        if (!SerialPorts.choice(p, { role, self }).pickable) return;   // its reason is beside it
        el.value = SerialPorts.value(p);
        el.dispatchEvent(new Event('input', { bubbles: true }));
        el.dispatchEvent(new Event('change', { bubbles: true }));
        this._cfSerialFill(px, `${px}Port-${i}`);
    },

    // a path typed: the list shows which port it names
    _cfSerialTyped(px) {
        const list = document.getElementById(px + 'SerialList');
        const form = (this._cf || {})[px];
        if (!form || !list) return;
        list.innerHTML = this._cfSerialListHtml(form);
    },

    _cfMqttHtml(form, test) {
        const { px, M, opts } = form;
        const t = (k, d) => this.t(k, d);
        const edit = opts.context === 'edit';
        return `<fieldset class="cf-fieldset" id="${px}MqttFields"><legend class="sr-only">MQTT</legend>
            <div class="form-row">
                <div class="form-group flex-2"><label class="form-label" for="${px}Broker">${t('devices.wizard.broker', 'MQTT broker')}</label>
                    <input type="text" id="${px}Broker" class="input" value="${this._esc(M.broker || '')}" placeholder="192.168.1.100" spellcheck="false" autocomplete="off"></div>
                ${this._cfNum(px, 'MqttPort', t('lbl.port', 'Port'), M.mqtt_port || 1883, '')}
            </div>
            <div class="form-group">
                <label class="form-label" for="${px}MqttTopic">${t('devices.wizard.mqttTopic', 'Topic (subscribe)')}</label>
                ${this._secretInput(`${px}MqttTopic`, M.topic || '', `placeholder="sensors/# or shellies/shelly1/status" aria-describedby="${px}MqttTopicHint ${px}MqttMaskHint"`, t('devices.wizard.mqttTopic', 'Topic (subscribe)'))}
                <div class="field-hint" id="${px}MqttTopicHint">${t('devices.wizard.mqttTopicHint', 'The device subscribes here; values are read from the JSON payload by the template’s json_path. + and # wildcards supported.')}</div>
                <div class="field-hint" id="${px}MqttMaskHint"><i aria-hidden="true" class="bi bi-eye-slash"></i> ${t('cf.maskedWhy', 'The topic and its variables are hidden on screen: they can carry an identifier of the installation (a GX portal id). Show them with the eye button.')}</div>
                ${edit || px !== 'csAdd' ? '' : `<div class="cf-presets"><span class="field-hint">${t('devices.wizard.presets', 'Presets:')}</span>
                    <button type="button" class="calc-chip" ${this._act('_adMqttPreset', ['zigbee2mqtt_sensor'])}><i aria-hidden="true" class="bi bi-broadcast-pin"></i> Zigbee (zigbee2mqtt)</button>
                    <button type="button" class="calc-chip" ${this._act('_adMqttPreset', ['ble_theengs_sensor'])}><i aria-hidden="true" class="bi bi-bluetooth"></i> BLE (Theengs/BTHome)</button></div>`}
            </div>
            <div class="form-group">
                <label class="form-label" for="${px}MqttVars">${t('devices.mqttVars', 'Topic variables')}</label>
                ${this._secretInput(`${px}MqttVars`, window.ConnformModel.vars2text(M.vars), `placeholder="portal=…, vebus=274" aria-describedby="${px}MqttVarsHint ${px}MqttMaskHint"`, t('devices.mqttVars', 'Topic variables'))}
                <div class="field-hint" id="${px}MqttVarsHint">${t('devices.mqttVarsHint', 'name=value, separated by commas: what {name} stands for in the template’s topics. A value that itself holds “, name=” writes that comma as \\,')}</div>
            </div>
            <div class="form-row">
                <div class="form-group"><label class="form-label" for="${px}MqttUser">${t('lbl.username', 'Username')}</label>
                    <input type="text" id="${px}MqttUser" class="input" value="${this._esc(M.username || '')}" autocomplete="off"></div>
                <div class="form-group"><label class="form-label" for="${px}MqttPass">${t('lbl.password', 'Password')}</label>
                    ${this._secretInput(`${px}MqttPass`, M.password || '', edit ? `placeholder="${M.has_password ? '••••••' : ''}" aria-describedby="${px}MqttPassHint"` : '', t('lbl.password', 'Password'))}
                    ${edit ? `<div class="field-hint" id="${px}MqttPassHint">${t('devices.editPassKeep', 'Leave the password blank to keep the stored one.')}</div>` : ''}</div>
                <div class="form-group cf-checks">
                    <label class="checkbox-label"><input type="checkbox" id="${px}MqttTls" ${M.tls ? 'checked' : ''}> ${t('devices.wizard.mqttTls', 'TLS (8883)')}</label>
                    <label class="checkbox-label" title="${this._esc(t('devices.mqttTlsInsecureHint', 'Encrypted, but the certificate is not checked — for a device with its own certificate (a Victron GX).'))}">
                        <input type="checkbox" id="${px}MqttTlsInsecure" ${M.tls_insecure ? 'checked' : ''}> ${t('devices.mqttTlsInsecure', 'Accept its own certificate')}</label>
                </div>
            </div>
            ${this._cfKeepaliveHtml(form)}
            <div class="cf-test">
                <button type="button" data-live class="btn btn-secondary btn-sm" id="${px}TestBtn" ${this._cfTestAttr(px)}>
                    <i aria-hidden="true" class="bi bi-activity"></i> ${t('devices.wizard.testConn', 'Test connection')}</button>
                <button type="button" class="btn btn-secondary btn-sm" id="${px}MqttBrowseBtn" ${this._act('_cfMqttBrowse', [px], { el: true })}>
                    <i aria-hidden="true" class="bi bi-binoculars"></i> ${t('devices.wizard.browseTopics', 'Browse topics')}</button>
                <span class="wiz-test-result" id="${px}TestResult" role="status" aria-live="polite"></span>
            </div>
            <div id="${px}MqttBrowse" hidden>
                <input type="text" id="${px}MqttBrowseFilter" class="input" aria-label="${this._esc(t('devices.wizard.browseFilter', 'Filter topics…'))}"
                       placeholder="${this._esc(t('devices.wizard.browseFilter', 'Filter topics…'))}" ${this._act('_cfBrowseRender', [px], { on: 'input' })}>
                <div class="mqtt-browse-list" id="${px}MqttBrowseList" role="listbox" aria-label="${this._esc(t('cf.topicsHeard', 'Topics heard'))}"></div>
                <div class="field-hint" id="${px}MqttBrowseHint" role="status"></div>
            </div></fieldset>`;
    },

    // how an MQTT device is asked to keep publishing: the template's
    // keepalive, its own (topic, payloads, every N s), or none
    _cfKeepaliveHtml(form) {
        const { px, M } = form;
        const t = (k, d) => this.t(k, d);
        const s = window.ConnformModel.display(M);
        const tk = M.template_keepalive;
        const tplText = tk ? `${t('devices.kaTemplate', 'As the template says')} (${tk.every_s ?? 30} s)` : t('devices.kaTemplateNone', 'As the template says (none)');
        return `<div class="form-row">
                <div class="form-group"><label class="form-label" for="${px}KaMode">${t('devices.keepalive', 'Keepalive')}</label>
                    <select id="${px}KaMode" class="input" aria-describedby="${px}KaHint" ${this._act('_cfKaModeChanged', [px], { value: true, on: 'change' })}>
                        <option value="template" ${s.ka_mode === 'template' ? 'selected' : ''}>${this._esc(tplText)}</option>
                        <option value="custom" ${s.ka_mode === 'custom' ? 'selected' : ''}>${t('devices.kaCustom', 'Its own')}</option>
                        <option value="off" ${s.ka_mode === 'off' ? 'selected' : ''}>${t('devices.kaOff', 'Off')}</option></select>
                    <div class="field-hint" id="${px}KaHint">${t('devices.kaHint', 'For a device that publishes only while it is asked (a Victron GX). The first payload goes out on connect, the other every N seconds (5–3600).')}</div></div>
            </div>
            <div class="form-row" id="${px}KaFields" ${s.ka_mode === 'custom' ? '' : 'hidden'}>
                <div class="form-group flex-2"><label class="form-label" for="${px}KaTopic">${t('devtpl.kaTopic', 'Keepalive topic')}</label>
                    ${this._secretInput(`${px}KaTopic`, s.ka_topic, 'placeholder="R/{portal}/keepalive"')}</div>
                <div class="form-group"><label class="form-label" for="${px}KaFirst">${t('devtpl.kaFirst', 'First payload')}</label>
                    <input class="input" id="${px}KaFirst" value="${this._esc(s.ka_first)}"></div>
                <div class="form-group flex-2"><label class="form-label" for="${px}KaPayload">${t('devtpl.kaPayload', 'Then')}</label>
                    <input class="input" id="${px}KaPayload" value="${this._esc(s.ka_payload)}"></div>
                ${this._cfNum(px, 'KaEvery', t('devtpl.kaEvery', 'Every (s)'), s.ka_every, '')}
            </div>`;
    },

    _cfKaModeChanged(px, mode) {
        const f = document.getElementById(px + 'KaFields');
        if (f) f.hidden = mode !== 'custom';
    },

    // ── MQTT topic browse: collect the broker's speaking topics, click to fill
    async _cfMqttBrowse(px, btn) {
        const g = id => document.getElementById(px + id);
        const form = (this._cf || {})[px];
        if (!form) return;
        form.read();
        const M = form.M;
        const out = g('TestResult');
        if (!M.broker) {
            out.className = 'wiz-test-result err';
            out.textContent = this.t('devices.wizard.browseNeedBroker', 'Enter the broker address first.');
            return;
        }
        btn.disabled = true;
        g('MqttBrowse').hidden = false;
        g('MqttBrowseList').innerHTML = `<div class="field-hint" style="padding:8px;">${this._esc(this.t('devices.wizard.browseListening', 'Listening 3s — retained topics appear instantly, live ones as they publish…'))}</div>`;
        g('MqttBrowseHint').textContent = '';
        try {
            // a saved device's stored password is used for its own broker when the field is left blank
            const id = form.opts.deviceId;
            const body = { broker: M.broker, port: M.mqtt_port || 1883, username: M.username || '', password: M.password || '',
                           tls: !!M.tls, tls_insecure: !!M.tls_insecure, ...(id ? { device_id: id } : {}) };
            const r = await fetch('/api/discover/mqtt/browse', {
                method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
            const data = await r.json().catch(() => ({}));
            if (!r.ok) throw new Error(this._respError(r, data));
            if (!data.ok) throw new Error(data.error || this.t('devices.wizard.browseFailed', 'The topics could not be read.'));
            form.topics = data.topics || [];
            this._cfBrowseRender(px);
            g('MqttBrowseHint').textContent = data.truncated
                ? this.t('devices.wizard.browseTruncated', 'Topic list truncated — narrow it with the filter field.')
                : this.t('devices.wizard.browsePick', 'Click a topic to use it as the subscribe topic.');
        } catch (e) {
            g('MqttBrowseList').innerHTML = `<div class="err" role="alert" style="padding:8px;">${this._esc(this._errMsg(e))}</div>`;
        } finally { btn.disabled = false; }
    },

    _cfBrowseRender(px) {
        const form = (this._cf || {})[px];
        const list = document.getElementById(px + 'MqttBrowseList');
        if (!list || !form) return;
        const q = (document.getElementById(px + 'MqttBrowseFilter')?.value || '').toLowerCase();
        const all = form.topics || [];
        const rows = q ? all.filter(x => x.topic.toLowerCase().includes(q)) : all;
        if (!rows.length) {
            list.innerHTML = `<div class="field-hint" style="padding:8px;">${this._esc(all.length
                ? this.t('devices.wizard.browseNoMatch', 'No topic matches the filter.')
                : this.t('devices.wizard.browseEmpty', 'No topics heard — the broker may be idle (nothing retained, nobody publishing). Try again while the device is sending.'))}</div>`;
            return;
        }
        list.innerHTML = rows.slice(0, 400).map(x => `
            <div class="mqtt-browse-row" role="option" tabindex="0" aria-selected="false" ${this._act('_cfBrowsePick', [px, x.topic])} data-key-enter>
                <span class="mqtt-browse-topic">${this._esc(x.topic)}</span>
                ${x.retained ? '<span class="badge badge-secondary">retained</span>' : ''}
                ${x.count > 1 ? `<span class="mqtt-browse-count">×${x.count}</span>` : ''}
                <span class="mqtt-browse-payload">${this._esc((x.payload || '').slice(0, 120))}</span>
            </div>`).join('');
    },

    _cfBrowsePick(px, topic) {
        const inp = document.getElementById(px + 'MqttTopic');
        if (inp) { inp.value = topic; inp.focus(); }
        const hint = document.getElementById(px + 'MqttBrowseHint');
        if (hint) hint.textContent = this.t('devices.wizard.browsePicked', 'Topic set. Wildcards + and # still work if you generalize it.');
    },

    // ── Test: the one connection the form holds, as the server would use it
    async _cfTest(px, btn) {
        const form = (this._cf || {})[px];
        if (!form) return;
        const { model: M, errors } = form.read();
        const out = document.getElementById(px + 'TestResult');
        const orig = btn ? btn.innerHTML : '';
        // what the form can see is said at its field first
        const local = Object.fromEntries(Object.entries(errors).filter(([k]) => !k.startsWith('connection.keepalive')));
        if (Object.keys(local).length) {
            const left = form.showErrors(local);
            if (out) { out.className = 'wiz-test-result err'; out.textContent = '✗ ' + (left.length ? left.join(' · ') : this.t('devices.fixMarked', 'Fix the marked fields.')); }
            return;
        }
        if (btn) { btn.disabled = true; btn.innerHTML = '<span class="btn-spinner"></span> …'; }
        try {
            const id = form.opts.deviceId;
            let r;
            if (id && !form.dirty()) {
                // unchanged: the saved device is asked — its stored secrets,
                // what its running input hears; never a second connection to a
                // broker that allows few
                r = await window.DeviceStore.devWrite(id, 'POST', `/api/devices/${encodeURIComponent(id)}/test`);
            } else {
                // edited or new: the connection a save would leave — the
                // edited values (on a bridge: the bus picked, resolved by the
                // server), a bridge left said, and what the form does not show
                // (a stored password, headers) taken from the saved device.
                // An edited tap is not probed: the server says save first.
                r = await fetch('/api/devices/test', {
                    method: 'POST', headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ connection: form.testConnection(), ...(id ? { device_id: id } : {}),
                                           template: (form.opts.template && form.opts.template()) || '' }),
                });
            }
            if (out) this._showTestResult(out, r, await r.json().catch(() => ({})));
        } catch (e) {
            if (out) { out.className = 'wiz-test-result err'; out.textContent = '✗ ' + this._errMsg(e); }
        } finally {
            if (btn) { btn.disabled = false; btn.innerHTML = orig; }
        }
    },
});
