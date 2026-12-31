/* Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
 * Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>
 * SPDX-License-Identifier: AGPL-3.0-or-later
 */
/* First in <head>: a page that lost one of its files is not left half alive (UI-BOOT-1).
 * A browser drops what it is loading when the network changes (a phone going from Wi-Fi to
 * mobile data): one script missing and the shell stands there with menus that do nothing.
 * The page is loaded again by itself, twice at most, then it says so. No other script and no
 * language file can be counted on here, so its two sentences live in this file.
 * Here too the words and the sign-in state are asked for, beside the scripts and not after
 * them: on a phone's connection that is a second or more (MF-7). app-core and app-auth read
 * window.mbgAhead once, and ask again themselves when it holds nothing. */
(function () {
    'use strict';
    var KEY = 'mbg-boot-again', lost = [];

    function count(n) {
        try {
            if (n === undefined) return +sessionStorage.getItem(KEY) || 0;
            sessionStorage.setItem(KEY, String(n));
            return n;
        } catch (e) { return 2; }                // cannot count: never reload by itself
    }

    function say() {
        var ro = (function () { try { return localStorage.getItem('mbg-lang') || navigator.language; } catch (e) { return ''; } })().slice(0, 2) === 'ro';
        var box = document.createElement('div'), text = document.createElement('span'), again = document.createElement('button');
        box.className = 'boot-lost';
        box.setAttribute('role', 'alert');
        text.textContent = ro ? 'Pagina nu s-a încărcat întreagă: legătura s-a întrerupt.' : 'The page did not load whole: the connection was interrupted.';
        again.type = 'button';
        again.className = 'btn btn-primary btn-sm';
        again.textContent = ro ? 'Încarcă din nou' : 'Load again';
        again.addEventListener('click', function () { count(0); location.reload(); });
        box.appendChild(text);
        box.appendChild(again);
        document.body.appendChild(box);
    }

    function settle() {
        if (!lost.length) { count(0); return; }
        if (navigator.onLine === false) { say(); window.addEventListener('online', function () { location.reload(); }); return; }
        var n = count();
        if (n >= 2) { say(); return; }
        count(n + 1);
        setTimeout(function () { location.reload(); }, 400 + 1200 * n);
    }

    // a file that did not arrive: the event does not bubble, it is caught on its way down
    window.addEventListener('error', function (e) {
        var el = e.target, url = el && (el.src || el.href);
        if (document.readyState !== 'complete' && el && /^(SCRIPT|LINK)$/.test(el.tagName) && /\/static\/(js|css|vendor)\//.test(url || '')) lost.push(url);
    }, true);
    window.addEventListener('load', settle);

    function ask(url, ms) {
        var stop = window.AbortSignal && AbortSignal.timeout ? AbortSignal.timeout(ms) : null;
        return fetch(url, { signal: stop }).then(function (r) { return r.ok ? r.json() : null; }).catch(function () { return null; });
    }
    var meta = document.querySelector('meta[name="mbg-build"]'), lang = '';
    try { lang = localStorage.getItem('mbg-lang') || ''; } catch (e) { /* a private window */ }
    if (!/^[a-z]{2,8}$/.test(lang)) lang = 'en';
    window.mbgAhead = {
        lang: lang,
        words: ask('/api/languages/' + lang + '?whole=1' + (meta && meta.content ? '&v=' + meta.content : ''), 20000),
        langs: ask('/api/languages', 8000),
        auth: ask('/api/auth/status', 8000)
    };
})();
