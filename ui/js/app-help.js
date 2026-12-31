/* Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
 * Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>
 * SPDX-License-Identifier: AGPL-3.0-or-later
 */
// help — augments JanitzaMonitor.prototype (ADR-0090)
//
// The manual inside the gateway: a page (#/help[/<id>]) with a search, step
// guides and the list of problems; the "?" beside a page's title, which opens
// the same text in a panel at its side; and "Show me where", which goes to the
// page a step speaks of and rings the button.
//
// The text is ui/help/<lang>.json, made from docs/ by tools/build_help.py: its
// markup is ours, written at build time, never a user's. Ids are the manual's
// numbers (s5-2 = § 5.2), the same in every language.

Object.assign(JanitzaMonitor.prototype, {

    // which page a chapter is about: the first that matches
    _HELP_PAGES: [
        [/^(s5b|g19)/, '#/devices', 'nav.devices'], [/^(s5|s6|s7|r1|g2$|g3|g4|g18|g20|g21|s14(?!c))/, '#/devices', 'nav.devices'],
        [/^(s14c|g22)/, '#/rules', 'nav.automations'], [/^(s8|g11)/, '#/config/mqtt', 'nav.config'], [/^(s9|g12)/, '#/config/influxdb', 'nav.config'],
        [/^s11d/, '#/config/opcua', 'nav.config'], [/^(s11e|g24)/, '#/vbms', 'nav.vbms'], [/^(s11|g7)(?!\w)/, '#/vmeters', 'nav.vmeters'],
        [/^(s12|g16)/, '#/config/alerts', 'nav.config'], [/^(s13|g8|g9|g10)/, '#/diagnostics', 'nav.diagnostics'],
        [/^(s15|g13)/, '#/config/backup', 'nav.config'], [/^(s16|g14|g15)/, '#/config/security', 'nav.config'],
        [/^(s17|g6)/, '#/status', 'nav.status'], [/^(s18$|g17)/, '#/config/general', 'nav.config'], [/^g23/, '#/config/can', 'nav.config'],
        [/^g5/, '#/templates', 'nav.templates'], [/^g1$/, '#/dashboard', 'nav.dashboard'],
    ],

    // what "Show me where" rings: the page, then the thing on it
    _HELP_SHOW: {
        'devices:add': ['#/devices', '#devicesListView [data-action="openDeviceWizard"]'],
        'devices:menu': ['#/devices', '#devicesListView [data-dev-menu]'],
        'rules:new': ['#/rules', '#rulesAddBtn'],
        'rules:list': ['#/rules', '#rulesContent'],
        'vmeters:add': ['#/vmeters', '#vmAddInstanceBtn'],
        'status:outputs': ['#/status/outputs', '#stTab-outputs'],
        'settings:mqtt': ['#/config', '#configSubtabs [data-cfgtab="mqtt"]'],
        'settings:backup': ['#/config/backup', '#configSubtabs [data-cfgtab="backup"]'],
        'settings:security': ['#/config/security', '#configSubtabs [data-cfgtab="security"]'],
        'settings:alerts': ['#/config/alerts', '#configSubtabs [data-cfgtab="alerts"]'],
    },

    // where each page keeps its title; a page drawn by a script writes its own _helpBtn
    _HELP_HEADS: {
        actions: '#actionsPage h2', history: '#historyPage .panel-header h3', energy: '#energyPage h2', alarms: '#alarmsPage h2',
        devices: '#devicesListView h2', templates: '#templatesPage h2', vmeters: '#vmetersPage h2', vbms: '#vbmsPage h2',
        drm: '#drmPage h2', points: '#pointsPage h2', check: '#checkPage h2', rules: '#automationsHead h2', status: '#statusPage h2', diagnostics: '#diagnosticsPage h2',
        dashboard: '#dashboardPage .section-header h2',
        ...Object.fromEntries(['mqtt', 'influxdb', 'backup', 'alerts', 'general', 'can', 'opcua', 'modbus', 'modules']
            .map(p => ['config/' + p, `#configPage [data-cfgpanel="${p}"] h3`])),
    },

    // ── the text ─────────────────────────────────────────────────────────
    async _helpLoad() {
        const lang = this._lang || 'en', all = this._helpAll ||= new Map();
        if (all.has(lang)) return (this._helpD = all.get(lang));
        const build = document.querySelector('meta[name="mbg-build"]')?.content || '';
        const get = async code => {
            const r = await fetch(`/static/help/${encodeURIComponent(code)}.json?v=${build}`);
            if (r.status === 404 && code !== 'en') return null;
            if (!r.ok) throw new Error(`HTTP ${r.status}`);
            return r.json();
        };
        // a language the manual is not written in reads the English one
        const d = lang === 'en' ? await get('en') : await get(lang) || await get('en');
        const plain = pairs => Object.assign(Object.create(null), Object.fromEntries(pairs));    // "constructor" is a word like any other
        const by = plain([]), kids = plain([]);
        for (const s of d.secs) { by[s.id] = s; if (s.up) (kids[s.up] ||= []).push(s); }
        const areas = d.areas.map(a => ({ ...a, s: a.s.filter(id => by[id]) }));
        all.set(lang, { ...d, lang, by, kids, areas, problem: plain(d.problems.map(p => [p.id, p])), guide: plain(d.guides.map(g => [g.id, g])),
                        same: plain(Object.entries(d.same)), order: areas.flatMap(a => a.s.flatMap(id => [id, ...(kids[id] || []).map(k => k.id)])) });
        return this._helpLoad();                            // the language may have changed while it came
    },

    _helpText(h) {
        return new DOMParser().parseFromString(h.replace(/<\/(p|li|td|th|tr|h3|summary|pre)>/g, ' '), 'text/html').body.textContent.replace(/\s+/g, ' ').trim();
    },

    _helpFold(s) { return s.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase(); },

    // built at the first search, not when the page opens
    _helpIndex(D) {
        if (D.idx) return D.idx;
        const parts = [
            ...D.guides.map(g => ({ kind: 'guide', id: g.id, title: g.t, text: this._helpText([g.d, ...g.steps.map(s => `${s.t}. ${s.d} ${s.warn || ''}`)].join(' ')) })),
            ...D.problems.map(p => ({ kind: 'problem', id: p.id, title: this._helpText(p.q), text: this._helpText(`${p.m ? p.m.replace(/\.?$/, '.') + ' ' : ''}${p.a}`) })),
            ...D.secs.filter(s => s.id !== 's19').map(s => ({ kind: 'chapter', id: s.id, title: s.t, text: this._helpText(s.h), up: D.by[s.up]?.t || '' })),
        ];
        D.idx = parts.map(p => ({ ...p, fTitle: this._helpFold(p.title), fText: this._helpFold(p.text), fUp: this._helpFold(p.up || '') }));
        return D.idx;
    },

    // a word counts from its beginning: "line" is not found in "online"
    _helpAt(text, w, from = 0) {
        for (let i = text.indexOf(w, from); i >= 0; i = text.indexOf(w, i + 1)) if (!i || !/[\p{L}\p{N}]/u.test(text[i - 1])) return i;
        return -1;
    },

    // without its ending, a word also finds its other forms (regulă, reguli, regulile)
    _helpStem(w) { return /\d/.test(w) ? w : w.length > 6 ? w.slice(0, -2) : w.length > 4 ? w.slice(0, -1) : w; },

    _helpWords(D, q) {
        const skip = new Set(D.skip.split(' '));
        const all = this._helpFold(q).split(/[^\p{L}\p{N}_.\/-]+/u).map(w => w.replace(/^[.\/-]+|[.\/-]+$/g, '')).filter(w => w.length > 1);
        const said = all.filter(w => !skip.has(w));
        return said.length ? said : all;
    },

    // every word has to be there, in the title for more
    _helpSearch(D, q) {
        const words = this._helpWords(D, q);
        if (!words.length) return null;
        const out = [];
        for (const d of this._helpIndex(D)) {
            let n = 0;
            for (const w of words) {
                const st = this._helpStem(w), same = D.same[w];
                const s = this._helpAt(d.fTitle, w) >= 0 ? 12 : this._helpAt(d.fTitle, st) >= 0 ? 9 : this._helpAt(d.fUp, st) >= 0 ? 4
                    : this._helpAt(d.fText, w) >= 0 ? 3 : this._helpAt(d.fText, st) >= 0 ? 2
                    : same && this._helpAt(`${d.fTitle} ${d.fText}`, this._helpFold(same)) >= 0 ? 2 : 0;
                if (!s) { n = 0; break; }
                n += s;
            }
            if (n) out.push({ d, n: n + (d.kind === 'guide' ? 5 : d.kind === 'problem' ? 1 : 0) });
        }
        return out.sort((a, b) => b.n - a.n);
    },

    // the words found, marked; "len" cuts the text around the first of them
    _helpMarked(D, text, q, len) {
        const f = this._helpFold(text), words = this._helpWords(D, q).map(w => this._helpStem(w));
        if (f.length !== text.length) return this._esc(len ? text.slice(0, len) : text);
        let a = 0;
        if (len) {
            const at = words.map(w => this._helpAt(f, w)).filter(i => i >= 0);
            a = at.length ? Math.max(0, Math.min(...at) - 50) : 0;
            if (a) a = text.indexOf(' ', a) + 1;
        }
        const end = len ? Math.min(text.length, a + len) : text.length, on = new Uint8Array(text.length);
        for (const w of words) for (let i = this._helpAt(f, w, a); i >= 0 && i < end; i = this._helpAt(f, w, i + 1)) {
            let e = i + w.length;
            while (e < end && /[\p{L}\p{N}]/u.test(f[e])) e++;
            on.fill(1, i, e);
        }
        let out = a ? '… ' : '';
        for (let i = a; i < end;) {
            let j = i;
            while (j < end && on[j] === on[i]) j++;
            const s = this._esc(text.slice(i, j));
            out += on[i] ? `<mark>${s}</mark>` : s;
            i = j;
        }
        return out + (end < text.length ? ' …' : '');
    },

    // ── the pieces, for the page and for the panel ───────────────────────
    _helpDone(id, value) {
        let all = {};
        try { all = JSON.parse(this._stLoad('mbg-help-steps', '{}')) || {}; } catch (e) { /* not ours */ }
        if (value === undefined) return Array.isArray(all[id]) ? all[id] : [];
        if (value.length) all[id] = value; else delete all[id];
        this._stSave('mbg-help-steps', JSON.stringify(all));
        return value;
    },

    // the first half of "Virtual Meters — step by step"
    _helpShort(s) { return s.split(' — ')[0]; },

    _helpName(D, s) { return this._esc((s.up ? this._helpShort(D.by[s.up].t) + ': ' : '') + this._helpShort(s.t)); },

    _helpGuideRow(g) {
        const n = this._helpDone(g.id).length, all = g.steps.length;
        return `<a class="help-row" href="#/help/${g.id}"><i aria-hidden="true" class="bi ${g.icon}"></i>
            <span><b>${g.t}</b><small>${g.d}</small></span>
            <span class="help-end">${n ? this.t('help.stepsDone', '{n} of {all}', { n, all }) : this.tn('help.steps', all, '{n} steps')}</span></a>`;
    },

    _helpProblem(D, p, open) {
        const up = p.s && p.s !== 's19' ? D.by[D.by[p.s].up || p.s] : null;
        return `<details class="help-prob" data-help-id="${p.id}"${open ? ' open' : ''}><summary><span>${p.q}</span></summary><div>
            ${p.m ? `<p><b>${this.t('help.means', 'What it means:')}</b> ${p.m}</p>` : ''}
            <p><b>${this.t('help.do', 'What to do:')}</b> ${p.a}</p>
            ${up ? `<p><a href="#/help/${up.id}">${this.t('help.chapterOf', 'Chapter')}: ${this._esc(up.t)}</a></p>` : ''}</div></details>`;
    },

    _helpGuide(D, g) {
        const t = (k, d, p) => this.t(k, d, p), done = this._helpDone(g.id);
        const steps = g.steps.map((s, i) => {
            const next = s.guide && D.guide[s.guide], id = `helpStep-${i}`;
            return `<li class="${done.includes(i) ? 'done' : ''}"><input type="checkbox" id="${id}" data-n="${i + 1}" ${done.includes(i) ? 'checked' : ''}
                    aria-label="${this._esc(t('help.stepDone', 'Step {n} is done: {what}', { n: i + 1, what: s.t }))}" ${this._act('helpStep', [g.id, i], { on: 'change' })}>
                <div><h3><label for="${id}">${s.t}</label></h3><div class="help-step-more"><p>${s.d}</p>
                    ${s.warn ? `<aside class="warn"><p>${s.warn}</p></aside>` : ''}
                    ${s.show || next ? `<div class="help-bar">
                        ${s.show ? `<button type="button" class="btn btn-secondary btn-sm" ${this._act('helpShow', [s.show, g.id])}><i aria-hidden="true" class="bi bi-cursor"></i> ${t('help.showMe', 'Show me where')}</button>` : ''}
                        ${next ? `<a class="btn btn-secondary btn-sm" href="#/help/${next.id}"><i aria-hidden="true" class="bi ${next.icon}"></i> ${next.t}</a>` : ''}</div>` : ''}</div></div></li>`;
        }).join('');
        return `<p class="help-lead">${t('help.need', 'You need:')} ${g.need.charAt(0).toLowerCase()}${g.need.slice(1)}.</p>
            <div class="help-prog" role="progressbar" aria-valuemin="0" aria-valuemax="${g.steps.length}" aria-valuenow="${done.length}" aria-label="${t('help.progress', 'Steps done')}"><i style="width:${done.length / g.steps.length * 100}%"></i></div>
            <ol class="help-steps">${steps}</ol>
            <p class="help-ok"><b>${t('help.okWhen', 'It worked when:')}</b> ${g.ok}</p>
            <div class="help-bar">${done.length ? `<button type="button" class="btn btn-ghost btn-sm" ${this._act('helpRestart', [g.id])}>${t('help.restart', 'Start over')}</button>` : ''}
                ${g.more.map(id => `<a class="btn btn-ghost btn-sm" href="#/help/${id}">${this._helpName(D, D.by[id])}</a>`).join('')}</div>`;
    },

    _helpChapter(D, s, panel) {
        const guides = D.guides.filter(g => g.more.includes(s.id)).slice(0, 2), kids = D.kids[s.id] || [];
        const page = this._HELP_PAGES.find(p => p[0].test(s.id));
        const toc = s.toc ? s.toc.map(([id, name]) => `<a href="#/help/${id}">${name}</a>`).join('') : '';
        return `<div class="help-bar">${guides.map(g => `<a class="btn btn-primary btn-sm" href="#/help/${g.id}"><i aria-hidden="true" class="bi bi-list-check"></i> ${g.t}, ${this.t('help.byStep', 'step by step')}</a>`).join('')}
                ${page && !panel ? `<a class="btn btn-secondary btn-sm" href="${page[1]}"><i aria-hidden="true" class="bi bi-box-arrow-up-right"></i> ${this.t('help.goTo', 'Open the page: {page}', { page: this.t(page[2], '') })}</a>` : ''}</div>
            ${toc ? `<details class="tech help-toc-fold"><summary>${this.t('help.onPage', 'On this page')}</summary>${toc}</details>` : ''}
            <div class="help-text">${s.h}</div>
            ${kids.length ? `<h3 class="help-h">${this.t('help.inChapter', 'In this chapter')}</h3><div class="help-rows">${kids.map(k => `<a class="help-row" href="#/help/${k.id}"><span><b>${this._esc(k.t)}</b></span></a>`).join('')}</div>` : ''}`;
    },

    // ── the page ─────────────────────────────────────────────────────────
    // what an address names: a chapter (or a place in it), a guide, a problem
    _helpKind(D, id) {
        const sec = String(id).split('--')[0];
        return !id ? 'home' : id === 'guides' || id === 'problems' ? id : D.guide[id] ? 'guide' : D.problem[id] ? 'problem' : D.by[sec] ? 'chapter' : '';
    },

    async openHelp(id = '') {
        this._helpId = id || '';
        this.navigateTo('help', { _opening: true, _fromRoute: true });
        if (this.currentPage !== 'help') return;           // something not saved held the page
        await this.renderHelpPage();
    },

    async renderHelpPage() {
        const box = document.getElementById('helpBox');
        if (!box) return;
        this.helpClose(false);
        let D;
        try { D = await this._helpLoad(); } catch (e) {
            box.innerHTML = `<h2 tabindex="-1">${this.t('nav.help', 'Help')}</h2><p class="help-lead" role="alert">${this.t('help.noText', 'The help text did not load.')} ${this._esc(e.message)}</p>
                <button type="button" class="btn btn-secondary btn-sm" data-action="renderHelpPage">${this.t('common.retry', 'Retry')}</button>`;
            return;
        }
        if (this.currentPage !== 'help') return;           // left while it loaded
        const id = this._helpId, kind = this._helpKind(D, id);
        if (!kind) {                                        // a chapter another language has, an old link
            this._helpId = '';
            this.showToast('info', this.t('help.noChapter', 'That chapter is not here'), this.t('help.noChapterMsg', 'Showing the start of the help instead.'));
            return this.renderHelpPage();
        }
        const sec = kind === 'chapter' ? id.split('--')[0] : '', cur = kind === 'guide' ? 'guides' : kind === 'problem' ? 'problems' : sec || kind;
        box.innerHTML = `<div class="help-side">
                ${kind === 'home' ? '' : this._helpFind('helpQ', this.t('help.search', 'Search the help'))}
                <button type="button" class="btn btn-secondary help-menu-btn" aria-expanded="false" aria-controls="helpTree" data-action="helpTree" data-with-el>${this.t('help.contents', 'Contents')} <i aria-hidden="true" class="bi bi-chevron-down"></i></button>
                ${this._helpTree(D, cur)}</div>
            <div class="help-main" id="helpMain">${this._helpBody(D, kind, sec || id)}</div><span class="sr-only" id="helpLive" role="status"></span>`;
        if (kind === 'problems' || kind === 'problem') { this._helpGroup = ''; this._helpProblems(); }
        const side = box.querySelector('.help-side'), at = side.querySelector('[aria-current]');
        if (at && side.scrollHeight > side.clientHeight) side.scrollTop = at.offsetTop - side.clientHeight / 2;
        if (this._helpPlace(id)) this._helpGoTo(box, id);
        box.onkeydown = e => this._helpKeys(e);
        // the address it is at already: the router has nothing to do, the search or the scroll has
        box.onclick = async e => {
            if (e.target.closest('a')?.getAttribute('href') !== location.hash || e.button || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
            e.preventDefault();
            const at = location.hash.slice(7);
            await this.renderHelpPage();
            this._routeAnnounce();
            if (!this._helpPlace(at)) this._routeTop();
        };
    },

    // an address with a place inside it: a paragraph, a problem
    _helpPlace(id) { return /--|-p\d+$/.test(id); },

    // after the router has put the page at its top
    _helpGoTo(box, id) {
        const el = box.querySelector(`[data-help-id="${CSS.escape(id)}"], [id="${CSS.escape(id)}"]`);
        if (!el) return;
        box.querySelectorAll('.help-here').forEach(x => x.classList.remove('help-here'));
        el.classList.add('help-here');
        const to = el.tagName === 'DETAILS' ? el.firstElementChild : el;
        if (to === el) el.tabIndex = -1; else el.open = true;
        setTimeout(() => { if (el.isConnected) { el.scrollIntoView({ block: 'start' }); to.focus({ preventScroll: true }); } }, 0);
    },

    // left: its ids are free for the panel
    _helpLeave() { const box = document.getElementById('helpBox'); if (box) box.innerHTML = ''; },

    _helpFind(id, words, big) {
        return `<div class="help-find${big ? ' big' : ''}"><i aria-hidden="true" class="bi bi-search"></i><input type="search" class="input" id="${id}" autocomplete="off"
            placeholder="${this._esc(words)}" aria-label="${this._esc(this.t('help.search', 'Search the help'))}" ${this._act(id === 'helpProbQ' ? '_helpProblems' : 'helpSearch', [], { on: 'input' })}></div>`;
    },

    _helpTree(D, cur) {
        const link = (id, name) => `<a href="#/help${id ? '/' + id : ''}"${cur === (id || 'home') ? ' aria-current="page"' : ''}>${name}</a>`;
        const top = D.by[cur]?.up || cur;
        return `<nav class="help-tree" id="helpTree" aria-label="${this.t('help.contents', 'Contents')}">
            ${link('', this.t('help.start', 'Start'))}${link('guides', this.t('help.guides', 'Step by step'))}${link('problems', this.t('help.wrong', 'Something is wrong'))}
            ${D.areas.map(a => `<details${a.s.includes(top) ? ' open' : ''}><summary><i aria-hidden="true" class="bi ${a.icon}"></i> ${a.t}</summary><div>
                ${a.s.map(id => link(id, this._esc(D.by[id].t)) + (id === top && D.kids[id] ? `<div>${D.kids[id].map(k => link(k.id, this._esc(k.t))).join('')}</div>` : '')).join('')}</div></details>`).join('')}</nav>`;
    },

    helpTree(btn) {
        const open = btn.closest('.help-side').classList.toggle('open');
        btn.setAttribute('aria-expanded', String(open));
    },

    _helpBody(D, kind, id) {
        const t = (k, d, p) => this.t(k, d, p), guides = `<div class="help-rows two">${D.guides.map(g => this._helpGuideRow(g)).join('')}</div>`;
        if (kind === 'home') return `<h2 tabindex="-1">${t('help.ask', 'What do you need help with?')}</h2>
            <p class="help-lead">${t('help.askLead', 'Write what you want to do, or the message you see on the screen.')}</p>
            ${this._helpFind('helpQ', t('help.eg', 'For example: meter on RS-485, line errors, 403'), true)}
            <div id="helpFound" hidden></div><div id="helpRest"><h3 class="help-h">${t('help.guides', 'Step by step')}</h3>${guides}
            <h3 class="help-h">${t('help.wrong', 'Something is wrong')}</h3>${D.common.map(p => this._helpProblem(D, D.problem[p])).join('')}
            <p class="help-bar"><a class="btn btn-secondary btn-sm" href="#/help/problems">${this.tn('help.allProblems', D.problems.length, 'All {n} problems and alarms')}</a></p>
            <h3 class="help-h">${t('help.areas', 'The manual, by subject')}</h3>
            <div class="help-rows two">${D.areas.map(a => `<a class="help-row" href="#/help/${a.s[0]}"><i aria-hidden="true" class="bi ${a.icon}"></i>
                <span><b>${a.t}</b><small>${a.s.slice(0, 3).map(x => this._esc(this._helpShort(D.by[x].t))).join(', ')}${a.s.length > 3 ? ' ' + t('help.andMore', 'and more') : ''}</small></span></a>`).join('')}</div></div>`;
        if (kind === 'guides') return `<h2 tabindex="-1">${t('help.guides', 'Step by step')}</h2>
            <p class="help-lead">${t('help.guidesLead', 'Tick the steps as you go. This browser remembers them, so you can go on later.')}</p>${guides}`;
        if (kind === 'problems' || kind === 'problem') return `<h2 tabindex="-1">${t('help.wrong', 'Something is wrong')}</h2>
            <p class="help-lead">${t('help.wrongLead', 'Paste the message, or write a few words of it.')}</p>
            ${this._helpFind('helpProbQ', t('help.wrongEg', 'For example: read latency'))}
            <div class="help-chips" role="group" aria-label="${t('help.which', 'Which problems')}">${['', ...new Set(D.problems.map(p => this._helpGroupOf(D, p)))].map(g =>
                `<button type="button" class="find-chip" aria-pressed="${!g}" ${this._act('helpProblemsOf', [g], { el: true })}>${this._esc(g || t('common.all', 'All'))}</button>`).join('')}</div>
            <p class="help-end" id="helpProbN" role="status"></p><div id="helpProbs"></div>`;
        if (kind === 'guide') return `<p class="help-crumb"><a href="#/help/guides">${t('help.guides', 'Step by step')}</a></p><h2 tabindex="-1">${D.guide[id].t}</h2>${this._helpGuide(D, D.guide[id])}`;
        const s = D.by[id], up = D.by[s.up], area = D.areas.find(a => a.s.includes(s.up || s.id)), i = D.order.indexOf(s.id);
        const near = (x, words, cls) => x ? `<a class="${cls}" href="#/help/${x.id}"><small>${words}</small>${this._helpName(D, x)}</a>` : '<span></span>';
        return `<div class="help-chap"><article><p class="help-crumb">${area ? area.t : ''}${up ? ` › <a href="#/help/${up.id}">${this._esc(up.t)}</a>` : ''}</p>
            <h2 tabindex="-1">${this._esc(s.t)}</h2>${this._helpChapter(D, s)}
            <nav class="help-near" aria-label="${t('help.nearby', 'Chapters before and after')}">${near(D.by[D.order[i - 1]], t('help.prev', 'Before'), 'prev')}${near(D.by[D.order[i + 1]], t('help.next', 'After'), 'next')}</nav></article>
            ${s.toc ? `<nav class="help-toc" aria-label="${t('help.onPage', 'On this page')}"><b>${t('help.onPage', 'On this page')}</b>${s.toc.map(([x, name]) => `<a href="#/help/${x}">${name}</a>`).join('')}</nav>` : ''}</div>`;
    },

    _helpGroupOf(D, p) {
        if (p.g) return this.t('help.alarmsOf', 'Alarms: {what}', { what: p.g });
        return p.s === 's19' ? this.t('general.title', 'General') : this._helpShort(D.by[D.by[p.s].up || p.s].t);
    },

    helpProblemsOf(group, btn) {
        this._helpGroup = group;
        btn.parentElement.querySelectorAll('button').forEach(b => b.setAttribute('aria-pressed', String(b === btn)));
        this._helpProblems();
    },

    _helpProblems() {
        const D = this._helpD, list = document.getElementById('helpProbs');
        if (!D || !list) return;
        const q = document.getElementById('helpProbQ').value.trim();
        const found = (q ? (this._helpSearch(D, q) || []).filter(r => r.d.kind === 'problem').map(r => D.problem[r.d.id]) : D.problems)
            .filter(p => !this._helpGroup || this._helpGroupOf(D, p) === this._helpGroup);
        document.getElementById('helpProbN').textContent = this.tn('help.nProblems', found.length, '{n} problems');
        list.innerHTML = found.map(p => this._helpProblem(D, p, q && found.length < 3)).join('')
            || `<p class="help-lead">${this.t('help.noProblem', 'No problem with these words. Try fewer of them.')}</p>`;
    },

    async helpSearch() {
        const D = this._helpD, input = document.getElementById('helpQ');
        if (!D || !input) return;
        const q = input.value.trim(), found = document.getElementById('helpFound'), main = document.getElementById('helpMain');
        if (found) {
            found.hidden = !q;
            document.getElementById('helpRest').hidden = !!q;
            found.innerHTML = q ? this._helpResults(D, q) : '';
        } else if (q) {
            main.innerHTML = this._helpResults(D, q);
        } else {                                            // emptied: the chapter that was there
            await this.renderHelpPage();
            document.getElementById('helpQ')?.focus();
        }
        const live = document.getElementById('helpLive');
        if (live) live.textContent = q ? document.querySelector('#helpMain [data-help-n]')?.textContent || '' : '';
    },

    _helpResults(D, q) {
        const all = this._helpSearch(D, q);
        if (!all) return `<p class="help-lead">${this.t('help.oneWord', 'Write at least one whole word.')}</p>`;
        const title = all.length ? this.tn('help.results', all.length, '{n} results') : this.t('help.nothing', 'Nothing for “{q}”', { q });
        const part = (kind, name, max) => {
            const hits = all.filter(r => r.d.kind === kind);
            const row = ({ d }) => `<a class="help-row" data-help-hit href="#/help/${d.id}"><span><b>${d.up ? `<span class="help-end">${this._esc(this._helpShort(d.up))} › </span>` : ''}${this._helpMarked(D, d.title, q)}</b>
                <small>${this._helpMarked(D, d.text, q, 170)}</small></span></a>`;
            return hits.length ? `<h4>${name} <span class="help-end">${hits.length}</span></h4><div class="help-rows">${hits.slice(0, max).map(row).join('')}</div>` : '';
        };
        return `<h3 class="help-h" data-help-n>${this._esc(title)}</h3>${all.length ? '' : `<p class="help-lead">${this.t('help.nothingTry', 'Try a single word, or the word written on the button.')}</p>`}
            ${part('guide', this.t('help.guides', 'Step by step'), 4)}${part('problem', this.t('help.problems', 'Problems and alarms'), 6)}${part('chapter', this.t('help.manual', 'In the manual'), 15)}`;
    },

    // ↑ ↓ walk the results from the search field, Enter opens one
    _helpKeys(e) {
        const field = e.target.id === 'helpQ';
        if (!(field && e.key === 'Enter') && !((field || e.target.matches('[data-help-hit]')) && ['ArrowDown', 'ArrowUp'].includes(e.key))) return;
        const hits = [...document.querySelectorAll('#helpMain [data-help-hit]')];
        if (!hits.length) return;
        e.preventDefault();
        if (e.key === 'Enter') { hits[0].click(); return; }
        const i = hits.indexOf(e.target) + (e.key === 'ArrowDown' ? 1 : -1);
        (i === -2 ? hits[hits.length - 1] : hits[i] || document.getElementById('helpQ')).focus();
    },

    // a step ticked, on the page or in the panel
    helpStep(id, i) {
        const now = new Set(this._helpDone(id));
        if (now.has(i)) now.delete(i); else now.add(i);
        this._helpDone(id, [...now].sort((a, b) => a - b));
        this._helpGuideAgain(id, `#helpStep-${i}`);
    },

    helpRestart(id) { this._helpDone(id, []); this._helpGuideAgain(id, '#helpStep-0'); },

    _helpGuideAgain(id, focus) {
        const D = this._helpD, panel = document.getElementById('helpPanel');
        const box = panel ? panel.querySelector('.help-panel-body') : document.getElementById('helpMain');
        if (!D || !box) return;
        const scroller = panel || this._scrollEl(), y = scroller.scrollTop;
        box.innerHTML = panel ? this._helpGuide(D, D.guide[id]) : this._helpBody(D, 'guide', id);
        scroller.scrollTop = y;
        box.querySelector(focus)?.focus({ preventScroll: true });
    },

    // ── the "?" of a page, and its panel ─────────────────────────────────
    _helpBtn(where) {
        return `<button type="button" class="help-q" ${this._act('openHelpPanel', [where])} aria-haspopup="dialog" data-i18n-aria="help.open" aria-label="${this._esc(this.t('help.open', 'Help for this page'))}"><i aria-hidden="true" class="bi bi-question-circle"></i></button>`;
    },

    // beside every title that is in the shell; again after a change of language is no harm
    _helpMark() {
        for (const [where, sel] of Object.entries(this._HELP_HEADS)) {
            const h = document.querySelector(sel);
            if (!h || h.dataset.help) continue;
            h.dataset.help = where;
            // a title that is itself translated is written whole: the "?" stays outside it
            h.insertAdjacentHTML(h.dataset.i18n ? 'afterend' : 'beforeend', this._helpBtn(where));
        }
        if (document.getElementById('helpPanel') && this._helpD?.lang !== this._lang) this._helpPanelDraw();
    },

    async openHelpPanel(where) {
        this._helpUnring();
        this._helpFrom = document.activeElement;
        this._helpStack = [{ where }];
        await this._helpPanelDraw(true);
    },

    async _helpPanelDraw(focus) {
        const t = (k, d, p) => this.t(k, d, p);
        let D;
        try { D = await this._helpLoad(); } catch (e) { this.showToast('error', t('help.noText', 'The help text did not load.'), e.message); return; }
        const at = this._helpStack?.[this._helpStack.length - 1];
        if (!at) return;
        let title, body, full = at.id || '';
        const kind = at.id ? this._helpKind(D, at.id) : '';
        if (kind === 'guide') { title = D.guide[at.id].t; body = this._helpGuide(D, D.guide[at.id]); }
        else if (kind === 'chapter') { const s = D.by[at.id.split('--')[0]]; title = this._esc(s.t); body = this._helpChapter(D, s, true); }
        else {
            const p = D.pages[at.where] || D.pages.dashboard;
            title = this._esc(p.t);
            body = `<p>${p.p}</p>
                ${p.g.length ? `<h3 class="help-h">${t('help.guides', 'Step by step')}</h3><div class="help-rows">${p.g.map(id => this._helpGuideRow(D.guide[id])).join('')}</div>` : ''}
                ${p.q.length ? `<h3 class="help-h">${t('help.wrong', 'Something is wrong')}</h3>${p.q.map(id => this._helpProblem(D, D.problem[id])).join('')}` : ''}
                <h3 class="help-h">${t('help.manual', 'In the manual')}</h3><div class="help-rows">${p.s.map(id => `<a class="help-row" href="#/help/${id}"><span><b>${this._helpName(D, D.by[id])}</b></span></a>`).join('')}</div>`;
        }
        let panel = document.getElementById('helpPanel');
        if (!panel) {
            panel = document.createElement('div');
            panel.id = 'helpPanel';
            panel.className = 'help-panel';
            panel.setAttribute('role', 'dialog');
            panel.setAttribute('aria-labelledby', 'helpPanelTitle');
            document.body.appendChild(panel);
            // a link to the help stays in the panel, the page behind stays where it is
            panel.addEventListener('click', e => {
                const a = e.target.closest('a[href^="#/help"]');
                if (!a || a.dataset.full !== undefined || e.button || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
                e.preventDefault();
                const id = a.getAttribute('href').slice(7), here = this._helpStack[this._helpStack.length - 1];
                if (here.id && here.id.split('--')[0] === id.split('--')[0]) { this._helpGoTo(panel, id); return; }
                here.y = panel.scrollTop;
                this._helpStack.push({ id });
                this._helpPanelDraw(true);
            });
        }
        panel.innerHTML = `<div class="help-panel-head">
                ${this._helpStack.length > 1 ? `<button type="button" class="btn btn-ghost btn-sm" data-action="helpPanelBack" aria-label="${t('common.back', 'Back')}"><i aria-hidden="true" class="bi bi-arrow-left"></i></button>` : ''}
                <h2 id="helpPanelTitle" tabindex="-1">${title}</h2>
                <a class="btn btn-ghost btn-sm" data-full href="#/help${full ? '/' + full : ''}" aria-label="${t('help.full', 'Open in the Help page')}" title="${t('help.full', 'Open in the Help page')}"><i aria-hidden="true" class="bi bi-arrows-angle-expand"></i></a>
                <button type="button" class="btn btn-ghost btn-sm" data-action="helpClose" aria-label="${t('common.close', 'Close')}"><i aria-hidden="true" class="bi bi-x-lg"></i></button></div>
            <div class="help-panel-body">${body}</div>`;
        panel.scrollTop = at.y || 0;
        if (at.id && at.id.includes('--')) this._helpGoTo(panel, at.id);
        if (focus) document.getElementById('helpPanelTitle').focus({ preventScroll: true });
        this._helpWireEsc();
    },

    _helpWireEsc() {
        if (this._helpEsc) return;
        this._helpEsc = e => {
            if (e.key !== 'Escape' || e.defaultPrevented || document.querySelector('.modal.active, .mbg-menu:not([hidden])')) return;
            if (document.getElementById('helpRing')) this._helpUnring(true); else this.helpClose();
        };
        document.addEventListener('keydown', this._helpEsc);
    },

    helpPanelBack() { this._helpStack.pop(); this._helpPanelDraw(true); },

    helpClose(focus = true) {
        const panel = document.getElementById('helpPanel');
        if (!panel) return;
        const held = panel.contains(document.activeElement);
        panel.remove();
        if (focus && held && this._helpFrom?.isConnected) this._helpFrom.focus({ preventScroll: true });
    },

    // ── "Show me where" ──────────────────────────────────────────────────
    async helpShow(what, guide) {
        const [hash, sel] = this._HELP_SHOW[what] || [];
        if (!hash) return;
        // the way back: the panel it was asked from, or the Help page
        this._helpBackTo = { guide, stack: document.getElementById('helpPanel') ? this._helpStack : null };
        this.helpClose(false);
        this._helpUnring();
        const turn = this._helpTurn;                        // another "show me", or the way back, ends this one
        if (location.hash !== hash) await this._routeFollow(hash);
        const seen = () => [...document.querySelectorAll(sel)].find(e => e.getClientRects().length);
        const there = () => location.hash.split('?')[0].split('/')[1] === hash.split('/')[1], asked = () => document.querySelector('.modal.active');
        let el = there() && !asked() && seen();
        for (let i = 0; !el && i < 40; i += asked() ? 0 : 1) {     // a question about what is not saved has all its time
            await new Promise(r => setTimeout(r, 100));
            if (turn !== this._helpTurn) return;
            if (i > 2 && !asked() && !there()) break;
            el = there() && !asked() && seen();
        }
        if (turn !== this._helpTurn) return;
        if (!el) {
            if (there()) this.showToast('info', this.t('help.showNone', 'It is not on the page now'),
                this.t('help.showNoneMsg', 'It may need the administrator role, or a device that is not added yet.'));
            this._helpPill();
            return;
        }
        this._helpWireEsc();
        el.scrollIntoView({ block: 'nearest', inline: 'nearest' });
        el.focus?.({ preventScroll: true });
        const words = this._helpD?.shows[what] || '';
        document.body.insertAdjacentHTML('beforeend', `<div id="helpRing" class="help-ring" aria-hidden="true"></div>
            <div id="helpSay" class="help-say" role="status"><p></p><button type="button" class="btn btn-primary btn-sm" data-action="helpBack">${this.t('help.back', 'Back to the guide')}</button></div>`);
        const ring = document.getElementById('helpRing'), say = document.getElementById('helpSay');
        setTimeout(() => { say.firstElementChild.innerHTML = words; if (ring.isConnected) place(); }, 30);   // written after it is there, or it is not read out
        let top = null;
        const place = e => {
            if (!el.isConnected || !el.getClientRects().length) el = seen();
            if (!el) { this._helpUnring(true); return; }
            let r = el.getBoundingClientRect();
            // pushed away by a page still filling in, not by a scroll: brought back
            if (!e && top !== null && r.top !== top && (r.top < 0 || r.top > innerHeight - 90)) { el.scrollIntoView({ block: 'center' }); r = el.getBoundingClientRect(); }
            top = r.top;
            const h = Math.min(r.height, innerHeight - Math.max(r.top, 0) - 90), w = say.offsetWidth;
            Object.assign(ring.style, { left: `${r.left}px`, top: `${r.top}px`, width: `${r.width}px`, height: `${Math.max(h, 24)}px` });
            const under = r.top + Math.max(h, 24) + 14, up = under + say.offsetHeight > innerHeight - 8;
            say.style.left = `${Math.max(8, Math.min(r.left + r.width / 2 - w / 2, innerWidth - w - 8))}px`;
            say.style.top = `${up ? Math.max(8, r.top - say.offsetHeight - 14) : under}px`;
        };
        place();
        const timer = setInterval(() => place(), 200), off = e => { if (!say.contains(e.target)) this._helpUnring(true); };
        document.addEventListener('scroll', place, true);
        setTimeout(() => document.addEventListener('click', off, true), 0);
        this._helpRingOff = () => { clearInterval(timer); document.removeEventListener('scroll', place, true); document.removeEventListener('click', off, true); };
    },

    // the ring goes at the first click; the way back to the guide stays, small
    _helpUnring(pill) {
        this._helpTurn = (this._helpTurn || 0) + 1;
        this._helpRingOff?.();
        this._helpRingOff = null;
        for (const id of ['helpRing', 'helpSay', 'helpPill']) document.getElementById(id)?.remove();
        if (pill) this._helpPill();
    },

    _helpPill() {
        const g = this._helpD?.guide[this._helpBackTo?.guide];
        document.getElementById('helpPill')?.remove();
        if (!g) return;
        document.body.insertAdjacentHTML('beforeend', `<div id="helpPill" class="help-pill"><button type="button" class="btn btn-sm" data-action="helpBack"><i aria-hidden="true" class="bi bi-list-check"></i> ${this.t('help.goOn', 'Guide')}: ${g.t}</button>
            <button type="button" class="btn btn-sm" data-action="helpPillClose" aria-label="${this.t('common.close', 'Close')}"><i aria-hidden="true" class="bi bi-x-lg"></i></button></div>`);
    },

    helpPillClose() { document.getElementById('helpPill')?.remove(); this._helpBackTo = null; },

    async helpBack() {
        const to = this._helpBackTo;
        this._helpUnring();
        this._helpBackTo = null;
        if (!to) return;
        if (to.stack) { this._helpStack = to.stack; await this._helpPanelDraw(true); return; }
        await this._routeFollow('#/help/' + to.guide);
    },
});
