/* Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
 * Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>
 * SPDX-License-Identifier: AGPL-3.0-or-later
 */
// registers domain — augments JanitzaMonitor.prototype
Object.assign(JanitzaMonitor.prototype, {

    async loadAllRegisters() {
        const qs = this._regDeviceQS();
        try {
            const response = await fetch('/api/registers/all' + qs);
            if (!response.ok) throw new Error('HTTP ' + response.status);
            const catalog = await response.json();
            if (qs !== this._regDeviceQS()) return;       // another device was chosen meanwhile
            this.allRegisters = catalog;
            this._allRegQs = qs;

            // Populate category filter (reset first — device switches re-run this)
            const filter = document.getElementById('categoryFilter');
            const measurements = this.allRegisters.measurements || {};

            while (filter.options.length > 1) filter.remove(1);
            Object.keys(measurements).forEach(cat => {
                const option = document.createElement('option');
                option.value = cat;
                option.textContent = this._regCatLabel(cat);
                filter.appendChild(option);
            });

        } catch (error) {
            console.error('Failed to load all registers:', error);
            if (qs !== this._regDeviceQS()) return;
            if (this._allRegQs !== qs) this.allRegisters = {};      // another device's map is not this one's
            this.showToast('error', this.t('registers.mapLoadFailed', 'The list of available measurements could not be loaded'), this._loadWhy(error));
        }
    },

    // ── the selection's own revision (ADR-0030) ─────────────────────────
    // A device's measurement selection lives in its own file, with its own
    // ETag. Each view keeps the tag of the rows IT holds, next to them
    // ({qs, tag}: the register editor's _regSel, the dashboard's _dashSel,
    // the raw editor's _rawSel) and sends it back on its save, so a change
    // made elsewhere meanwhile is refused (412) instead of overwritten.
    _selRev(qs, r) {
        return { qs, tag: (r && r.headers && r.headers.get('ETag')) || null };
    },

    // opts.staged: the full editor says a 412 itself (its edits re-applied)
    async _selSave(rev, qs, rows, opts = {}) {
        // rows without their own tag are not known to be THIS device's: a failed or late load left
        // them here, and a save replaces the whole selection (AUD-UI-1)
        if (!rev || rev.qs !== qs || !rev.tag) {
            throw new Error(this.t('registers.selNotLoaded', 'The measurement selection of this device is not loaded, so nothing was saved. Reload the page.'));
        }
        const headers = { 'Content-Type': 'application/json', 'If-Match': rev.tag };
        const r = await fetch('/api/registers/selected' + qs, { method: 'POST', headers, body: JSON.stringify(rows) });
        if (r.ok && rev) Object.assign(rev, this._selRev(qs, r));
        else if (r.status === 412 && !opts.staged) {
            this.showToast('error', this.t('registers.selChangedTitle', 'Changed elsewhere'),
                this.t('registers.selChanged', 'The measurement selection was changed elsewhere since this page read it. Nothing was saved: reload it and apply your change again.'));
        }
        return r;
    },

    async loadSelectedRegisters() {
        const qs = this._regDeviceQS();
        if (this._regSel && this._regSel.qs !== qs) {     // the rows here are another device's
            this._regSel = null;
            this.selectedRegisters = [];
        }
        try {
            const response = await fetch('/api/registers/selected' + qs);
            if (!response.ok) throw new Error('HTTP ' + response.status);
            const rev = this._selRev(qs, response);
            const data = await response.json();
            if (qs !== this._regDeviceQS()) return;       // the last device chosen wins
            this.selectedRegisters = data.registers || [];
            this._regSel = rev;                    // the tag of these rows
            // what was read, as read: a full editor's staged edits are its
            // difference from these rows (re-applied after a 412, M2)
            this._regSelBase = JSON.parse(JSON.stringify(this.selectedRegisters));
            this.pollGroups = data.poll_groups || {};
            this._renderRegSourceSelector(data);
            // The first answer for a unit read several ways is the DEVICE-level
            // map (no source asked for yet); the picker has now chosen the first
            // source, so fetch that source's catalog and selection instead of
            // showing an empty list under a picker that says "3/7 ticked".
            if (this._regSource && (data.source || '') !== this._regSource) {
                await this.loadAllRegisters();
                return this.loadSelectedRegisters();
            }

            this.updatePollGroupsStatus();
            // Keep the dashboard's OWN list in sync when both contexts look at
            // the same device (an edit in Measurements shows up on the widgets);
            // otherwise the dashboard keeps its device's list untouched.
            const regDev = this._regDevice === undefined ? this._defaultDeviceId() : this._regDevice;
            if (regDev === this._dashDeviceId()) {
                if (rev.qs === this._dashQS()) {
                    this.dashRegisters = this.selectedRegisters;
                    this._dashSel = { ...rev };             // the same rows, the same tag
                } else {
                    await this._refreshDashRegisters();     // one source's rows are not the device's
                }
                this.updateDashboard();
            }

        } catch (error) {
            console.error('Failed to load selected registers:', error);
            this.showToast('error', this.t('registers.selLoadFailed', 'The measurement selection could not be loaded'), this._loadWhy(error));
        }
    },

    // What a measurement is, in words — one vocabulary for the picker, the
    // Selected list, the Overview and the Monitor.
    _regCatLabel(cat) {
        const c = String(cat || 'other');
        const fromCatalog = ((this.allRegisters || {}).measurements || {})[c]?.name;
        return this.t(`cat.${c}`, this._catName(c, fromCatalog));
    },

    // What is done to the raw value, in order: "× 10^sf ÷ 10 − 273.15"; empty when it is taken
    // as read. The stored scale DIVIDES, so a scale of 0.1 is said as × 10. A value decoded to
    // words (enum, bits), or shown as a time (format), is not calculated at all.
    _conversion(reg) {
        if (reg.enum || reg.bits || reg.format || reg.type === 'text') return '';
        const num = n => Number(n).toLocaleString(this._loc(), { maximumSignificantDigits: 9, useGrouping: false }).replace('-', '−'), out = [];
        if (reg.scale_from) out.push(`× 10^${reg.scale_from}`);
        const s = Number(reg.scale ?? 1) || 1, times = Math.round(1 / s);
        if (s === -1) out.push('× −1');
        else if (s !== 1) out.push(Math.abs(s) < 1 && Math.abs(1 / s - times) < 1e-6 ? `× ${num(times)}` : `÷ ${num(s)}`);
        const o = Number(reg.offset) || 0;
        if (o) out.push(`${o < 0 ? '−' : '+'} ${num(Math.abs(o))}`);
        return out.join(' ');
    },

    // Where a value is read from, as an operator reads it: a JSON path, a topic,
    // or a Modbus address with its shape.
    _regWhere(reg) {
        const conv = this._conversion(reg), done = conv ? ` <span class="reg-name-mono">${this._esc(conv)}</span>` : '';
        if (reg.json_path && !reg.topic) return `<span class="address" title="JSON">${this._esc(reg.json_path)}</span>${done}`;
        if (reg.topic) return `<span class="address">${this._esc(reg.topic)}</span>${reg.json_path ? ` <span class="reg-name-mono">${this._esc(reg.json_path)}</span>` : ''}${done}`;
        const bits = [String(reg.address)];
        if (reg.register_type && reg.register_type !== 'holding') bits.push(this._esc(reg.register_type));
        if (reg.data_type) bits.push(this._esc(reg.data_type));
        if (conv) bits.push(this._esc(conv));
        return `<span class="address">${bits[0]}</span> <span class="reg-name-mono">${bits.slice(1).join(' · ')}</span>`;
    },

    _regIntervalText(reg) {
        const g = (this.pollGroups || {})[reg.poll_group];
        if (!g || g.interval == null) return this._esc(reg.poll_group || '—');
        const iv = g.interval < 1 ? `${Math.round(g.interval * 1000)} ms` : `${g.interval} s`;
        return `${this.t('registers.every', 'every')} ${iv}`;
    },

    _regValueHtml(name) {
        const v = (this._regLive || {})[name];
        if (!v || v.value == null) return '<span style="color:var(--text-tertiary,#8a94a0);">—</span>';
        const num = typeof v.value === 'number'
            ? (Number.isInteger(v.value) ? String(v.value) : this._fixed(v.value, 0, 3))
            : this._esc(this._valueWord(v.value));
        const age = v.ts ? Math.max(0, Math.round(Date.now() / 1000 - v.ts)) : null;
        const held = this._heldDev(this._regDeviceIdOrNull() || this._primaryDeviceId());
        return `<span class="${held ? 'held-value' : ''}">${num}</span> <span style="color:var(--text-secondary);">${this._esc(v.unit || '')}</span>${age != null ? ` <span class="reg-age">${this._esc(age < 60 ? `${age} s` : this._span(age))}</span>` : ''}`;
    },

    // template-derived rows are unticked, never deleted; custom ones may go
    _regInCatalog(reg) {
        return this.flattenRegisters().some(r => this._rk(r) === this._rk(reg)
            && (!reg.json_path || r.json_path === reg.json_path));
    },

    _regCategoryOrder() {
        return Object.keys((this.allRegisters || {}).measurements || {});
    },

    renderRegistersTable() {
        const tbody = document.getElementById('registersTableBody');
        if (!tbody) return;
        const searchQuery = (document.getElementById('registerSearch')?.value || '').toLowerCase();
        const categoryFilter = document.getElementById('categoryFilter')?.value || '';
        const allRegs = this.flattenRegisters();
        const http = this._regDeviceIsHttp(), mqttIn = this._regDeviceIsMqtt();
        const keyHead = document.getElementById('regColKeyHead');
        if (keyHead) keyHead.textContent = this.t('registers.where', 'Where');
        const queryBtn = document.getElementById('queryRegisterBtn');
        if (queryBtn) queryBtn.style.display = (http || mqttIn) ? 'none' : '';

        const filtered = allRegs.filter(reg => {
            const mine = searchQuery && this.selectedRegisters.find(s => this._rk(s) === this._rk(reg));      // its name once it is read
            const matchesSearch = this._labelFound(searchQuery, mine?.label || reg.label || reg.description || reg.name, reg.name, reg.description, reg.address, reg.unit, reg.json_path);
            const matchesCategory = !categoryFilter || reg.category === categoryFilter;
            return matchesSearch && matchesCategory;
        });
        // grouped by what they measure, in the catalog's order; by address inside
        const order = this._regCategoryOrder();
        filtered.sort((a, b) => (order.indexOf(a.category) - order.indexOf(b.category)) || (a.address - b.address));

        const start = (this.registerSearchPage - 1) * this.registersPerPage;
        const paginated = filtered.slice(start, start + this.registersPerPage);

        tbody.innerHTML = '';
        let lastCat = null;
        paginated.forEach(reg => {
            if (reg.category !== lastCat) {
                lastCat = reg.category;
                const gh = document.createElement('tr');
                gh.className = 'reg-group';
                gh.innerHTML = `<td colspan="6">${this._esc(this._regCatLabel(reg.category))}</td>`;
                tbody.appendChild(gh);
            }
            const configuredReg = this.selectedRegisters.find(s => this._rk(s) === this._rk(reg));
            const isConfigured = !!configuredReg;
            const tr = document.createElement('tr');
            tr.dataset.address = this._rk(reg);
            if (isConfigured) tr.classList.add('configured');
            // the name it has in "Selected"
            const label = this._labelWord(configuredReg?.label || reg.label || reg.description || reg.name, reg.name);
            const editSay = isConfigured ? this.t('registers.editConfig', 'Edit how it is published') : this.t('registers.configureAdd', 'Configure & read');
            const queryBtnHtml = (http || mqttIn) ? '' :
                `<button class="btn-action query" data-address="${this._rk(reg)}" title="${this.t('registers.queryNow', 'Query now')}" aria-label="${this._esc(this.t('registers.queryNow', 'Query now'))}: ${this._esc(label)}">&#128269;</button>`;
            tr.innerHTML = `
                <td class="reg-tick"><label><input type="checkbox" ${isConfigured ? 'checked' : ''}
                        aria-label="${this.t('registers.readCol', 'Read')}: ${this._esc(label)}"></label></td>
                <td class="description-cell">
                    <div class="reg-description">${this._esc(label)}</div>
                    <span class="reg-name-mono">${this._esc(reg.name)}</span>
                </td>
                <td>${this._regWhere(reg)}</td>
                <td class="value num" data-reg-name="${this._esc(reg.name)}">${this._regValueHtml(reg.name)}</td>
                <td class="reg-interval">${isConfigured ? this._regIntervalText(configuredReg) : `<span style="color:var(--text-tertiary,#8a94a0);">${this.t('registers.notRead', 'not read')}</span>`}</td>
                <td class="actions-cell">${queryBtnHtml}
                    <button data-admin class="btn-action edit" data-address="${this._rk(reg)}" title="${this._esc(editSay)}"
                            aria-label="${this._esc(editSay)}: ${this._esc(label)}">&#9998;</button>
                </td>`;
            tr.querySelector('input[type=checkbox]').addEventListener('change', (ev) => {
                if (ev.target.checked) this.quickAddRegister(reg);
                else this.removeRegisterFromTable(this._rk(reg));
            });
            const qb = tr.querySelector('.query');
            if (qb) qb.addEventListener('click', () => this.queryRegisterNow(reg));
            tr.querySelector('.edit').addEventListener('click', () =>
                isConfigured ? this.editRegister(configuredReg) : this.openAddModal(reg));
            tbody.appendChild(tr);
        });
        this.renderPagination(filtered.length);
        this._updateRegTabCounts();
        this._startRegLive();
    },

    _updateRegTabCounts() {
        const sel = document.getElementById('regTabSelCount');
        const all = document.getElementById('regTabAllCount');
        const all2 = this.selectedRegisters || [], calc = all2.filter(r => r.calculated).length;
        // the same total as on the device's tab, and what it is made of (UI-17)
        if (sel) sel.textContent = calc ? `(${all2.length}: ${this.t('registers.readCalc', '{r} read + {c} calculated', { r: all2.length - calc, c: calc })})` : `(${all2.length})`;
        if (all) all.textContent = `(${this.flattenRegisters().length})`;
    },

    // ── live values for the open map, by NAME: a JSON path has no address ──
    _startRegLive() {
        if (this._regLiveTimer) return;
        const tick = async () => {
            if (!this._registersVisible()) { this._stopRegLive(); return; }
            await this._fetchRegLive();
            this.updateRegistersValues();
        };
        tick();
        this._regLiveTimer = setInterval(tick, 3000);
    },

    _stopRegLive() {
        if (this._regLiveTimer) { clearInterval(this._regLiveTimer); this._regLiveTimer = null; }
    },

    async _fetchRegLive() {
        try {
            const id = this._regDeviceIdOrNull();
            const d = await (await fetch('/api/values' + (id ? '?device=' + encodeURIComponent(id) : ''))).json();
            const out = {};
            Object.values(d.values || {}).forEach(v => { if (v && v.name) out[v.name] = v; });
            this._regLive = out;
        } catch (e) { /* a blip keeps the last values */ }
    },

    flattenRegisters() {
        // the map itself is the key: two maps with the same categories are two maps (AUD-UI-8)
        const cacheKey = this.allRegisters;
        if (!cacheKey) return [];

        if (this._flattenedRegistersCache && this._flattenedRegistersCacheKey === cacheKey) {
            return this._flattenedRegistersCache;
        }

        const result = [];
        const measurements = this.allRegisters.measurements || {};

        for (const [catName, catData] of Object.entries(measurements)) {
            if (catData.entries) {
                catData.entries.forEach(e => {
                    result.push({ ...e, category: catName });
                });
            }
            if (catData.subtypes) {
                for (const [subName, subData] of Object.entries(catData.subtypes)) {
                    (subData.entries || []).forEach(e => {
                        result.push({ ...e, category: catName, subtype: subName });
                    });
                }
            }
        }

        this._flattenedRegistersCache = result.sort((a, b) => a.address - b.address);
        this._flattenedRegistersCacheKey = cacheKey;

        return this._flattenedRegistersCache;
    },

    renderPagination(totalItems) {
        const container = document.getElementById('registersPagination');
        const totalPages = Math.ceil(totalItems / this.registersPerPage);

        container.innerHTML = '';

        if (totalPages <= 1) return;

        // Prev button
        const prevLi = document.createElement('li');
        prevLi.className = `page-item ${this.registerSearchPage === 1 ? 'disabled' : ''}`;
        const prevBtn = document.createElement('a');
        prevBtn.className = 'page-link';
        prevBtn.href = '#';
        prevBtn.textContent = this.t('common.prev', 'Previous');
        prevBtn.addEventListener('click', (e) => {
            e.preventDefault();
            if (this.registerSearchPage > 1) {
                this.registerSearchPage--;
                this.renderRegistersTable();
            }
        });
        prevLi.appendChild(prevBtn);
        container.appendChild(prevLi);

        // Page numbers
        for (let i = 1; i <= Math.min(totalPages, 10); i++) {
            const li = document.createElement('li');
            li.className = `page-item ${i === this.registerSearchPage ? 'active' : ''}`;
            const btn = document.createElement('a');
            btn.className = 'page-link';
            btn.href = '#';
            btn.textContent = i;
            btn.addEventListener('click', (e) => {
                e.preventDefault();
                this.registerSearchPage = i;
                this.renderRegistersTable();
            });
            li.appendChild(btn);
            container.appendChild(li);
        }

        // Next button
        const nextLi = document.createElement('li');
        nextLi.className = `page-item ${this.registerSearchPage === totalPages ? 'disabled' : ''}`;
        const nextBtn = document.createElement('a');
        nextBtn.className = 'page-link';
        nextBtn.href = '#';
        nextBtn.textContent = this.t('common.next', 'Next');
        nextBtn.addEventListener('click', (e) => {
            e.preventDefault();
            if (this.registerSearchPage < totalPages) {
                this.registerSearchPage++;
                this.renderRegistersTable();
            }
        });
        nextLi.appendChild(nextBtn);
        container.appendChild(nextLi);
    },

    // Measurements lives only inside the device workspace now (no top-nav page),
    // so currentPage is 'devices', never 'registers'. Gate the live value refresh
    // on the register view being laid out (embedded tab open) instead.
    _registersVisible() {
        const el = document.getElementById('deviceRegistersView');
        return !!(el && el.offsetParent !== null);
    },

    updateRegistersValues() {
        document.querySelectorAll('#deviceRegistersView [data-reg-name]').forEach(td => {
            td.innerHTML = this._regValueHtml(td.dataset.regName);
        });
    },

    queryRegisterNow(reg) { return this._askOnce(`query ${this._regDeviceIdOrNull()} ${this._rk(reg)}`, () => this._queryRegisterNow(reg)); },

    async _queryRegisterNow(reg) {
        try {
            const response = await fetch('/api/query/register', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    address: reg.address,
                    data_type: reg.data_type || 'float',
                    register_type: reg.register_type || 'holding',
                    scale: reg.scale,
                    ...(this._regDeviceIdOrNull() ? { device_id: this._regDeviceIdOrNull() } : {})
                })
            });

            const data = await response.json().catch(() => ({}));
            if (!response.ok) throw new Error(this._respError(response, data));
            const displayValue = typeof data.value === 'number'
                ? this._fixed(data.value, 4)
                : data.value;

            this.showToast('info', reg.name, `${displayValue} ${reg.unit || ''}`);

            // Update value in table
            const tr = document.querySelector(`#registersTableBody tr[data-address="${this._rk(reg)}"]`);
            if (tr) {
                const valueCell = tr.querySelector('.value');
                if (valueCell) {
                    valueCell.textContent = displayValue;
                    valueCell.classList.add('flash');
                    setTimeout(() => valueCell.classList.remove('flash'), 1000);
                }
            }

        } catch (error) {
            this.showToast('error', this.t('toast.queryFailed', 'Query Failed'), `${this.t('toast.couldNotRead', 'Could not read measurement')} ${reg.address}: ${this._errMsg(error)}`);
        }
    },

    // ============ Smart Defaults Generation ============

    generateRegisterDefaults(reg) {
        const cat = (reg.category || '').toLowerCase();
        const desc = reg.description || reg.name;

        // 1. Determine poll group based on category
        let pollGroup = 'normal';
        if (cat.includes('energy')) {
            pollGroup = 'slow';
        } else if (cat.includes('power') || cat.includes('voltage') || cat.includes('current')) {
            pollGroup = 'realtime';
        }
        // a map that says how often its rows are read is followed: a guessed group the device does
        // not have is a row nobody reads (AUD-UI-10)
        const groups = new Set([...(this.selectedRegisters || []), ...this.flattenRegisters()].map(r => r.poll_group)
            .concat(Object.keys(this.pollGroups || {})).filter(Boolean));
        if (reg.poll_group && ((groups.size > 1 && reg.poll_group !== 'normal') || !groups.has(pollGroup))) pollGroup = reg.poll_group;

        // 2. Generate clean label from description
        const label = desc;

        // 3+4. MQTT topic + InfluxDB measurement. Prefer the canonical
        // dictionary when the register name is canonical (uniform output across
        // devices); otherwise fall back to the category/description heuristic.
        const canon = this._canonicalFields && this._canonicalFields[(reg.name || '').toLowerCase()];
        const topicBase = cat.replace(/\s+/g, '_').toLowerCase();
        const topicName = desc
            .toLowerCase()
            .replace(/[,;]/g, '')
            .replace(/\s+/g, '_')
            .replace(/[^a-z0-9_]/g, '')
            .replace(/_+/g, '_')
            .replace(/^_|_$/g, '');
        const mqttTopic = canon ? canon.mqtt_topic : `${topicBase}/${topicName}`;
        const measurement = canon ? canon.measurement : cat.replace(/\s+/g, '_').toLowerCase();

        // 5. Extract tags from description
        const tags = {};

        // Extract phase (L1, L2, L3, N)
        const phaseMatch = desc.match(/L([1-3N])/i);
        if (phaseMatch) {
            tags.phase = 'L' + phaseMatch[1].toUpperCase();
        }

        // Extract type indicators
        if (desc.toLowerCase().includes('active')) tags.type = 'active';
        else if (desc.toLowerCase().includes('reactive')) tags.type = 'reactive';
        else if (desc.toLowerCase().includes('apparent')) tags.type = 'apparent';

        // Line-to-neutral vs line-to-line
        if (desc.match(/L\d-N/i)) tags.connection = 'line_neutral';
        else if (desc.match(/L\d-L\d/i)) tags.connection = 'line_line';

        // Total/Sum indicator
        if (desc.toLowerCase().includes('total') || desc.toLowerCase().includes('sum')) {
            tags.aggregate = 'total';
        }

        return {
            pollGroup,
            label,
            mqttTopic,
            measurement,
            tags
        };
    },

    quickAddRegister(reg) {
        // Ensure we have description from allRegisters
        if (!reg.description) {
            // Try to find description from allRegisters
            const allRegs = this.flattenRegisters();
            const fullReg = allRegs.find(r => this._rk(r) === this._rk(reg));
            if (fullReg && fullReg.description) {
                reg.description = fullReg.description;
            }
        }

        const defaults = this.generateRegisterDefaults(reg);

        // Create register config with smart defaults
        // (how it is read — scale, offset, scale factor, states — the server takes from the map: a
        // default sent from here would stand in its place, AUD-UI-9)
        const newReg = {
            address: reg.address,
            ...(reg.key != null ? { key: reg.key } : {}),
            register_type: reg.register_type || 'holding',
            name: reg.name,
            description: reg.description || '',
            label: defaults.label,
            unit: reg.unit || '',
            data_type: reg.data_type || 'float',
            poll_group: defaults.pollGroup,
            ...(reg.json_path ? { json_path: reg.json_path } : {}),    // HTTP/JSON devices poll by path
            ...(reg.topic ? { topic: reg.topic } : {}),                // MQTT input: subscribe topic
            mqtt_enabled: true,
            mqtt_topic: defaults.mqttTopic,
            influxdb_enabled: true,
            influxdb_measurement: defaults.measurement,
            influxdb_tags: defaults.tags,
            ui_show_on_dashboard: true,
            ui_widget: 'value',
            // quick-add inherits the convention default (phase/category) so a
            // one-click widget lands with the right identity color
            ui_config: { color: this._defaultColorFor(reg) },
            ...this._canFieldsOf(reg)
        };

        this.selectedRegisters.push(newReg);
        this.saveSelectedRegistersQuiet();
        if (!this._regStagedNow()) this.showToast('success', this.t('toast.added', 'Added'), `${defaults.label} · ${defaults.pollGroup}`);
        this._afterSelectionChange();
    },

    // a tick or an untick is saved at once; every view of the selection follows
    _afterSelectionChange() {
        this.renderRegistersTable();
        if (this.updateConfigTabs) this.updateConfigTabs();
        this.renderSelectedRegistersList();
    },

    removeRegisterFromTable(key) {                 // key: address in its table (_rk)
        const reg = this.selectedRegisters.find(r => this._rk(r) === key);
        if (reg) {
            this.selectedRegisters = this.selectedRegisters.filter(r => this._rk(r) !== key);
            this.saveSelectedRegistersQuiet();
            // staged: the row leaves the list and "Not saved" says the rest
            if (!this._regStagedNow()) this.showToast('info', this.t('toast.removed', 'Removed'), `${reg.name} ${this.t('toast.fromConfig', 'removed from configuration')}`);
            this._afterSelectionChange();
        }
    },

    // the device page's full-screen Measurements editor stages the selection:
    // nothing is written until its one Save (ADR-0032 §6, L3.11b)
    _regStagedNow() {
        const s = this._devDetail;
        return !!(s && this._ddvEditing && this._ddvFullEditor === 'measurements' && this._view?.type === 'device'
                  && String(this._regDevice || this._defaultDeviceId()) === String(s.id));
    },

    // a staged change: kept, said on the edit bar (selection: false — a
    // calculated value changed, the selection did not)
    _regStage({ selection = true } = {}) {
        if (selection) this._regDirty = true;
        const fb = document.getElementById('ddvEditFeedback');
        if (fb) { fb.textContent = this.t('ddv.full.staged', 'Not saved yet — Save writes it.'); fb.className = 'save-feedback'; }
    },

    // the full editor's Save: the selection (its own revision), then the
    // calculated values (the device's tag) — {saved, failed, skipped}
    async _regSaveStaged() {
        const t = (k, d) => this.t(k, d);
        const steps = [];
        if (this._regDirty) steps.push(['selection', t('ddv.full.selection', 'the selection')]);
        if (this._calc && this._calc.dirty) steps.push(['calculated', t('ddv.full.calculated', 'the calculated values')]);
        const rep = { saved: [], failed: null, skipped: [] };
        for (const [id, label] of steps) {
            if (rep.failed) { rep.skipped.push(label); continue; }
            let err = '';
            try {
                if (id === 'selection') {
                    const r = await this._selSave(this._regSel, this._regDeviceQS(), this.selectedRegisters, { staged: true });
                    if (r.status === 412) err = await this._regRebaseStaged();
                    else if (!r.ok) err = this._respError(r, await r.json().catch(() => ({})));
                    else {
                        this._regDirty = false;
                        // the primary's map reloads by the gateway's own call (a device's save reloads it)
                        if (!this._regDeviceQS()) await fetch('/api/config/reload-registers', { method: 'POST' }).catch(() => null);
                        await this.loadSelectedRegisters?.();
                        this._afterSelectionChange();
                    }
                } else {
                    err = await this._calcSaveStaged();
                }
            } catch (e) { err = String(e.message || e); }
            if (err) rep.failed = { id: label, error: err };
            else rep.saved.push(label);
        }
        return rep;
    },

    // a 412 of the staged selection (changed elsewhere since it was read):
    // the selection stored now is read with its tag, the staged changes
    // re-applied over it, the rows both changed said (ADR-0030, as the Edit
    // modal does; review of L3.11b M2). Nothing is saved: the words for the
    // edit bar (Save again goes through)
    async _regRebaseStaged() {
        const t = (k, d, p) => this.t(k, d, p);
        const qs = this._regDeviceQS();
        let r, data;
        try {
            r = await fetch('/api/registers/selected' + qs);
            data = await r.json();
        } catch (e) { r = null; }
        if (!r || !r.ok) return t('ddv.full.selUnread', 'Changed elsewhere, and it could not be read again: nothing was saved; your changes are still here.');
        const stored = data.registers || [];
        const rb = window.DeviceShell.rebaseRows(this._regSelBase || [], this.selectedRegisters, stored, x => this._rk(x));
        this.selectedRegisters = rb.rows;
        this._regSel = this._selRev(qs, r);
        this._regSelBase = JSON.parse(JSON.stringify(stored));
        this._regDirty = true;
        this._afterSelectionChange();
        const names = rb.conflicts.map(c => (c.mine || c.stored || c.was || {}).name || c.key);
        return names.length
            ? t('ddv.full.selRebasedConf', 'Changed elsewhere since it was read: your changes were re-applied over the selection stored now; {n} of them were changed there too ({names}) — yours are kept. Nothing was saved: review, then Save again.',
                { n: names.length, names: names.join(', ') })
            : t('ddv.full.selRebased', 'Changed elsewhere since it was read: your changes were re-applied over the selection stored now. Nothing was saved: review, then Save again.');
    },

    // a map tool (Import CSV, Upload map, Raw JSON) works on what is stored:
    // the editor's staged edits are asked about first (Discard reads the
    // stored selection again); true when it may go on
    async _regToolsLeave() {
        if (!this._regStagedNow() || !this._ddvFullDirty()) return true;
        if (!await this._confirmDiscard()) return false;
        this._regDirty = false;
        if (this._calc) { this._calc.dirty = false; this._calc.editing = null; }
        await this.loadSelectedRegisters?.();
        this._afterSelectionChange();
        if (this._calc) await this._initCalculated(this._calc.deviceId);
        return true;
    },

    async saveSelectedRegistersQuiet() {
        if (this._regStagedNow()) { this._regStage(); return; }
        try {
            const response = await this._selSave(this._regSel, this._regDeviceQS(), this.selectedRegisters);

            if (!response.ok) {
                throw new Error('Save failed');
            }
            // the selection census on the source picker follows the save
            this.loadSelectedRegisters?.();
        } catch (error) {
            this.showToast('error', this.t('toast.saveFailed', 'Save Failed'), error.message);
        }
    },

    // ============ Add Modal ============

    // Add a register NOT in the catalog: a custom register with a manually
    // entered address. It is added straight to the Selected set (the poller
    // reads by address, so it works whether or not it exists in the map).
    // Is the device currently open in the Measurements view an HTTP/JSON source?
    // HTTP measurements are keyed by json_path, not a Modbus address.
    _regSourceProto() {
        const src = (this._regSources || []).find(x => x.id === this._regSource);
        return src ? String(src.protocol || '').toLowerCase() : null;
    },

    _regDeviceIsHttp() {
        const sp = this._regSourceProto();
        if (sp) return sp === 'http';
        const id = this._regDevice || this._defaultDeviceId();
        const dev = (this._devices || []).find(d => d.id === id);
        return dev?.protocol === 'http';
    },

    // MQTT-input measurements key on a subscribe topic + json_path into the payload.
    _regDeviceIsMqtt() {
        const sp = this._regSourceProto();
        if (sp) return sp === 'mqtt';
        const id = this._regDevice || this._defaultDeviceId();
        const dev = (this._devices || []).find(d => d.id === id);
        return dev?.protocol === 'mqtt';
    },

    // ============ Canonical field guidance ============

    // Load the canonical dictionary once (the single source of truth for field
    // naming) and wire the register editor to it: datalist autocomplete on Name
    // + a hint that flags non-canonical names, and manual-edit tracking so we
    // stop auto-overwriting the topic/measurement once the user touches them.
    async _loadCanonicalFields(force = false) {
        // force: a field was just added or changed on Templates → Fields
        if (this._canonicalFields && !force) return this._canonicalFields;
        try {
            const r = await fetch('/api/canonical-fields');
            if (!r.ok) return null;
            const data = await r.json();
            this._canonicalFields = data.fields || {};
            this._canonicalNames = Object.keys(this._canonicalFields);
            const dl = document.getElementById('canonicalNamesList');
            if (dl) {
                dl.innerHTML = this._canonicalNames.map(n => {
                    const f = this._canonicalFields[n];
                    return `<option value="${this._esc(n)}">${this._esc(this._labelWord(f.description, n))}</option>`;
                }).join('');
            }
            // once the user edits topic/measurement/unit/category by hand, stop auto-filling it
            ['addMqttTopic', 'addInfluxMeasurement', 'addUnitInput', 'addCategoryInput'].forEach(id => {
                const el = document.getElementById(id);
                if (el && !el._canonWired) {
                    el.addEventListener('input', () => { el.dataset.canonAuto = ''; });
                    el._canonWired = true;
                }
            });
        } catch (e) { /* guidance is best-effort */ }
        return this._canonicalFields;
    },

    _isCanonical(name) {
        return !!(this._canonicalFields && this._canonicalFields[String(name).toLowerCase()]);
    },

    // Closest canonical name (client-side "did you mean"), or null — mirrors the
    // server's difflib cutoff of 0.6 with a normalized Levenshtein ratio.
    _canonicalSuggest(name) {
        if (!this._canonicalNames) return null;
        const a = String(name).toLowerCase();
        let best = null, bestScore = 0;
        for (const c of this._canonicalNames) {
            const d = this._levenshtein(a, c);
            const score = 1 - d / Math.max(a.length, c.length, 1);
            if (score > bestScore) { bestScore = score; best = c; }
        }
        return bestScore >= 0.6 ? best : null;
    },

    _levenshtein(a, b) {
        const m = a.length, n = b.length;
        if (!m) return n; if (!n) return m;
        let prev = Array.from({ length: n + 1 }, (_, i) => i);
        for (let i = 1; i <= m; i++) {
            let cur = [i];
            for (let j = 1; j <= n; j++) {
                cur[j] = Math.min(prev[j] + 1, cur[j - 1] + 1,
                    prev[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
            }
            prev = cur;
        }
        return prev[n];
    },

    // React to typing in the custom-register Name field: show canonical status
    // and auto-fill the hierarchical MQTT topic + InfluxDB measurement from the
    // dictionary (only while the user hasn't overridden them by hand).
    _checkCanonicalName() {
        const nameEl = document.getElementById('addNameInput');
        const hint = document.getElementById('canonicalNameHint');
        if (!nameEl || !hint) return;
        const raw = nameEl.value.trim();
        const name = raw.toLowerCase();
        if (!raw) { hint.textContent = ''; hint.className = 'field-hint'; return; }

        const f = this._canonicalFields && this._canonicalFields[name];
        const topicEl = document.getElementById('addMqttTopic');
        const measEl = document.getElementById('addInfluxMeasurement');
        if (f) {
            hint.className = 'field-hint canon-ok';
            hint.textContent = '✓ ' + this.t('registers.canon.ok', 'Canonical field') +
                (f.description ? ' — ' + this._labelWord(f.description, name) : '');
            // auto-fill what the name promises — topic, measurement, unit,
            // category — unless the user typed their own
            this._canonFill(topicEl, f.mqtt_topic);
            this._canonFill(measEl, f.measurement);
            this._canonFill(document.getElementById('addUnitInput'), f.unit);
            this._canonFill(document.getElementById('addCategoryInput'), f.measurement);
        } else {
            // a unit or category filled for an earlier canonical name no longer applies
            this._canonUnfill(document.getElementById('addUnitInput'));
            this._canonUnfill(document.getElementById('addCategoryInput'));
            const s = this._canonicalSuggest(name);
            hint.className = 'field-hint canon-warn';
            if (s) {
                hint.innerHTML = '⚠ ' + this._esc(this.t('registers.canon.non', 'Non-canonical name')) +
                    ' — ' + this._esc(this.t('registers.canon.didYouMean', 'did you mean')) +
                    ` <a href="#" ${this._act('_applyCanonicalSuggestion', [s])}><code>${this._esc(s)}</code></a>?`;
            } else {
                hint.textContent = '⚠ ' + this.t('registers.canon.non', 'Non-canonical name') +
                    ' — ' + this.t('registers.canon.pickFromList', 'pick a canonical name from the list for uniform output.');
            }
        }
    },

    // An input the canonical dictionary may fill: only while it is empty or
    // still holds what the dictionary put there (dataset.canonAuto).
    _canonFill(el, value) {
        if (!el || !value || (el.value && el.dataset.canonAuto !== '1')) return;
        el.value = value;
        el.dataset.canonAuto = '1';
    },

    _canonUnfill(el) {
        if (el && el.dataset.canonAuto === '1') { el.value = ''; el.dataset.canonAuto = ''; }
    },

    _applyCanonicalSuggestion(name) {
        const nameEl = document.getElementById('addNameInput');
        if (nameEl) { nameEl.value = name; this._checkCanonicalName(); nameEl.focus(); }
    },

    // a CAN row's frame and bits travel with it, or the CAN driver never reads it
    _canFieldsOf(reg) {
        const out = {};
        for (const k of ['can_id', 'can_id_extended', 'start_bit', 'bit_length', 'byte_order']) {
            if (reg && reg[k] !== undefined && reg[k] !== null && reg[k] !== '') out[k] = reg[k];
        }
        return out.can_id !== undefined ? out : {};
    },

    openCustomRegisterModal() {
        this._loadCanonicalFields();
        const modal = document.getElementById('addRegisterModal');
        modal.dataset.mode = 'custom';
        modal.dataset.description = '';
        modal.dataset.can = '';
        const http = this._regDeviceIsHttp();
        const mqtt = this._regDeviceIsMqtt();
        modal.dataset.http = http ? '1' : '';
        modal.dataset.mqtt = mqtt ? '1' : '';
        const title = document.getElementById('addModalTitle');
        if (title) title.textContent = this.t('registers.addCustom', 'Add measurement');
        document.getElementById('addInfoBox').style.display = 'none';
        document.getElementById('addCustomFields').style.display = '';
        // clear editable identity
        ['addAddressInput', 'addNameInput', 'addUnitInput', 'addCategoryInput', 'addDescInput', 'addJsonPathInput', 'addScaleInput', 'addOffsetInput', 'addTopicInput', 'addGaugeMin', 'addGaugeMax']
            .forEach(id => { const e = document.getElementById(id); if (e) e.value = ''; });
        // reset canonical guidance for a fresh custom register
        const _ch = document.getElementById('canonicalNameHint');
        if (_ch) { _ch.textContent = ''; _ch.className = 'field-hint'; }
        ['addMqttTopic', 'addInfluxMeasurement', 'addUnitInput', 'addCategoryInput'].forEach(id => {
            const e = document.getElementById(id); if (e) e.dataset.canonAuto = '';
        });
        const _jpp = document.getElementById('jsonPathPicker');
        if (_jpp) _jpp.style.display = 'none';
        document.getElementById('addDataTypeInput').value = 'float';
        const _sc = document.getElementById('addScaleInput'); if (_sc) _sc.value = '1';
        // Protocol-aware fields: HTTP keys on json_path (address auto-assigned),
        // MQTT on a subscribe topic + json_path, Modbus on a numeric address.
        const addrGroup = document.getElementById('addAddressGroup');
        const jpGroup = document.getElementById('addJsonPathGroup');
        const rtGroup = document.getElementById('addRegTypeGroup');
        const topicGroup = document.getElementById('addTopicGroup');
        const byPath = http || mqtt;                       // address auto-assigned
        if (addrGroup) addrGroup.style.display = byPath ? 'none' : '';
        if (jpGroup) jpGroup.style.display = byPath ? '' : 'none';
        if (rtGroup) rtGroup.style.display = byPath ? 'none' : '';   // Modbus only (FC3/FC4)
        if (topicGroup) topicGroup.style.display = mqtt ? '' : 'none';
        const rt = document.getElementById('addRegType'); if (rt) rt.value = 'holding';
        this._addRegTypeSync();
        document.getElementById('addGaugeColor').value = '#3b82f6';
        // sensible routing defaults
        document.getElementById('addLabel').value = '';
        this._fillPollGroups('addPollGroup', 'normal');
        document.getElementById('addWidget').value = 'value';
        this.toggleGaugeOptions('add', 'value');
        document.getElementById('addMqttEnabled').checked = true;
        document.getElementById('addMqttTopic').value = '';
        document.getElementById('addInfluxEnabled').checked = true;
        document.getElementById('addInfluxMeasurement').value = '';
        document.getElementById('addInfluxTags').value = '{}';
        document.getElementById('addThresholdEnabled').checked = false;
        this.openModal('addRegisterModal', { focus: document.getElementById(
            mqtt ? 'addTopicInput' : http ? 'addJsonPathInput' : 'addAddressInput') });
    },

    // a bit has no data type, scale or offset
    _addRegTypeSync() {
        const bit = ['coil', 'discrete'].includes(document.getElementById('addRegType').value);
        const type = document.getElementById('addDataTypeInput');
        if (bit) type.value = 'bool'; else if (type.value === 'bool') type.value = 'float';
        for (const id of ['addDataTypeInput', 'addScaleInput', 'addOffsetInput']) document.getElementById(id).disabled = bit;
    },

    openAddModal(reg) {
        // catalog mode — driven by an existing register from the map
        const modal0 = document.getElementById('addRegisterModal');
        modal0.dataset.mode = 'catalog';
        const _t = document.getElementById('addModalTitle');
        if (_t) _t.textContent = this.t('registers.configure', 'Configure measurement');
        document.getElementById('addInfoBox').style.display = '';
        document.getElementById('addCustomFields').style.display = 'none';
        // Ensure we have description from allRegisters
        if (!reg.description) {
            const allRegs = this.flattenRegisters();
            const fullReg = allRegs.find(r => this._rk(r) === this._rk(reg));
            if (fullReg && fullReg.description) {
                reg.description = fullReg.description;
            }
        }

        // Generate smart defaults
        const defaults = this.generateRegisterDefaults(reg);

        // Default widget color by phase/category convention (Settings→General):
        // the color input needs a literal hex, so var(--phase-lN) is resolved
        // against the current theme here.
        const colEl = document.getElementById('addGaugeColor');
        if (colEl) colEl.value = this._resolveCssColor(this._defaultColorFor(reg)) || '#3b82f6';

        // Store register data in hidden fields
        document.getElementById('addAddress').value = reg.address;
        document.getElementById('addName').value = reg.name;
        document.getElementById('addUnit').value = reg.unit || '';
        document.getElementById('addDataType').value = reg.data_type || 'float';
        document.getElementById('addCategory').value = reg.category || '';

        // Store description + json_path in data attributes on the modal
        const modal = document.getElementById('addRegisterModal');
        modal.dataset.description = reg.description || '';
        modal.dataset.jsonPath = reg.json_path || '';
        modal.dataset.topic = reg.topic || '';
        modal.dataset.scale = reg.scale != null ? String(reg.scale) : '1';
        modal.dataset.regType = reg.register_type || 'holding';
        modal.dataset.can = JSON.stringify(this._canFieldsOf(reg));

        // Display info - show description prominently. For HTTP sources the numeric
        // address is just an internal key, so show the json_path instead.
        const _isHttp = this._regDeviceIsHttp();
        const _keyLabel = document.getElementById('addInfoKeyLabel');
        if (_keyLabel) _keyLabel.textContent = _isHttp ? this.t('registers.custom.jsonPath', 'JSON path') + ':' : this.t('lbl.address', 'Address') + ':';
        document.getElementById('addAddressDisplay').textContent =
            _isHttp ? (reg.json_path || '—') : reg.address;
        document.getElementById('addNameDisplay').textContent = this._labelWord(reg.description || reg.name, reg.name);

        // Set defaults from smart generation
        document.getElementById('addLabel').value = defaults.label;
        this._fillPollGroups('addPollGroup', defaults.pollGroup);

        // Set MQTT defaults
        document.getElementById('addWidget').value = 'value';
        this.toggleGaugeOptions('add', 'value');
        ['addGaugeMin', 'addGaugeMax'].forEach(id => { document.getElementById(id).value = ''; });
        document.getElementById('addMqttEnabled').checked = true;
        document.getElementById('addMqttTopic').value = defaults.mqttTopic;

        // Set InfluxDB defaults
        document.getElementById('addInfluxEnabled').checked = true;
        document.getElementById('addInfluxMeasurement').value = defaults.measurement;
        document.getElementById('addInfluxTags').value = JSON.stringify(defaults.tags, null, 2);

        // Auto-fill thresholds based on detected type
        this.autoFillThresholds('add', reg.unit, reg.name);

        // Show modal
        this.openModal('addRegisterModal');
    },

    closeAddModal() {
        this.closeModal('addRegisterModal');
    },

    openQueryModal() {
        // Reset the form
        document.getElementById('queryAddress').value = '';
        document.getElementById('queryDataType').value = 'float';
        document.getElementById('queryRegType').value = '';
        document.getElementById('queryResultContainer').style.display = 'none';
        document.getElementById('queryResult').innerHTML = '';
        document.getElementById('queryBtn').disabled = false;
        this.openModal('queryModal', { focus: document.getElementById('queryAddress') });
    },

    closeQueryModal() {
        this.closeModal('queryModal');
    },

    saveNewRegister() {
        const modal = document.getElementById('addRegisterModal');

        // Custom mode: pull the manually-entered identity into the hidden fields
        // the rest of this function reads from (address accepts 0x… or decimal).
        if (modal.dataset.mode === 'custom') {
            const isHttp = modal.dataset.http === '1';
            const isMqtt = modal.dataset.mqtt === '1';
            const nm = document.getElementById('addNameInput').value.trim();
            let addr;
            if (isHttp || isMqtt) {
                // HTTP/MQTT measurements key on json_path (+ topic for MQTT); the
                // address is just an internal key → auto-assign the next free one.
                const jp = document.getElementById('addJsonPathInput').value.trim();
                if (isHttp && !jp) {
                    this.showToast('error', this.t('registers.custom.noJsonPath', 'JSON path required'),
                                   this.t('registers.custom.noJsonPathMsg', 'Enter where to read this value, e.g. Body.Data.PowerReal_P_Sum.'));
                    return;
                }
                if (isMqtt && !document.getElementById('addTopicInput').value.trim()) {
                    this.showToast('error', this.t('registers.custom.noTopic', 'Topic required'),
                                   this.t('registers.custom.noTopicMsg', 'Enter the MQTT topic this value is published on.'));
                    return;
                }
                const used = new Set([
                    ...this.selectedRegisters.map(r => r.address),
                    ...this.flattenRegisters().map(r => r.address),
                ]);
                addr = 0;
                while (used.has(addr)) addr++;
            } else {
                const raw = document.getElementById('addAddressInput').value.trim();
                addr = /^0x/i.test(raw) ? parseInt(raw, 16) : parseInt(raw, 10);
                if (!Number.isInteger(addr) || addr < 0 || addr > 65535) {
                    this.showToast('error', this.t('registers.custom.badAddr', 'Invalid address'),
                                   this.t('registers.custom.badAddrMsg', 'Use a decimal or 0x… value in 0–65535.'));
                    return;
                }
            }
            if (!nm) {
                this.showToast('error', this.t('registers.custom.noName', 'Name required'), '');
                return;
            }
            document.getElementById('addAddress').value = addr;
            document.getElementById('addName').value = nm;
            document.getElementById('addUnit').value = document.getElementById('addUnitInput').value.trim();
            document.getElementById('addDataType').value = document.getElementById('addDataTypeInput').value;
            document.getElementById('addCategory').value = document.getElementById('addCategoryInput').value.trim();
            modal.dataset.description = document.getElementById('addDescInput').value.trim();
            if (!document.getElementById('addLabel').value.trim())
                document.getElementById('addLabel').value = nm;
        }

        const address = parseInt(document.getElementById('addAddress').value);
        const _rtype = modal.dataset.mode === 'custom'
            ? (document.getElementById('addRegType')?.value || 'holding')
            : (modal.dataset.regType || 'holding');

        // Check if already monitored — the same address in ANOTHER table is another register
        if (this.selectedRegisters.some(r => this._rk(r) === this._rk({ address, register_type: _rtype }))) {
            this.showToast('warning', this.t('toast.alreadyMonitored', 'Already Monitored'), this.t('toast.alreadyMonitoredMsg', 'This measurement is already being monitored'));
            return;
        }

        // Build register config
        const newReg = {
            address: address,
            name: document.getElementById('addName').value,
            description: modal.dataset.description || '',
            label: document.getElementById('addLabel').value,
            unit: document.getElementById('addUnit').value,
            data_type: document.getElementById('addDataType').value || 'float',
            poll_group: document.getElementById('addPollGroup').value,
            json_path: (modal.dataset.mode === 'custom'
                ? (document.getElementById('addJsonPathInput')?.value.trim() || '')
                : (modal.dataset.jsonPath || '')),
            topic: (modal.dataset.mode === 'custom'
                ? (document.getElementById('addTopicInput')?.value.trim() || '')
                : (modal.dataset.topic || '')),
            // one from the map is read as the map says: the server fills it (AUD-UI-9)
            ...(modal.dataset.mode === 'custom'
                ? { scale: parseFloat((document.getElementById('addScaleInput')?.value || '').replace(',', '.')) || 1,
                    offset: parseFloat((document.getElementById('addOffsetInput')?.value || '').replace(',', '.')) || 0,
                    // the section it is filed under: `category` alone is only what the gateway answers
                    ...(document.getElementById('addCategory').value
                        ? { section: document.getElementById('addCategory').value, category: document.getElementById('addCategory').value } : {}) } : {}),
            register_type: (modal.dataset.mode === 'custom'
                ? (document.getElementById('addRegType')?.value || 'holding')
                : (modal.dataset.regType || 'holding')),
            mqtt_enabled: document.getElementById('addMqttEnabled').checked,
            mqtt_topic: document.getElementById('addMqttTopic').value,
            influxdb_enabled: document.getElementById('addInfluxEnabled').checked,
            influxdb_measurement: document.getElementById('addInfluxMeasurement').value,
            influxdb_tags: {},
            ui_show_on_dashboard: true,
            ui_widget: document.getElementById('addWidget').value,
            ui_config: (() => {
                const cfg = {};
                const min = document.getElementById('addGaugeMin').value;
                const max = document.getElementById('addGaugeMax').value;
                if (min !== '') cfg.min = parseFloat(min);
                if (max !== '') cfg.max = parseFloat(max);
                cfg.color = document.getElementById('addGaugeColor').value;
                return cfg;
            })(),
            thresholds: this.readThresholdsFromForm('add'),
            ...this._canFieldsOf(modal.dataset.mode === 'custom' ? {} : JSON.parse(modal.dataset.can || '{}'))
        };

        // Parse InfluxDB tags
        const tagsStr = document.getElementById('addInfluxTags').value;
        if (tagsStr) {
            try {
                newReg.influxdb_tags = JSON.parse(tagsStr);
            } catch (e) {
                this.showToast('error', this.t('toast.invalidJson', 'Invalid JSON'), this.t('toast.influxTagsJson', 'InfluxDB tags must be valid JSON'));
                return;
            }
        }

        // Add and save
        this.selectedRegisters.push(newReg);
        this.saveSelectedRegistersQuiet();
        this.showToast('success', this.t('toast.added', 'Added'), `${newReg.label} ${this.t('toast.toConfig', 'added to configuration')}`);
        this.closeAddModal();
        this.renderRegistersTable();
        // keep the Selected tab (+ its category tabs) in sync
        this.updateConfigTabs();
        this.renderSelectedRegistersList();
    },

    async queryRegister() {
        const address = parseInt(document.getElementById('queryAddress').value);
        const dataType = document.getElementById('queryDataType').value;

        if (!Number.isInteger(address) || address < 0) {      // 0 is an address too
            this.showToast('warning', this.t('toast.missingAddress', 'Missing Address'), this.t('toast.enterAddress', 'Please enter an address'));
            return;
        }

        const btn = document.getElementById('queryBtn');
        if (btn.disabled) return;                 // Enter in the address as well: one read at a time (B04)
        btn.disabled = true;
        const resultContainer = document.getElementById('queryResultContainer');
        const resultDiv = document.getElementById('queryResult');
        const mine = this._turn('queryModal');

        // Show the result container
        resultContainer.style.display = 'block';
        resultDiv.innerHTML = `<div class="loading"><i aria-hidden="true" class="bi bi-arrow-repeat spin"></i> ${this._esc(this.t('registers.querying', 'Querying…'))}</div>`;

        // Look up register info from our database
        const allRegs = this.flattenRegisters();
        // one address may exist in two tables (holding, input): the one of the chosen type first
        const table = (r) => r?.register_type || 'holding';
        const chosen = document.getElementById('queryRegType').value;
        const here = allRegs.filter(r => r.address === address && (!chosen || table(r) === chosen));
        const regInfo = here.find(r => r.data_type === dataType) || here[0];
        const isConfigured = this.selectedRegisters.some(r => r.address === address && table(r) === (regInfo ? table(regInfo) : chosen || 'holding'));

        try {
            const response = await fetch('/api/query/register', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ address, data_type: dataType, scale: regInfo?.scale, register_type: chosen || table(regInfo),
                    ...(this._regDeviceIdOrNull() ? { device_id: this._regDeviceIdOrNull() } : {}) })
            });

            const data = await response.json().catch(() => ({}));
            if (!mine()) return;
            if (!response.ok) throw new Error(this._respError(response, data));

            const displayValue = typeof data.value === 'number' ?
                this._fixed(data.value, 4) : data.value;

            // Build detailed result HTML
            let html = `
                <div class="query-result-header">
                    <div class="result-value">${this._esc(displayValue)}</div>
                    <div class="result-unit">${this._esc(regInfo?.unit || '')}</div>
                </div>
            `;

            if (regInfo) {
                html += `
                    <div class="result-details">
                        <div class="detail-row">
                            <span class="detail-label">${this.t('lbl.description', "Description")}</span>
                            <span class="detail-value">${this._esc(this._labelWord(regInfo.description || '-', regInfo.name))}</span>
                        </div>
                        <div class="detail-row">
                            <span class="detail-label">${this.t('lbl.name', "Name")}</span>
                            <span class="detail-value mono">${this._esc(regInfo.name)}</span>
                        </div>
                        <div class="detail-row">
                            <span class="detail-label">${this.t('lbl.address', "Address")}</span>
                            <span class="detail-value mono">${data.address}</span>
                        </div>
                        <div class="detail-row">
                            <span class="detail-label">${this.t('lbl.category', "Category")}</span>
                            <span class="detail-value">${this._esc(regInfo.category)}${regInfo.subtype ? ' / ' + this._esc(regInfo.subtype) : ''}</span>
                        </div>
                        <div class="detail-row">
                            <span class="detail-label">${this.t('lbl.dataType', "Data Type")}</span>
                            <span class="detail-value">${data.data_type}</span>
                        </div>
                        <div class="detail-row">
                            <span class="detail-label">${this.t('lbl.timestamp', "Timestamp")}</span>
                            <span class="detail-value">${(data.ts ? new Date(data.ts * 1000) : new Date(data.timestamp)).toLocaleString(this._loc())}</span>
                        </div>
                    </div>
                    <div class="result-actions">
                        ${isConfigured
                            ? `<span class="badge configured"><i aria-hidden="true" class="bi bi-check-circle"></i> ${this._esc(this.t('registers.monitored', 'Monitored'))}</span>`
                            : `<button data-admin class="btn btn-primary btn-sm" id="queryConfigureBtn">
                                <i aria-hidden="true" class="bi bi-plus-circle"></i> ${this._esc(this.t('registers.addToMonitoring', 'Add to the readings…'))}
                               </button>
                               <button data-admin class="btn btn-ghost btn-sm" id="queryQuickAddBtn">
                                <i aria-hidden="true" class="bi bi-lightning"></i> ${this._esc(this.t('registers.quickAdd', 'Quick add'))}
                               </button>`
                        }
                    </div>
                `;
            } else {
                html += `
                    <div class="result-details">
                        <div class="detail-row">
                            <span class="detail-label">${this.t('lbl.address', "Address")}</span>
                            <span class="detail-value mono">${data.address}</span>
                        </div>
                        <div class="detail-row">
                            <span class="detail-label">${this.t('lbl.dataType', "Data Type")}</span>
                            <span class="detail-value">${data.data_type}</span>
                        </div>
                        <div class="detail-row">
                            <span class="detail-label">${this.t('lbl.timestamp', "Timestamp")}</span>
                            <span class="detail-value">${(data.ts ? new Date(data.ts * 1000) : new Date(data.timestamp)).toLocaleString(this._loc())}</span>
                        </div>
                        <div class="result-note">
                            <i aria-hidden="true" class="bi bi-info-circle"></i> ${this._esc(this.t('registers.notInMap', 'This address is not in the map of this device.'))}
                        </div>
                    </div>
                `;
            }

            resultDiv.innerHTML = html;

            // Add event listeners for action buttons
            if (regInfo && !isConfigured) {
                document.getElementById('queryConfigureBtn')?.addEventListener('click', () => {
                    this.closeQueryModal();
                    this.openAddModal(regInfo);
                });
                document.getElementById('queryQuickAddBtn')?.addEventListener('click', () => {
                    this.quickAddRegister(regInfo);
                    this.closeQueryModal();
                    this.showToast('success', this.t('toast.added', 'Added'), `${regInfo.name} ${this.t('toast.toMonitoring', 'added to monitoring')}`);
                });
            }

        } catch (error) {
            if (!mine()) return;
            resultDiv.innerHTML = `<div class="result-error"><i aria-hidden="true" class="bi bi-exclamation-triangle"></i> ${this._esc(this.t('common.error', 'Error'))}: ${this._esc(this._errMsg(error))}</div>`;
        } finally { if (mine()) btn.disabled = false; }
    },

    renderSelectedRegistersList() {
        const container = document.getElementById('selectedRegistersList');
        if (!container) return;
        const t = this.t.bind(this);
        let filtered = this.selectedRegisters.filter(reg => {
            if (this.configTab !== 'all' && (reg.category || reg._category) !== this.configTab) return false;
            if (this.configSearch) {
                if (!this._labelFound(this.configSearch, reg.label || reg.description || reg.name, reg.name, reg.description, reg.address, reg.unit, reg.poll_group, reg.json_path)) return false;
            }
            return true;
        });
        this._updateRegTabCounts();
        if (filtered.length === 0) {
            container.innerHTML = this.selectedRegisters.length === 0
                ? this._stateBlock({ kind: 'empty', live: true, reason: t('registers.noneSelected', 'Nothing is read yet — tick measurements under "All available".') })
                : this._stateBlock({ kind: 'search', live: true, reason: t('registers.noneMatch', 'No measurements match the current filter.') });
            return;
        }
        // grouped by what they measure, in the catalog's order
        const order = this._regCategoryOrder();
        const catOf = r => r.category || r._category || 'other';
        filtered = [...filtered].sort((a, b) => {
            const ia = order.indexOf(catOf(a)), ib = order.indexOf(catOf(b));
            return ((ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib)) || (a.address - b.address);
        });
        container.innerHTML = `
            <table class="selected-registers-table reg-table">
                <thead><tr>
                    <th class="reg-tick"><span class="sr-only">${t('registers.readCol', 'Read')}</span></th>
                    <th>${t('registers.measurement', 'Measurement')}</th>
                    <th>${t('registers.where', 'Where')}</th>
                    <th class="num">${t('lbl.value', 'Value')}</th>
                    <th>${t('registers.interval', 'Interval')}</th>
                    <th class="center">MQTT</th>
                    <th class="center">${t('lbl.influx', 'Influx')}</th>
                    <th>${t('lbl.actions', 'Actions')}</th>
                </tr></thead>
                <tbody id="selectedRegistersBody"></tbody>
            </table>`;
        const tbody = document.getElementById('selectedRegistersBody');
        let lastCat = null;
        filtered.forEach(reg => {
            const cat = catOf(reg);
            if (cat !== lastCat) {
                lastCat = cat;
                const gh = document.createElement('tr');
                gh.className = 'reg-group';
                gh.innerHTML = `<td colspan="8">${this._esc(this._regCatLabel(cat))}</td>`;
                tbody.appendChild(gh);
            }
            const tr = document.createElement('tr');
            tr.dataset.address = this._rk(reg);
            const on = this.t('ddv.enabled', 'Enabled'), off = this.t('lbl.disabled', 'Disabled');
            const mqttTooltip = reg.mqtt_enabled && reg.mqtt_topic ? `${this.t('templates.topic', 'Topic')}: ${reg.mqtt_topic}` : (reg.mqtt_enabled ? on : off);
            let influxTooltip = off;
            if (reg.influxdb_enabled) {
                influxTooltip = reg.influxdb_measurement || on;
                if (reg.influxdb_tags && Object.keys(reg.influxdb_tags).length) {
                    influxTooltip += ` [${Object.entries(reg.influxdb_tags).map(([k, v]) => `${k}=${v}`).join(', ')}]`;
                }
            }
            const custom = !this._regInCatalog(reg);
            // one name of the row, in the page's language: seen, and said by each of its controls (UI-20)
            const label = this._esc(this._labelWord(reg.label || reg.description || reg.name, reg.name));
            tr.innerHTML = `
                <td class="reg-tick"><label><input type="checkbox" checked aria-label="${t('registers.readCol', 'Read')}: ${label}"></label></td>
                <td class="label-cell">
                    <span class="reg-label">${label}</span>
                    <span class="reg-name">${this._esc(reg.name)}</span>
                </td>
                <td>${this._regWhere(reg)}</td>
                <td class="value num" data-reg-name="${this._esc(reg.name)}">${this._regValueHtml(reg.name)}</td>
                <td class="reg-interval">${this._regIntervalText(reg)}</td>
                <td class="center"><span class="status-icon ${reg.mqtt_enabled ? 'active' : ''}" title="${this._esc(mqttTooltip)}">${reg.mqtt_enabled ? '&#10003;' : '&#10005;'}</span></td>
                <td class="center"><span class="status-icon ${reg.influxdb_enabled ? 'active' : ''}" title="${this._esc(influxTooltip)}">${reg.influxdb_enabled ? '&#10003;' : '&#10005;'}</span></td>
                <td class="actions-cell">
                    <button data-admin class="btn-action edit" title="${t('registers.editConfig', 'Edit how it is published')}" aria-label="${t('registers.editConfig', 'Edit how it is published')}: ${label}">&#9998;</button>
                    ${custom
                        ? `<button data-admin class="btn-action remove" title="${t('common.delete', 'Delete')}" aria-label="${t('common.delete', 'Delete')}: ${label}">&#10006;</button>`
                        : `<span class="reg-lock" title="${t('registers.fromTemplate', 'From the template — untick it instead of deleting')}" aria-label="${t('registers.fromTemplate', 'From the template — untick it instead of deleting')}"><i aria-hidden="true" class="bi bi-lock"></i></span>`}
                </td>`;
            tr.querySelector('input[type=checkbox]').addEventListener('change', () => this.removeRegisterFromTable(this._rk(reg)));
            tr.querySelector('.edit').addEventListener('click', () => this.editRegister(reg));
            tr.querySelector('.remove')?.addEventListener('click', () => this.removeRegisterFromTable(this._rk(reg)));
            tbody.appendChild(tr);
        });
        this._startRegLive();
    },

    // The poll groups a row may have here: the usual three, those of this map, and always its own —
    // a group the list did not know was saved as none (AUD-UI-7).
    _fillPollGroups(id, value, dash = false) {
        const sel = document.getElementById(id);
        const known = ['realtime', 'normal', 'slow'];
        // of the row's own device only: another one's group is a group nobody reads here
        const rows = dash ? this._dashRegs() : [...(this.selectedRegisters || []), ...this.flattenRegisters()];
        for (const g of [...rows.map(r => r.poll_group), ...(dash ? [] : Object.keys(this.pollGroups || {})), value]) if (g && !known.includes(g)) known.push(g);
        sel.replaceChildren(...known.map(g => {
            const o = document.createElement('option');
            o.value = g;
            o.textContent = ['realtime', 'normal', 'slow'].includes(g) ? this.t('pg.' + g, g) : g;
            return o;
        }));
        sel.value = value || 'normal';
    },

    // dash: the row belongs to the dashboard's device, not to the one open in Measurements
    editRegister(reg, { dash = false } = {}) {
        this._editFromDash = dash;
        document.getElementById('editAddress').value = this._rk(reg);    // identity, not the shown address
        document.getElementById('editLabel').value = reg.label;
        this._fillPollGroups('editPollGroup', reg.poll_group, dash);
        document.getElementById('editWidget').value = reg.ui_widget;
        document.getElementById('editMqttEnabled').checked = reg.mqtt_enabled;
        document.getElementById('editMqttTopic').value = reg.mqtt_topic;
        document.getElementById('editInfluxEnabled').checked = reg.influxdb_enabled;
        document.getElementById('editInfluxMeasurement').value = reg.influxdb_measurement;
        document.getElementById('editInfluxTags').value = JSON.stringify(reg.influxdb_tags || {});

        // how it is read: a bit has neither scale nor offset
        const bit = ['coil', 'discrete'].includes(reg.register_type);
        document.getElementById('editReadInfo').innerHTML = this._regWhere(reg);
        document.getElementById('editScale').value = reg.scale ?? 1;
        document.getElementById('editOffset').value = reg.offset ?? 0;
        document.getElementById('editScale').disabled = document.getElementById('editOffset').disabled = bit;
        document.getElementById('editUnit').value = reg.unit || '';

        // Gauge options
        document.getElementById('editGaugeMin').value = reg.ui_config?.min ?? '';
        document.getElementById('editGaugeMax').value = reg.ui_config?.max ?? '';
        document.getElementById('editGaugeColor').value =
            this._resolveCssColor(reg.ui_config?.color || this._defaultColorFor(reg)) || '#3b82f6';
        this.toggleGaugeOptions('edit', reg.ui_widget);

        // Fill thresholds - use existing or auto-detect
        this.autoFillThresholds('edit', reg.unit, reg.name, reg.thresholds);

        this.openModal('registerModal');
    },

    toggleGaugeOptions(prefix, widgetType) {
        const el = document.getElementById(`${prefix}GaugeOptions`);
        if (el) {
            el.style.display = (widgetType === 'gauge') ? 'block' : 'none';
        }
    },

    closeRegisterModal() {
        this.closeModal('registerModal');
    },

    saveRegisterEdit() {
        const key = parseInt(document.getElementById('editAddress').value);
        const fromDash = !!this._editFromDash;
        // a typo is said, as the Add dialog does; it does not erase the tags (AUD-UI-5)
        let influxTags;
        try {
            influxTags = JSON.parse(document.getElementById('editInfluxTags').value || '{}');
            if (!influxTags || typeof influxTags !== 'object' || Array.isArray(influxTags)) throw new Error('not an object');
        } catch (e) {
            this.showToast('error', this.t('toast.invalidJson', 'Invalid JSON'), this.t('toast.influxTagsJson', 'InfluxDB tags must be valid JSON'));
            return;
        }
        const num = id => { const e = document.getElementById(id); return e.value.trim() === '' ? NaN : Number(e.value); };
        const scale = num('editScale'), offset = num('editOffset');
        const bit = document.getElementById('editScale').disabled;
        if (!bit && (!Number.isFinite(scale) || scale === 0 || !Number.isFinite(offset))) {
            this.showToast('error', this.t('registers.badScale', 'Invalid scale'),
                this.t('registers.badScaleMsg', 'The scale is a number other than 0; the offset is a number.'));
            return;
        }
        // the dashboard's card changes only once the gateway has taken it: a copy until then
        const rows = fromDash ? this._dashCopy() : this.selectedRegisters;
        const reg = rows.find(r => this._rk(r) === key);

        if (reg) {
            if (!bit) { reg.scale = scale; reg.offset = offset; }
            reg.unit = document.getElementById('editUnit').value.trim();
            reg.label = document.getElementById('editLabel').value;
            reg.poll_group = document.getElementById('editPollGroup').value;
            reg.ui_widget = document.getElementById('editWidget').value;
            reg.mqtt_enabled = document.getElementById('editMqttEnabled').checked;
            reg.mqtt_topic = document.getElementById('editMqttTopic').value;
            reg.influxdb_enabled = document.getElementById('editInfluxEnabled').checked;
            reg.influxdb_measurement = document.getElementById('editInfluxMeasurement').value;

            reg.influxdb_tags = influxTags;

            // Save gauge options
            const plain = !reg.ui_config && reg.ui_widget !== 'gauge';
            if (!reg.ui_config) reg.ui_config = {};
            const gaugeMin = document.getElementById('editGaugeMin').value;
            const gaugeMax = document.getElementById('editGaugeMax').value;
            reg.ui_config.min = gaugeMin !== '' ? parseFloat(gaugeMin) : undefined;
            reg.ui_config.max = gaugeMax !== '' ? parseFloat(gaugeMax) : undefined;
            if (reg.ui_widget === 'gauge' || reg.ui_config.color) reg.ui_config.color = document.getElementById('editGaugeColor').value;
            if (plain) delete reg.ui_config;

            // thresholds only when they were changed here: the usual limits offered are not stored by a new label
            const thr = this.readThresholdsFromForm('edit');
            if (this._thrTouched || JSON.stringify(thr) !== this._thrShown) reg.thresholds = thr;
        } else {
            this.showToast('error', this.t('toast.saveFailed', 'Save Failed'), this.t('registers.rowGone', 'This measurement is no longer selected on the device. Nothing was saved.'));
            return;
        }

        if (fromDash) {
            if (this._dashEditBusy) return;
            this._dashEditBusy = true;
            this._saveDashRegisters(rows).then(() => {
                this.closeModal('registerModal');
                this.updateDashboard(true);
                this.showToast('success', this.t('toast.configSaved', 'Configuration Saved'), reg.label);
            }, e => this.showToast('error', this.t('toast.saveFailed', 'Save Failed'), this._errMsg(e)))
                .finally(() => { this._dashEditBusy = false; });
        } else {
            this.closeModal('registerModal');
            this.renderSelectedRegistersList();
            this.updateDashboard();
            this.saveSelectedRegisters();
        }
    },

    async saveSelectedRegisters() {
        if (this._regStagedNow()) { this._regStage(); return; }
        const btn = document.getElementById('saveRegistersBtn');
        this.setButtonLoading(btn, true);

        try {
            // Save registers to file
            const response = await this._selSave(this._regSel, this._regDeviceQS(), this.selectedRegisters);

            if (!response.ok) {
                throw new Error('Save failed');
            }

            // Auto-reload registers in backend (no restart needed). A
            // non-primary device's save endpoint already hot-reloaded ITS
            // pollers; the global reload below is for device #1 only.
            if (this._regDeviceQS()) {
                this.showToast('success', this.t('toast.configSaved', 'Configuration Saved'), this.t('toast.deviceReloaded', 'Device measurements reloaded.'));
            } else {
                const reloadResponse = await fetch('/api/config/reload-registers', {
                    method: 'POST'
                });

                if (reloadResponse.ok) {
                    this.showToast('success', this.t('toast.configSaved', 'Configuration Saved'), this.t('toast.registersReloaded', 'Registers reloaded successfully.'));
                } else {
                    this.showToast('success', this.t('toast.configSaved', 'Configuration Saved'), this.t('toast.applyToReload', 'Saved. Apply configuration to reload.'));
                }
            }

        } catch (error) {
            this.showToast('error', this.t('toast.saveFailed', 'Save Failed'), error.message);
        } finally {
            this.setButtonLoading(btn, false);
        }
    },

    _regDeviceQS(sep = '?') {
        // Query-string suffix routing register catalog/selection calls to the
        // currently edited device AND, when it is reached several ways, to the
        // source whose map is being edited.
        //
        // Every source has its own template and therefore its own address
        // space: the SunSpec view of an inverter reads holding registers, the
        // Solar API view reads JSON paths. Editing them as one list would make
        // neither editable, and saving one over the other would have a source
        // polling addresses that mean nothing to it.
        const id = this._regDevice;
        const parts = [];
        if (id && id !== this._primaryDeviceId()) parts.push(`device=${encodeURIComponent(id)}`);
        if (this._regSource) parts.push(`source=${encodeURIComponent(this._regSource)}`);
        return parts.length ? sep + parts.join('&') : '';
    },

    // The sources this device offers, learned from the last selection load —
    // the API returns them alongside, so choosing one costs no extra call.
    _renderRegSourceSelector(data) {
        const host = document.getElementById('regSourceBar');
        if (!host) return;
        const srcs = (data && data.sources) || [];
        this._regSources = srcs;
        // one way of being read is not a choice: say nothing rather than show a
        // dropdown with a single entry
        if (srcs.length < 2) { host.innerHTML = ''; this._regSource = ''; return; }
        if (!srcs.some(s => s.id === this._regSource)) this._regSource = srcs[0].id;
        const t = (k, d) => this.t(k, d);
        const PROTO = { http: 'HTTP', tcp: 'Modbus TCP', 'rtu-tcp': 'Modbus RTU/TCP', rtu: 'Modbus RTU', mqtt: 'MQTT' };
        host.innerHTML = `
            <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:10px;" role="group" aria-label="${t('registers.sourceLabel', 'Read from')}">
              <span style="color:var(--text-secondary);font-size:12.5px;">
                <i aria-hidden="true" class="bi bi-diagram-2"></i> ${t('registers.sourceLabel', 'Read from')}</span>
              ${srcs.map(x => `
                <button class="btn btn-sm ${x.id === this._regSource ? 'btn-primary' : 'btn-ghost'}" aria-pressed="${x.id === this._regSource}"
                        ${this._act('setRegSource', [x.id])}>
                  ${this._esc(x.id)} <span>· ${PROTO[x.protocol] || this._esc(x.protocol)}${x.interval_s != null ? ` · ${t('registers.every', 'every')} ${x.interval_s} s` : ''}${x.selected != null ? ` · ${x.selected}${x.catalog != null ? '/' + x.catalog : ''} ${t('registers.ticked', 'ticked')}` : ''}</span>
                </button>`).join('')}
              <span class="field-hint" style="margin:0;">${t('registers.sourceHint',
                'Each source has its own map and its own intervals. Ticking a field here changes only what THIS source reads.')}</span>
            </div>`;
    },

    async setRegSource(sourceId) {
        if (this._regSource === sourceId) return;
        if (!await this._regToolsLeave()) return;      // another source's map: the staged edits asked about
        this._regSource = sourceId;
        await this.loadAllRegisters?.();
        await this.loadSelectedRegisters?.();
        // Loading data is not showing it: the two lists render on their own
        // schedule, so without this the operator switches source and keeps
        // looking at the previous source's map — the most misleading thing this
        // screen could do, since ticking a box then edits the wrong one.
        this.registerSearchPage = 1;
        try { this.renderRegistersTable?.(); } catch (e) { console.error(e); }
        try { this.renderSelectedRegistersList?.(); } catch (e) { console.error(e); }
    },

    // The currently-scoped device id for POST bodies (on-demand queries), or
    // null for the primary — so 'Query now' reads the RIGHT device's bus.
    _regDeviceIdOrNull() {
        // nothing chosen yet = the device the page opens on: the first one
        // where there is no primary, which must be named (H4)
        const id = this._regDevice || this._defaultDeviceId();
        return (id && id !== this._primaryDeviceId()) ? id : null;
    },

    async setRegDevice(id) {
        this._regDevice = id;
        // a source id belongs to ONE device; carrying it across would ask for a
        // map that device has never heard of
        this._regSource = '';
        await this.loadAllRegisters();
        await this.loadSelectedRegisters();
        if (this.currentPage === 'registers') this.renderRegistersTable();
        if (this.currentPage === 'config') {
            this.updateConfigTabs();
            this.renderSelectedRegistersList();
            this.renderPollGroups();
        }
    },

    _maybeResetRegDevice() {
        if (this._regDevice && this._regDevice !== this._defaultDeviceId()) {
            this._regDevice = this._defaultDeviceId();
            this.loadAllRegisters();
            this.loadSelectedRegisters();
        }
    },

    // empty-state shortcut: "primary" = the primary device, "view" = the one on screen
    _jumpToRegisters(which) {
        this.jumpToDeviceRegisters(which === 'view' ? this._viewDeviceId() : this._primaryDeviceId());
    },

    // the device's Measurements editor, from anywhere (the dashboard's and
    // Monitor's shortcuts): the device page's full-screen editor — one
    // editor, never a stand-alone overlay (L3-UX-6); a role that does not
    // edit gets the Measurements tab (the view)
    async jumpToDeviceRegisters(id) {
        if (!id || !await this.openDeviceDetail(id)) return;
        if (window.DeviceViewModel.allows(this._effRole(), 'admin')) this.ddvEdit('measurements');
        else this._switchDeviceTab('measurements');
    },

    _wireDeviceRegTabs() {
        document.querySelectorAll('#deviceRegTabs .config-main-tab').forEach(t => {
            if (t._wired) return;
            t._wired = true;
            t.addEventListener('click', () => this.switchDeviceRegTab(t.dataset.regtab));
        });
    },

    switchDeviceRegTab(name) {
        document.querySelectorAll('#deviceRegTabs .config-main-tab').forEach(t =>
            t.classList.toggle('active', t.dataset.regtab === name));
        this._tabAria('#deviceRegTabs');
        document.querySelectorAll('#deviceRegistersView .reg-pane').forEach(p =>
            p.style.display = p.dataset.regpane === name ? '' : 'none');
        // Save applies to the Selected set only — hide it on the Available tab.
        const save = document.getElementById('saveRegistersBtn');
        if (save) save.style.display = name === 'selected' ? '' : 'none';
    },

    // Download this device's full register map. If the device has a template we
    // export it in the re-uploadable template format (round-trips with Upload
    // map); otherwise we export the live catalog as Janitza-model JSON.
    downloadRegisterMap(deviceId) {
        const id = deviceId || this._regDevice || this._defaultDeviceId();
        const dev = (this._devices || []).find(d => d.id === id);
        if (dev?.template) {
            const a = document.createElement('a');
            a.href = `/api/device-templates/${encodeURIComponent(dev.template)}/export`;
            a.download = `${dev.template}.json`;
            document.body.appendChild(a); a.click(); a.remove();
            return;
        }
        const map = { device: id, template: '', registers: this.flattenRegisters() };
        const blob = new Blob([JSON.stringify(map, null, 2)], { type: 'application/json' });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url; a.download = `${id}_register_map.json`;
        document.body.appendChild(a); a.click(); a.remove();
        URL.revokeObjectURL(url);
    },

    // Upload a register map (device-template JSON) and assign it to the current
    // device. The primary keeps its built-in Janitza catalog, so it's blocked
    // there to protect the byte-identical migration.
    async uploadDeviceMap() {
        if (!await this._regToolsLeave()) return;
        const id = this._regDevice || this._defaultDeviceId();
        if (id === this._primaryDeviceId()) {
            this.showToast('info', this.t('registers.upload.primaryTitle', 'Uses built-in map'),
                           this.t('registers.upload.primaryMsg',
                                  'The primary device keeps its built-in measurement map. Upload applies to other devices.'));
            return;
        }
        const input = document.getElementById('devTplUploadInput');
        input.onchange = async () => {
            const file = input.files[0];
            input.value = '';
            if (!file) return;
            const text = await file.text();
            // a YAML map has its own import, with a preview
            if (/\.ya?ml$/i.test(file.name)) { await this.openCsvImport(false, 'yaml'); document.getElementById('csvText').value = text; return; }
            let data;
            try { data = JSON.parse(text); }
            catch (e) {
                this.showToast('error', this.t('devtpl.uploadFail', 'Upload failed'),
                               this.t('devtpl.badJson', 'Not valid JSON: ') + e.message);
                return;
            }
            await this._uploadMapAndAssign(data, id, false);
        };
        input.click();
    },

    async _uploadMapAndAssign(data, deviceId, overwrite) {
        try {
            const r = await fetch('/api/device-templates/upload', {
                method: 'POST', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ template: data, overwrite }),
            });
            const res = await r.json();
            // (the 409 says builtin inside detail: a built-in id is never overwritten)
            if (r.status === 409 && !res.detail?.builtin && !res.detail?.config_blocked) {
                if (await this._tplOverwriteAsk(data?.device_template?.id || data?.id))
                    return this._uploadMapAndAssign(data, deviceId, true);
                return;
            }
            if (!r.ok) {
                const errs = res.detail?.errors || ['upload failed'];
                this.showToast('error', this.t('devtpl.uploadFail', 'Upload failed'), errs.slice(0, 4).join('\n'));
                return;
            }
            const tplId = res.template.id;
            // assign the imported template to the device: its Model section
            // alone (the Edit modal's), never the rest of the device from a
            // cached row — that undid a connection saved meanwhile (L3-F11).
            // The tag: the page's when it holds this device, else read now.
            let ifMatch = null;
            if (window.DeviceStore.id !== String(deviceId)) {
                const g = await fetch(`/api/devices/${encodeURIComponent(deviceId)}`);
                ifMatch = g.ok ? g.headers.get('ETag') : null;
            }
            const put = await window.DeviceStore.devWrite(deviceId, 'PATCH', `/api/devices/${encodeURIComponent(deviceId)}`,
                                                          { sections: { model: { template: tplId } } }, { ifMatch });
            if (!put.ok) {
                const errs = (await put.json()).detail?.errors || ['assign failed'];
                this.showToast('error', this.t('registers.upload.assignFail', 'Template imported but assign failed'),
                               errs.join(' · '));
                return;
            }
            this.showToast('success', this.t('registers.upload.done', 'Measurement map applied'),
                           `${tplId} · ${res.template.registers} reg`);
            await this._fetchDevices(true);
            await this.setRegDevice(deviceId);      // reload catalog + selected for this device
            this.renderRegistersTable();
            return true;
        } catch (e) {
            this.showToast('error', this.t('devtpl.uploadFail', 'Upload failed'), e.message);
        }
    },

    // ── Modbus write (FC5/FC6/FC16) — gated, non-primary only ─────────────
    openWriteModal(deviceId) {
        // F3a: no hardcoded read-only — the per-device write LOCK decides
        // (the primary ships locked by default; the envelope lookup in
        // submitWrite surfaces the lock with a clear message).
        const id = deviceId || this._regDevice || this._defaultDeviceId();
        this._writeDeviceId = id;
        this._turn('writeModal');
        this._writing = false;                      // a write still on its way is the other dialog's
        // the dialog writes to hardware: it says which device, from the start
        const dev = (this._devices || []).find(d => d.id === id) || {};
        const named = document.getElementById('writeModalDevice');
        if (named) named.textContent = this.t('write.toDevice', 'To {name} ({id})', { name: dev.name || id, id });
        ['writeAddr', 'writeValue', 'writeLease'].forEach(k => { const e = document.getElementById(k); if (e) e.value = ''; });
        document.getElementById('writeScale').value = '1';
        document.getElementById('writeResult').innerHTML = '';
        document.getElementById('writeRegType').value = 'holding';
        this._syncWriteForm();
        this._pendingWrite = null;
        // what was reviewed is what is written: a change in the form takes the review away
        const form = document.getElementById('writeModal');
        if (!form._reviewWired) {
            form._reviewWired = true;
            const stale = e => { if (!e.target.closest('#writeResult')) this._writeForm = (this._writeForm || 0) + 1; if (this._pendingWrite && !this._writing && !e.target.closest('#writeResult')) this._cancelWrite(); };
            form.addEventListener('input', stale);
            form.addEventListener('change', stale);
        }
        this.openModal('writeModal');
    },

    _syncWriteForm() {
        const coil = document.getElementById('writeRegType').value === 'coil';
        document.getElementById('writeHoldingFields').style.display = coil ? 'none' : '';
        document.getElementById('writeCoilHint').style.display = coil ? '' : 'none';
    },

    async submitWrite(btn) {
        const id = this._writeDeviceId;
        const rtype = document.getElementById('writeRegType').value;
        const address = parseInt(document.getElementById('writeAddr').value, 10);
        if (!Number.isInteger(address)) {
            this.showToast('error', this.t('toast.missingAddress', 'Missing Address'),
                           this.t('toast.enterAddress', 'Please enter an address'));
            return;
        }
        const raw = document.getElementById('writeValue').value.trim();
        const body = { register_type: rtype, address };
        if (rtype === 'coil') {
            const on = ['1', 'true', 'on'].includes(raw.toLowerCase());
            if (!on && !['0', 'false', 'off'].includes(raw.toLowerCase())) {     // a typo is not OFF
                this.showToast('error', this.t('write.badValue', 'Invalid value'),
                               this.t('write.coilValue', 'A coil takes 1, true or on, or 0, false or off.'));
                return;
            }
            body.value = on ? 1 : 0;
        } else {
            body.data_type = document.getElementById('writeDataType').value;
            body.scale = parseFloat(document.getElementById('writeScale').value) || 1;
            const num = Number(raw);
            body.value = (raw !== '' && Number.isFinite(num)) ? num : raw;
        }
        const leaseS = parseInt(document.getElementById('writeLease').value, 10);
        if (Number.isInteger(leaseS) && leaseS > 0) body.lease_ms = leaseS * 1000;

        // Envelope lookup (F3a): declared register → its guards enforce and the
        // server owns the encoding; undeclared → raw path with an explicit
        // unguarded acknowledgement in the confirm card.
        let info = null;
        const form = this._writeForm = (this._writeForm || 0) + 1, mine = this._here('writeModal');
        try {
            const r = await fetch(`/api/devices/${encodeURIComponent(id)}/write-info/${rtype}/${address}`);
            if (r.ok) info = await r.json();
        } catch (e) { /* said below */ }
        if (form !== this._writeForm || !mine()) return;       // changed, or opened for another device, while its limits were read: nothing to confirm yet
        const box = document.getElementById('writeResult');
        if (typeof info?.declared !== 'boolean') {
            // not knowing is not "not declared": nothing to confirm on a guess
            this._pendingWrite = null;
            box.innerHTML = `<div class="settings-card" style="padding:8px 12px;color:var(--danger-text,#c0392b);">
                ${this.t('write.noInfo', 'The limits of this register could not be read from the gateway, so there is nothing to confirm. Try again.')}</div>`;
            return;
        }
        if (info?.write_locked) {
            box.innerHTML = `<div class="settings-card" style="padding:8px 12px;color:var(--danger-text,#c0392b);">
                <i aria-hidden="true" class="bi bi-lock"></i> ${this._roleHint('write.locked', 'This device is write-locked. Unlock it first from its ⋯ → Unlock writes.', 'write.lockedOther', 'This device is write-locked. An admin unlocks it.')}</div>`;
            return;
        }
        let guardTxt = '';
        if (info?.declared) {
            const g = [];
            if (info.write_min != null || info.write_max != null)
                g.push(`${info.write_min ?? '−∞'} … ${info.write_max ?? '+∞'}`);
            if (info.write_allowed) g.push(`${this.t('write.allowed', 'allowed')}: ${info.write_allowed.join(', ')}`);
            // client-side pre-check so the user gets the verdict before confirming
            const v = this._liveNum(body.value) ?? Number(body.value);       // '05:55' is judged as 555
            if (info.write_min != null && v < info.write_min || info.write_max != null && v > info.write_max
                || (info.write_allowed && !info.write_allowed.includes(v))) {
                box.innerHTML = `<div class="settings-card" style="padding:8px 12px;color:var(--danger-text,#c0392b);">
                    ${this.t('write.guardFail', 'Value is outside this register’s declared envelope')} (${this._esc(g.join(' · '))}).</div>`;
                return;
            }
            guardTxt = `<div style="font-size:12px;margin-top:4px;color:var(--success-text,#1a8f4c);">
                <i aria-hidden="true" class="bi bi-shield-check"></i> ${this.t('write.guarded', 'Declared register')} · ${this._esc(info.data_type || '')}${g.length ? ' · ' + this._esc(g.join(' · ')) : ' · ' + this.t('write.noGuards', 'no guards declared')}</div>`;
        } else if (!window.DeviceViewModel.allows(this._effRole(), 'admin')) {
            // not declared writable: only a raw write is left, and the server
            // gives that to the admin account alone — said before Confirm
            box.innerHTML = `<div class="settings-card" style="padding:8px 12px;color:var(--danger-text,#c0392b);">
                <i aria-hidden="true" class="bi bi-shield-lock"></i> ${this.t('write.rawAdmin', 'This register is not declared writable: a raw write needs the admin account.')}</div>`;
            return;
        } else {
            body.unguarded = true;
            guardTxt = `<div style="font-size:12px;margin-top:6px;color:var(--warning-text,#c77700);">
                <i aria-hidden="true" class="bi bi-exclamation-octagon"></i> <b>${this.t('write.unguardedTitle', 'UNGUARDED write')}</b> — ${this.t('write.unguardedMsg', 'this register is not declared in the template; the value is sent verbatim with the type/scale above. Nothing is checked or clamped.')}<br>
                <label style="display:flex;align-items:center;gap:6px;margin-top:6px;"><input type="checkbox" id="writeUnguardedAck"> ${this.t('write.unguardedAck', 'I understand — write it anyway')}</label></div>`;
        }
        // Review-and-confirm: a write hits real hardware, so never fire on the
        // first click — show exactly what will be written and require a second,
        // deliberate confirmation.
        this._pendingWrite = { id, body, needsAck: !info?.declared };
        const fc = rtype === 'coil' ? 'FC5' : 'FC6/16';
        const leaseTxt = body.lease_ms ? ` · ${this.t('write.lease', 'Auto-revert (s)')}: ${body.lease_ms / 1000}s` : '';
        box.innerHTML = `
            <div class="settings-card" style="border-left:3px solid #e08e0b;padding:10px 12px;">
              <div style="font-weight:600;margin-bottom:6px;color:var(--warning-text,#c77700);"><i aria-hidden="true" class="bi bi-exclamation-triangle"></i> ${this.t('write.confirmTitle', 'Confirm write to hardware')}</div>
              <div style="font-size:13px;font-variant-numeric:tabular-nums;">
                ${this.t('lbl.name', 'Name')}: <b>${this._esc(id)}</b> · ${this.t('lbl.address', 'Address')}: <b>${address}</b> (${fc}) · ${this.t('lbl.value', 'Value')}: <b>${this._esc(String(body.value))}</b>${leaseTxt}
              </div>
              ${guardTxt}
              <div style="margin-top:8px;display:flex;gap:8px;">
                <button class="btn btn-ghost btn-sm" data-action="_cancelWrite">${this.t('common.cancel', 'Cancel')}</button>
                <button data-live class="btn btn-primary btn-sm" data-action="confirmWrite" data-with-el><i aria-hidden="true" class="bi bi-check-lg"></i> ${this.t('write.confirm', 'Confirm write')}</button>
              </div>
            </div>`;
    },

    _cancelWrite() {
        this._pendingWrite = null;
        document.getElementById('writeResult').innerHTML = '';
    },

    async confirmWrite(btn) {
        if (!this._pendingWrite) return;
        if (this._pendingWrite.needsAck && !document.getElementById('writeUnguardedAck')?.checked) {
            this.showToast('error', this.t('write.unguardedTitle', 'UNGUARDED write'),
                           this.t('write.ackFirst', 'Tick the acknowledgement first.'));
            return;
        }
        const { id, body } = this._pendingWrite;
        const address = body.address;
        const box = document.getElementById('writeResult');
        const orig = btn ? btn.innerHTML : '';
        if (btn) { btn.disabled = true; btn.innerHTML = '<span class="btn-spinner"></span>'; }
        this._writing = true;
        const mine = this._here('writeModal');      // the result of this write is not said in the dialog of another
        const failed = text => this.showToast('error', this.t('write.failed', 'The write was not confirmed'), `${id} @ ${address}: ${text}`);
        try {
            const r = await window.DeviceStore.devWrite(id, 'POST', `/api/devices/${encodeURIComponent(id)}/write`, body);
            const res = await r.json();
            if (!r.ok) {
                const errs = res.detail?.errors || [res.detail || 'write failed'];
                if (!mine()) { failed(errs.join(' · ')); return; }
                box.innerHTML = `<div class="settings-card" style="padding:8px 12px;color:var(--danger-text,#c0392b);">${errs.map(e => this._esc(String(e))).join('<br>')}</div>`;
                return;
            }
            const vflag = res.verified === true ? ' ✓' : (res.verified === false ? ` ⚠ ${this.t('write.mismatch', 'mismatch')}` : '');
            const lease = res.lease_ms ? ` · <i aria-hidden="true" class="bi bi-hourglass-split"></i> ${this.t('write.leases', 'auto-revert')} ${res.lease_ms / 1000}s → ${this._esc(String(res.reverts_to))}` : '';
            if (mine()) box.innerHTML = `<div class="settings-card" style="padding:8px 12px;color:var(--success-text,#1a8f4c);">
                <i aria-hidden="true" class="bi bi-check-circle"></i> ${this.t('write.done', 'Written')} · ${this.t('write.readBack', 'read-back')}: <b>${this._esc(String(res.read_back))}</b>${vflag}${lease}</div>`;
            this.showToast('success', this.t('write.done', 'Written'), `${id} @ ${address} = ${String(res.written)}`);
            if (mine()) this._pendingWrite = null;
        } catch (e) {
            if (!mine()) { failed(e.message); return; }
            box.innerHTML = `<div class="settings-card" style="padding:8px 12px;color:var(--danger-text,#c0392b);">${this._esc(e.message)}</div>`;
        } finally { if (mine()) this._writing = false; if (btn) { btn.disabled = false; btn.innerHTML = orig; } }
    }
});

// ── json_path picker: flatten a live payload into clickable leaf paths ──
Object.assign(JanitzaMonitor.prototype, {

    // Flatten parsed JSON into [{path, value}] leaves using the same syntax
    // resolve_json_path() reads back: dots for keys, [i] for array indices.
    // Keys containing '.' or '[' are inexpressible in that syntax — skipped.
    _flattenJson(obj) {
        const out = [];
        const walk = (v, path) => {
            if (out.length >= 500) return;
            if (v === null || typeof v !== 'object') { out.push({ path, value: v }); return; }
            if (Array.isArray(v)) { v.forEach((x, i) => walk(x, `${path}[${i}]`)); return; }
            for (const [k, x] of Object.entries(v)) {
                if (k.includes('.') || k.includes('[')) continue;
                walk(x, path ? `${path}.${k}` : k);
            }
        };
        walk(obj, '');
        return out;
    },

    async pickJsonPath() {
        const panel = document.getElementById('jsonPathPicker');
        const list = document.getElementById('jsonPathPickerList');
        const hint = document.getElementById('jsonPathPickerHint');
        panel.style.display = '';
        hint.textContent = '';
        list.innerHTML = `<div class="field-hint" style="padding:8px;">${this._esc(
            this.t('registers.custom.pickFetching', 'Fetching a live payload…'))}</div>`;
        const device = this._regDevice || this._defaultDeviceId();
        const mqtt = this._regDeviceIsMqtt();
        const topic = mqtt ? (document.getElementById('addTopicInput')?.value || '').trim() : '';
        try {
            const r = await window.DeviceStore.devWrite(device, 'POST', `/api/devices/${encodeURIComponent(device)}/payload-sample`,
                                                        topic ? { topic } : {});
            const data = await r.json();
            if (!r.ok) throw new Error((data.detail?.errors || [data.detail || r.statusText]).join('; '));
            if (!data.ok) throw new Error(data.error || 'sample failed');
            let doc;
            try {
                doc = JSON.parse(data.payload);
            } catch (_) {
                // not JSON — the whole payload IS the value (json_path stays empty)
                list.innerHTML = `<div class="field-hint" style="padding:8px;">${this._esc(
                    this.t('registers.custom.pickNotJson',
                           'Payload is not JSON — the value is the whole message, leave the path empty.'))}
                    <div class="mqtt-browse-payload" style="max-width:none;margin-top:4px;">${this._esc(String(data.payload).slice(0, 200))}</div></div>`;
                return;
            }
            this._jsonPathLeaves = this._flattenJson(doc);
            this._renderJsonPathPicker();
            hint.textContent = this.t('registers.custom.pickHint', 'Click a field to use its path.')
                + (data.topic ? ` (${data.topic})` : '');
        } catch (e) {
            list.innerHTML = `<div class="err" style="padding:8px;">${this._esc(String(e.message || e))}</div>`;
        }
    },

    _renderJsonPathPicker() {
        const list = document.getElementById('jsonPathPickerList');
        if (!list) return;
        const q = (document.getElementById('jsonPathPickerFilter')?.value || '').toLowerCase();
        const all = this._jsonPathLeaves || [];
        const rows = q ? all.filter(l => l.path.toLowerCase().includes(q)) : all;
        if (!rows.length) {
            list.innerHTML = `<div class="field-hint" style="padding:8px;">${this._esc(
                all.length ? this.t('registers.custom.pickNoMatch', 'No field matches the filter.')
                           : this.t('registers.custom.pickEmpty', 'No usable fields in the payload.'))}</div>`;
            return;
        }
        list.innerHTML = rows.slice(0, 400).map(l => {
            const val = JSON.stringify(l.value);
            const numeric = typeof l.value === 'number' || typeof l.value === 'boolean';
            return `<div class="mqtt-browse-row" role="option" tabindex="0"
                 ${this._act('_pickJsonPathLeaf', [l.path])} data-key-enter>
                <span class="mqtt-browse-topic">${this._esc(l.path)}</span>
                <span class="mqtt-browse-payload" style="${numeric ? 'color:var(--text-primary);' : ''}">${this._esc(String(val).slice(0, 60))}</span>
            </div>`;
        }).join('');
    },

    _pickJsonPathLeaf(path) {
        const inp = document.getElementById('addJsonPathInput');
        if (inp) inp.value = path;
        const panel = document.getElementById('jsonPathPicker');
        if (panel) panel.style.display = 'none';
        inp?.focus();
    },
});
