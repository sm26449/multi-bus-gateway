/* Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
 * Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>
 * SPDX-License-Identifier: AGPL-3.0-or-later
 */
/**
 * Multi-Bus Gateway - Frontend Application
 */

// Utility: Debounce function
function debounce(func, wait) {
    let timeout;
    return function executedFunction(...args) {
        const later = () => {
            clearTimeout(timeout);
            func(...args);
        };
        clearTimeout(timeout);
        timeout = setTimeout(later, wait);
    };
}

class JanitzaMonitor {
    constructor() {
        this.ws = null;
        this.currentValues = {};
        this.valueHistory = {};  // for the chart widget: the last N values
        this.allRegisters = {};
        this.selectedRegisters = [];
        this.currentPage = 'dashboard';
        // First-run prompt state: show a "connect your meter" modal only on a
        // genuinely unconfigured system (Modbus never connected), never on a
        // configured one having a temporary outage.
        this._everConnected = false;
        this._firstRunGraceOver = false;
        this._firstRunShown = false;
        this.registerSearchPage = 1;
        this.registersPerPage = 50;
        this.maxHistoryPoints = 60;  // 60 points for a chart

        // Config page state
        this.configTab = 'all';
        this.configSearch = '';
        this.config = {};  // Server config (MQTT, InfluxDB status etc.)

        // Monitor page state
        this.monitorData = {};  // { address: { name, unit, color, data: [{time, value}], min, max } }
        this.monitorColors = ['#12a3b2', '#30d158', '#ff453a', '#ffd60a', '#bf5af2', '#ff9f0a'];
        this.monitorColorIndex = 0;
        this.monitorPaused = false;
        this.monitorMaxPoints = 120;  // at least; two minutes of a faster reading (app-monitor.js)
        this.monitorCanvas = null;
        this.monitorCtx = null;
        this.monitorSearch = '';

        // Monitor zoom/pan state
        this.monitorZoom = 1;
        this.monitorPanX = 0;  // Pan offset in pixels
        this.monitorIsDragging = false;
        this.monitorDragStart = { x: 0, y: 0 };
        this.monitorLastPanX = 0;

        // Monitor tooltip state
        this.monitorGraphParams = null;  // Store graph params for tooltip calculations

        // Performance optimizations
        this._flattenedRegistersCache = null;
        this._flattenedRegistersCacheKey = null;
        this._monitorRAFPending = false;

        // Debounced functions
        this._debouncedRenderRegisters = debounce(() => this.renderRegistersTable(), 200);
        this._debouncedRenderSelectedList = debounce(() => this.renderSelectedRegistersList(), 200);
        this._debouncedRenderMonitorCategories = debounce(() => this.renderMonitorCategories(), 150);

        // localStorage can THROW, not just return null (private windows,
        // blocked site data) — a throw here killed the whole app at boot
        const ls = k => { try { return localStorage.getItem(k); } catch (e) { return null; } };
        // Theme state
        this.theme = ls('mbg-theme') || 'auto';
        this.wasDisconnected = false;

        // Dashboard view state (cards or table)
        // Dashboard device (Phase B): null = primary; persisted per browser
        this.dashDevice = ls('mbg-dash-device') || null;
        this.dashValues = {};
        this.dashRegisters = [];

        // Threshold templates for auto-fill based on measurement type
        this.thresholdTemplates = {
            voltage_ln: {
                dangerLow: 200, warningLow: 210, warningHigh: 245, dangerHigh: 253,
                type: 'value', unit: 'V'
            },
            voltage_ll: {
                dangerLow: 346, warningLow: 363, warningHigh: 424, dangerHigh: 438,
                type: 'value', unit: 'V'
            },
            frequency: {
                dangerLow: 49.0, warningLow: 49.5, warningHigh: 50.5, dangerHigh: 51.0,
                type: 'value', unit: 'Hz'
            },
            power_factor: {
                dangerLow: 0.75, warningLow: 0.85, warningHigh: null, dangerHigh: null,
                type: 'value', unit: ''
            },
            thd: {
                dangerLow: null, warningLow: null, warningHigh: 5, dangerHigh: 8,
                type: 'value', unit: '%'
            }
            // no current/power template: a limit for those is a share of a
            // rating (the breaker, the inverter) this app cannot know — the
            // old 90/100 "percent" defaults were applied as raw amps/VA and
            // painted any load above 100 VA danger-red
        };

        this.init();
    }
}

// core helpers, i18n, theme, nav, websocket, boot init
Object.assign(JanitzaMonitor.prototype, {

    // ============ UI Helpers ============

    setButtonLoading(btn, loading, originalText = null) {
        if (loading) {
            btn.disabled = true;
            // keep the full markup — restoring via textContent stripped the
            // button's <i> icon permanently; and say "Saving…" in the UI's language
            btn.dataset.originalHtml = btn.innerHTML;
            btn.innerHTML = '<span class="btn-spinner"></span> '
                + this._esc(this.t('common.saving', 'Saving...'));
        } else {
            btn.disabled = false;
            if (originalText != null) btn.textContent = originalText;
            else if (btn.dataset.originalHtml != null) btn.innerHTML = btn.dataset.originalHtml;
            else btn.textContent = this.t('common.save', 'Save');
        }
    },

    // ============ Theme System ============

    initTheme() {
        // Apply saved theme immediately
        this.applyTheme(this.theme);

        // Listen for system preference changes
        window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', (e) => {
            if (this.theme === 'auto') {
                this.applyTheme('auto');
            }
        });

        // Setup toggle buttons
        this.setupThemeToggle();
        // a chart keeps the width it was drawn at: a turned phone or a resized window squashes its text
        window.addEventListener('resize', () => { clearTimeout(this._chartsLater);
            this._chartsLater = setTimeout(() => document.querySelectorAll('canvas').forEach(c => { if (c._redraw && c.clientWidth) c._redraw(); }), 150); });
    },

    applyTheme(theme) {
        this.theme = theme;
        this._stSave('mbg-theme', theme);

        let effectiveTheme = theme;
        if (theme === 'auto') {
            effectiveTheme = window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
        }

        document.documentElement.setAttribute('data-theme', effectiveTheme);
        // the phone's own bar: the theme chosen here, not only the system's
        document.querySelectorAll('meta[name="theme-color"]').forEach(m => { m.content = effectiveTheme === 'dark' ? '#111a20' : '#f4f7f9'; });
        this.updateThemeIcons();
        this._applyDefaultColors();     // phase vars are theme-aware (IEC negru)
        // a canvas keeps the colours it was drawn with: draw those on screen again
        document.querySelectorAll('canvas').forEach(c => { if (c._redraw && c.clientWidth) c._redraw(); });
    },

    updateThemeIcons() {
        const toggle = document.getElementById('themeToggle');
        if (toggle) {
            const icon = toggle.querySelector('i');
            if (icon) {
                // Update icon based on current effective theme
                const effectiveTheme = this.theme === 'auto'
                    ? (window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light')
                    : this.theme;
                icon.className = effectiveTheme === 'dark' ? 'bi bi-moon-fill' : 'bi bi-sun-fill';
            }
            // in the phone's menu it has words: which one is chosen, and it is called that
            const word = document.getElementById('themeWord'), inMenu = !!this._navPlaces;
            const say = this.t('theme.is', 'Theme: {name}', { name: { dark: this.t('theme.dark', 'dark'), light: this.t('theme.light', 'light') }[this.theme] || this.t('theme.auto', 'as the device') });
            if (word) word.textContent = say;
            toggle.setAttribute('aria-label', inMenu ? say : this.t('tip.theme', 'Toggle theme'));
        }
    },

    setupThemeToggle() {
        const toggle = document.getElementById('themeToggle');
        if (!toggle) return;

        const cycleTheme = () => {
            const cycle = { dark: 'light', light: 'auto', auto: 'dark' };
            this.applyTheme(cycle[this.theme]);
        };
        // Keyboard-operable control (2.1.1): the toggle is a div in markup,
        // so give it the button contract — focusable + Enter/Space.
        toggle.setAttribute('role', 'button');
        toggle.setAttribute('tabindex', '0');
        toggle.addEventListener('click', cycleTheme);
        toggle.addEventListener('keydown', (e) => {
            if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); cycleTheme(); }
        });
    },

    // ============ Connection Banner ============

    showConnectionBanner(type, text) {
        // The dedicated banner element was retired — surface connection state
        // via toasts (the statusbar dot tracks it too).
        this.showToast(type === 'connected' ? 'success' : 'error', text);
    },

    // ============ Error text hygiene ============

    // a refusal that carries its reason as a code (core/why.py): the sentence, in the page's language
    _whySaid(det) {
        const w = det && typeof det === 'object' && det.why;
        return w && w.code ? this.t('why.' + w.code, det.error || det.detail || (det.errors || []).join(' ') || w.code, this._whyVals(w)) : '';
    },

    // sentences the server sends with their codes beside them (the same order), in the page's language
    _codedSaid(texts, codes) {
        return (texts || []).map((s, i) => { const c = (codes || [])[i]; return c && c.code ? this.t('why.' + c.code, s, this._whyVals(c)) : s; });
    },
    // the values of a code: one that is a sentence itself ({code, text, …}), or a list of them, in words
    _whyVals(c) {
        const say = v => (Array.isArray(v) ? v.map(say).join('; ') : v && v.code ? this.t('why.' + v.code, v.text, this._whyVals(v)) : v);
        return Object.fromEntries(Object.entries(c).map(([k, v]) => [k, say(v)]));
    },

    _errMsg(x) {
        // Human-readable error text for toasts/panels: network failures get a
        // friendly line instead of "TypeError: Failed to fetch", FastAPI
        // validation payloads render their messages, objects never show as
        // [object Object], and a bare HTTP status reads as "HTTP 500".
        if (x instanceof TypeError) return this.t('err.network', 'Cannot reach the gateway.');
        if (x instanceof Error) return x.message || String(x);
        const d = (x && typeof x === 'object' && 'detail' in x) ? x.detail : x;
        const why = this._whySaid(d);
        if (why) return why;
        if (d === null || d === undefined || d === '') return this.t('err.generic', 'Request failed.');
        if (Array.isArray(d)) return d.map(i => (i && (i.msg || i.error)) || JSON.stringify(i)).join('; ');
        if (typeof d === 'object') return d.error || d.msg || JSON.stringify(d);
        if (typeof d === 'number') return `HTTP ${d}`;
        return String(d);
    },

    // Guided prerequisites (ADR-0046): an action's endpoint answered 409 with
    // {prerequisites:[{id,title,where,met:false,fix?}]}. Ask, per unmet one, to
    // enable it now or later; "now" calls its fix endpoint. Returns true when
    // every prerequisite is satisfied (the caller then retries the action),
    // false when the operator chose "later" or a fix failed. Reusable across
    // features — the same dialog everywhere.
    async _resolvePrerequisites(prereqs) {
        const t = (k, d, p) => this.t(k, d, p);
        for (const p of (prereqs || [])) {
            if (p.met) continue;
            const name = t('prereq.' + p.id + '.title', p.title || p.id);
            const where = t('prereq.' + p.id + '.where', p.where || '');
            if (this._isAdminView && !this._isAdminView()) {      // a setting is the administrator's to change
                this.showToast('warning', t('prereq.offTitle', 'Not done: {name} is off', { name }),
                    t('prereq.askAdmin', 'An administrator can turn it on in {where}.', { where }));
                return false;
            }
            const ok = await this.confirmAction({
                title: t('prereq.needTitle', 'Enable {name}?', { name }),
                message: t('prereq.needMsg', '{name} is needed for this. Enable it now, or set it later in {where}.', { name, where })
                    // the master switch arms more than what was asked for here
                    + (p.id === 'allow_writes' ? '\n' + t('prereq.allow_writes.also', 'It also lets every other armed rule, enabled command and armed virtual BMS write to its device.') : ''),
                confirmLabel: t('prereq.now', 'Enable now'),
                cancelLabel: t('prereq.later', 'Later'),
            });
            if (!ok) {
                if (where) this.showToast('info', t('prereq.laterTitle', 'You can enable it later'), t('prereq.laterWhere', 'Find it in {where}.', { where }));
                return false;
            }
            const req = this._applyPrereqFix(p);           // our OWN known endpoint, never a server URL
            if (!req) { this.showToast('info', t('prereq.manualTitle', 'Set {name} manually', { name }), t('prereq.laterWhere', 'Find it in {where}.', { where })); return false; }
            try {
                const fr = await req;
                if (!fr.ok) { this.showToast('error', t('prereq.failTitle', 'Could not enable {name}', { name }), this._errMsg(await fr.json().catch(() => ({})))); return false; }
            } catch (e) { this.showToast('error', t('prereq.failTitle', 'Could not enable {name}', { name }), this._errMsg(e)); return false; }
        }
        return true;
    },

    // Apply one prerequisite's fix — ONLY through MBG's own known endpoints (never a URL the
    // server made up), so a prerequisite can never make the UI write to an arbitrary or
    // device-naming address. Returns the fetch promise, or null when there is no auto-fix.
    _applyPrereqFix(p) {
        const pr = p.params || {};
        switch (p.id) {
            case 'allow_writes':
                return fetch('/api/config/security', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ allow_writes: true }) });
            case 'allow_write_entities':
                return fetch('/api/config/mqtt', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ allow_write_entities: true }) });
            case 'can_transmit':
                return fetch(`/api/can-interfaces/${encodeURIComponent(pr.channel)}`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ mode: 'transmit', up: true }) });
            case 'can_bitrate': {
                // devices may be READING this bus at its current rate: the gateway refuses to
                // change it under them (409 bus_has_readers) unless told to. Ask, naming them,
                // then repeat with force — an informed choice, never a silent override.
                const post = body => fetch(`/api/can-interfaces/${encodeURIComponent(pr.channel)}`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
                return (async () => {
                    const r = await post({ bitrate: pr.bitrate, up: true });
                    if (r.status !== 409) return r;
                    const d = await r.clone().json().catch(() => ({}));
                    if ((d.detail || {}).code !== 'bus_has_readers') return r;
                    const ok = await this.confirmAction({
                        title: this.t('prereq.busReadersTitle', 'Change the bitrate of {channel}?', { channel: pr.channel }),
                        message: this.t('prereq.busReadersMsg', '{channel} is read by {readers} at {from} bit/s. Changing it to {to} bit/s stops those readings until they are set to the same rate.', { channel: pr.channel, readers: (d.detail.readers || []).join(', '), from: d.detail.bitrate, to: pr.bitrate }),
                        confirmLabel: this.t('prereq.busReadersGo', 'Change the bitrate'),
                        danger: true,
                    });
                    return ok ? post({ bitrate: pr.bitrate, up: true, force: true }) : r;
                })();
            }
            default:
                return null;
        }
    },

    // ============ Modal Helpers ============

    _modalFocusables(el) {
        return [...el.querySelectorAll(
            'a[href],button:not([disabled]),input:not([disabled]),select:not([disabled]),' +
            'textarea:not([disabled]),[tabindex]:not([tabindex="-1"])')]
            .filter(n => n.offsetParent !== null);
    },

    // Whose dialog it is (UI-LATE-1). A dialog that asks the gateway something may be closed, and opened for
    // something else, before the answer comes: that answer must not fill it, nor what it would send.
    //   const mine = this._turn('xModal');  …await…  if (!mine()) return;    the one who opens it
    //   const mine = this._here('xModal');  …await…  if (!mine()) return;    a question asked from inside
    // Every opener takes a turn before its first await, and closing ends the turn.
    _turn(modalId) {
        const modal = document.getElementById(modalId);
        if (modal) modal._turnNo = (modal._turnNo || 0) + 1;
        return this._here(modalId);
    },
    _here(modalId) {
        const modal = document.getElementById(modalId), turn = modal?._turnNo;
        return () => modal?._turnNo === turn;
    },

    // opts.focus: the element that takes focus (default: the first focusable).
    openModal(modalId, opts = {}) {
        const modal = document.getElementById(modalId);
        if (!modal) return;
        // per modal, not one shared slot: a confirm opened over an editor
        // overwrote the editor's opener, and closing the editor stranded focus
        modal._returnFocus = document.activeElement;
        modal.classList.add('active');
        this._modalTrackTyped(modal);            // what is typed from now on is unsaved (L3-F15)
        // Stacking: every .modal shares z-index 1000, so which of two OPEN
        // modals paints on top used to be DOM order — the enum builder
        // (declared early in index.html) rendered BEHIND the template editor
        // that opened it. The latest-opened modal must always win.
        this._modalZ = Math.max(this._modalZ || 1000, 1000) + 1;
        modal.style.zIndex = this._modalZ;
        document.body.classList.add('modal-open');
        this._dlgSoon?.();                       // Back closes it (app-router.js)
        // Dialog semantics on the content box (the backdrop is just chrome).
        const dialog = modal.querySelector('.modal-content') || modal;
        dialog.setAttribute('role', 'dialog');
        dialog.setAttribute('aria-modal', 'true');
        dialog.tabIndex = -1;
        const head = dialog.querySelector('.modal-header h3, .modal-header h2, h3, h2');
        if (head) {
            if (!head.id) head.id = modalId + '-title';
            dialog.setAttribute('aria-labelledby', head.id);
        }
        // Move focus into the dialog (keyboard + screen-reader users land inside).
        setTimeout(() => {
            if (!modal.classList.contains('active')) return;
            // a field taller than the dialog pulled its title and its cross out of a small window (zoom 150 %)
            const at = this._modalFirstFocus(modal, dialog, head, opts.focus);
            at.focus({ preventScroll: true });
            if (dialog && at !== head && at.getBoundingClientRect().top > dialog.getBoundingClientRect().bottom - 110) at.scrollIntoView({ block: 'center' });
        }, 30);
        // Trap Tab within the dialog; Escape closes. stopPropagation: without
        // it the document-level shortcut handler saw the same Escape and
        // closed ANOTHER modal too — one press dismissed both the enum
        // builder and the template editor under it (audit 2026-10-01).
        const onKey = (e) => {
            if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); this._dismissModal(modalId); return; }
            if (e.key !== 'Tab') return;
            const f = this._modalFocusables(modal);
            if (!f.length) return;
            const first = f[0], last = f[f.length - 1];
            const on = document.activeElement;            // on the title, before the first one: round to the last too
            if (e.shiftKey && (on === first || on === document.body || on.compareDocumentPosition(first) & Node.DOCUMENT_POSITION_FOLLOWING)) { e.preventDefault(); last.focus(); }
            else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
        };
        modal._trapHandler = onKey;
        modal.addEventListener('keydown', onKey);
    },

    // Where the keyboard starts in a dialog: its first field; by finger its title, or
    // the phone's keyboard covers half of what just opened. Never the cross: Enter or
    // Space right after opening closed the form (MF-18). A button the caller names
    // (Cancel of a red question) keeps it on both.
    _modalFirstFocus(modal, dialog, head, asked) {
        const field = el => this._modalIsField(el);
        const touch = matchMedia('(pointer: coarse)').matches;
        if (asked && !(touch && field(asked))) return asked;
        const first = !touch && this._modalFocusables(dialog).find(field);
        if (first) return first;
        if (!head) return dialog;
        head.tabIndex = -1;
        return head;
    },

    // What is said only by a mouse hint, by finger (MF-21): a tap on words or a sign that carry one shows
    // it; on a button, which has its own work, a long press does. The next touch, a scroll or Esc takes it away.
    _wireTapTips() {
        const does = 'a, button, input, select, textarea, label, summary, [role="button"], [role="menuitem"], [role="option"], [data-action], [draggable="true"]';
        let hold = 0, at = null, held = false;
        const off = () => { clearTimeout(this._tapTipT); document.querySelector('.tap-tip')?.remove(); };
        const show = (el, text) => {
            off();
            const tip = document.createElement('div');
            tip.className = 'tap-tip';
            tip.setAttribute('role', 'status');
            document.body.appendChild(tip);
            tip.textContent = text;
            const r = el.getBoundingClientRect(), b = tip.getBoundingClientRect();
            tip.style.left = `${Math.max(8, Math.min(r.left + r.width / 2 - b.width / 2, innerWidth - b.width - 8))}px`;
            tip.style.top = `${r.top - b.height - 8 >= 8 ? r.top - b.height - 8 : Math.min(r.bottom + 8, innerHeight - b.height - 8)}px`;
            this._tapTipT = setTimeout(off, 10000);
        };
        const clear = () => { clearTimeout(hold); at = null; };
        document.addEventListener('pointerdown', e => {
            clear(); off(); held = false;
            if (e.pointerType !== 'touch') return;
            const el = e.target.closest?.('[data-tip], button[title], a[title]');
            const text = el && (el.dataset.tip || el.title);
            if (!text) return;
            at = { x: e.clientX, y: e.clientY };
            hold = setTimeout(() => { held = true; at = null; show(el, text); }, 500);
        }, true);
        document.addEventListener('pointermove', e => { if (at && Math.hypot(e.clientX - at.x, e.clientY - at.y) > 10) clear(); }, true);
        for (const k of ['pointerup', 'pointercancel']) document.addEventListener(k, clear, true);
        // the phone's own menu over a button says nothing here; a link keeps its own
        document.addEventListener('contextmenu', e => { if ((held || at) && e.target.closest?.('button')) e.preventDefault(); }, true);
        document.addEventListener('click', e => {
            if (held) { held = false; e.preventDefault(); e.stopImmediatePropagation(); return; }      // it was read, not pressed
            if (e.pointerType ? e.pointerType !== 'touch' : !matchMedia('(hover: none)').matches) return;
            const el = e.target.closest?.('[title]'), own = e.target.closest?.(does);
            if (!el || !el.title || (own && el.contains(own)) || (own && own.contains(el))) return;
            // the same words, all of them on the screen: nothing to add
            if (el.textContent.trim() === el.title.trim() && el.scrollWidth <= el.clientWidth + 1) return;
            show(el, el.title);
        }, true);
        document.addEventListener('scroll', off, { capture: true, passive: true });
        window.addEventListener('hashchange', off);
        document.addEventListener('keydown', e => { if (e.key === 'Escape') off(); }, true);
    },

    // fields a form refuses to be saved without: a * after the name, and said to a screen
    // reader (MF-19). The star is the stylesheet's: a change of language keeps it.
    _markRequired(ids, on = true) {
        for (const id of ids) {
            // a list that became a search field: what is on the screen carries it
            const el = document.getElementById(`${id}-pick`) || document.getElementById(id);
            if (!el) continue;
            if (on) el.setAttribute('aria-required', 'true'); else el.removeAttribute('aria-required');
            document.querySelector(`label[for="${CSS.escape(el.id)}"], label[for="${CSS.escape(id)}"]`)?.classList.toggle('is-required', on);
        }
    },

    // no id → the TOP-most open modal (highest z-index), not the first in
    // DOM order — with nested modals the old query closed the OUTER one
    _modalTop(modalId) {
        return modalId ? document.getElementById(modalId)
            : [...document.querySelectorAll('.modal.active')]
                .sort((a, b) => (+b.style.zIndex || 0) - (+a.style.zIndex || 0))[0];
    },

    // ── unsaved edits in a modal (L3-F15) ───────────────────────────────
    // The user edited it: a trusted input or change event inside it since it
    // opened (modal._userEdited, sticky; what the page fills in itself never
    // sets it). Refined per field: each field's value when the user first
    // reached it (focus) — changed back, it is not unsaved; a field the form
    // has since redrawn still counts as edited.
    // Esc, ✕ and Cancel ask before such a modal closes (the page's own dialog, Keep
    // editing focused); Save closes it as it always did. A modal
    // may say for itself (modal._dirty()) or opt out (data-no-dirty-guard);
    // a search box (type=search) or a field marked data-no-dirty never counts.
    // The backdrop never closes a modal, so there is nothing to guard there.
    _modalFieldVal(el) {
        return (el.type === 'checkbox' || el.type === 'radio') ? el.checked : el.value;
    },

    _modalIsField(el) {
        return !!el && /^(INPUT|SELECT|TEXTAREA)$/.test(el.tagName) && !el.readOnly
            && !['hidden', 'file', 'button', 'submit', 'reset', 'search'].includes(el.type)
            && !el.hasAttribute('data-no-dirty');
    },

    _modalTrackTyped(modal) {
        modal._typed = new Map();
        modal._userEdited = modal._pressed = modal._staged = false;
        modal.querySelector('.modal-said')?.remove();
        if (modal._typedWired) return;
        modal._typedWired = true;
        modal.addEventListener('focusin', e => {
            const el = e.target;
            if (modal._typed && this._modalIsField(el) && !modal._typed.has(el)) modal._typed.set(el, this._modalFieldVal(el));
        });
        const edited = e => { if (e.isTrusted && this._modalIsField(e.target)) { modal._userEdited = true; modal._pressed = false; modal.querySelector('.modal-said')?.remove(); } };
        modal.addEventListener('input', edited);
        modal.addEventListener('change', edited);
    },

    _modalDirty(modal) {
        if (!modal || ['appDialog', 'appKeyDialog'].includes(modal.id) || modal.hasAttribute('data-no-dirty-guard')) return false;
        if (typeof modal._dirty === 'function') return !!modal._dirty();
        if (modal._staged) return true;                  // a dialog over it changed what it will save
        if (!modal._userEdited) return false;
        const typed = [...(modal._typed || [])];
        if (!typed.length) return true;
        // a field the form redrew: the edit is still there to lose
        if (typed.some(([el]) => !el.isConnected || !modal.contains(el))) return true;
        return typed.some(([el, v]) => !el.disabled && this._modalFieldVal(el) !== v);
    },

    _confirmDiscard() {
        return this.confirmAction({
            title: this.t('dialog.discardTitle', 'Discard your changes?'),
            message: this.t('dialog.discardMsg', 'What you changed here is not saved. Close it anyway?'),
            confirmLabel: this.t('dialog.discard', 'Discard'),
            cancelLabel: this.t('dialog.keepEditing', 'Keep editing'),
            danger: true,
        });
    },

    // Esc (and ✕, _wireModalDismiss): closes — after asking, when unsaved
    async _dismissModal(modalId) {
        const modal = this._modalTop(modalId);
        if (!modal) return;
        if (this._modalDirty(modal) && !await this._confirmDiscard()) return;
        this.closeModal(modal.id || modalId);
    },

    // ✕ on a modal with unsaved edits asks first; its own action runs after
    // a Discard (every ✕ has one: closeModal or a modal's own close)
    _wireModalDismiss() {
        window.addEventListener('beforeunload', ev => {      // a reload asks too
            if ([...document.querySelectorAll('.modal.active')].some(m => this._modalDirty(m))) { ev.preventDefault(); ev.returnValue = ''; }
        });
        document.addEventListener('click', ev => {
            const own = ev.target.closest && ev.target.closest('.modal-footer button');
            if (own) own.closest('.modal')._pressed = true;
            let x = ev.target.closest && ev.target.closest('.modal .modal-close');
            // Cancel is the ✕ with a word on it: the footer's button that does the same (MF-14)
            const cross = !x && own && !own.matches('.btn-primary') && own.dataset.action
                && own.closest('.modal').querySelector('.modal-close');
            if (cross && cross.dataset.action === own.dataset.action && (cross.dataset.args || '') === (own.dataset.args || '')) x = cross;
            if (!x) return;
            if (x._discardOk) { x._discardOk = false; return; }
            if (!this._modalDirty(x.closest('.modal'))) return;
            ev.preventDefault();
            ev.stopImmediatePropagation();
            this._confirmDiscard().then(ok => { if (ok) { x._discardOk = true; x.click(); } });
        }, true);
    },

    closeModal(modalId) {
        const modal = this._modalTop(modalId);
        if (!modal) return;
        if (modal._keepOpen && modal._keepOpen()) return;
        modal._turnNo = (modal._turnNo || 0) + 1;    // what it asked is not awaited any more
        modal.classList.remove('active');
        modal.style.zIndex = '';                 // back to the stylesheet default
        // nested modals (enum builder over the template editor): only unlock
        // the body scroll when the LAST open modal closes
        if (!document.querySelector('.modal.active')) {
            document.body.classList.remove('modal-open');
        }
        this._dlgSoon?.();
        const dialog = modal.querySelector('.modal-content') || modal;
        dialog.removeAttribute('aria-modal');
        if (modal._trapHandler) {
            modal.removeEventListener('keydown', modal._trapHandler);
            modal._trapHandler = null;
        }
        // Return focus to whatever opened the modal (don't strand the caret).
        const ret = modal._returnFocus;
        modal._returnFocus = null;
        if (ret && typeof ret.focus === 'function') setTimeout(() => ret.focus(), 0);
        // whoever waits on this modal (app-dialogs) hears every way it closes:
        // ✕, Escape, Cancel — not only its own buttons
        const onClose = modal._onClose;
        modal._onClose = null;
        if (onClose) onClose();
    },

    // A time the gateway wrote as a naive ISO string (its own zone, no offset)
    // shown as written — a browser in another zone would otherwise move it by
    // the difference. Epoch numbers and strings with a zone are converted.
    _gatewayTime(v) {
        if (v === null || v === undefined || v === '') return '—';
        if (typeof v === 'number') return new Date(v * (v < 1e12 ? 1000 : 1)).toLocaleTimeString(this._loc());
        const s = String(v);
        const naive = /^\d{4}-\d{2}-\d{2}T(\d{2}:\d{2}:\d{2})(\.\d+)?$/.exec(s);
        if (naive) return naive[1];
        const d = new Date(s);
        return isNaN(d.getTime()) ? s : d.toLocaleTimeString(this._loc());
    },

    // ── First-run "connect your meter" prompt ──────────────────────────────
    // Shows once per session only when Modbus has never connected (fresh/
    // misconfigured deploy). Auto-closes the moment a read succeeds, and never
    // appears on a configured system having a temporary outage.
    _maybeFirstRun(modbus, devices = []) {
        // any device that reads counts: device #1 may be a spare that is off
        // while ten others run
        if ((modbus && modbus.last_success_ts)
                || (devices || []).some(d => d.connected || (d.successful_reads || 0) > 0)) {
            this._everConnected = true;
            this._closeFirstRun();
            return;
        }
        // a first run is a gateway with no device yet: one that has devices,
        // none answering, is not set up by this offer — its devices' pages
        // say why they do not read (L3-UX-12: it opened over 15 devices)
        if ((devices || []).length) { this._closeFirstRun(); return; }
        // setting a device up is an admin's job: never offered to anyone else
        if (this._authEnabled && this._role !== 'admin') return;
        if (this._everConnected || !this._firstRunGraceOver || this._firstRunShown) return;
        // never over a dialog the user is in (Add Device half filled): the
        // offer waits for the next status tick with nothing open
        if (document.querySelector('.modal.active')) return;
        this._firstRunShown = true;
        this.openModal('firstRunModal');
    },

    _closeFirstRun() {
        const m = document.getElementById('firstRunModal');
        if (m && m.classList.contains('active')) this.closeModal('firstRunModal');
    },

    dismissFirstRun() { this.closeModal('firstRunModal'); },

    firstRunOpenSettings() {
        this.closeModal('firstRunModal');
        // a gateway with no device yet (a fresh install has none) starts by
        // adding one; else the first device's connection is what to fix
        const id = this._defaultDeviceId();
        if (!id) { this.openDeviceWizard(); return; }
        // Connection settings live on the device now (its ⋯ → Edit connection…)
        this.openDeviceDetail(id).then(() => this.ddvEdit('connection'));
    },

    // ============ Toast Notifications ============

    // what was refused stays in the dialog until something in it is changed: the toast is gone in seconds
    _modalSays(text) {
        const modal = this._modalTop(), foot = modal?.querySelector('.modal-content > .modal-footer');
        if (!foot || !modal._pressed ||       // only what one of its own buttons was told
             [...foot.querySelectorAll('.save-feedback:not(.modal-said)')].some(x => x.textContent.trim())) return;
        let el = foot.querySelector('.modal-said');
        if (!el) { el = document.createElement('span'); el.className = 'save-feedback err modal-said'; foot.prepend(el); }
        el.textContent = text;
    },

    showToast(type, title, message, duration = 4000) {
        const container = document.getElementById('toast-container');
        const toast = document.createElement('div');
        toast.className = `toast ${type}`;
        // Errors/warnings interrupt (assertive) via role=alert; success/info ride
        // the container's polite aria-live so a screen reader still announces them.
        if (type === 'error' || type === 'warning') toast.setAttribute('role', 'alert');

        if (type === 'error') this._modalSays([title, message].filter(Boolean).join(': '));
        else if (type === 'success') this._modalTop()?.querySelector('.modal-said')?.remove();
        const icons = {
            success: '&#10003;',
            error: '&#10007;',
            info: '&#8505;',
            warning: '&#9888;'
        };

        toast.innerHTML = `
            <span class="toast-icon" aria-hidden="true">${icons[type] || icons.info}</span>
            <div class="toast-content">
                <div class="toast-title">${this._esc(title)}</div>
                ${message ? `<div class="toast-message">${this._esc(message)}</div>` : ''}
            </div>
            <button class="toast-close" aria-label="${this._esc(this.t('common.dismiss', 'Dismiss'))}">&times;</button>
        `;

        toast.querySelector('.toast-close').addEventListener('click', () => {
            toast.classList.add('fade-out');
            setTimeout(() => toast.remove(), 300);
        });

        container.appendChild(toast);

        setTimeout(() => {
            if (toast.parentNode) {
                toast.classList.add('fade-out');
                setTimeout(() => toast.remove(), 300);
            }
        }, duration);
    },

    // ── i18n (languages/*.json; English is the always-loaded fallback base) ──
    async initI18n() {
        this._tEn = {};
        this._t = {};
        this._langs = [];
        this._defaultLang = 'en';
        const langs = async () => await window.mbgAhead?.langs
            || this._fetchT('/api/languages', {}, 8000).then(r => r.json()).catch(() => ({}));     // no languages: English, as written in the page
        const first = this.setLanguage(this._stLoad('mbg-lang', this._defaultLang), false);
        const d = await langs();
        this._langs = d.languages || [];
        this._defaultLang = d.default || 'en';
        await first;
        if (this._lang !== this._stLoad('mbg-lang', this._defaultLang)) await this.setLanguage(this._defaultLang, false);
        this._renderLangSelector();
    },

    // one language, whole: its words over the English ones, and in `_en` the
    // English of the terms _termWord compares. The first one was asked for by
    // the page itself, before its scripts (boot-guard.js)
    async _fetchLang(code) {
        const ahead = window.mbgAhead?.lang === code && window.mbgAhead.words;
        if (ahead) { window.mbgAhead.words = null; const words = await ahead; if (words) return words; }
        const build = document.querySelector('meta[name="mbg-build"]')?.content || '';
        try { const r = await this._fetchT(`/api/languages/${code}?whole=1${build ? '&v=' + build : ''}`, {}, 20000); return r.ok ? await r.json() : null; }
        catch (e) { return null; }
    },

    // dates, times and numbers in the page's language, not the browser's:
    // en-GB keeps a 24-hour clock and day/month order
    _loc() {
        return ({ ro: 'ro-RO', en: 'en-GB' })[this._lang] || this._lang || 'en-GB';
    },

    t(key, fallback, params) {
        let s = (this._t && this._t[key]) || fallback || key;
        if (params) s = s.replace(/\{(\w+)\}/g, (m, name) => name in params ? String(params[name]) : m);
        return s;
    },

    // a category's name in the page's language: the dictionary's, else ''
    _catWord(cat) {
        const c = String(cat || 'other');
        const has = k => !!(this._t && this._t[k]);
        if (has(`sec.${c}`)) return this.t(`sec.${c}`);
        if (has(`cat.${c}`)) return this.t(`cat.${c}`);
        return '';
    },

    // the labels the Janitza template gives its categories are Romanian without diacritics, and saved
    // selections and exports hold them: they stay there, and each page says cat.given.<category>.
    // Another label of the same category is somebody's own, shown as written
    _CATS_GIVEN: {
        voltage_line_neutral: 'Linie-Neutru (L-N)', voltage_line_line: 'Linie-Linie (L-L)', current_phase: 'Per faza',
        current_sum: 'Suma/Total', current_sequence: 'Secventa', power_active: 'Activa P (W)',
        power_reactive: 'Reactiva Q (var)', power_apparent: 'Aparenta S (VA)', power_distortion: 'Distorsiune D',
        energy_active: 'Activa (Wh)', energy_reactive: 'Reactiva (varh)', thd_harmonics_interharmonics: 'Interarmonice',
        quality_symmetry: 'Simetrie', quality_crest_factor: 'Factor de cresta', quality_peak_values: 'Valori de varf',
        statistics_mean: 'Valori medii (AVG)', statistics_min: 'Valori minime (MIN)', statistics_max: 'Valori maxime (MAX)',
        config_transformer: 'Transformator', config_other: 'Altele',
    },

    // what a category is called on screen: the template's own label for it,
    // else the dictionary's name, else its key made readable ("power_factor"
    // → "Power factor") — one naming for every list grouped by category
    _catName(cat, label) {
        if (label && Object.hasOwn(this._CATS_GIVEN, cat) && this._CATS_GIVEN[cat] === label) return this.t('cat.given.' + cat, label);
        if (label) return this._labelWord(label, cat);
        const c = String(cat || 'other');
        return this._catWord(c) || (c.charAt(0).toUpperCase() + c.slice(1)).replace(/_/g, ' ');
    },

    // UX-14: one shared presentation for the recurring non-data states (loading,
    // empty, filtered-empty, no permission, no sample, error). Each supplies an
    // honest reason and only an appropriate next action; `live` announces async
    // changes via role=status without stealing focus. Delivered as one component
    // family; callers migrate their ad-hoc empty/loading markup to it over time.
    _stateBlock(o = {}) {
        const live = o.live ? ' role="status" aria-live="polite"' : '';
        const ICON = { loading: 'bi-hourglass-split', empty: 'bi-inbox', search: 'bi-search',
            nopermission: 'bi-lock', nosample: 'bi-activity', error: 'bi-exclamation-triangle', disabled: 'bi-slash-circle' };
        const icon = o.icon || ICON[o.kind] || ICON.empty;
        return `<div class="state-block state-${o.kind || 'empty'}"${live}>`
            + `<i class="bi ${icon} state-block-icon" aria-hidden="true"></i>`
            + `<div class="state-block-text">`
            + (o.title ? `<div class="state-block-title">${this._esc(o.title)}</div>` : '')
            + (o.reason ? `<div class="state-block-reason">${this._esc(o.reason)}</div>` : '')
            + `</div>`
            + (o.actionHtml || '')
            + `</div>`;
    },

    // UX-12: a readable form of a raw register key for display WHEN there is no
    // author/template label — the raw key is kept copyable elsewhere. snake_case
    // becomes words; a small set of domain acronyms (and an acronym+index token
    // like `iu0`) stays upper-case. Never used to override an administrator's label.
    _humanizeKey(key) {
        if (!key) return '';
        const ACR = new Set(['dhw', 'iu', 'ou', 'pv', 'soc', 'soh', 'dc', 'ac', 'mppt', 'rssi', 'id',
            'hp', 'ess', 'bms', 'rpm', 'cop', 'co2', 'ph', 'tds', 'ot', 'ct', 'pf', 'thd', 'l1', 'l2', 'l3']);
        return String(key).split('_').map((w, i) => {
            if (!w) return w;
            if (ACR.has(w.toLowerCase())) return w.toUpperCase();
            const m = w.match(/^([a-z]+)(\d+)$/i);
            if (m && ACR.has(m[1].toLowerCase())) return m[1].toUpperCase() + m[2];
            return i === 0 ? w.charAt(0).toUpperCase() + w.slice(1) : w;
        }).join(' ');
    },

    // a count said in the language's own plural: `${key}.${category}` (one,
    // few, other… from Intl.PluralRules), else `${key}`; {n} is the count
    tn(key, n, fallback, params = {}) {
        let cat = 'other';
        try { cat = new Intl.PluralRules(this._lang || 'en').select(n); } catch (e) { /* old browser */ }
        const k = (this._t && this._t[`${key}.${cat}`]) ? `${key}.${cat}`
            : (this._t && this._t[`${key}.other`]) ? `${key}.other` : key;
        return this.t(k, fallback, { ...params, n });
    },

    async setLanguage(code, persist = true) {
        code = code || 'en';
        const seq = this._langSeq = (this._langSeq || 0) + 1;
        const kept = this._termsKept(code) ? this._termsAsk(code) : null;
        const words = await this._fetchLang(code);
        const terms = kept && await Promise.race([kept, new Promise(r => setTimeout(r, 200))]);
        if (seq !== this._langSeq) return;           // another one was chosen meanwhile
        if (!words && persist) {                     // the page stays as it is, and says so
            this.showToast('error', this.t('lang.failed', 'The language did not load'), this.t('err.noAnswer', 'the gateway did not answer'));
            this._renderLangSelector();
            return;
        }
        const { _en, ...sel } = words || {};
        this._t = sel;
        this._tEn = _en || sel;
        this._lang = code;
        this._termsComing = null;
        this._termsAwaited = null;
        if (terms) sel._terms = terms;
        else if (sel._hasTerms) { this._termsComing = kept; this._termsWatch(); }
        if (persist) this._stSave('mbg-lang', code);
        document.documentElement.lang = code;
        this.applyTranslations();
        if (this._wsDown !== undefined) this.updateConnectionStatus(!this._wsDown);
        this._renderLangSelector();
        // Re-render the current page only on a user-initiated switch (persist), so
        // dynamic t() strings update without double-rendering during initial load.
        if (persist && this.currentPage) {
            await this._redrawPage();
            this._routeAnnounce?.({ focus: false });      // the tab's title is words too
        }
        if (persist) this._termsLate();
    },

    // ── what the templates say, in this language (ui/languages/terms/<code>.json) ──
    // Names, words of values, notes, descriptions: as heavy as the dictionary, so it is an answer
    // of its own. The first time it is asked for after the first numbers are drawn, and the page is
    // drawn again once when it comes; without it the names stay English. The browser keeps it until
    // the next build: from then on it comes with the dictionary and nothing is drawn twice.
    _termsKept(code) {
        const build = document.querySelector('meta[name="mbg-build"]')?.content;
        return !!build && this._stLoad('mbg-terms', '') === `${code} ${build}`;
    },
    async _termsAsk(code) {
        const build = document.querySelector('meta[name="mbg-build"]')?.content || '';
        try {
            const r = await this._fetchT(`/api/languages/${code}/terms${build ? '?v=' + build : ''}`, { priority: 'low' }, 60000);
            const words = r.ok ? await r.json() : null;
            if (words && build) this._stSave('mbg-terms', `${code} ${build}`);
            return words;
        } catch (e) { return null; }
    },
    // until it comes: which words were drawn without it, and where the user typed
    _termsWatch() {
        const asked = new Map();
        this._termsAwaited = (...a) => { if (asked.size < 20000) asked.set(a.join('\n'), a); };
        this._termsAwaited.asked = asked;
        if (this._termsTyped) return;
        this._termsTyped = new Set();
        document.addEventListener('input', this._termsInput = e => this._termsTyped.add(e.target), true);
    },
    async _termsLate() {
        const seq = this._langSeq, sel = this._t;
        if (!sel || !sel._hasTerms || sel._terms || this._termsSeq === seq) return;
        this._termsSeq = seq;
        const words = await (this._termsComing || this._termsAsk(this._lang));
        if (seq !== this._langSeq) return;
        const asked = [...(this._termsAwaited?.asked.values() || [])];
        this._termsAwaited = this._termsComing = null;
        if (words) {
            sel._terms = words;
            const find = this._findState?.('templates');               // the search of Templates goes by these names too
            if (find?.items?.length) { this._tplDeepIndex(find); if (this._findWords(find.q).length && this.currentPage === 'templates') this._tplFindApply(); }
            const late = asked.filter(([fn, s, name]) => this[fn](s, name) !== s).map(a => a[1]);
            // drawn again only when one of them is on the page (or a chart, whose words cannot be read)
            if (late.length && this._onPage(late)) await this._namesAgain(seq);
        }
        if (seq !== this._langSeq) return;
        document.removeEventListener('input', this._termsInput, true);
        this._termsTyped = null;
    },

    _onPage(words) {
        const page = document.querySelector('.page.active');
        if (!page) return false;
        const all = [page.textContent, ...[...page.querySelectorAll('[title], [aria-label]')].flatMap(el => [el.title, el.getAttribute('aria-label') || ''])].join('\n');
        return !!page.querySelector('canvas') || words.some(w => all.includes(w));
    },

    // may the page be drawn again by itself? Not under a dialog or a menu, nor over something typed or edited
    _pageHeld() {
        const a = document.activeElement;
        return !!(document.querySelector('.modal.active, .mbg-menu:not([hidden]), .cbx-pop:not([hidden])')
            || (a && a.matches('input:not([type=checkbox]):not([type=radio]), select, textarea, [contenteditable]'))
            || [...(this._termsTyped || [])].some(el => el.isConnected && el.value && el.getClientRects().length)
            || this._devEdit?.open || this._ddvEditing || this._cfgDirtyForms?.().length || this._secDirty
            || String(window.getSelection?.() || ''));
    },

    // the page drawn again where it is: the same scroll, focus and opened details. It waits while the
    // page is held; another page opened meanwhile has the words already
    async _namesAgain(seq) {
        const where = () => location.hash.split('?')[0], at = where();
        while (this._pageHeld()) {
            await new Promise(r => setTimeout(r, 400));
            if (seq !== this._langSeq || where() !== at) return;
        }
        const page = document.querySelector('.page.active');
        if (!page) return;
        // an element by its id, else by its place on the page
        const placeOf = el => {
            const p = [];
            for (; el && el !== page; el = el.parentElement) {
                if (el.id) return ['#' + CSS.escape(el.id), p];
                p.unshift([...el.parentElement.children].indexOf(el));
            }
            return [null, p];
        };
        const find = ([id, p]) => p.reduce((el, i) => el?.children[i], id ? document.querySelector(id) : page);
        const a = document.activeElement, focus = a && a !== page && page.contains(a) ? placeOf(a) : null;
        const open = [...page.querySelectorAll('details[open]')].map(placeOf), y = this._scrollTop();
        let moved = false;                         // the user went on: nothing is put back any more
        const went = () => { moved = true; }, on = ['wheel', 'touchstart', 'pointerdown', 'keydown'];
        on.forEach(e => window.addEventListener(e, went, { capture: true, passive: true }));
        try {
            await this._redrawPage();
            // a page may fill in steps: put back until it stays so for 0.3 s, 3 s at most
            for (let i = 0, still = 0; i < 60 && still < 6 && !moved; i++) {
                let ok = true;
                for (const d of open) { const el = find(d); if (el?.tagName === 'DETAILS') el.open = true; }
                if (focus && !page.contains(document.activeElement)) { const el = find(focus); if (el) el.focus({ preventScroll: true }); else ok = false; }
                if (Math.abs(this._scrollTop() - y) > 1) { this._scrollTo(y); ok = ok && Math.abs(this._scrollTop() - y) <= 1; }
                still = ok ? still + 1 : 0;
                await new Promise(r => setTimeout(r, 50));
            }
        } finally { on.forEach(e => window.removeEventListener(e, went, { capture: true })); }
    },

    // what is on screen, drawn again where it is: same device, same tab, and
    // nothing that was typed thrown away
    async _redrawPage() {
        const page = this.currentPage, v = this._view || {};
        if (page === 'dashboard') {
            if ((this._dashMode || 'fleet') === 'device' || !this._fleetCapable()) this.redrawDashDevice();
            else { this.renderFleet(); this.renderOverview(); this.renderQuick(); }
            return;
        }
        if (page === 'devices' && v.type === 'device') {
            if (this._devEdit?.open || this._ddvFullDirty() || (this._ddvEditing && this._ddvEditDirty())) {
                this.showToast('info', this.t('lang.kept', 'This page is not redrawn yet'),
                    this.t('lang.keptBody', 'It holds edits that are not saved. It changes language after you save or discard them.'));
                return;
            }
            const tab = document.querySelector('#deviceWsTabs .config-main-tab.active[data-dtab]')?.dataset.dtab;
            const y = this._scrollTop(), ok = await this.openDeviceDetail(v.id);
            if (ok !== false && ok !== null && tab && tab !== 'overview') this._switchDeviceTab(tab);
            this._scrollTo(y);
            return;
        }
        if (page === 'devices' && v.type === 'installation') { await this.openEndpointDetail(v.id); return; }
        if (page === 'devices' && v.type === 'missing') { this._routeMissing(v.what, v.id); return; }
        if (page === 'help') {                              // what was searched stays; a chapter this language has not, the start
            const q = document.getElementById('helpQ')?.value;
            await this.renderHelpPage();
            if (q) { document.getElementById('helpQ').value = q; await this.helpSearch(); }
            this._routeSync(false);
            return;
        }
        this.navigateTo(page);
    },

    // a dictionary text with markup → HTML where only b, strong, em, code and
    // br are tags; everything else is escaped text
    _i18nMarkup(text) {
        return this._esc(String(text ?? ''))
            .replace(/&lt;(\/?)(b|strong|em|code)&gt;/g, '<$1$2>')
            .replace(/&lt;br\s*\/?&gt;/g, '<br>');
    },

    // the phone header names the open page: its entry in the menu, or its own heading when it has none (UI-NAV-1)
    _navCaption(page = this.currentPage) {
        const lbl = document.getElementById('navCurrentLabel'), tab = document.querySelector(`.nav-tab[data-page="${page}"]`);
        const name = (tab?.querySelector('span') || document.getElementById(page + 'Page')?.querySelector('h1, h2'))?.textContent.trim() || tab?.getAttribute('aria-label');
        if (lbl && name) lbl.textContent = name;
    },

    applyTranslations() {
        this._helpMark?.();               // the "?" of each page's title, before its words are set
        document.querySelectorAll('[data-i18n]').forEach(el => {
            if (el.dataset.i18nOrig === undefined) el.dataset.i18nOrig = el.textContent;
            el.textContent = this.t(el.getAttribute('data-i18n'), el.dataset.i18nOrig);
        });
        // a text with a few words marked (bold, code): opt-in per element, and
        // only those tags survive — every other < is shown, never parsed
        document.querySelectorAll('[data-i18n-html]').forEach(el => {
            if (el.dataset.i18nOrigHtml === undefined) el.dataset.i18nOrigHtml = el.innerHTML;
            el.innerHTML = this._i18nMarkup(this.t(el.getAttribute('data-i18n-html'), el.dataset.i18nOrigHtml));
        });
        document.querySelectorAll('[data-i18n-placeholder]').forEach(el => {
            if (el.dataset.i18nOrigPh === undefined) el.dataset.i18nOrigPh = el.getAttribute('placeholder') || '';
            el.setAttribute('placeholder', this.t(el.getAttribute('data-i18n-placeholder'), el.dataset.i18nOrigPh));
        });
        document.querySelectorAll('[data-i18n-title]').forEach(el => {
            if (el.dataset.i18nOrigTitle === undefined) el.dataset.i18nOrigTitle = el.getAttribute('title') || '';
            el.setAttribute('title', this.t(el.getAttribute('data-i18n-title'), el.dataset.i18nOrigTitle));
        });
        // aria-labels are UI text too — without this, every labelled control
        // stayed English for a screen-reader user who switched the language
        document.querySelectorAll('[data-i18n-aria]').forEach(el => {
            if (el.dataset.i18nOrigAria === undefined) el.dataset.i18nOrigAria = el.getAttribute('aria-label') || '';
            el.setAttribute('aria-label', this.t(el.getAttribute('data-i18n-aria'), el.dataset.i18nOrigAria));
        });
        this.updateThemeIcons();
        this._signDraw();                 // the menu's sign says it in the new language too
        this._drmNotice?.();
        this._navCaption();
    },

    // Secondary tab bars (.config-main-tabs): tab semantics + selection state
    // synced from .active — the bars were plain buttons whose active state was
    // color-only. Call after every toggle; idempotent.
    // One tab stop per bar (roving tabindex): the selected tab is reached
    // with Tab, ←/→/Home/End move between the bar's shown tabs, Enter or
    // Space opens one (manual activation — some tabs embed a heavy page).
    // A tab names its panel (aria-controls) only when that panel exists.
    _tabAria(sel) {
        const bar = typeof sel === 'string' ? document.querySelector(sel) : sel;
        if (!bar) return;
        bar.setAttribute('role', 'tablist');
        const tabs = [...bar.querySelectorAll('[role=tab], .config-main-tab')];
        const shown = tabs.filter(t => !t.hidden);
        const sel1 = shown.find(t => t.classList.contains('active')) || shown[0];
        tabs.forEach(t => {
            t.setAttribute('role', 'tab');
            const on = t.classList.contains('active');
            t.setAttribute('aria-selected', String(on));
            t.tabIndex = t === sel1 ? 0 : -1;
            const pid = t.dataset.panelId;
            const panel = pid && document.getElementById(pid);
            if (panel) {
                t.setAttribute('aria-controls', pid);
                if (!t.id) t.id = pid + '-tab';
                if (!panel.hasAttribute('role')) panel.setAttribute('role', 'tabpanel');
                // several tabs may share one panel: it is named by the one that is open
                if (panel.getAttribute('role') === 'tabpanel' && (on || !tabs.some(x => x !== t && x.dataset.panelId === pid))) {
                    panel.setAttribute('aria-labelledby', t.id);
                }
            }
        });
        this._tabKeys(bar);
    },

    // the arrows of a bar; also for the stable node around a bar that is redrawn
    _tabKeys(bar) {
        if (!bar || bar._keys) return;
        bar._keys = true;
        bar.addEventListener('keydown', e => {
            if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(e.key)) return;
            const its = [...bar.querySelectorAll('[role=tab]')].filter(t => !t.hidden);
            const i = its.indexOf(document.activeElement);
            if (i < 0 || !its.length) return;
            e.preventDefault();
            const j = e.key === 'Home' ? 0 : e.key === 'End' ? its.length - 1
                : (i + (e.key === 'ArrowRight' ? 1 : -1) + its.length) % its.length;
            its.forEach(t => { t.tabIndex = t === its[j] ? 0 : -1; });
            its[j].focus();
            if (its[j].scrollIntoView) its[j].scrollIntoView({ block: 'nearest', inline: 'nearest' });
        });
    },

    // ── one actions menu (⋯) ────────────────────────────────────────────────
    // A button (aria-haspopup="menu", aria-controls=<the menu's id>) and its
    // role=menu list of role=menuitem buttons. ↑/↓/Home/End move, Esc and a
    // click elsewhere close it; an item closes the menu and gives the focus
    // back to the button BEFORE it acts, so a dialog it opens returns there.
    // One document listener serves every menu on the page.
    _menuToggle(btn, open) {
        if (typeof btn === 'string') btn = document.getElementById(btn);
        const menu = btn && document.getElementById(btn.getAttribute('aria-controls'));
        if (!menu) return;
        this._menuWire();
        const willOpen = open === undefined ? menu.hidden : !!open;
        if (willOpen) document.querySelectorAll('.mbg-menu:not([hidden])').forEach(m => {
            if (m !== menu) this._menuClose(m);
        });
        menu.hidden = !willOpen;
        btn.setAttribute('aria-expanded', String(willOpen));
        if (willOpen) this._menuPlace(menu, btn);
        if (willOpen) this._menuItems(menu)[0]?.focus();
    },

    // An open menu floats over the page (fixed), so no card, table or scroll
    // box around it can cut it: under its button, above it when there is more
    // room there, beside it when neither holds it, and never taller than the
    // window (it scrolls inside). A phone's bottom sheet is the stylesheet's.
    _menuPlace(menu, btn) {
        if (!menu || menu.hidden) return;
        btn = btn || document.querySelector(`[aria-controls="${CSS.escape(menu.id)}"]`);
        const st = menu.style, kept = menu.scrollTop;
        this._menuUnplace(menu);
        if (!btn || getComputedStyle(menu).position !== 'absolute') return;
        Object.assign(st, { position: 'fixed', left: '0', top: '0', right: 'auto', bottom: 'auto' });
        const b = btn.getBoundingClientRect(), m = menu.getBoundingClientRect();
        // .window clips a fixed child too (its backdrop-filter makes it the frame)
        const w = document.querySelector('.window')?.getBoundingClientRect() || { left: 0, top: 0, right: innerWidth, bottom: innerHeight };
        const gap = 4, edge = 8;
        const L = Math.max(0, w.left) + edge, T = Math.max(0, w.top) + edge;
        const R = Math.min(innerWidth, w.right) - edge, B = Math.min(innerHeight, w.bottom) - edge;
        const below = B - b.bottom - gap, above = b.top - gap - T;
        let x = b.right - m.width, y, h = m.height;
        if (h <= below) y = b.bottom + gap;
        else if (h <= above) y = b.top - gap - h;
        else if (b.left - gap - m.width >= L) {
            h = Math.min(h, B - T);
            x = b.left - gap - m.width;
            y = Math.min(Math.max(b.top, T), B - h);
        } else {
            h = Math.min(h, Math.max(below, above));
            y = below >= above ? b.bottom + gap : b.top - gap - h;
        }
        x = Math.max(L, Math.min(x, R - m.width));
        if (h < m.height) { st.maxHeight = `${h}px`; st.overflowY = 'auto'; }
        st.left = `${x - m.left}px`;
        st.top = `${y - m.top}px`;
        menu.scrollTop = kept;
    },

    _menuUnplace(menu) {
        for (const k of ['position', 'left', 'right', 'top', 'bottom', 'maxHeight', 'overflowY']) menu.style[k] = '';
    },

    // the page moved under an open menu: it follows its button, and closes
    // when the button is out of sight
    _menuFollow(ev) {
        for (const m of document.querySelectorAll('.mbg-menu:not([hidden])')) {
            if (ev && ev.target === m) continue;                       // its own scroll
            const btn = document.querySelector(`[aria-controls="${CSS.escape(m.id)}"]`);
            const r = btn && btn.getBoundingClientRect();
            const box = document.getElementById('mainContent')?.getBoundingClientRect();
            const inPage = btn && btn.closest('#mainContent');
            if (r && inPage && box && (r.bottom < box.top || r.top > box.bottom)) this._menuClose(m, m.contains(document.activeElement));
            else this._menuPlace(m, btn);
        }
    },

    _menuItems(menu) {
        return [...menu.querySelectorAll('[role=menuitem]')].filter(x => !x.hidden && x.offsetParent !== null);
    },

    _menuClose(menu, focusBtn = false) {
        if (!menu || menu.hidden) return;
        menu.hidden = true;
        const btn = document.querySelector(`[aria-controls="${CSS.escape(menu.id)}"]`);
        if (btn) { btn.setAttribute('aria-expanded', 'false'); if (focusBtn) btn.focus({ preventScroll: true }); }
    },

    _menuWire() {
        if (this._menuWired) return;
        this._menuWired = true;
        window.addEventListener('resize', () => this._menuFollow());
        document.addEventListener('scroll', e => this._menuFollow(e), true);
        // capture: the item closes its menu and hands the focus to its button
        // before the item's own action runs
        document.addEventListener('click', e => {
            const item = e.target.closest && e.target.closest('.mbg-menu [role=menuitem]');
            if (item) { this._menuClose(item.closest('.mbg-menu'), true); return; }
            document.querySelectorAll('.mbg-menu:not([hidden])').forEach(m => {
                const btn = document.querySelector(`[aria-controls="${CSS.escape(m.id)}"]`);
                if (!m.contains(e.target) && !(btn && btn.contains(e.target))) this._menuClose(m);
            });
        }, true);
        document.addEventListener('keydown', e => {
            // Esc on the ⋯ button of an open menu closes it too
            const opener = e.key === 'Escape' && e.target.closest && e.target.closest('[aria-haspopup=menu][aria-expanded=true]');
            if (opener) {
                const m = document.getElementById(opener.getAttribute('aria-controls'));
                if (m && !m.hidden) { e.preventDefault(); e.stopPropagation(); this._menuClose(m, true); return; }
            }
            const menu = e.target.closest && e.target.closest('.mbg-menu');
            if (!menu || menu.hidden) return;
            const its = this._menuItems(menu);
            const i = its.indexOf(document.activeElement);
            let j = null;
            if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); this._menuClose(menu, true); return; }
            if (e.key === 'Tab') { this._menuClose(menu); return; }
            if (e.key === 'ArrowDown') j = (i + 1) % its.length;
            else if (e.key === 'ArrowUp') j = (i - 1 + its.length) % its.length;
            else if (e.key === 'Home') j = 0;
            else if (e.key === 'End') j = its.length - 1;
            if (j == null || !its.length) return;
            e.preventDefault();
            its[j].focus();
        }, true);
    },

    _renderLangSelector() {
        const el = document.getElementById('langSelect');
        if (!el) return;
        el.style.display = this._langs.length ? '' : 'none';        // the words may come before the list
        if (!this._langs.length) return;
        el.innerHTML = this._langs.map(l =>
            `<option value="${this._esc(l.code)}" ${l.code === this._lang ? 'selected' : ''}>${this._esc(l.flag || '')} ${this._esc(l.nativeName || l.name)}</option>`).join('');
        if (!el._wired) { el._wired = true; el.addEventListener('change', () => this.setLanguage(el.value)); }
    },

    // A trackpad pinch enlarges the page while the browser still says 100 %, and pushes its right and
    // bottom edges out of the window (LOOK-2). Said, never undone: somebody may need it larger.
    _watchPinch() {
        const vv = window.visualViewport;
        if (!vv || this._pinch || !matchMedia('(hover: hover) and (pointer: fine)').matches) return;
        const box = this._pinch = document.createElement('div');
        box.className = 'pinch-note';
        box.setAttribute('role', 'status');
        document.body.appendChild(box);
        let said = '';
        const place = () => {
            const pct = Math.round(vv.scale * 100), on = pct >= 102 && !this._pinchOff;
            box.classList.toggle('on', on);
            if (pct < 102) this._pinchOff = false;          // back to whole: the next time is said again
            if (!on) { if (said) { said = ''; box.replaceChildren(); } return; }
            const text = this.t('look.pinch', 'The page is enlarged to {n} %. Pinch in on the trackpad to see all of it.', { n: pct });
            if (text !== said) {
                said = text;
                box.innerHTML = `<span>${this._esc(text)}</span><button type="button" class="btn btn-ghost btn-sm" aria-label="${this._esc(this.t('common.dismiss', 'Dismiss'))}"><i aria-hidden="true" class="bi bi-x-lg"></i></button>`;
                box.querySelector('button').onclick = () => { this._pinchOff = true; place(); };
            }
            box.style.transform = `translate(${vv.offsetLeft + 12}px, ${vv.offsetTop + vv.height - box.offsetHeight - 12}px)`;
        };
        vv.addEventListener('resize', place);
        vv.addEventListener('scroll', place);
        place();
    },

    async init() {
        this.installApiAuth();   // wrap fetch so writes carry the optional API key
        // Initialize theme FIRST to prevent flash
        this.initTheme();
        // the menus first: whatever the gateway is slow to answer, a click on them opens them (NAV-DEAD-1)
        this._wireTapTips();
        this._wireActionDelegation();
        this._wireNavDisclosure();
        await this.initI18n();   // load languages + apply the saved/default one
        this._watchPinch();

        // Login gate: if auth is enabled and we're not authenticated, show the
        // login overlay and stop here — the rest of init runs after login.
        if (!(await this._checkAuth())) {
            this._showLogin();
            return;
        }
        // Authenticated (or auth off): reveal the logout button when auth is on
        this._paintLogout();
        // After a grace window, a still-never-connected Modbus means "unconfigured".
        setTimeout(() => { this._firstRunGraceOver = true; }, 10000);

        // Setup navigation
        this.setupNavigation();

        // Setup event listeners
        this.setupEventListeners();
        this._wireDashboardClicks();
        // the menus and every data-action button answer from here on; a
        // script (e2e) waits for this before its first click (E2E-FLAKE-3)
        document.documentElement.dataset.uiWired = 'true';

        // Connect WebSocket
        this.connectWebSocket();

        // Load initial data. Each step reads its answer in this order; the
        // questions leave together, not one round trip after another (MF-7)
        this._askAhead(['/api/config', '/api/device-types', '/api/status', '/api/fleet', '/api/devices',
            '/api/registers/selected' + this._regDeviceQS(), '/api/registers/all' + this._regDeviceQS()]);
        await this.loadConfig();
        // the device-type catalog every list, filter and menu reads (ADR-0027)
        await this._loadDeviceTypes?.();
        // Default widget colors (phase convention + categories) — needed at
        // boot, not just on the Settings page; failure keeps built-ins.
        fetch('/api/config/general').then(r => r.ok ? r.json() : null).then(g => {
            if (g) { this._defaultColors = g.default_colors || {}; this._applyDefaultColors(); }
        }).catch(() => {});
        await this.loadStatus();
        await this.loadAllRegisters();
        await this.loadSelectedRegisters();
        this._loadCanonicalFields();   // canonical dictionary for register-editor guidance
        // dashboard device dimension: restore the persisted selection (its
        // registers + value snapshot), then render. The device list first: a
        // gateway with no primary opens on its first device, which only it names
        await this._fetchDevices?.();
        await this._setDashDevice(this.dashDevice || null);
        // fleet overview: the dashboard's default face with 2+ devices
        await this.initFleet();
        this._ahead = null;                          // what nobody read is not kept for later
        this.initOverview();
        this.initQuick();
        this.updateDashboard();
        this.renderDashDeviceChips();
        this._termsLate();                           // the first numbers are on screen: now the names

        // Start status polling (stopped by _sessionLost)
        this._statusTimer = setInterval(() => this.loadStatus(), 5000);
        // the address says where to go (a link, a reload); from now on it follows the view
        // (that is no pick from the menu: one opened while the page was starting stays open)
        this._starting = true;
        try { if (this._routeStart) await this._routeStart(); } finally { this._starting = false; }
    },

    // GETs of the start, sent at once: the first fetch() of each address takes
    // its answer (installApiAuth), any later one asks again
    _askAhead(urls) {
        const ahead = new Map();
        for (const u of urls) {
            const p = this._fetchT(u);
            p.catch(() => {});                       // whoever reads it hears of it
            ahead.set(u, p);
        }
        this._ahead = ahead;
    },

    async loadConfig() {
        try {
            const response = await fetch('/api/config');
            if (!response.ok) throw new Error('HTTP ' + response.status);
            this.config = await response.json();
        } catch (error) {
            console.error('Failed to load config:', error);
        }
    },

    setupNavigation() {
        // UX-13: the top-level destinations are now real <a href="#/page"> links.
        // The router's click handler (app-router.js) intercepts them for clean
        // history, and a native hash change is the fallback — so no per-tab click
        // wiring here (which would double-fire with the router). The mobile
        // "Navigation" disclosure IS wired here.
        this._wireNavDisclosure();
    },

    // UX-13 mobile: a disclosure button (not a menu role — W3C disclosure pattern)
    // reveals the full destination list; Escape closes and returns focus to it,
    // an outside click closes it, and picking a link closes it (via navigateTo).
    _wireNavDisclosure() {
        const btn = document.getElementById('navDisclosure');
        const nav = document.getElementById('mainNav');
        if (!btn || !nav || btn._wired) return;
        btn._wired = true;
        const phone = window.matchMedia('(max-width: 768px)');
        // the sheet of a phone ends above the status line: that says whether the gateway answers
        const fit = () => nav.style.setProperty('--nav-bottom', `${document.querySelector('.statusbar')?.offsetHeight || 0}px`);
        const open = (yes) => {
            const show = yes === undefined ? btn.getAttribute('aria-expanded') !== 'true' : yes;
            const inside = nav.contains(document.activeElement);
            btn.setAttribute('aria-expanded', String(show));
            if (show && phone.matches) fit();
            nav.classList.toggle('nav-open', show);
            if (!show) { if (phone.matches && (inside || yes === undefined)) btn.focus(); return; }
            const here = phone.matches && nav.querySelector('.nav-tab[aria-current="page"]:not(.nav-submenu-btn)');
            (here || nav.querySelector('.nav-tab'))?.focus();
            if (here) here.scrollIntoView({ block: 'nearest' });
        };
        this._navClose = () => { if (btn.getAttribute('aria-expanded') === 'true') open(false); };
        btn.addEventListener('click', () => open());
        // past its last entry, or back past its button, the focus would be on the page the sheet covers
        document.addEventListener('focusin', (e) => {
            if (phone.matches && e.target !== btn && !nav.contains(e.target)) this._navClose();
        });
        window.addEventListener('resize', () => { if (phone.matches && btn.getAttribute('aria-expanded') === 'true') fit(); });
        const shape = () => { this._navClose(); this._navShape(phone.matches); };
        phone.addEventListener('change', shape);
        shape();
        document.addEventListener('click', (e) => {
            if (btn.getAttribute('aria-expanded') !== 'true') return;
            if (!nav.contains(e.target) && !btn.contains(e.target)) open(false);
        });
        document.addEventListener('keydown', (e) => {
            if (e.key === 'Escape' && btn.getAttribute('aria-expanded') === 'true') {
                e.preventDefault(); open(false); btn.focus();
            }
        });
    },

    // The phone's menu: what is opened most often first, then the other pages under the title of their group, then the
    // language, the theme and the sign-out. The elements themselves are moved, and go back to their places on a wider screen.
    _navShape(phone) {
        const nav = document.getElementById('mainNav'), at = id => document.getElementById(id);
        if (!nav || !!this._navPlaces === phone) return;
        const menus = [...nav.querySelectorAll('.nav-submenu')];
        if (phone) {
            this._navPlaces = [];
            const move = (el, to, before = null) => {
                if (!el || !to) return;
                const mark = document.createComment('');
                el.replaceWith(mark);
                this._navPlaces.push([el, mark]);
                to.insertBefore(el, before);
            };
            const rest = nav.firstChild;             // the five stand before whatever was first
            for (const page of ['dashboard', 'actions', 'alarms', 'rules', 'status']) move(nav.querySelector(`.nav-tab[data-page="${page}"]`), nav, rest);
            move(at('langSelect'), at('navLang'));
            move(at('themeToggle'), at('navTheme'));
            move(at('logoutBtn'), at('navOut'));
        } else {
            for (const [el, mark] of this._navPlaces.reverse()) mark.replaceWith(el);
            this._navPlaces = null;
        }
        // flattened, a group of links is a group with a title, not a menu that opens
        for (const m of menus) {
            this._menuUnplace(m);                  // where it floated on the other width: it would leave the sheet
            m.setAttribute('role', phone ? 'group' : 'menu');
            m.setAttribute('aria-labelledby', m.id.replace(/Menu$/, phone ? 'Title' : ''));
        }
        for (const a of nav.querySelectorAll('.nav-tab[href]')) {
            if (!phone && a.closest('.nav-submenu')) a.setAttribute('role', 'menuitem'); else a.removeAttribute('role');
        }
        this._navGroups();
        this.updateThemeIcons();
    },

    // a page inside a group lights up the group's own button too
    _navGroups() {
        document.querySelectorAll('.nav-submenu-btn').forEach(btn => {
            const holds = !!document.getElementById(btn.getAttribute('aria-controls'))?.querySelector('.nav-tab.active');
            btn.classList.toggle('active', holds);
            if (holds) btn.setAttribute('aria-current', 'page'); else btn.removeAttribute('aria-current');
        });
    },

    navigateTo(page, opts = {}) {
        const prevPage = this.currentPage;
        // a device page's editor holds what is not saved (a full editor's
        // staged edits, an editor's typed ones, the Edit modal): asked first,
        // as Back is (one leave guard, review of L3.11b M1). navigateTo is
        // synchronous: the answer "leave" navigates again with _leave set
        // (the same page again — a language switch — is not a leave)
        if (!opts._leave && !opts._opening && (page !== prevPage || opts.fromNav) && this._ddvLeave
            && ((this._ddvFullDirty && this._ddvFullDirty()) || (this._ddvEditing && this._ddvEditDirty && this._ddvEditDirty())
                || (this._devEdit?.open && this._deDirty && this._deDirty()))) {
            this._ddvLeave().then(ok => { if (ok) this.navigateTo(page, { ...opts, _leave: true }); });
            return;
        }
        // unsaved settings, whichever form: ask before leaving them behind, and
        // put the stored values back when the answer is "leave"
        // (navigateTo is synchronous: it stops here, and the answer "leave"
        // navigates again with _leave set)
        if (prevPage === 'config' && page !== 'config' && !opts._leave && this._cfgDirtyForms && this._cfgDirtyForms().length) {
            this._cfgAskLeave().then(ok => {
                if (!ok || this.currentPage !== 'config') return;
                this._cfgDiscard();
                this.navigateTo(page, { ...opts, _leave: true });
            });
            return;
        }
        // Update nav links (class + aria-current for the active page; UX-13 made the
        // top-level nav real links in a <nav>, not a tablist)
        document.querySelectorAll('.nav-tab').forEach(t => {
            t.classList.remove('active');
            t.removeAttribute('aria-current');
            if (t.getAttribute('role') === 'tab') t.setAttribute('aria-selected', 'false');
        });
        const activeTab = document.querySelector(`.nav-tab[data-page="${page}"]`);
        if (activeTab) {
            activeTab.classList.add('active');
            // only a real tablist tab uses aria-selected; links (incl. the submenu's
            // role=menuitem items) mark the current page with aria-current
            if (activeTab.getAttribute('role') === 'tab') activeTab.setAttribute('aria-selected', 'true');
            else activeTab.setAttribute('aria-current', 'page');
            // a destination inside a task submenu → light up that submenu's trigger too
            this._navGroups();
            if (this._navClose && !this._starting) this._navClose();   // close the mobile menu after a pick
        }
        this._navCaption(page);

        // leaving Devices: an open device page stops its log poll and sends
        // the pages it embedded (Monitor, History…) home — before the pages
        // are switched, so the one asked for is shown where it lives
        if (page !== 'devices' && this._leaveDeviceDetail) this._leaveDeviceDetail();
        if (page !== 'help' && this._helpLeave) this._helpLeave();
        if (page !== prevPage && this.helpClose) this.helpClose(false);

        // Update pages
        document.querySelectorAll('.page').forEach(p => p.classList.remove('active'));
        document.getElementById(`${page}Page`)?.classList.add('active');

        this.currentPage = page;
        this._drmNotice?.();
        if (this.updatePollGroupsStatus) this.updatePollGroupsStatus();   // the footer follows the page

        // stop any virtual-meter observability polling when leaving the page
        if (page !== 'vmeters' && this._stopVmPolls) this._stopVmPolls();
        if (page !== 'rules' && this._stopRulesPolls) this._stopRulesPolls();
        if (page !== 'alarms' && this._stopAlarmsPoll) this._stopAlarmsPoll();
        // stop the Monitor's non-primary value poll when leaving Monitor
        if (page !== 'monitor' && this._stopMonitorPoll) this._stopMonitorPoll();
        // stop the Status page auto-refresh when leaving it
        if (page !== 'status' && this._stopStatusPoll) this._stopStatusPoll();
        if (page !== 'devices' && this._bridgesLiveStop) this._bridgesLiveStop();
        // stop the bus-monitor live poll when leaving Diagnostics
        if (page !== 'diagnostics' && this._stopDiagPoll) this._stopDiagPoll();

        // The register-editing context (device selector) only follows the
        // registers/config pages; anywhere else snaps back to device #1 so the
        // dashboard/monitor never mix another device's register set.
        if (page !== 'registers' && page !== 'config' && page !== 'devices') this._maybeResetRegDevice();

        // Page-specific init
        if (page === 'devices') {
            // Keep an open detail/register editor alive across re-navigations
            // (language switch re-runs navigateTo on the current page).
            const detailOpen = document.getElementById('deviceDetailView')?.style.display !== 'none'
                            && document.getElementById('deviceDetailView')?.innerHTML;
            const regOpen = document.getElementById('deviceRegistersView')?.style.display !== 'none';
            if (opts._opening) {
                // the caller shows a device or an installation itself (and the
                // router draws the list it restores): nothing drawn here
            } else if (opts.fromNav || (!detailOpen && !regOpen)) {
                this._showDevicesList();
                this.renderDevicesList();
            } else if (detailOpen && prevPage !== 'devices' && this._devDetail && !opts._opening) {
                // back on a device page left open: its tab starts again
                // (its embedded page and log poll were stopped on the way out)
                const tab = document.querySelector('#deviceWsTabs .config-main-tab.active[data-dtab]');
                if (this._ddvEditing) this.ddvEdit(this._ddvEditing);      // the editor left open
                else if (tab) this._switchDeviceTab(tab.dataset.dtab);
                const rv = this._devDetail.entry?.read_via || [];
                this._footerOverride = rv.length ? rv : null;
            }
        } else if (page === 'config') {
            if (prevPage === 'config' && this._secDirty) {
                // already here with unsaved security edits (a language switch,
                // a link on the page): keep them, redraw what is translated
                if (this._secPaint) this._secPaint();
            } else {
                // coming from another page: what the gateway has now; a re-render
                // here (a language switch) keeps edits that are not saved
                this.loadSettingsConfig({ force: prevPage !== 'config' });
                // a re-render (a language switch) stays on the sub-tab it was on
                this.switchConfigTab(prevPage === 'config' && this._cfgTab ? this._cfgTab : 'mqtt');
            }
        } else if (page === 'monitor') {
            this.initMonitorPage();
        } else if (page === 'history') {
            this.initHistoryPage();
        } else if (page === 'energy') {
            this.initEnergyPage();
        } else if (page === 'actions') {
            this.renderActionsPage();
        } else if (page === 'alarms') {
            this.renderAlarmsPage();
        } else if (page === 'vmeters') {
            this.renderVirtualMeters();
        } else if (page === 'points') {
            this.renderPointsPage();
        } else if (page === 'drm') {
            this.renderDrmPage();
        } else if (page === 'check') {
            this.renderInstallCheckPage();
        } else if (page === 'vbms') {
            this.renderVbmsPage();
        } else if (page === 'rules') {
            // from the menu: the list; to a rule's page, or drawn again in another language: what was asked for
            this.renderRulesPage({ list: !opts._opening && (opts.fromNav || prevPage !== 'rules') });
        } else if (page === 'templates') {
            this.renderTemplateManager();
        } else if (page === 'help') {
            if (!opts._opening || opts._leave) this.renderHelpPage();     // _leave: the answer to a question, nobody else draws it
        } else if (page === 'status') {
            this.initStatusPage();
        } else if (page === 'diagnostics') {
            this.initDiagnosticsPage();
        } else if (page === 'dashboard') {
            this.renderActionsPage();            // what is active is true at once, not at the next reading
            // "take me to the overview" — a Dashboard tab click never shows a stale
            // drilled-in device. The router drives the device dimension from the URL
            // (_fromRoute), so only a user-initiated nav resets here.
            if (!opts._fromRoute && (this._dashMode || 'fleet') === 'device' && this.showFleetView) {
                this.showFleetView();
            }
            this.enterOverview();
        }
    },

    // an icon-only button's name: what it does to which thing, for a screen
    // reader (unique in a list of rows), and the same words shown on hover
    // and on keyboard focus (data-tip; a title never shows on focus or touch)
    _ib(action, name) {
        const a = String(action || '');
        const full = name ? `${a} ${name}` : a;
        return `aria-label="${this._esc(full)}" data-tip="${this._esc(a)}"`;
    },

    _fmtInterval(s) {
        s = Number(s);
        return (isFinite(s) && s < 1) ? `${Math.round(s * 1000)}ms` : `${s}s`;
    },

    _hexA(hex, a) {
        hex = String(hex).trim().replace('#', '');
        if (hex.length === 3) hex = hex.split('').map(c => c + c).join('');
        const n = parseInt(hex || '2f81f7', 16);
        return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${a})`;
    },

    // ── Default widget colors (Settings → General) ─────────────────────────
    // Phase conventions: hex triplets per theme. 'iec' maps the RO/EU conductor
    // colors (maro/negru/gri) to screen-legible tints — true black is invisible
    // on dark, so 'negru' renders near-white there (standard SCADA practice).
    _PHASE_CONVENTIONS: {
        distinct: { light: ['#3b82f6', '#12a3b2', '#8b5cf6'],
                    dark:  ['#3b82f6', '#12a3b2', '#8b5cf6'] },
        iec:      { light: ['#8a5a2b', '#3f4750', '#8a94a0'],
                    dark:  ['#c08a52', '#e8e8ea', '#9aa4af'] },
        rst:      { light: ['#c0504a', '#b58414', '#3b82f6'],
                    dark:  ['#d4635d', '#d29922', '#3b82f6'] },
    },
    _CATEGORY_DEFAULTS: { temperature: '#f97316', humidity: '#06b6d4',
                          power: '#12a3b2', energy: '#d29922' },

    // Set --phase-l1..3 from the configured convention + effective theme.
    // Called after config load and on every theme switch.
    _applyDefaultColors() {
        const dc = this._defaultColors || {};
        const conv = dc.phase_convention || 'distinct';
        const theme = document.documentElement.getAttribute('data-theme') === 'dark' ? 'dark' : 'light';
        const triplet = conv === 'custom' && (dc.phase_custom || []).length === 3
            ? dc.phase_custom
            : (this._PHASE_CONVENTIONS[conv] || this._PHASE_CONVENTIONS.distinct)[theme];
        triplet.forEach((c, i) =>
            document.documentElement.style.setProperty(`--phase-l${i + 1}`, c));
    },

    // The default color for a register: phase identity when the name/label
    // says L1/L2/L3 (or [0]/[1]/[2]) on a per-phase quantity, else the
    // category hue by unit, else the accent. Returns var(--phase-lN) for
    // phases so theme/convention switches recolor live (SVG accepts var()).
    _defaultColorFor(reg) {
        const name = `${reg.name || ''} ${reg.label || ''}`;
        const unit = (reg.unit || '').toLowerCase();
        let phase = null;
        const m = name.match(/\[([012])\]/);
        if (m) phase = Number(m[1]) + 1;
        else { const lm = name.match(/\bL([123])\b/i); if (lm) phase = Number(lm[1]); }
        if (phase && phase <= 3 && ['v', 'a', 'w', 'va', 'var', 'kw'].includes(unit)) {
            return `var(--phase-l${phase})`;
        }
        const cats = (this._defaultColors || {}).categories || {};
        const pick = (k) => cats[k] || this._CATEGORY_DEFAULTS[k];
        if (unit === '°c' || unit === 'c' || unit === '°f') return pick('temperature');
        if (unit === '%' && /hum|umid/i.test(name)) return pick('humidity');
        if (unit === 'w' || unit === 'kw') return pick('power');
        if (['wh', 'kwh', 'mwh', 'varh', 'kvarh', 'vah', 'kvah'].includes(unit)) return pick('energy');
        return 'var(--accent)';
    },

    // Resolve var(--x) to a concrete hex/rgb (color <input> needs a literal).
    _resolveCssColor(c) {
        if (!c || !c.startsWith('var(')) return c;
        const name = c.slice(4, -1).trim();
        return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || '#3b82f6';
    },

    // Locale-aware number for display: thousands grouping + fixed fraction
    // digits (54840 → 54,840 / -45017.62 → -45,017.62). One formatter for the
    // whole UI so KPIs, cards and tables never disagree on formatting.
    // one way to show a measured value, everywhere: the dashboard's unit
    // scaling (W → kW, Wh → kWh …), locale separators, and seconds as a
    // duration. Returns {text, unit}; text is not escaped (numbers only,
    // or the value as given when it is not a number — escape that).
    _fmtValue(value, unit) {
        if (typeof value !== 'number' || !isFinite(value)) return { text: value == null ? '—' : this._valueWord(value), unit: unit || '', raw: true };
        const moment = this._fmtMoment(value, unit);
        if (moment) return moment;
        if (unit === 's' && Math.abs(value) >= 60) {
            const sec = Math.floor(Math.abs(value)), d = Math.floor(sec / 86400),
                h = Math.floor(sec % 86400 / 3600), m = Math.floor(sec % 3600 / 60);
            const txt = d ? `${d} d ${h} h` : h ? `${h} h ${m} min` : `${m} min ${sec % 60} s`;
            return { text: (value < 0 ? '−' : '') + txt, unit: '' };
        }
        const f = this.formatValueWithUnit(value, unit || '');
        return { text: this._fmtNum(f.value, f.decimals, f.keep), unit: f.unit || '' };
    },

    // The number of a live value, or null. Takes a value or its entry in the store: the `num` the server
    // sends beside a formatted text, the number itself, or a time of day as its register holds it
    // (hour * 100 + minute: '05:55' is 555, as the server reads it) (UI-HHMM-1).
    _liveNum(v) {
        if (v && typeof v === 'object') {
            if (Number.isFinite(v.num)) return v.num;
            v = v.value;
        }
        if (typeof v === 'number') return Number.isFinite(v) ? v : null;
        const m = typeof v === 'string' && /^\s*(\d{1,2}):([0-5]\d)\s*$/.exec(v);
        const n = m ? +m[1] * 100 + +m[2] : null;
        return n !== null && n <= 2400 ? n : null;
    },

    // Seconds that count from 1970 are a moment, not a duration (UI-TRUTH-3:
    // "20811 d 2 h" for the time of a minimum). 1e9 s is 31 years as a duration
    // and 2001 as a date; INT32 max is a register's "not available". Said in
    // UTC, with the word: the page does not know the device's zone.
    _fmtMoment(value, unit) {
        if ((unit !== 's' && unit !== 'sec') || typeof value !== 'number') return null;
        if (!(value >= 1e9 && value < 4.2e9) || value === 2147483647) return null;
        return { text: new Date(value * 1000).toLocaleString(this._loc(),
            { timeZone: 'UTC', dateStyle: 'medium', timeStyle: 'medium' }), unit: 'UTC', moment: true };
    },

    // AbortSignal.timeout, also where the browser has none (Safari before 16): without it the page stopped
    // at its first question (UI-BOOT-2)
    _timeoutSignal(ms) {
        if (AbortSignal.timeout) return AbortSignal.timeout(ms);
        const c = new AbortController();
        setTimeout(() => c.abort(new DOMException('no answer in time', 'TimeoutError')), ms);
        return c.signal;
    },

    // fetch with an end: a frozen gateway neither answers nor fails. The limit
    // covers the body too. For what a page polls or loads — never for a scan or
    // an apply, which may rightly take long.
    _fetchT(url, opts = {}, ms = 15000) {
        return fetch(url, { ...opts, signal: this._timeoutSignal(ms), limitMs: ms });    // limitMs: app-auth's second try
    },

    // the JSON of a list, or an error that says why there is none: a 500's
    // body is not an empty list (A7-01)
    async _getJson(url, ms = 15000) {
        const r = await this._fetchT(url, {}, ms);
        if (!r.ok) throw Object.assign(new Error('HTTP ' + r.status), { status: r.status });
        return r.json();
    },

    _loadWhy(e) {
        return e && (e.name === 'TimeoutError' || e.name === 'AbortError')
            ? this.t('err.noAnswer', 'the gateway did not answer') : this._errMsg(e);
    },

    // A list that did not load is never "none yet" (CX-UI-04/05): why, and a way to ask again.
    // `actionHtml` is trusted markup built by the caller.
    _loadFailed(title, e, actionHtml = '') {
        return `<div class="settings-card" role="alert" style="padding:14px;border-left:3px solid var(--danger);">
            <b>${this._esc(title)}</b>: ${this._esc(this._loadWhy(e))} ${actionHtml}</div>`;
    },

    // a Modbus unit as typed: 1 when nothing was, and 0 stays 0 (many TCP devices answer there)
    _unitOr1(v) {
        const n = parseInt(v, 10);
        return Number.isInteger(n) ? n : 1;
    },

    // …and one shown before stays, marked as old
    _markOld(el, e) {
        if (el.querySelector(':scope > .load-old')) return;
        el.insertAdjacentHTML('afterbegin', `<div class="load-old settings-card text-warning" role="status" style="padding:8px 12px;margin-bottom:10px;">
            <i aria-hidden="true" class="bi bi-exclamation-triangle"></i> ${this._esc(this.t('err.oldList', 'Not refreshed ({why}) — this is what was read last', { why: this._loadWhy(e) }))}</div>`);
    },

    // one empty state for every page: an icon, a short title, one sentence
    // and (optionally) the action that fills it. Strings are escaped here;
    // actionHtml is trusted markup built by the caller.
    _emptyState({ icon = 'bi-inbox', title = '', body = '', actionHtml = '' } = {}) {
        return `<div class="empty-state compact" role="status">
            <i aria-hidden="true" class="bi ${this._esc(icon)}"></i>
            ${title ? `<h3>${this._esc(title)}</h3>` : ''}
            ${body ? `<p>${this._esc(body)}</p>` : ''}
            ${actionHtml || ''}</div>`;
    },

    // keep: a measurement with decimals keeps them when they are zero ('50,00 Hz' beside '50,02 Hz')
    _fmtNum(value, decimals = 2, keep = false) {
        if (typeof value !== 'number' || isNaN(value)) return '--';
        // an integer is an integer: 'Packs online 8.00' and 'Alarms 0.00'
        // read as broken, not precise (counts, enum codes, whole mV deltas)
        const d = Number.isInteger(value) && !keep ? 0 : decimals;
        return value.toLocaleString(this._loc(), {
            minimumFractionDigits: d, maximumFractionDigits: d });
    },

    // a number with just these decimals, the mark between them that of the page's language (no grouping)
    _fixed(v, least, most = least) {
        return Number(v).toLocaleString(this._loc(), { minimumFractionDigits: least, maximumFractionDigits: most, useGrouping: false });
    },

    _esc(s) {
        return String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/"/g, '&quot;')
            .replace(/</g, '&lt;').replace(/>/g, '&gt;')
            .replace(/'/g, '&#39;').replace(/`/g, '&#96;');
    },

    // seconds as every page says them: "45 s", "53 min", "3 h 5 min", "4 days"; '' when not known
    _span(s) {
        if (s == null || s === '' || !isFinite(s)) return '';
        s = Math.max(0, Number(s));
        if (s < 90) return Math.round(s) + ' s';
        const m = Math.round(s / 60), h = Math.floor(m / 60);
        if (m < 60) return m + ' min';
        if (h < 48) return m % 60 ? `${h} h ${m % 60} min` : h + ' h';
        return this.tn('common.nDays', Math.floor(h / 24), '{n} days');
    },

    // …and how long ago that was
    _ago(s) {
        const t = this._span(s);
        return !t ? '' : s < 1 ? this.t('common.justNow', 'just now') : this.t('common.agoShort', '{t} ago', { t });
    },

    // when an entry of an /api/values answer was read, on this browser's clock: the gateway's may differ
    _readAt(d, v) { return v?.ts && d?.now ? Date.now() - Math.max(0, d.now - v.ts) * 1000 : null; },

    // how old it is, in seconds, once that is worth saying: three of its own rounds missed, a minute at
    // the least. null while it is fresh, or when its time is not known
    _oldFor(at, interval) {
        const s = at == null ? 0 : (Date.now() - at) / 1000;
        return s > Math.max(60, 3 * (interval || 100)) ? s : null;
    },

    // The values shown for this device are the last ones received (it is down or
    // reconnecting, its data is old, or it sleeps): {state, last, text} to say beside them, else null.
    // The judgement is the device's one state (ADR-0054), the age its own.
    _heldOf(d) {
        const state = DeviceState.of(d);
        if (!d || !DeviceState.held(state)) return null;
        const ago = this._ago(d.staleness_age_s);
        const last = ago ? this.t('held.last', 'last value {ago}', { ago }) : this.t('fleet.lastKnown', 'last known');
        return { state, last, text: state === 'asleep' ? `${this.t('held.asleep', 'asleep')} · ${last}`
            : state === 'reconnecting' ? `${this.t('held.reconnecting', 'reconnecting')} · ${last}` : last };
    },

    // the class of a value shown for it: grey when it is not the present one
    _heldCls(d) { return this._heldOf(d) ? 'held-value' : ''; },

    // …for a device named by its id, from the newest answer this page holds
    _heldDev(id) {
        return this._heldOf([...(this.status?.devices || []), ...(this._devices || [])].find(d => d.id === id));
    },

    // a word a device says as its value ("Heat", "Off"), in the page's language;
    // a word the dictionary does not hold is shown as it came
    _valueWord(v) {
        const s = String(v), own = (this._t || {})._terms?.values || {};
        this._termsAwaited?.('_valueWord', s);
        const word = x => this._termWord('vw.', x) || (Object.hasOwn(own, x) ? own[x] : '');
        const whole = word(s);
        if (whole || !s.includes(', ')) return whole || s;
        // the names of the bits that are set, joined by the gateway: a name may hold a comma itself.
        // Said in words only when each of them is known (or is a code, as "F12")
        const parts = s.split(', '), out = [];
        for (let i = 0; i < parts.length;) {
            let j = parts.length, w = '';
            while (j > i && !(w = word(parts.slice(i, j).join(', ')))) j--;
            if (!w && !/^[A-Z]{0,3}\d+$/.test(parts[i])) return s;
            out.push(w || parts[i]);
            i = Math.max(j, i + 1);
        }
        return out.join(', ');
    },

    // a sentence of a built-in template or preset (a note, a hint, what a poll group reads), in the
    // page's language; one that somebody wrote is shown as written
    _saidText(s) {
        const own = (this._t || {})._terms?.texts, said = String(s ?? '');
        this._termsAwaited?.('_saidText', said);
        if (!own || !said) return said;
        let h = 0x811c9dc5;                        // textKey of tools/e2e/label_terms.mjs
        for (let i = 0; i < said.length; i++) h = Math.imul(h ^ said.charCodeAt(i), 0x01000193);
        const k = (h >>> 0).toString(36);
        return Object.hasOwn(own, k) ? own[k] : said;
    },

    // the address of a source, "· unit N" said in the page's language (`unit`: sent beside it)
    _addrSaid(r) {
        const a = String(r.address || ''), end = ` · unit ${r.unit}`;
        return r.unit != null && a.endsWith(end) ? `${a.slice(0, -end.length)} · ${this.t('cs.bus.unit', 'unit {n}', { n: r.unit })}` : a;
    },

    // the name of a measurement, a group or a command as its template gives it
    // (English), in the page's language: the common ones are in the dictionary,
    // with the phase or the number of the thing kept ("Voltage L1", "Relay 2").
    // For the screen only — what is saved or searched keeps the name as given.
    // `name` is the field, command or category it belongs to: only the label a
    // built-in template gives that very name is translated (template-labels.js),
    // so a name somebody typed is always shown as typed.
    _labelWord(label, name) {
        const s = String(label ?? ''), own = window.TEMPLATE_LABELS || {};
        if (Object.hasOwn(own, s) && (own[s].includes(String(name ?? '')) || (own[s].includes('*') && this._labelStd(s, name)))) return this._labelHas(s) || s;
        this._termsAwaited?.('_labelWord', s, name);
        return this._labelMade(s, String(name ?? '')) || s;
    },
    // a measurement read under its standard name (current_l1 for the maker's _ILN[0]) keeps the label of
    // its template: that label is translated too, when the two speak of the same phase (U03)
    _labelStd(label, name) {
        const n = String(name ?? '');
        return !!window.STANDARD_FIELDS?.has(n) && (n.match(/l\d/g) || []).every(p => label.toLowerCase().includes(p));
    },
    // is this measurement what was typed? By the name that is shown, the English one and the technical
    // one, whatever the case and the accents
    _labelFound(q, label, name, ...more) {
        if (!q) return true;
        const text = this._fold([name, label, this._labelWord(label, name), ...more].join(' '));
        return this._findWords(q).every(w => text.includes(w));
    },
    // the other names of the templates (ui/languages/terms/<code>.json, made by
    // tools/e2e/label_terms.mjs): "#" is a number of the label, kept in its place; the names
    // that carry it stand beside it, {0} the first of those numbers, {0-} that less one
    _labelMade(s, name) {
        const own = (this._t || {})._terms?.labels;
        if (!own) return '';
        const k = Object.hasOwn(own, s) ? s : s.replace(/\d+/g, '#');
        if (!Object.hasOwn(own, k)) return '';
        const nums = s.match(/\d+/g) || [], n = name.replace(/\[\d+\]/g, '[*]');
        if (!(own[k][1].includes('*') && this._labelStd(s, name)) && !own[k][1].some(f => f.replace(/\{(\d+)(-?)\}/g, (_m, i, less) => (less ? nums[i] - 1 : nums[i])) === n)) return '';
        let i = 0;
        return own[k][0].replace(/#/g, () => nums[i++] ?? '#');
    },
    _labelHas(s) {
        const whole = this._termWord('mw.', s);
        if (whole) return whole;
        const which = s.match(/\b(?:L[1-4](?:[-–]?N|[-–]L[1-4])?|(?:PV)?\d+)\b/g) || [];
        const word = which.length === 1 && this._termWord('mw.', s.replace(which[0], ' '));
        return word ? `${word} ${which[0]}` : '';
    },

    // the dictionary's word for a text, only when the text IS the entry's English
    // one: case, spacing, a hyphenated word and the kind of dash may differ; a
    // sign, a digit, a unit or anything else in brackets may not
    _termWord(ns, s) {
        if (!this._lang || this._lang === 'en' || !this._t) return '';
        const said = this._termSaid(s), key = ns + this._termKey(said);
        return this._t[key] && said === this._termSaid((this._tEn || {})[key]) ? this._t[key] : '';
    },
    _termSaid(s) {
        return String(s ?? '').toLowerCase().replace(/[−–—]/g, '-').replace(/(\p{L})-(?=\p{L})/gu, '$1 ')
            .replace(/\(\s*\)/g, ' ').replace(/\s*\/\s*/g, '/').replace(/\s+/g, ' ').replace(/^[ ;:,]+|[ ;:,]+$/g, '');
    },
    // "power (- charging)" → power_minus_charging: a sign is part of the key
    _termKey(said) {
        return said.replace(/(^|[ (])\+(?=[ \w])/g, '$1plus ').replace(/(^|[ (])-(?=[ \w])/g, '$1minus ')
            .replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '');
    },

    // a question to a device, asked once: pressed again before the answer, by key or pointer, it is the same one
    _askOnce(key, run) {
        const open = this._askedNow ||= new Map();
        if (!open.has(key)) open.set(key, run().finally(() => open.delete(key)));
        return open.get(key);
    },

    // the actions that write: see _actBusy in the dispatcher
    _ONCE: /^_?(save|submit|create|delete|import|upload|apply|restore)[A-Z]|[a-z](Save|Create|Delete|Revoke|Upload|Import|Apply|ImportRun)$|^(ackAlarm|ackAllAlarms|drmReset|drmMakeRule|endRuleForce|endRulePause|setRuleMode|setRuleEnabled|cancelSequence)$/,
    _actBusy: new Set(),

    // Delegated actions: elements rendered with a data-action attribute dispatch
    // to app.<method>(...) — the page carries no inline event handlers at all.
    // Motivation (U1): _esc() is an HTML-context escaper, but an inline handler
    // is a JS-string-inside-attribute context — the HTML parser decodes &#39;
    // back to ' BEFORE the JS engine parses the handler, so a value containing a
    // quote breaks out of the JS string. With data-* + delegation the value only
    // ever lives in attribute context, where _esc IS the right escaper.
    // Conventions:
    //   data-args='["a",1]'  JSON array of arguments (attribute-escaped)
    //   data-with-el         append the clicked element as the last argument
    //   data-guard=".sel"    ignore clicks landing inside a matching descendant
    //                        (row-click vs. its action-buttons cell)
    // Every UI action is declared in markup as data-action="<method>" (plus
    // data-args JSON, data-with-el, data-with-value, data-guard and
    // data-on="click|change|input") and dispatched from here. The page carries
    // no inline event handlers, so the CSP can forbid inline script entirely
    // (script-src 'self') and an injected attribute can never execute.
    _wireActionDelegation() {
        const find = (target, type) => {
            let el = target && target.closest ? target.closest('[data-action]') : null;
            // an <input data-on="change"> inside a clickable row: the click still
            // belongs to the row, so keep walking up past elements of another type
            while (el && (el.dataset.on || 'click') !== type) {
                el = el.parentElement ? el.parentElement.closest('[data-action]') : null;
            }
            return el;
        };
        const dispatch = (ev, type) => {
            const el = find(ev.target, type);
            if (!el) return;
            const menu = el.getAttribute('aria-haspopup') === 'menu';
            if (!menu && !document.documentElement.dataset.uiWired) return;      // still starting: only the menus answer
            if (menu && type === 'click' && ev.detail > 1) return;               // a double click opens a menu, it does not close it again
            const guard = el.dataset.guard;
            if (guard && ev.target.closest(guard) !== el && ev.target.closest(guard)) return;
            if (type === 'click' && el.tagName === 'A') ev.preventDefault();   // href="#" links
            const fn = this[el.dataset.action];
            if (typeof fn !== 'function') {
                console.warn('data-action: unknown method', el.dataset.action);
                return;
            }
            let args = [];
            if (el.dataset.args) {
                try { args = JSON.parse(el.dataset.args); }
                catch (e) { console.error('data-action: bad data-args', el.dataset.args); return; }
            }
            if ('withEl' in el.dataset) args.push(el);
            if ('withValue' in el.dataset) args.push(el.value);
            // one Save at a time, whoever forgot to hold its button: the same
            // action, pressed again before the first answer, sends nothing
            const key = type === 'click' && this._ONCE.test(el.dataset.action) ? el.dataset.action + (el.dataset.args || '') : '';
            if (key && this._actBusy.has(key)) return;
            const run = fn.apply(this, args);
            if (!key || typeof run?.then !== 'function') return;
            this._actBusy.add(key);
            el.setAttribute('aria-busy', 'true');
            // the page may have drawn it again meanwhile (_act says it waits): every one of it is free again
            const over = () => {
                this._actBusy.delete(key);
                el.removeAttribute('aria-busy');
                document.querySelectorAll('[data-action][aria-busy="true"]').forEach(x => { if (x.dataset.action + (x.dataset.args || '') === key) x.removeAttribute('aria-busy'); });
            };
            run.then(over, over);
        };
        document.addEventListener('click', (ev) => dispatch(ev, 'click'));
        document.addEventListener('change', (ev) => dispatch(ev, 'change'));
        document.addEventListener('input', (ev) => dispatch(ev, 'input'));
        // a formula or a topic pasted with characters nobody sees: said at once,
        // under the field (the server refuses to save them anyway)
        document.addEventListener('input', (ev) => this._pasteCheck(ev.target));
        // Enter on non-<button> actionable elements (div[role=button] rows) —
        // real buttons already synthesize a click on Enter natively.
        document.addEventListener('keydown', (ev) => {
            if (ev.key !== 'Enter') return;
            const el = ev.target.closest('[data-action]');
            if (el && 'keyEnter' in el.dataset) dispatch(ev, 'click');
        });
    },

    // Build the data-action attribute string for a template literal:
    //   `<button ${this._act('deleteDevice', [d.id])}>` — args JSON-encoded and
    // attribute-escaped in one place so call sites can't get the escaping wrong.
    // opts: el (append the element), value (append el.value), guard (selector
    // whose nested matches don't count), on ('change' | 'input' instead of click).
    // Modbus transports on a serial port of this host (RTU or ASCII framing)
    _isSerialProto(p) { return p === 'rtu' || p === 'ascii'; },

    // What a template tells its users (a limitation, a model it does not fit,
    // a step to take first) — shown where the template is picked and on every
    // device made from it. `fields` names the rows/commands a note is about.
    // notes: the template's own notes. folded: one line "N notes" that opens
    // them (the device page — they are read once, not on every visit)
    // a map nobody has tried on a device yet says so wherever it is offered (ADR-0092)
    _tplPreviewHtml(x) {
        return (x || {}).maturity === 'preview'
            ? ` <span class="ad-badge is-preview" title="${this._esc(this.t('templates.previewTip', 'Made from published register maps, not yet tried on a device'))}">${this._esc(this.t('templates.preview', 'preview, untested'))}</span>` : '';
    },

    _tplNotesHtml(notes, { folded = false } = {}) {
        const list = (notes || []).filter(n => n && n.text);
        if (!list.length) return '';
        const body = this._tplNotesList(list);
        if (!folded) return body;
        const warn = list.some(n => n.level === 'warning');
        return `<details class="tpl-notes-fold${warn ? ' warn' : ''}">
            <summary><i aria-hidden="true" class="bi ${warn ? 'bi-exclamation-triangle' : 'bi-info-circle'}"></i>
            ${this._esc(this.tn('tplNotes.count', list.length, '{n} notes about this template'))}</summary>${body}</details>`;
    },

    _tplNotesList(list) {
        return `<div class="tpl-notes">${list.map(n => {
            const warn = n.level === 'warning';
            const fields = (n.fields || []).map(f => `<code>${this._esc(f)}</code>`).join(' ');
            const link = /^https?:\/\//.test(n.link || '')
                ? ` <a href="${this._esc(n.link)}" target="_blank" rel="noopener">${this.t('common.moreInfo', 'More')} <i aria-hidden="true" class="bi bi-box-arrow-up-right"></i></a>` : '';
            return `<div class="tpl-note ${warn ? 'warn' : ''}" role="note">
                <i aria-hidden="true" class="bi ${warn ? 'bi-exclamation-triangle' : 'bi-info-circle'}"></i>
                <div><span class="tpl-note-text">${this._esc(this._saidText(n.text))}</span>${link}${fields ? `<div class="tpl-note-fields">${fields}</div>` : ''}</div>
            </div>`;
        }).join('')}</div>`;
    },

    // The warning notes that name `field` (a row or a command) — one line.
    _tplNoteFor(notes, field) {
        return (notes || []).filter(n => n && n.level === 'warning' && (n.fields || []).includes(field))
            .map(n => this._saidText(n.text)).join(' · ');
    },

    // A register's identity: its address IN ITS TABLE. coil 0, holding 0 and
    // input 0 are three registers; the server's store keys each by address +
    // the table's offset (the API sends it as `key`). The address itself is
    // only for display.
    _rk(reg) {
        if (!reg) return null;
        if (reg.key != null) return Number(reg.key);
        const off = { input: 100000, coil: 200000, discrete: 300000 }[String(reg.register_type || 'holding').toLowerCase()] || 0;
        return Number(reg.address) + off;
    },

    // ── what a copy/paste brings (mirrors multibus/text_check.py) ──────────
    _PASTE_FORMULA_IDS: ['calcExpr', 'advExpr', 'rlSignal', 'rlWhen', 'rlUntil', 'rlSchedWhen', 'rlTrimSignal', 'rlKeepOn'],
    _PASTE_TOPIC_IDS: ['ddvMqttTopic', 'csAddMqttTopic', 'ddvKaTopic', 'tplKaTopic', 'tplAvTopic'],
    _PASTE_INSTEAD: {
        0x2212: '-', 0x2010: '-', 0x2011: '-', 0x2012: '-', 0x2013: '-', 0x2014: '-',
        0x00A0: ' ', 0x202F: ' ', 0x2009: ' ', 0x2007: ' ', 0x3000: ' ',
        0x2018: "'", 0x2019: "'", 0x201A: "'", 0x201C: '"', 0x201D: '"', 0x201E: '"', 0x00AB: '"', 0x00BB: '"',
        0x00D7: '*', 0x22C5: '*', 0x00B7: '*', 0x00F7: '/', 0x2215: '/',
        0x2264: '<=', 0x2265: '>=', 0x2260: '!=', 0xFF08: '(', 0xFF09: ')', 0xFF0C: ',',
    },
    _PASTE_INVISIBLE: [0x200B, 0x200C, 0x200D, 0x2060, 0xFEFF, 0x00AD, 0x200E, 0x200F,
                       0x202A, 0x202B, 0x202C, 0x202D, 0x202E, 0x2066, 0x2067, 0x2068, 0x2069],

    _pasteCharIssue(ch, pos) {
        const cp = ch.codePointAt(0);
        const code = 'U+' + cp.toString(16).toUpperCase().padStart(4, '0');
        if (this._PASTE_INVISIBLE.includes(cp) || cp < 0x20 || (cp >= 0x7F && cp < 0xA0))
            return this.t('paste.invisible', 'An invisible character at position {pos} ({code}) — delete it (it usually comes with a copy/paste).', { pos, code });
        if (cp in this._PASTE_INSTEAD) {
            const fix = this._PASTE_INSTEAD[cp] === ' ' ? this.t('paste.space', 'a normal space') : `“${this._PASTE_INSTEAD[cp]}”`;
            return this.t('paste.instead', '“{ch}” at position {pos} ({code}) is not allowed — type {fix} instead.', { ch, pos, code, fix });
        }
        if (/\p{L}/u.test(ch))
            return this.t('paste.letter', '“{ch}” at position {pos} ({code}) is not a plain letter — names use a–z, 0–9 and _ (a look-alike or a diacritic names a value that does not exist).', { ch, pos, code });
        return this.t('paste.other', '“{ch}” at position {pos} ({code}) is not allowed here.', { ch, pos, code });
    },

    // the first character a formula must not carry, or ''
    _formulaIssue(text) {
        let pos = 0;
        let s = String(text || '');
        // the words of a state are the device's own: only what is outside their quotes is checked
        if (s.includes('state_is')) s = s.replace(/"[^"]*"|'[^']*'/g, q => `"${'_'.repeat([...q].length - 2)}"`);
        for (const ch of s) {
            pos++;
            if (ch === '\t' || ch === '\n' || ch === '\r' || (ch >= ' ' && ch <= '~')) continue;
            return this._pasteCharIssue(ch, pos);
        }
        return '';
    },

    // a topic may carry any printable text, never an invisible character, a
    // look-alike space or a space at either end
    _topicIssue(text) {
        const s = String(text || '');
        let pos = 0;
        for (const ch of s) {
            pos++;
            const cp = ch.codePointAt(0);
            if (this._PASTE_INVISIBLE.includes(cp) || cp < 0x20 || (cp >= 0x7F && cp < 0xA0)
                    || (/\s/u.test(ch) && ch !== ' ')) return this._pasteCharIssue(ch, pos);
        }
        if (s !== s.replace(/^ +| +$/g, '')) return this.t('paste.edgeSpace', 'It starts or ends with a space — remove it.');
        return '';
    },

    _pasteCheck(el) {
        if (!el || !(el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement)) return;
        const formula = this._PASTE_FORMULA_IDS.includes(el.id);
        const topic = this._PASTE_TOPIC_IDS.includes(el.id) || ['topic', 'write_topic'].includes(el.dataset.f);
        if (!formula && !topic) return;
        const msg = formula ? this._formulaIssue(el.value) : this._topicIssue(el.value);
        const host = el.closest('.secret-field') || el;
        let box = host.nextElementSibling;
        if (!box || !box.classList.contains('paste-issue')) box = null;
        if (!msg) {
            el.removeAttribute('aria-invalid');
            box?.remove();
            return;
        }
        el.setAttribute('aria-invalid', 'true');
        if (!box) {
            box = document.createElement('div');
            box.className = 'field-error paste-issue';
            box.setAttribute('role', 'alert');
            host.insertAdjacentElement('afterend', box);
        }
        box.textContent = msg;
    },

    // A field whose value should not sit on the screen (a password, a topic
    // carrying a site id): shown as •••• with an eye that reveals it.
    // a masked input with a Show/Hide toggle; `what` names it for a screen
    // reader ("Show topic", not a bare "Show" beside every masked field)
    _secretInput(id, value, attrs = '', what = '') {
        const show = this._esc(what ? this.t('common.showWhat', 'Show {what}', { what }) : this.t('common.show', 'Show'));
        return `<div class="secret-field" style="display:flex;gap:4px;align-items:center;">
            <input type="password" id="${id}" class="input" value="${this._esc(value ?? '')}" ${attrs}
                autocomplete="new-password" data-lpignore="true" data-1p-ignore spellcheck="false" style="flex:1;min-width:0;">
            <button type="button" class="btn btn-ghost btn-sm" ${this._act('toggleSecret', [id], { el: true })}
                ${what ? `data-secret-name="${this._esc(what)}"` : ''} title="${show}" aria-label="${show}" aria-pressed="false"><i aria-hidden="true" class="bi bi-eye"></i></button></div>`;
    },

    toggleSecret(id, btn) {
        const inp = document.getElementById(id);
        if (!inp) return;
        const reveal = inp.type === 'password';
        inp.type = reveal ? 'text' : 'password';
        btn?.setAttribute('aria-pressed', String(reveal));
        const what = btn?.dataset.secretName;
        const label = what
            ? (reveal ? this.t('common.hideWhat', 'Hide {what}', { what }) : this.t('common.showWhat', 'Show {what}', { what }))
            : (reveal ? this.t('common.hide', 'Hide') : this.t('common.show', 'Show'));
        btn?.setAttribute('title', label);
        btn?.setAttribute('aria-label', label);
        const ic = btn?.querySelector('i');
        if (ic) ic.className = `bi ${reveal ? 'bi-eye-slash' : 'bi-eye'}`;
    },

    _act(method, args = [], opts = {}) {
        let s = `data-action="${method}"`;
        if (args.length) s += ` data-args="${this._esc(JSON.stringify(args))}"`;
        // drawn again while its answer is awaited: it still says so
        if (this._actBusy.has(method + (args.length ? JSON.stringify(args) : ''))) s += ' aria-busy="true"';
        if (opts.el) s += ' data-with-el';
        if (opts.value) s += ' data-with-value';
        if (opts.on) s += ` data-on="${this._esc(opts.on)}"`;
        if (opts.guard) s += ` data-guard="${this._esc(opts.guard)}"`;
        return s;
    },

    // Repoint a live element's delegated action (a shared modal's Save button
    // serves several editors). Never set a handler attribute from script: the CSP
    // refuses a handler attribute set from script exactly like a static one
    // — the endpoint modal's Save was dead that way in 3.82.0–3.83.0.
    _setAction(el, method, args = []) {
        if (!el) return;
        el.removeAttribute('onclick');
        el.dataset.action = method;
        if (args.length) el.dataset.args = JSON.stringify(args); else delete el.dataset.args;
    },

    // Small DOM helpers reachable from markup (data-action) so no template
    // needs an inline handler for a one-liner.
    _selectEl(el) { el.select(); },
    _removeRow(el) { const tr = el.closest('tr'); if (tr) tr.remove(); },
    _clearHtml(id) { const el = document.getElementById(id); if (el) el.innerHTML = ''; },

    setupEventListeners() {
        this._findWireKey();          // Ctrl+K, from any page
        this._wireModalDismiss();     // ✕ on unsaved edits asks first (L3-F15)
        // Register search (debounced)
        document.getElementById('registerSearch').addEventListener('input', (e) => {
            this.registerSearchPage = 1;
            this._debouncedRenderRegisters();
        });

        document.getElementById('categoryFilter').addEventListener('change', () => {
            this.registerSearchPage = 1;
            this.renderRegistersTable(); // Immediate for dropdown
        });

        // Query Modal button (in Registers page header)
        document.getElementById('queryRegisterBtn').addEventListener('click', () => this.openQueryModal());

        // Query button (in modal)
        document.getElementById('queryBtn').addEventListener('click', () => this.queryRegister());

        // Enter key for query
        document.getElementById('queryAddress').addEventListener('keypress', (e) => {
            if (e.key === 'Enter') this.queryRegister();
        });

        // Save registers button
        document.getElementById('saveRegistersBtn').addEventListener('click', () => this.saveSelectedRegisters());

        // Edit Modal
        document.getElementById('modalSave').addEventListener('click', () => this.saveRegisterEdit());
        document.getElementById('editWidget').addEventListener('change', (e) => this.toggleGaugeOptions('edit', e.target.value));

        // Add Modal
        document.getElementById('addModalSave').addEventListener('click', () => this.saveNewRegister());
        document.getElementById('addWidget').addEventListener('change', (e) => this.toggleGaugeOptions('add', e.target.value));

        // Config Page - Search (debounced)
        document.getElementById('configSearch').addEventListener('input', (e) => {
            this.configSearch = e.target.value.toLowerCase();
            this._debouncedRenderSelectedList();
        });

        // Raw Config Modal
        document.getElementById('rawConfigBtn').addEventListener('click', () => this.openRawConfigModal());
        document.getElementById('rawConfigFormat').addEventListener('click', () => this.formatRawConfig());
        document.getElementById('rawConfigSave').addEventListener('click', () => this.saveRawConfig());

        // Live validation for raw config editor
        document.getElementById('rawConfigEditor').addEventListener('input', () => this.validateRawConfig());

        // Customize Dashboard Modal
        document.getElementById('customizeDashBtn').addEventListener('click', () => this.openCustomizeDashModal());
        document.getElementById('customizeDashSave').addEventListener('click', () => this.saveCustomizeDash());
        // Compact density: class on the grid, persisted; aria-pressed tracks state.
        const densBtn = document.getElementById('dashboardDensityToggle');
        const applyDensity = (on) => {
            document.getElementById('dashboardGrid')?.classList.toggle('compact', on);
            densBtn?.setAttribute('aria-pressed', String(on));
            densBtn?.classList.toggle('active', on);
        };
        applyDensity(this._stLoad('mbg-dashboard-density', '') === 'compact');
        densBtn?.addEventListener('click', () => {
            const on = !document.getElementById('dashboardGrid')?.classList.contains('compact');
            this._stSave('mbg-dashboard-density', on ? 'compact' : 'normal');
            applyDensity(on);
        });

        // Global keyboard shortcuts
        document.addEventListener('keydown', (e) => this.handleKeyboardShortcuts(e));

        // Config page main tabs (Settings/Registers)
        this.setupConfigMainTabs();
        this._tabAria('#configSubtabs');     // initial state, before any switch
        this._tabAria('#deviceRegTabs');

        // Settings form listeners
        this.setupSettingsListeners();
    },

    handleKeyboardShortcuts(e) {
        // Escape - close active modal (asking first when it holds unsaved edits)
        if (e.key === 'Escape') {
            const activeModal = document.querySelector('.modal.active');
            if (activeModal) {
                e.preventDefault();
                this._dismissModal();
            }
        }

        // Enter - confirm in modals, but ONLY from a text field: with focus on
        // Cancel or the ✕ close, preventDefault suppressed the button's native
        // activation and SAVED instead — a keyboard user pressing Enter on
        // "Cancel" committed the edit (audit 2026-10-01)
        if (e.key === 'Enter' && e.target.tagName === 'INPUT'
                && !['checkbox', 'radio', 'button', 'submit'].includes(e.target.type)) {
            const registerModal = document.getElementById('registerModal');
            const addModal = document.getElementById('addRegisterModal');
            const customizeModal = document.getElementById('customizeDashModal');

            if (registerModal && registerModal.classList.contains('active')) {
                e.preventDefault();
                this.saveRegisterEdit();
            } else if (addModal && addModal.classList.contains('active')) {
                e.preventDefault();
                this.saveNewRegister();
            } else if (customizeModal && customizeModal.classList.contains('active')) {
                e.preventDefault();
                this.saveCustomizeDash();
            }
        }
    },

    // the gateway answers over HTTP again while the socket waits out its
    // back-off (up to 60 s): no longer "not answering", and dialled now
    _wsRedial() {
        if (!this._wsRetry) return;
        clearTimeout(this._wsRetry);
        this._wsRetry = null;
        this.updateConnectionStatus(false);
        this.connectWebSocket();
    },

    connectWebSocket() {
        if (this._sessionDead) return;       // the login screen owns the page now
        const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
        const wsUrl = `${protocol}//${window.location.host}/ws`;

        const ws = this.ws = new WebSocket(wsUrl);
        const clock = () => Date.now() / 1000;
        const watch = LiveWatch.start(clock());
        let opened = false;                  // a handshake the server refused never opens
        let ended = false;

        // the socket is over: closed by the other side, or silent (a frozen
        // gateway and a dead path never close it — A7-02, live-watch.js)
        const end = (silent) => {
            if (ended) return;
            ended = true;
            clearInterval(timer);
            ws.onopen = ws.onmessage = ws.onclose = ws.onerror = null;
            if (silent) { try { ws.close(); } catch (e) { /* already closing */ } }
            // "not answering" only for a gateway that went quiet; a proxy that
            // swallows the handshake while the pages load is "disconnected"
            this.updateConnectionStatus(false, (silent && opened) || !!this._statusLost);

            // ONE toast per outage, not one per 3s retry (the retry loop below
            // ends here on every failed attempt), and one between this and
            // loadStatus, which notices the same outage over HTTP. The
            // statusbar dot keeps showing the live state throughout.
            if (!this.wasDisconnected) {
                this.wasDisconnected = true;
                this._wsToasted = !this._outageSaid;
                this._outageSaid = true;         // until /api/status answers again
                if (this._wsToasted) this.showConnectionBanner('disconnected',
                    this.t('conn.lost', '⚠ Connection lost. Reconnecting…'));
            }

            // Reconnect after 3 seconds — unless the handshake was refused
            // because the session is dead (the server answers 403 before
            // accepting; the browser only sees "closed"), in which case
            // _verifySession stops the page and shows the login screen.
            // A refusal while the session lives (an IP allowlist, a proxy
            // that rewrites Host, status unreachable) backs off 3, 6, 12…
            // up to 60 s instead of re-dialling every 3 s forever (WS-LOG-1).
            const retry = (ms) => { this._wsRetry = setTimeout(() => { this._wsRetry = null; this.connectWebSocket(); }, ms); };
            if (opened) { this._wsRefused = 0; retry(3000); }
            else this._verifySession().then((alive) => {
                if (!alive) return;
                const n = this._wsRefused = (this._wsRefused || 0) + 1;
                retry(Math.min(60000, 3000 * 2 ** Math.min(n - 1, 5)));
            });
        };

        const timer = setInterval(() => {
            if (this._sessionDead || this.ws !== ws) { clearInterval(timer); return; }
            const verdict = LiveWatch.tick(watch, clock());
            if (verdict === 'lost') end(true);
            else if (verdict === 'probe' && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ type: 'ping' }));
        }, LiveWatch.TICK_S * 1000);

        ws.onopen = () => {
            opened = true;
            LiveWatch.opened(watch, clock());
            this.updateConnectionStatus(true);

            // Show reconnected banner if was disconnected
            if (this.wasDisconnected) {
                if (this._wsToasted) this.showConnectionBanner('connected',
                    this.t('conn.restored', '✓ Connection restored'));
                this.wasDisconnected = this._wsToasted = false;
                // settings that could not be read meanwhile
                Object.values(this._cfgFormsNow || {}).filter(f => f.state === 'failed').forEach(f => this.cfgReload(f.name));
                // the counts and the fleet too, not at their next round
                this.loadStatus();
                if (this.currentPage === 'dashboard' && this.refreshFleet) this.refreshFleet();
            }
        };

        ws.onclose = () => end(false);

        ws.onerror = (error) => {
            console.error('WebSocket error:', error);
        };

        ws.onmessage = (event) => {
            LiveWatch.heard(watch, clock());
            let msg;
            try { msg = JSON.parse(event.data); }
            catch (e) { return; }   // ignore malformed frames
            this.handleWebSocketMessage(msg);
        };
    },

    // ── Dashboard device dimension (Phase B) ───────────────────────────────
    // Address spaces overlap across devices (MQTT sources use synthetic 1,2,3…),
    // so the dashboard keeps its OWN store for a non-primary device instead of
    // merging into currentValues (which stays the primary's store — Monitor and
    // the registers table contractually read it).
    _dashDeviceId() {
        return this.dashDevice || this._defaultDeviceId();
    },
    _dashIsPrimary() {
        return this._dashDeviceId() === this._primaryDeviceId();
    },
    _dashStore() {
        return this._dashIsPrimary() ? this.currentValues : (this.dashValues || {});
    },
    // The dashboard's OWN register list — decoupled from selectedRegisters,
    // which is contextual to the Measurements page (it gets REPLACED when you
    // browse another device's measurements; the dashboard must not follow it).
    _dashRegs() {
        return this.dashRegisters || [];
    },
    // how the dashboard reads its device's selection
    _dashQS() {
        return this._dashIsPrimary() ? '' : ('?device=' + encodeURIComponent(this._dashDeviceId()));
    },

    async _refreshDashRegisters() {
        const dev = this._dashDeviceId();
        try {
            const qs = this._dashIsPrimary() ? '' : ('?device=' + encodeURIComponent(dev));
            const r = await fetch('/api/registers/selected' + qs);
            if (r.status === 404 && this.dashDevice === dev) {
                // a remembered device that no longer exists — the page can
                // load before the device list that would have caught it
                this.dashDevice = null;
                try { localStorage.removeItem('mbg-dash-device'); } catch (e2) { /* private mode */ }
                return this._refreshDashRegisters();
            }
            if (!r.ok) throw new Error('HTTP ' + r.status);
            const d = await r.json();
            // last device wins: a slow answer for a device the operator has
            // already switched away from must not put ITS labels on the new
            // device's values
            if (dev !== this._dashDeviceId()) return;
            this.dashRegisters = d.registers || [];
            this._dashRegsFor = dev;
            this._dashSel = this._selRev ? this._selRev(qs, r) : null;   // the tag of these rows (ADR-0030)
            // how the template presents this unit (sections, bitmasks, alarms)
            this.dashDisplay = d.display || {};
        } catch (e) {
            // the rows of another device are not this one's: none are shown, and none can be saved
            const qs = dev === this._dashDeviceId() ? this._dashQS() : null;
            if (qs !== null && (!this._dashSel || this._dashSel.qs !== qs)) { this.dashRegisters = []; this._dashSel = null; }
            this.dashRegisters = this.dashRegisters || [];
        }
    },
    async _setDashDevice(id) {
        const dev = id || this._defaultDeviceId();
        this.dashDevice = dev === this._primaryDeviceId() ? null : dev;
        try { localStorage.setItem('mbg-dash-device', this.dashDevice || ''); } catch (e) { /* private mode */ }
        this.valueHistory = {};                    // sparkline history is per device
        this.dashValues = {};
        // last-wins: rapid chip switching fires overlapping fetches — a slow
        // /api/values for the PREVIOUS device must not land in the new one's
        // store (audit 2026-10-01)
        const seq = this._dashSeq = (this._dashSeq || 0) + 1;
        const jobs = [this._refreshDashRegisters()];
        if (this.dashDevice) {
            jobs.push(fetch('/api/values?device=' + encodeURIComponent(dev))
                .then(r => r.json())
                // the snapshot only fills what the socket has not delivered
                // yet — a value pushed while the fetch was pending is newer
                .then(d => { if (seq === this._dashSeq) this.dashValues = { ...(d.values || {}), ...(this.dashValues || {}) }; })
                .catch(() => {}));
        }
        await Promise.all(jobs);
    },

    handleWebSocketMessage(msg) {
        if (msg.type === 'init' || msg.type === 'data') {
            this._lastDataAt = Date.now();        // what "values as of" says after a loss
            // Route by device: primary messages feed currentValues (as always);
            // the ACTIVE dashboard device also feeds the dashboard store +
            // sparkline history. Everything else is ignored client-side.
            if (msg.type === 'init' && msg.device) this._primaryIdHint = msg.device;
            const msgDev = msg.device || this._primaryDeviceId();
            const isPrimary = msgDev === this._primaryDeviceId();
            const isDashActive = msgDev === this._dashDeviceId();
            if (msg.values && (isPrimary || isDashActive)) {
                const timestamp = Date.now();
                for (const [addr, data] of Object.entries(msg.values)) {
                    if (isPrimary) this.currentValues[addr] = data;
                    if (isDashActive) {
                        if (!isPrimary) (this.dashValues = this.dashValues || {})[addr] = data;
                        // Store history for chart widgets (active dash device only)
                        if (!this.valueHistory[addr]) {
                            this.valueHistory[addr] = [];
                        }
                        const num = this._liveNum(data);
                        if (num !== null) {
                            // when it was read: its delay counted on the server's clock, the browser's may be off (CX-FLOW-04)
                            const late = msg.ts && data.ts ? Math.max(0, msg.ts - data.ts) * 1000 : 0;
                            this.valueHistory[addr].push({ time: timestamp - late, value: num, text: typeof data.value === 'string' ? data.value : undefined });
                            if (this.valueHistory[addr].length > this.maxHistoryPoints) {
                                this.valueHistory[addr].shift();
                            }
                        }
                    }
                }
            }

            // Update last update time
            if (msg.ts || msg.timestamp) {
                const lastUpdateEl = document.getElementById('lastUpdate');
                if (lastUpdateEl) {
                    // `ts` is epoch seconds; `timestamp` is the server's local
                    // time without a zone (read as the browser's — wrong
                    // across zones), kept only for an older server
                    const when = msg.ts ? new Date(msg.ts * 1000) : new Date(msg.timestamp);
                    lastUpdateEl.textContent = this.t('status.lastUpdate', 'Last update:') + ' ' + when.toLocaleTimeString(this._loc());
                }
            }

            // Update dashboard if active — fleet face harvests hero values
            // from the same broadcast, device face repaints its widgets
            if (this.currentPage === 'dashboard') {
                if (this._fleetVisible && this._fleetVisible()) this._fleetIngest(msg);
                else this.updateDashboard();
            }

            // Update the measurements table if it is visible. Like the Monitor it
            // lives only inside the device workspace now (currentPage stays
            // 'devices'), so gate on the register view being laid out.
            if (this._registersVisible && this._registersVisible()) {
                this.updateRegistersValues();
            }

            // Update monitor if visible. It lives only inside the device
            // workspace now (currentPage stays 'devices'), so gate on the monitor
            // page being laid out, not on a 'monitor' top-nav page.
            if (this._monitorVisible && this._monitorVisible()) {
                this.onMonitorDataUpdate();
            }
        } else if (msg.type === 'ping') {
            this.ws.send(JSON.stringify({ type: 'pong' }));
        }
    },

    updateConnectionStatus(connected, silent = false) {
        const status = document.getElementById('connectionStatus');
        if (!status) return;

        if (connected) {
            status.classList.add('connected');
            status.classList.remove('disconnected');
            status.innerHTML = '<i class="bi bi-circle-fill" aria-hidden="true"></i> '
                + this._esc(this.t('status.uiConnected', 'connected (UI)'));
        } else {
            status.classList.remove('connected');
            status.classList.add('disconnected');
            status.innerHTML = '<i class="bi bi-circle-fill" aria-hidden="true"></i> '
                + this._esc(silent ? this.t('status.notAnswering', 'not answering') : this.t('status.disconnected', 'disconnected'));
        }
        // The dashboard keeps showing its last numbers after a disconnect with
        // nothing marking them stale — the page people actually watch. Dim it
        // and stamp WHEN the data is from (audit 2026-10-01).
        this._wsDown = !connected;
        this._paintStale();
    },

    // What of the dashboard is old, by how that part is fed: a device's widgets
    // by the socket, the fleet by its own request (behind a proxy without
    // WebSocket the fleet stays current). The badge says when the data is
    // from — the last that arrived, not the last retry.
    _paintStale() {
        const fleet = !!(this._fleetVisible && this._fleetVisible());
        document.body.classList.toggle('ws-stale', !!this._wsDown);
        // the socket alone still moves the fleet's main values
        document.body.classList.toggle('fleet-stale', !!(this._fleetLost && this._wsDown));
        const lost = fleet ? this._fleetLost : this._wsDown;
        // the fleet's main values also come by the socket: with both gone, the later of the two
        const at = !fleet ? this._lastDataAt : this._wsDown ? Math.max(this._fleetAt || 0, this._lastDataAt || 0) : this._fleetAt;
        let badge = document.getElementById('staleBadge');
        if (!lost) { if (badge) badge.remove(); return; }
        if (!badge) {
            badge = document.createElement('div');
            badge.id = 'staleBadge';
            badge.className = 'stale-badge';
            badge.setAttribute('role', 'status');
            const host = document.getElementById('fleetView') || document.getElementById('dashboardGrid');
            (host?.parentElement || document.body).insertBefore(badge, host || null);
        }
        const text = fleet && !this._wsDown
            ? this.t('status.fleetLost', 'Device states and alarms are not being refreshed') + (at ? ' · ' + new Date(at).toLocaleTimeString(this._loc()) : '')
            : at ? this.t('status.asOf', 'Live updates lost — values as of') + ' ' + new Date(at).toLocaleTimeString(this._loc())
            : this.t('status.noLive', 'Live updates lost');
        if (badge.textContent !== text) badge.textContent = text;
    },

    // ═══════════════════ Devices (Tier 2) ═══════════════════

    _primaryDeviceId() {
        // the device list, else the id the server named in its WS init; ''
        // means "the primary" to every API route, so it is a safe default
        return (this._devices || []).find(d => d.primary)?.id || this._primaryIdHint || '';
    },

    _defaultDeviceId() {
        // the device a page opens on: device #1 where there is one, else the
        // first device — a fresh install has no primary (ADR-0024), and ''
        // would show the empty store of a meter that is not there
        return this._primaryDeviceId() || (this._devices || [])[0]?.id || '';
    }
});
