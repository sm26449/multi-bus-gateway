/* Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
 * Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>
 * SPDX-License-Identifier: AGPL-3.0-or-later
 */
// diagnostics domain (frame-level bus monitor) — augments JanitzaMonitor.prototype
Object.assign(JanitzaMonitor.prototype, {

    _stopDiagPoll() {
        if (this._diagTimer) { clearInterval(this._diagTimer); this._diagTimer = null; }
    },

    initDiagnosticsPage() {
        this._diagRows = this._diagRows || [];       // newest first, capped
        this._diagLastSeq = this._diagLastSeq || 0;
        this._diagPaused = !!this._diagPaused;       // the page drawn again (a language change) stays paused
        this._diagFilter = this._diagFilter || '';
        this._diagWired = this._diagWired || this._wireDiagControls();
        this._probeWired = this._probeWired || this._wireProbe();
        this._ssWired = this._ssWired || this._wireSunspec();
        this._loadDiagDevices();
        if (this._diagPaused) this._renderDiagTable(); else this._pollBusTrace(true);
        this._stopDiagPoll();
        this._diagTimer = setInterval(() => {
            if (this.currentPage === 'diagnostics' && !document.hidden && !this._diagPaused) {
                this._pollBusTrace();
            }
        }, 1000);
    },

    _wireDiagControls() {
        document.getElementById('diagToggleBtn')?.addEventListener('click', () => this._toggleBusTrace());
        document.getElementById('diagClearBtn')?.addEventListener('click', () => this._clearBusTrace());
        document.getElementById('diagPauseBtn')?.addEventListener('click', (e) => {
            this._diagPaused = !this._diagPaused;
            e.currentTarget.classList.toggle('active', this._diagPaused);
            e.currentTarget.setAttribute('aria-pressed', this._diagPaused ? 'true' : 'false');
            if (!this._diagPaused) this._pollBusTrace();
        });
        document.getElementById('diagDeviceFilter')?.addEventListener('change', (e) => {
            this._diagFilter = e.target.value;
            this._renderDiagTable();
        });
        document.getElementById('diagBusFilter')?.addEventListener('change', (e) => {
            this._diagBus = e.target.value;
            this._renderDiagTable();
        });
        // expand/collapse hex detail (delegated — rows are re-rendered)
        const body = document.getElementById('diagTableBody');
        const toggle = (tr) => {
            const seq = Number(tr.dataset.seq);
            this._diagOpen = this._diagOpen === seq ? null : seq;
            this._diagShowOpen();
        };
        body?.addEventListener('click', (e) => {
            const tr = e.target.closest('tr[data-seq]');
            if (tr) toggle(tr);
        });
        body?.addEventListener('keydown', (e) => {
            const tr = e.target.closest('tr[data-seq]');
            if (!tr || (e.key !== 'Enter' && e.key !== ' ')) return;
            e.preventDefault();
            toggle(tr);
        });
        return true;
    },

    _diagShowOpen() {
        document.querySelectorAll('#diagTableBody .diag-detail').forEach(d => d.remove());
        document.querySelectorAll('#diagTableBody tr[data-seq]').forEach(tr => {
            const on = Number(tr.dataset.seq) === this._diagOpen;
            tr.classList.toggle('expanded', on);
            tr.setAttribute('aria-expanded', String(on));
            const row = on && this._diagRows.find(r => r.seq === this._diagOpen);
            if (row) tr.insertAdjacentHTML('afterend', this._diagDetailHtml(row));
        });
    },

    async _loadDiagDevices() {
        try {
            if (this._loadBridges && !this._bridges) await this._loadBridges();   // names for the buses
            const r = await fetch('/api/devices');
            const devs = ((await r.json()).devices || [])
                .filter(d => ['tcp', 'udp', 'rtu', 'ascii', 'rtu-tcp', 'ascii-tcp'].includes(d.protocol || 'tcp'));   // every polling Modbus client
            const opts = devs.map(d =>
                `<option value="${this._esc(d.id)}">${this._esc(d.name || d.id)}</option>`).join('');
            // the buses those devices ride on — the key the monitor stamps on
            // each transaction: the serial port, or host:port (a bridge's bus)
            const buses = new Map();
            for (const d of devs) {
                const key = this._isSerialProto(d.protocol) ? (d.serial?.serial_port || '') : `${d.host}:${d.port}`;
                if (!key || key === ':') continue;
                const b = (this._bridges || []).find(x => x.id === d.bridge);
                const label = b ? `${b.name || b.id} :${d.bridge_port || d.port}` : key;
                const cur = buses.get(key) || { label, n: 0 };
                cur.n++;
                buses.set(key, cur);
            }
            const bsel = document.getElementById('diagBusFilter');
            if (bsel) {
                const want = this._diagBus || '';
                bsel.innerHTML = `<option value="">${this._esc(this.t('diag.allBuses', 'All buses'))}</option>`
                    + [...buses].map(([k, v]) => `<option value="${this._esc(k)}">${this._esc(v.label)} · ${this._esc(this.tn('bridges.nDevices', v.n, '{n} devices'))}</option>`).join('');
                if (want && !buses.has(want)) bsel.insertAdjacentHTML('beforeend', `<option value="${this._esc(want)}">${this._esc(want)}</option>`);
                bsel.value = want;
            }
            const sel = document.getElementById('diagDeviceFilter');
            if (sel) {
                const cur = sel.value;
                sel.innerHTML = `<option value="">${this._esc(this.t('diag.allDevices', 'All devices'))}</option>` + opts;
                sel.value = cur;
            }
            const psel = document.getElementById('probeDevice');
            if (psel) {
                const cur = psel.value;
                psel.innerHTML = opts;
                if (cur) psel.value = cur;
            }
            this._pickDevice('diagDeviceFilter');
            this._pickDevice('probeDevice');
            this._probeGone();                        // the device it was about may be gone from the list
        } catch (_) { /* filter stays generic */ }
    },

    // ── register probe (endianness workbench) ────────────────────────────

    _wireProbe() {
        document.getElementById('probeBtn')?.addEventListener('click', () => this._runProbe());
        document.getElementById('probeAddr')?.addEventListener('keydown', (e) => {
            if (e.key === 'Enter') this._runProbe();
        });
        ['probeDevice', 'probeUnit', 'probeAddr', 'probeType', 'probeCount'].forEach(id =>
            ['input', 'change'].forEach(ev => document.getElementById(id)?.addEventListener(ev, () => this._probeGone())));
        return true;
    },

    _probeAsked() {
        const val = id => document.getElementById(id)?.value ?? '';
        return [val('probeDevice'), val('probeUnit'), val('probeAddr'), val('probeType') || 'holding', val('probeCount') || '2'].join('|');
    },

    // another device or register is asked for: the answer of the one before, and its buttons, go (F08)
    _probeGone() {
        if (!this._probed || this._probed.asked === this._probeAsked()) return;
        this._probed = null;
        document.getElementById('probeResult').innerHTML = '';
        document.getElementById('probeBtn').disabled = false;
    },

    // the template a device is read with, and its revision
    async _probeTemplate(devId) {
        const devs = (await this._getJson('/api/devices', 8000)).devices || [];
        const dev = devs.find(d => d.id === devId) || {};
        const tid = dev.template || ((dev.sources || []).find(sx => sx.template) || {}).template || '';
        if (!tid) return { devs, dev, tid, tpl: {}, tag: null };
        const r = await fetch(`/api/device-templates/${encodeURIComponent(tid)}`);
        if (!r.ok) throw new Error(r.statusText);
        return { devs, dev, tid, tpl: (await r.json()).device_template || {}, tag: r.headers.get('ETag') };
    },

    async _runProbe() {
        const host = document.getElementById('probeResult');
        const btn = document.getElementById('probeBtn');
        if (btn.disabled) return;                 // Enter in the address as well: one read at a time (B04)
        const addr = document.getElementById('probeAddr')?.value;
        if (addr === '' || addr == null) {
            this._probed = null;
            host.innerHTML = `<div class="field-hint">${this._esc(this.t('probe.needAddr', 'Enter a register address.'))}</div>`;
            return;
        }
        const body = {
            device: document.getElementById('probeDevice')?.value,
            address: Number(addr),
            register_type: document.getElementById('probeType')?.value || 'holding',
            count: Number(document.getElementById('probeCount')?.value || 2),
        };
        const unit = document.getElementById('probeUnit')?.value;
        if (unit !== '' && unit != null) body.unit_id = Number(unit);
        const mine = this._probed = { asked: this._probeAsked(), body };
        btn.disabled = true;
        host.innerHTML = `<div class="field-hint">${this._esc(this.t('probe.reading', 'Reading… (a failed read retries a few times before giving up)'))}</div>`;
        try {
            // what the order would be written to, as it was when this was read
            const tpl = this._probeTemplate(body.device).catch(() => ({}));
            const r = await fetch('/api/diagnostics/probe', {
                method: 'POST', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(body),
            });
            const data = await r.json();
            if (!r.ok) throw new Error(data.detail || r.statusText);
            mine.at = Date.now();
            const { tid, tag, dev } = await tpl;
            // another unit of the same line is another device: its order is not this one's template's.
            // An order is offered only for the unit, the template and the revision known now (B02)
            Object.assign(mine, { tid, tag, unit: dev?.unit_id, known: !!(dev?.id && tid && tag), name: dev?.name, other: body.unit_id != null && body.unit_id !== Number(dev?.unit_id) });
            if (this._probed === mine) host.innerHTML = this._probeWhatHtml(mine) + this._probeResultHtml(data, mine);
        } catch (e) {
            if (this._probed === mine) host.innerHTML = `<div class="diag-exc"><i aria-hidden="true" class="bi bi-exclamation-triangle"></i> ${this._esc(String(e.message || e))}</div>`;
        } finally {
            if (this._probed === mine) btn.disabled = false;
        }
    },

    _probeWhatHtml(p) {
        const b = p.body, table = { holding: 'FC3', input: 'FC4', coil: 'FC1', discrete: 'FC2' }[b.register_type] || b.register_type;
        const unit = b.unit_id == null ? '' : this.t('probe.whatUnit', 'unit {n}', { n: b.unit_id });
        return `<p class="field-hint">${this._esc([p.name || b.device, unit, `${table} · ${b.address} × ${b.count}`,
            this.t('probe.whatAt', 'read at {time}', { time: new Date(p.at).toLocaleTimeString(this._loc()) })].filter(Boolean).join(' · '))}</p>`;
    },

    // an exception is an answer: the device is reached, the request is what it refuses
    _probeFailText(d) {
        if (d.kind === 'exception') {
            const what = {
                1: this.t('probe.exc.1', 'illegal function: it does not serve this table. Read another one (Holding, Input, Coil, Discrete).'),
                2: this.t('probe.exc.2', 'illegal data address. Check the table (Holding or Input), the start address (manuals often count from 1, the protocol from 0) and the length.'),
                3: this.t('probe.exc.3', 'illegal data value. Check how many registers are read at once.'),
                4: this.t('probe.exc.4', 'the device failed to carry out the request. Look at its own fault state, then read again.'),
                5: this.t('probe.exc.5', 'accepted, but still being worked on. Read again in a few seconds.'),
                6: this.t('probe.exc.6', 'the device is busy. Read again in a few seconds.'),
                10: this.t('probe.exc.10', 'the gateway in between has no path to this unit. Check the unit ID and the gateway’s settings.'),
                11: this.t('probe.exc.11', 'the gateway in between answered, the unit behind it did not. Check the unit ID, the RS-485 wiring and the line settings.'),
            }[d.exception] || this.t('probe.exc.other', 'look this code up in the device’s manual.');
            const code = String(d.exception).padStart(2, '0');
            return this.t('probe.exception', 'It answered with exception {code}: {what}', { code, what });
        }
        if (d.kind === 'timeout') return this.t('probe.noResponse', 'No response within the timeout. Check the unit ID, the wiring and the line settings.');
        if (d.kind === 'connection') return this.t('probe.noLink', 'The connection could not be opened or was closed. Check the address, the port and whether the device is powered.');
        return this.t('probe.noAnswer', 'The read ended without a valid answer. The bus monitor above shows the frames while it captures.');
    },

    _probeResultHtml(d, p = {}) {
        if (!d.ok) {
            return `<div class="diag-exc" role="alert"><i aria-hidden="true" class="bi bi-exclamation-triangle"></i> ${this._esc(this._probeFailText(d))}</div>`;
        }
        if (d.bits) {
            const bits = d.bits.map((b, i) =>
                `<span class="badge ${b ? 'badge-success' : 'badge-secondary'}">${d.address + i}: ${b ? 'ON' : 'OFF'}</span>`).join(' ');
            return `<div class="probe-bits">${bits}</div>`;
        }
        const rawRow = d.hex.map(h => `<span class="diag-seg diag-seg-pdu">${this._esc(h.toUpperCase())}</span>`).join('');
        const orders = ['abcd', 'cdab', 'badc', 'dcba'];
        const fmt = (v) => {
            if (v == null) return '—';
            if (typeof v === 'string') return v;                      // NaN/inf
            if (typeof v === 'number' && !Number.isInteger(v)) {
                const a = Math.abs(v);
                return (a !== 0 && (a >= 1e9 || a < 1e-4)) ? v.toExponential(4) : String(Math.round(v * 1e6) / 1e6);
            }
            return String(v);
        };
        const rows = d.interpretations.map(it => `<tr>
            <td class="mono">${this._esc(it.type)}</td>
            ${orders.map(o => `<td class="mono">${this._esc(fmt(it.orders[o]))}</td>`).join('')}
        </tr>`).join('');
        return `
            <div class="probe-raw mono">
                <span class="diag-dir">${this._esc(this.t('probe.raw', 'Raw'))}</span>${rawRow}
                <span class="probe-ascii" title="ASCII">${this._esc(d.ascii)}</span>
            </div>
            <div class="diag-table-wrap">
                <table class="data-table probe-table">
                    <thead><tr>
                        <th>${this._esc(this.t('probe.colType', 'Type'))}</th>
                        <th class="mono">ABCD <small>big</small></th>
                        <th class="mono">CDAB <small>word swap</small></th>
                        <th class="mono">BADC <small>byte swap</small></th>
                        <th class="mono">DCBA <small>little</small></th>
                    </tr></thead>
                    <tbody>${rows}</tbody>
                </table>
            </div>
            <p class="field-hint">${this._esc(this.t('probe.hint', 'The column that yields a plausible value is the device\'s word order — set it as byte_order in the device template.'))}</p>
            ${p.other ? `<p class="field-hint">${this._esc(this.t('probe.otherUnit', 'Unit {n} was read, which is not {name}. To keep an order, choose the device with this unit above and read again.', { n: p.body.unit_id, name: p.name || p.body.device }))}</p>` : !p.known ? `<p class="field-hint">${this._esc(this.t('probe.tplUnknown', 'The template of this device was not known when this was read, so no order can be kept. Read the register again.'))}</p>` : `<div class="probe-apply">
                <span class="field-hint">${this._esc(this.t('probe.applyLead', 'Use this order on the device\'s template:'))}</span>
                ${[['big', 'ABCD'], ['little', 'CDAB'], ['badc', 'BADC'], ['dcba', 'DCBA']].map(([v, l]) =>
                    `<button data-admin class="btn btn-ghost btn-sm" ${this._act('applyProbeOrder', [v])}>${l}</button>`).join('')}
            </div>`}`;
    },

    // the probe found the order that reads sanely: write it into the template
    // the device reads with (its devices restart and read with it at once)
    async applyProbeOrder(order) {
        const t = (k, d, p) => this.t(k, d, p);
        const was = this._probed;
        if (!was || was.other || !was.known) return;
        try {
            const { devs, dev, tid, tpl, tag } = await this._probeTemplate(was.body.device);
            if (!tid) throw new Error(t('probe.noTemplate', 'This device has no template to change.'));
            if (was.tid !== tid || was.tag !== tag || was.unit !== dev.unit_id) throw new Error(t('probe.tplChanged', 'The device’s template changed since this was read. Read the register again, then choose the order.'));
            if (tpl.builtin) {
                this.showToast('info', t('probe.builtinTitle', 'Built-in map'),
                    t('probe.builtinMsg', '{tpl} is built in and read-only: on Templates, Duplicate it, set the order there, and point the device at the copy.', { tpl: tid }));
                return;
            }
            if (((tpl.protocol || {}).byte_order || 'big') === order) {
                this.showToast('info', t('probe.applyFail', 'Could not change the template'), t('probe.same', '{tpl} already uses this order.', { tpl: tid }));
                return;
            }
            const reads = d => [d.template, ...(d.sources || []).map(sx => sx.template)]
                .some(x => x === tid || String(x || '').startsWith(tid + ':'));
            const waits = d => t('probe.primaryWaits', '{name}: the primary device reads the old way until the gateway is restarted.', { name: d.name || d.id });
            const users = devs.filter(reads);
            if (!await this.confirmAction({
                title: t('probe.confirmTitle', 'Change the word order of {tpl} to {order}?', { tpl: tid, order: { big: 'ABCD', little: 'CDAB', badc: 'BADC', dcba: 'DCBA' }[order] }),
                message: t('probe.confirmText', 'The order belongs to the template, so every device that reads with it changes. The running ones restart, and their values pause for a few seconds.'),
                details: users.map(d => (d.primary ? waits(d) : d.name || d.id)),
                confirmLabel: t('probe.confirmGo', 'Change and restart'), danger: true,
            })) return;
            delete tpl.builtin;
            tpl.protocol = { ...(tpl.protocol || {}), byte_order: order };
            const s = await fetch('/api/device-templates', {
                method: 'POST', headers: { 'Content-Type': 'application/json', ...(tag ? { 'If-Match': tag } : {}) },
                body: JSON.stringify({ device_template: tpl }) });
            const res = await s.json();
            if (s.status === 412) throw new Error(t('conflict.template', 'This template was changed elsewhere since you opened it.'));
            if (!s.ok) throw new Error((res.detail?.errors || [s.statusText]).slice(0, 3).join(' · '));
            // the words read stand, and another order may still be tried on them
            this._probeTemplate(was.body.device).then(x => Object.assign(was, { tid: x.tid, tag: x.tag }), () => {});
            const primary = users.filter(d => (res.needs_gateway_restart || []).includes(d.id));
            this.showToast(primary.length ? 'warning' : 'success', t('probe.applied', 'Word order saved on {tpl}', { tpl: tid }),
                [(res.restarted || []).length
                    ? t('devtpl.restarted', 'how it is read changed — restarted {list}', { list: res.restarted.join(', ') })
                    : primary.length ? '' : t('probe.noRestart', 'No running device needed a restart.'), ...primary.map(waits)].filter(Boolean).join(' · '));
        } catch (e) {
            this.showToast('error', t('probe.applyFail', 'Could not change the template'), String(e.message || e));
        }
    },

    async _toggleBusTrace() {
        const on = document.getElementById('diagToggleBtn')?.dataset.on === '1';
        try {
            const r = await fetch('/api/bus-trace/config', {
                method: 'POST', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ enabled: !on }),
            });
            if (!r.ok) throw new Error(await r.text());
            this._applyDiagState(await r.json());
            this._pollBusTrace();
        } catch (e) {
            this.showToast('error', this.t('diag.title', 'Bus Monitor'),
                           this.t('diag.toggleFailed', 'Could not change capture state'));
        }
    },

    async _clearBusTrace() {
        try {
            const r = await fetch('/api/bus-trace/config', {
                method: 'POST', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ clear: true }),
            });
            if (!r.ok) throw new Error(this._respError(r, await r.json().catch(() => ({}))));
        } catch (e) {
            this.showToast('error', this.t('diag.clearFailed', 'The captured frames were not cleared'), this._errMsg(e));
            return;                                   // they are still in the gateway: the view keeps them
        }
        this._diagRows = [];
        this._diagLastSeq = 0;
        this._renderDiagTable();
    },

    _applyDiagState(st) {
        const btn = document.getElementById('diagToggleBtn');
        if (btn) {
            btn.dataset.on = st.enabled ? '1' : '0';
            btn.classList.toggle('btn-danger', st.enabled);
            btn.classList.toggle('btn-primary', !st.enabled);
            btn.innerHTML = st.enabled
                ? `<i aria-hidden="true" class="bi bi-stop-fill"></i> ${this._esc(this.t('diag.stop', 'Stop capture'))}`
                : `<i aria-hidden="true" class="bi bi-record-fill"></i> ${this._esc(this.t('diag.start', 'Start capture'))}`;
        }
        const stats = document.getElementById('diagStats');
        if (stats) {
            stats.textContent = st.enabled
                ? `${this.t('diag.capturing', 'Capturing')} — ${st.captured_total} ${this.t('diag.frames', 'transactions')}`
                : `${this.t('diag.idle', 'Capture off')} — ${st.captured_total} ${this.t('diag.frames', 'transactions')}`;
        }
    },

    async _pollBusTrace(reset) {
        try {
            const r = await fetch(`/api/bus-trace?after=${reset ? 0 : this._diagLastSeq}&limit=500`);
            if (!r.ok) return;
            const data = await r.json();
            this._applyDiagState(data);
            if (reset) { this._diagRows = []; }
            for (const e of data.entries) {
                if (e.seq > this._diagLastSeq) this._diagLastSeq = e.seq;
                this._diagRows.unshift(e);
            }
            if (this._diagRows.length > 600) this._diagRows.length = 600;
            if (data.entries.length || reset) this._renderDiagTable();
        } catch (_) { /* transient — next tick retries */ }
    },

    _diagResultBadge(res, exc) {
        const map = {
            ok: ['badge-success', this.t('diag.ok', 'OK')],
            exception: ['badge-warning', `${this.t('diag.exception', 'Exception')} ${exc ?? ''}`],
            no_response: ['badge-danger', this.t('diag.noResponse', 'No response')],
            crc_error: ['badge-danger', 'CRC'],
            mismatch: ['badge-danger', this.t('diag.mismatch', 'Mismatch')],
            malformed: ['badge-danger', this.t('diag.malformed', 'Malformed')],
        };
        const [cls, label] = map[res] || ['badge-secondary', res];
        return `<span class="badge ${cls}">${this._esc(label)}</span>`;
    },

    _renderDiagTable() {
        const body = document.getElementById('diagTableBody');
        if (!body) return;
        const rows = this._diagRows.filter(r =>
            (!this._diagFilter || r.device === this._diagFilter)
            && (!this._diagBus || r.bus === this._diagBus));
        if (!rows.length) {
            body.innerHTML = `<tr><td colspan="8" class="diag-empty"><span style="position:sticky;left:0;display:inline-block;max-width:calc(100vw - 80px);white-space:normal;">${this._esc(
                this.t('diag.empty', 'No transactions captured. Start the capture and the polled traffic appears here — each retry as its own frame.'))}</span></td></tr>`;
            return;
        }
        const focused = document.activeElement?.closest?.('#diagTableBody tr[data-seq]')?.dataset.seq;
        body.innerHTML = rows.map(r => {
            const t = new Date(r.ts * 1000);
            const hh = t.toTimeString().slice(0, 8) + '.' + String(t.getMilliseconds()).padStart(3, '0');
            const req = r.addr != null
                ? `${r.addr}${r.count != null ? ' ×' + r.count : ''}${r.value != null ? ' = ' + r.value : ''}`
                : '—';
            return `<tr data-seq="${r.seq}" tabindex="0" aria-expanded="false" title="${this._esc(this.t('diag.rowTip', 'Click for the raw frames'))}">
                <td class="mono">${hh}</td>
                <td>${this._esc(r.device)}</td>
                <td class="mono">${r.unit ?? '—'}</td>
                <td><span class="diag-fc mono" title="${this._esc(r.fc_name || '')}">${r.fc ?? '—'}</span></td>
                <td class="mono">${req}</td>
                <td>${this._diagResultBadge(r.result, r.exc)}</td>
                <td class="mono">${r.latency_ms != null ? this._fixed(r.latency_ms, 1) : '—'}</td>
                <td class="mono diag-proto">${r.proto}</td>
            </tr>`;
        }).join('');
        if (this._diagOpen != null) this._diagShowOpen();
        if (focused) body.querySelector(`tr[data-seq="${focused}"]`)?.focus({ preventScroll: true });
    },

    _diagHexFmt(hex, proto, isTx) {
        if (!hex) return `<span class="diag-hex-none">${this._esc(this.t('diag.noBytes', '(no bytes)'))}</span>`;
        const bytes = hex.toUpperCase().match(/../g) || [];
        const seg = (arr, cls, tip) =>
            arr.length ? `<span class="diag-seg ${cls}" title="${this._esc(tip)}">${arr.join(' ')}</span>` : '';
        if (proto === 'ascii') {
            // ':' + hex characters + CR LF — shown as the text it is
            const txt = (hex.match(/../g) || []).map(h => String.fromCharCode(parseInt(h, 16))).join('').replace(/\r?\n$/, '');
            return `<span class="diag-seg diag-seg-pdu" title="Modbus ASCII: ':' unit · PDU · LRC">${this._esc(txt)}</span>`;
        }
        if (proto === 'rtu') {
            return seg(bytes.slice(0, 1), 'diag-seg-unit', 'Unit ID')
                 + seg(bytes.slice(1, -2), 'diag-seg-pdu', 'PDU')
                 + seg(bytes.slice(-2), 'diag-seg-crc', 'CRC-16');
        }
        return seg(bytes.slice(0, 7), 'diag-seg-mbap', 'MBAP header (TID·PID·LEN·Unit)')
             + seg(bytes.slice(7), 'diag-seg-pdu', 'PDU');
    },

    _diagDetailHtml(r) {
        const excLine = r.exc != null
            ? `<div class="diag-exc"><i aria-hidden="true" class="bi bi-exclamation-triangle"></i> ${this._esc(r.exc_name || '')} (${r.exc})</div>` : '';
        return `<tr class="diag-detail"><td colspan="8">
            ${excLine}
            <div class="diag-frame"><span class="diag-dir">TX →</span>${this._diagHexFmt(r.tx, r.proto, true)}</div>
            <div class="diag-frame"><span class="diag-dir">RX ←</span>${this._diagHexFmt(r.rx, r.proto, false)}</div>
            <div class="diag-meta">${this._esc(r.fc_name || '')}${r.tid != null ? ` · TID ${r.tid}` : ''}${r.latency_ms != null ? ` · ${this._fixed(r.latency_ms, 1)} ms` : ''}</div>
        </td></tr>`;
    },

    // ── SunSpec model walk ────────────────────────────────────────────────

    _wireSunspec() {
        document.getElementById('ssBtn')?.addEventListener('click', () => this._runSunspec());
        document.getElementById('ssHost')?.addEventListener('keydown', (e) => {
            if (e.key === 'Enter') this._runSunspec();
        });
        return true;
    },

    async _runSunspec() {
        const host = document.getElementById('ssHost')?.value?.trim();
        const out = document.getElementById('ssResult');
        const btn = document.getElementById('ssBtn');
        if (btn.disabled) return;
        if (!host) {
            out.innerHTML = `<div class="field-hint">${this._esc(this.t('ss.needHost', 'Enter the device IP or hostname.'))}</div>`;
            return;
        }
        btn.disabled = true;
        out.innerHTML = `<div class="field-hint">${this._esc(this.t('ss.scanning', 'Walking the model chain…'))}</div>`;
        try {
            const r = await fetch('/api/discover/sunspec', {
                method: 'POST', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    host,
                    port: Number(document.getElementById('ssPort')?.value || 502),
                    unit_id: Number(document.getElementById('ssUnit')?.value || 1),
                }),
            });
            const data = await r.json();
            if (!r.ok) throw new Error((data.detail?.errors || [r.statusText]).join('; '));
            out.innerHTML = this._ssResultHtml(data);
        } catch (e) {
            out.innerHTML = `<div class="diag-exc"><i aria-hidden="true" class="bi bi-exclamation-triangle"></i> ${this._esc(String(e.message || e))}</div>`;
        } finally {
            btn.disabled = false;
        }
    },

    _ssResultHtml(d) {
        if (!d.ok) {
            return `<div class="diag-exc"><i aria-hidden="true" class="bi bi-exclamation-triangle"></i> ${this._esc(d.error || 'scan failed')}</div>`;
        }
        const id = d.identity;
        const idCard = id ? `
            <div class="ss-identity">
                <span class="badge badge-success">SunSpec @ ${d.base}</span>
                <b>${this._esc(id.manufacturer || '?')}</b> ${this._esc(id.model || '')}
                ${id.version ? `<span class="ss-dim">fw ${this._esc(id.version)}</span>` : ''}
                ${id.serial ? `<span class="ss-dim">SN ${this._esc(id.serial)}</span>` : ''}
            </div>` : `
            <div class="ss-identity"><span class="badge badge-success">SunSpec @ ${d.base}</span>
                <span class="ss-dim">${this._esc(this.t('ss.noIdentity', '(no Common model — identity unavailable)'))}</span></div>`;
        const rows = (d.models || []).map(m => `<tr>
            <td class="mono">${m.id}</td>
            <td>${this._esc(m.name)}</td>
            <td class="mono">${m.addr}</td>
            <td class="mono">${m.length}</td>
        </tr>`).join('');
        return `${idCard}
            <div class="diag-table-wrap">
                <table class="data-table probe-table">
                    <thead><tr>
                        <th>ID</th>
                        <th>${this._esc(this.t('ss.colModel', 'Model'))}</th>
                        <th>${this._esc(this.t('ss.colAddr', 'Address'))}</th>
                        <th>${this._esc(this.t('ss.colLen', 'Length'))}</th>
                    </tr></thead>
                    <tbody>${rows}</tbody>
                </table>
            </div>
            <p class="field-hint">${this._esc(this.t('ss.hint', 'Model addresses are live from the device — use them when building a template (the register block of a model starts at its address + 2).'))}</p>`;
    },
});
