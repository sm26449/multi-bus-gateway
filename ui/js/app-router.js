/* Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
 * Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>
 * SPDX-License-Identifier: AGPL-3.0-or-later
 */
// router — augments JanitzaMonitor.prototype
//
// Where you are lives in the address: a page, a device and its tab, an
// installation, a list's search and filters. Back and Forward walk it, a
// reload lands on the same view, a link opens it.
//
//   #/devices?q=…&kind=meter,inverter&state=online&view=list&sort=-name
//   #/devices/<id>[/<tab>]
//   #/installations/<id>
//   #/templates?q=…&vendor=…&view=list
//   #/config[/<tab>]  #/status/<tab>
//   #/help[/<chapter, guide or problem>]
//   #/<page>                  (dashboard, monitor, rules…)
//
// An open dialog has a history entry of its own, at the same address, one per
// dialog on screen: Back closes the top one and nothing else (MF-13). Closed
// any other way, its entry is walked back too, so none is left behind.
//
// The pages keep their own functions (navigateTo, openDeviceDetail…): this
// only follows them, and calls them when the address changes. One user step
// is one history entry, however many of those functions it runs. The view
// on screen is said by whoever shows it (`this._view`); the address is read
// from that, never guessed.

Object.assign(JanitzaMonitor.prototype, {

    _ROUTE_PAGES: ['dashboard', 'actions', 'monitor', 'history', 'energy', 'alarms', 'devices', 'templates', 'vmeters',
                   'vbms', 'drm', 'points', 'check', 'rules', 'status', 'diagnostics', 'config', 'help'],

    // the page scrolls inside .content (#mainContent, overflow-y:auto), NOT the
    // window — so a return-to-list/overview must save and restore THAT element's
    // scroll, not window.scrollY (which stays ~0). One helper, used everywhere.
    _scrollEl() { return document.getElementById('mainContent') || document.scrollingElement || document.documentElement; },
    _scrollTop() { try { return this._scrollEl().scrollTop || 0; } catch (e) { return 0; } },
    _scrollTo(y) { try { this._scrollEl().scrollTop = y || 0; } catch (e) { /* */ } },

    // a new place opens at its top — unless its opener already took the user
    // to something in it (a rule, a bridge, a section: that holds the focus)
    _routeTop() {
        const a = document.activeElement, page = document.querySelector('.page.active');
        if (a && page && a !== page && page.contains(a) && a.getClientRects().length) return;
        this._scrollTo(0);
    },

    // what a click changed, brought into view: `bar` (its tabs) goes to the top
    // when less than a third of the page below it shows
    _reveal(bar) {
        const box = this._scrollEl().getBoundingClientRect(), r = bar && bar.getBoundingClientRect();
        if (r && r.height && r.bottom > box.top + box.height * 2 / 3) this._scrollTo(this._scrollTop() + r.top - box.top - 8);
    },

    _routeParse(hash) {
        const h = String(hash || '').replace(/^#/, '');
        if (!h.startsWith('/')) return null;            // "#" or an in-page anchor: not a route
        const [path, query = ''] = h.slice(1).split('?');
        const parts = path.split('/').filter(Boolean).map(p => { try { return decodeURIComponent(p); } catch (e) { return p; } });
        return { parts, params: new URLSearchParams(query) };
    },

    // the address of what is on screen now
    _routeNow() {
        const page = this.currentPage || 'dashboard';
        if (page === 'devices') {
            const v = this._view || { type: 'list' };
            if (v.type === 'device' || (v.type === 'missing' && v.what === 'device')) {
                const tab = v.type === 'device'
                    ? document.querySelector('#deviceWsTabs .config-main-tab.active[data-dtab]')?.dataset.dtab : '';
                return `#/devices/${encodeURIComponent(v.id)}${tab && tab !== 'overview' ? '/' + encodeURIComponent(tab) : ''}`;
            }
            if (v.type === 'installation' || (v.type === 'missing' && v.what === 'installation')) {
                return `#/installations/${encodeURIComponent(v.id)}`;
            }
            const q = this._find?.devices ? this._findToQuery(this._find.devices) : '';
            return `#/devices${q ? '?' + q : ''}`;
        }
        if (page === 'templates') {
            const q = this._find?.templates ? this._findToQuery(this._find.templates) : '';
            return `#/templates${q ? '?' + q : ''}`;
        }
        // the dashboard's device drill-in is a real route, so Back/Forward, a
        // refresh and a shared link all land on the same view (not a hidden flag).
        // Use _dashDeviceId() (not this.dashDevice): the PRIMARY is held as null,
        // so dashDevice alone would drop the primary device from the URL.
        if (page === 'dashboard' && (this._dashMode || 'fleet') === 'device' && this._dashDeviceId) {
            const did = this._dashDeviceId();
            if (did) return `#/dashboard/${encodeURIComponent(did)}`;
        }
        if (page === 'rules' && this._ruleOpen) return `#/rules/${encodeURIComponent(this._ruleOpen.id)}${this._ruleOpen.tab !== 'now' ? '/' + this._ruleOpen.tab : ''}`;
        if (page === 'rules' && this._autoTab === 'sequences') return '#/sequences';
        if (page === 'config' && this._cfgTab && this._cfgTab !== 'mqtt') return `#/config/${encodeURIComponent(this._cfgTab)}`;
        if (page === 'status' && this._st?.tab) return `#/status/${encodeURIComponent(this._st.tab)}`;
        if (page === 'help' && this._helpId) return `#/help/${encodeURIComponent(this._helpId)}`;
        return `#/${page}`;
    },

    // the tab an address names on Settings or Status; one that is not there
    // (or not for this account) is said, and the first one is shown
    _routeTab(page, tab) {
        const buttons = page === 'config' ? '#configSubtabs [data-cfgtab]' : '#stTabs .st-tab';
        const tabs = [...document.querySelectorAll(buttons)].filter(b => !b.hidden && getComputedStyle(b).display !== 'none')
            .map(b => b.dataset.cfgtab || b.id.replace(/^stTab-/, ''));
        if (tab && !tabs.includes(tab)) {
            this.showToast('info', this.t('route.noTab', 'No such tab'), this.t('route.noPageTab', 'This page has no "{tab}" tab.', { tab }));
            tab = '';
        }
        if (page === 'config') { if ((tab || 'mqtt') !== this._cfgTab) this.switchConfigTab(tab || 'mqtt'); }
        else if (tab) this.statusTab(tab);
    },

    // ── the history entries of the dialogs on screen (MF-13) ─────────────
    // An entry of a dialog carries state.dlg, how many are open there, and
    // state.dlgOf, the pile it belongs to. _dlgFit makes the two agree once
    // everything has settled: entries are added for dialogs that opened,
    // walked back for those that closed.
    _dlgOpen() { return document.querySelectorAll('.modal.active').length; },
    _dlgAt() { return history.state?.dlg || 0; },

    _dlgSoon() {
        if (this._dlgT || !this._routeReady) return;
        this._dlgT = setTimeout(() => { this._dlgT = 0; this._dlgFit(); }, 0);
    },

    _dlgFit() {
        if (!this._routeReady || this._dlgGoing || this._dlgStop) return;               // _routeStart and _dlgLanded call again
        if (this._routeApplying || this._routePending || this._routeSoonT) {
            clearTimeout(this._dlgT);
            this._dlgT = setTimeout(() => { this._dlgT = 0; this._dlgFit(); }, 30);
            return;
        }
        const open = this._dlgOpen(), at = this._dlgAt();
        if (open > at) {
            try {
                if (!at) {
                    this._dlgPile = `${Date.now()}`;
                    history.replaceState({ ...(history.state || {}), scrollY: this._scrollTop(), opened: this._view?.id ?? null, dlgOf: this._dlgPile }, '');
                }
                for (let n = at + 1; n <= open; n++) history.pushState({ dlg: n, dlgOf: this._dlgPile }, '');
            } catch (e) { /* a browser that refuses: Back leaves the page, as before */ }
        } else if (open < at) this._dlgWalk(open - at);
    },

    // back over the entries of dialogs that are closed; a page asked for
    // meanwhile waits (_dlgWait)
    _dlgWalk(by) {
        this._dlgGoing = setTimeout(() => {                            // a browser that does not answer: a plain entry from now on
            try { history.replaceState({ ...(history.state || {}), dlg: 0 }, ''); } catch (e) { /* */ }
            this._dlgLanded();
        }, 1000);
        history.go(by);
    },

    _dlgLanded() {
        clearTimeout(this._dlgGoing);
        this._dlgGoing = 0;
        this._dlgAddress();
        const then = this._dlgThen;
        this._dlgThen = null;
        (then || []).forEach(f => f());
        this._dlgSoon();
    },

    // the page's address may have changed under its dialogs (a tab, a search)
    _dlgAddress() {
        if (this._routeLast && location.hash !== this._routeLast) {
            try { history.replaceState(history.state, '', this._routeLast); } catch (e) { /* */ }
        }
    },

    // true: `f` runs once the entries of closed dialogs are walked back
    _dlgWait(f) {
        if (!this._dlgGoing) {
            const open = this._dlgOpen(), at = this._dlgAt();
            if (!this._routeReady || open >= at) return false;
            this._dlgWalk(open - at);
        }
        (this._dlgThen = this._dlgThen || []).push(f);
        return true;
    },

    // Back with dialogs on screen: those above the entry it landed on close, the
    // top one first, each as its ✕ closes it (asking, when something was typed).
    // One that stays gets its entry again.
    async _dlgBack() {
        this._dlgAddress();
        for (let n = this._dlgOpen(); n > this._dlgAt();) {
            const m = this._modalTop(), x = m.querySelector('.modal-close');
            if (this._modalDirty(m) && !await this._confirmDiscard()) break;
            if (!m.classList.contains('active')) { n = this._dlgOpen(); continue; }
            if (x && !x.disabled) { x._discardOk = true; x.click(); x._discardOk = false; } else this.closeModal(m.id);
            await Promise.resolve();
            const left = this._dlgOpen();
            if (left >= n) break;                      // busy: it stays
            n = left;
        }
        this._dlgSoon();
    },

    // the page again: the entry of a dialog closed just now is walked back first,
    // or that walk would call the reload off
    _reload() {
        const go = () => { this._dlgStop = true; setTimeout(() => { this._dlgStop = false; }, 2000); location.reload(); };   // or they chose to stay
        if (!this._dlgWait || !this._dlgWait(go)) go();
    },

    _routePop() {
        if (this._dlgGoing) { this._dlgLanded(); return; }
        const st = history.state || {};
        if (st.dlgOf && st.dlgOf === this._dlgPile && this._dlgOpen() > this._dlgAt()) { this._dlgBack(); return; }
        this._routeApply().finally(() => this._dlgSoon());
    },

    // a dialog belongs to the page it was opened on: it closes with it, and
    // asks first when it holds something that is not saved
    async _routeCloseDialogs() {
        const top = () => [...document.querySelectorAll('.modal.active')]
            .sort((a, b) => (+b.style.zIndex || 0) - (+a.style.zIndex || 0))[0];
        for (let m = top(), n = 0; m && n < 10; m = top(), n++) {
            if (this._modalDirty(m) && !await this._confirmDiscard()) return false;
            m._returnFocus = null;
            const x = m.querySelector('.modal-close');
            if (x && !x.disabled) { x._discardOk = true; x.click(); x._discardOk = false; } else this.closeModal(m.id);
            await Promise.resolve();
            if (m.classList.contains('active')) return false;      // busy: it stays, and so does the page
        }
        return true;
    },

    // an in-app link: the dialogs it leaves close first (asking), so their
    // entries are gone before the new place gets its own
    async _routeFollow(href, opened = null) {
        if (this._dlgOpen()) {
            if (this._routeAsking || !await this._routeLeaves()) return;
        }
        await new Promise(go => { if (!this._dlgWait(go)) go(); });
        try {
            history.replaceState({ ...(history.state || {}), scrollY: this._scrollTop(), opened }, '', location.hash);
            history.pushState(null, '', href);
        } catch (e) { location.hash = href; return; }
        await this._routeApply();
    },

    // the Edit device dialog, a full editor or a typed editor of the page holds
    // something unsaved (one leave guard: _ddvLeave, review of L3.11b M1)
    _routeEditing() {
        return this._ddvLeave && (this._devEdit?.open || (this._ddvFullDirty && this._ddvFullDirty())
            || (this._ddvEditing && this._ddvEditDirty && this._ddvEditDirty()));
    },

    // asked once; true: what was open is closed and the page may be left
    async _routeLeaves({ initial = false } = {}) {
        this._routeAsking = true;
        try { return (!this._routeEditing() || await this._ddvLeave()) && (initial || await this._routeCloseDialogs()); }
        finally { this._routeAsking = false; }
    },

    // record the view: a new history entry for a new place (the entry left
    // keeps its scroll and what was opened from it), the same entry for a
    // search or a tab change
    _routeSync(push) {
        if (this._routeApplying || this._routePending || !this._routeReady) return;
        const h = this._routeNow();
        if (location.hash === h) return;
        if (push && this._dlgWait(() => this._routeSync(true))) return;
        try {
            if (push) {
                const leave = this._routeLeave || {};
                history.replaceState({ ...(history.state || {}), scrollY: leave.scrollY ?? this._scrollTop(),
                                       opened: leave.opened ?? this._view?.id ?? null }, '', location.hash);
                history.pushState(null, '', h);
            } else {
                history.replaceState(history.state, '', h);
            }
        } catch (e) { return; }
        this._routeLast = h;
        this._routeLeave = null;
        if (push) { this._routeTop(); this._routeAnnounce(); }
    },

    _routeReplace() {
        clearTimeout(this._routeReplaceT);
        this._routeReplaceT = setTimeout(() => this._routeSync(false), 250);
    },

    // several functions fire for one user step (a page, then its device):
    // they make one history entry, written when the last of them settles
    _routeSoon(push) {
        this._routePush = this._routePush || push;
        if (this._routeSoonT) return;
        this._routeSoonT = setTimeout(() => {
            const p = this._routePush;
            this._routeSoonT = 0;
            this._routePush = false;
            this._routeSync(p);
        }, 0);
    },

    // the page's name in the tab title, and the focus on its heading, so a
    // screen reader hears where it landed (never on the first load)
    _routeHeading() {
        const v = this._view || {};
        if (this.currentPage === 'devices' && v.type && v.type !== 'list') {
            return document.querySelector('#deviceDetailView .section-header h2');
        }
        const page = document.getElementById(`${this.currentPage}Page`);
        if (!page) return null;
        // On the settings page, prefer the ACTIVE sub-panel's heading, not the
        // first in the DOM (A-LOW-9): #/config showed the MQTT panel but titled
        // "General" because _routeHeading grabbed the first h2 it found.
        const activeTab = page.querySelector('.config-main-tab.active[data-cfgtab]');
        if (activeTab) {
            const panel = page.querySelector(
                `.cfg-panel[data-cfgpanel="${CSS.escape(activeTab.dataset.cfgtab)}"]`);
            const ph = panel && panel.querySelector('.section-header h2, h2, h3');
            if (ph) return ph;
        }
        const one = this.currentPage === 'rules' && this._ruleOpen && document.querySelector('#rulePage h2');
        if (one) return one;                    // a rule's page, over the list it was opened from
        return page.querySelector('.section-header h2, h2, h3');
    },

    _routeAnnounce({ focus = true } = {}) {
        if (!this._routeBaseTitle) this._routeBaseTitle = document.title || 'Multi-Bus Gateway';
        const h = this._routeHeading();
        // the heading's words without its id chips and screen-reader extras
        let name = '';
        if (h) {
            const c = h.cloneNode(true);
            c.querySelectorAll('.dev-chip, .sr-only, button, nav > span[aria-hidden]').forEach(x => x.remove());
            // the device page names itself (.ddv-name); elsewhere the last crumb
            const own = c.querySelector('.ddv-name');
            const crumbs = c.querySelectorAll('nav a, nav span');
            name = (own ? own.textContent : crumbs.length ? crumbs[crumbs.length - 1].textContent : c.textContent).replace(/\s+/g, ' ').trim();
        }
        const tab = document.querySelector(`.nav-tab[data-page="${this.currentPage}"]`)?.textContent.trim() || '';
        document.title = `${name || tab || ''}${name || tab ? ' — ' : ''}${this._routeBaseTitle}`;
        if (focus && h) {
            if (!h.hasAttribute('tabindex')) h.setAttribute('tabindex', '-1');
            h.focus({ preventScroll: true });
        }
        // a link to a place inside the device page (Setup, at a section)
        // ends there, not on the page's title
        const inner = focus && this._ddvFocusTarget ? this._ddvFocusTarget() : null;
        if (inner) inner.focus({ preventScroll: true });
    },

    // a link that names nothing: said plainly, with the way back
    _routeMissing(what, id) {
        const t = (k, d, p) => this.t(k, d, p);
        if (this.currentPage !== 'devices') this.navigateTo('devices', { _opening: true });
        this._leaveDeviceDetail?.();
        this._stopEndpointDetail?.();
        this._devDetail = null;
        document.getElementById('devicesListView').style.display = 'none';
        document.getElementById('deviceRegistersView').style.display = 'none';
        const view = document.getElementById('deviceDetailView');
        view.style.display = '';
        const title = what === 'device'
            ? t('route.noDevice', 'No device "{id}" here', { id })
            : t('route.noInstallation', 'No installation "{id}" here', { id });
        view.innerHTML = `
        <div class="section-header"><h2 tabindex="-1"><i aria-hidden="true" class="bi bi-question-circle"></i> ${this._esc(title)}</h2></div>
        <div class="settings-card"><div class="settings-card-body route-missing">
            <p>${this._esc(t('route.missingHint', 'It may have been deleted or renamed, or the link is mistyped. A deleted device can be restored from the Devices page.'))}</p>
            <a class="btn btn-primary btn-sm" href="#/devices"><i aria-hidden="true" class="bi bi-arrow-left"></i> ${this._esc(t('route.backToDevices', 'Back to devices'))}</a>
        </div></div>`;
        this._view = { type: 'missing', what, id };
    },

    // the address changed (Back, Forward, a typed or opened link): go there
    async _routeApply({ initial = false } = {}) {
        if (!this._routeParse(location.hash) || location.hash === this._routeLast) return;
        // what is not saved is asked about first (Back, a link, a typed
        // address); "Keep editing" puts the address back
        if (this._routeEditing() || (!initial && document.querySelector('.modal.active'))) {
            // one question per move (a hash change fires popstate and hashchange)
            if (this._routeAsking) return;
            const was = this._routeLast;
            if (!await this._routeLeaves({ initial })) {
                if (was && location.hash !== was) { try { history.pushState(null, '', was); } catch (e) { /* */ } }
                return;
            }
            if (location.hash === was) return;        // gone back meanwhile
        }
        const r = this._routeParse(location.hash);    // where it is now, not where the question was asked
        if (!r) return;
        const place = hash => (this._routeParse(hash)?.parts || []).slice(0, 2).join('/');
        const moved = place(this._routeLast) !== place(location.hash);
        this._routeLast = location.hash;
        const [first, id, tab] = r.parts;
        const state = history.state || {};
        this._routeApplying = (this._routeApplying || 0) + 1;
        let restore = null;
        try {
            if (first === 'devices' && id) {
                // the same device, another tab: switch it, do not reopen
                const same = this._view?.type === 'device' && this._view.id === id && this.currentPage === 'devices';
                const ok = same || await this.openDeviceDetail(id);
                if (ok === false) this._routeMissing('device', id);
                else if (ok || this._view?.id === id) {       // (overtaken by another device: its own tab is its own)
                    // a tab that left (connection, outputs, attributes,
                    // meters, `edit`) opens Setup at its section; a group's
                    // name opens its tab; a tab this account may not open —
                    // by role, not by sight — lands on the Overview
                    let want = tab || 'overview';
                    const section = (this._DTAB_SECTION || {})[want] || '';
                    want = (this._DTAB_ALIAS || {})[want] || want;
                    if ((this._DGROUPS || []).includes(want) && this._dgroupTab) want = this._dgroupTab(want);
                    // a tab this page does not have is said, not silently swapped
                    if (tab && this._DTAB_GROUP && !(want in this._DTAB_GROUP)) {
                        this.showToast('info', this.t('route.noTab', 'No such tab'),
                            this.t('route.noTabMsg', 'This device has no "{tab}" tab — showing its Overview.', { tab }));
                        want = 'overview';
                    }
                    const btn = document.querySelector(`#deviceWsTabs [data-dtab="${CSS.escape(want)}"]`);
                    if (this._switchDeviceTab) {
                        this._switchDeviceTab(btn && this._dtabAllowed(btn) ? want : 'overview',
                                              section && want === 'setup' ? { section, focusSection: true } : {});
                    }
                }
            } else if (first === 'installations' && id && this.openEndpointDetail) {
                const ok = await this.openEndpointDetail(id);
                if (ok === false) this._routeMissing('installation', id);
            } else if (first === 'devices') {
                this._findFromQuery(this._findState('devices'), r.params);
                this.navigateTo('devices', { _opening: true, _fromRoute: true });
                this._showDevicesList();
                await this.renderDevicesList();
                restore = state;
            } else if (first === 'templates') {
                this._findFromQuery(this._findState('templates'), r.params);
                this.navigateTo('templates', { fromNav: true, _fromRoute: true });
            } else if (first === 'dashboard') {
                this.navigateTo('dashboard', { _fromRoute: true });
                if (id && this.openFleetDevice) {
                    // a deleted / restricted device in the URL must not show silently
                    // as another one: when the fleet is loaded and has no such device,
                    // land on the overview and say so (if not loaded yet, let the
                    // drill-in try — it resolves against the real device set).
                    const known = !this.fleetData || (this.fleetData.devices || []).some(d => d.id === id);
                    if (!known) {
                        if (this.showFleetView) this.showFleetView();
                        this.showToast && this.showToast('info', this.t('route.noDevice', 'No device "{id}" here', { id }),
                            this.t('route.noDeviceDash', 'Showing the overview instead.'));
                    } else if (!((this._dashMode || 'fleet') === 'device' && this._dashDeviceId && this._dashDeviceId() === id)) {
                        // drill into the device the URL names (no double history entry:
                        // _routeSync bails while applying, then _routeNow already matches)
                        await this.openFleetDevice(id);
                    }
                } else if (this.showFleetView && (this._dashMode || 'fleet') === 'device') {
                    this.showFleetView();     // bare #/dashboard → the overview, never a stale device
                    restore = state;          // Back to the overview restores its scroll + the row left from
                }
            } else if (first === 'rules' && id && this.openRulePage) {
                await this.openRulePage(id, tab);    // one that is not there is said on its own page
            } else if (first === 'help' && this.openHelp) {
                await this.openHelp(id);
                if (!this._helpPlace(id || '')) restore = state;       // Back: where it was read
            } else if ((first === 'rules' || first === 'sequences') && this.showAutomations) {
                this.showAutomations(first);
                restore = state;                     // back on the list: where it was scrolled
            } else if (this._ROUTE_PAGES.includes(first)) {
                this.navigateTo(first, { _fromRoute: true });
                if ((first === 'config' || first === 'status') && this.currentPage === first) this._routeTab(first, id);
            } else if (first) {
                // the address is put right below, and says what is on screen
                this.showToast('info', this.t('route.noPage', 'No such page'),
                    this.t('route.noPageMsg', 'The address names a page that is not here: "{page}".', { page: first }));
            } else this.navigateTo('dashboard', { _fromRoute: true });
        } catch (e) {
            console.error('route', location.hash, e);
        } finally {
            this._routeApplying -= 1;
        }
        if (this._routeApplying) return;
        // what the page settled on, in its own words
        const h = this._routeNow();
        if (h !== location.hash) { try { history.replaceState(history.state, '', h); } catch (e) { /* */ } }
        this._routeLast = h;
        if (moved && !initial && restore?.scrollY == null) this._routeTop();
        this._routeAnnounce({ focus: !initial });
        // back on a list/overview: where it was scrolled (in .content, not the
        // window), and the row it was left from — so the operator keeps their place.
        if (restore && restore.scrollY != null && !initial) {
            this._scrollTo(restore.scrollY);
            // the one shown: a devices-list/tree row, or a fleet-overview row on the
            // dashboard. Severity re-ordering may move it — find it by id, not pixels.
            const row = restore.opened && [...document.querySelectorAll(
                `#devicesList [data-f="${CSS.escape(restore.opened)}"] .device-row-name, `
                + `#devicesTable tr[data-f="${CSS.escape(restore.opened)}"] a, `
                + `#fleetView .fleet-row[data-id="${CSS.escape(restore.opened)}"], `
                + `#rulesPage .rl-row[data-rule="${CSS.escape(restore.opened)}"]`)]
                .find(el => el.offsetParent);
            if (row) row.focus({ preventScroll: true });
        }
    },

    // after init: follow the address the page was opened with, then listen
    async _routeStart() {
        if (this._routeReady) return;
        this._routeBaseTitle = document.title || 'Multi-Bus Gateway';
        window.addEventListener('popstate', () => this._routePop());
        window.addEventListener('hashchange', () => { if (!this._dlgGoing) this._routeApply(); });
        // a plain click on an in-app link goes the router's way, so the entry
        // it leaves keeps its scroll and the row it was left from (a click
        // with a modifier still opens a new tab)
        document.addEventListener('click', e => {
            if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
            const a = e.target.closest && e.target.closest('a[href^="#/"]');
            if (!a || a.target === '_blank' || a.hasAttribute('data-action')) return;
            const r = this._routeParse(a.getAttribute('href'));
            if (!r) return;
            e.preventDefault();
            const href = a.getAttribute('href');
            if (href === location.hash) return;
            this._routeFollow(href, ['devices', 'installations', 'dashboard', 'rules'].includes(r.parts[0]) ? r.parts[1] || null : null);
        });
        if (history.state?.dlg) this._dlgPile = history.state.dlgOf;      // reloaded with a dialog open
        const r = this._routeParse(location.hash);
        if (r && r.parts.length) await this._routeApply({ initial: true });
        this._routeReady = true;
        try { history.replaceState(history.state, '', this._routeNow()); } catch (e) { /* */ }
        this._routeLast = location.hash;
        this._dlgSoon();                 // a dialog the link opened, or the entry of one a reload closed
    },
});

// follow the functions that change the view
(function () {
    const P = JanitzaMonitor.prototype;
    const follow = (name, push, when) => {
        const orig = P[name];
        if (typeof orig !== 'function') return;
        P[name] = function (...args) {
            // the scroll of the place being left, for Back to come home to
            if (!this._routePending && !this._routeApplying) this._routeLeave = { scrollY: this._scrollTop() };
            this._routePending = (this._routePending || 0) + 1;
            let out;
            try { out = orig.apply(this, args); } catch (e) { this._routePending -= 1; throw e; }
            const recorded = !when || when.apply(this, args);
            const asPush = typeof push === 'function' ? push.apply(this, args) : push;
            Promise.resolve(out).finally(() => {
                this._routePending -= 1;
                if (recorded) this._routeSoon(asPush);
                else if (!this._routePending) this._routeSoon(false);
            });
            return out;
        };
    };
    // a page opened only to host a device page records nothing on its own;
    // one the router opened (Back, a link) replaces, never truncating Forward
    follow('navigateTo', function (page, opts = {}) { return !opts._fromRoute; },
           function (page, opts = {}) { return !opts._opening; });
    follow('openDeviceDetail', true);
    follow('closeDeviceDetail', true);
    follow('openEndpointDetail', true);
    follow('closeEndpointDetail', true);
    follow('_switchDeviceTab', false);
    follow('switchConfigTab', false);
    follow('statusTab', false);
    follow('openRulePage', true);
    follow('ruleTab', false);
    const came = function () { return !!this._autoCame; };      // a tab of the page on screen is not a new page
    follow('showAutomations', came);
    // the dashboard's device drill-in and the return to the overview are each a
    // user step → one history entry, so Back/Forward walk them (app-fleet.js)
    follow('openFleetDevice', true);
    follow('showFleetView', true);
})();
