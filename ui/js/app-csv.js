// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>
//
// csv — augments JanitzaMonitor.prototype
//
// History and energy saved as a CSV file (ADR-0091): what to save is asked in
// a dialog; the server makes the file, a refusal is said in the dialog.

Object.assign(JanitzaMonitor.prototype, {

    // the form the file takes; the first is what this language's spreadsheet opens
    _csvFormats() {
        const all = [
            { value: 'excel_comma', label: this.t('csv.excelComma', 'Spreadsheet (12,5)') },
            { value: 'excel', label: this.t('csv.excel', 'Spreadsheet (12.5)') },
            { value: 'csv', label: this.t('csv.programs', 'For programs (ISO times)') },
        ];
        return (1.5).toLocaleString(this._loc()).includes(',') ? all : [all[1], all[0], all[2]];
    },

    _csvField() {
        return { name: 'format', kind: 'select', label: this.t('csv.format', 'File for'), options: this._csvFormats() };
    },

    async openHistoryCsv() {
        const names = (this.histSelected || []).slice();
        if (!names.length) {
            this.showToast('info', this.t('csv.histTitle', 'Save the history'), this.t('history.pickHint', 'Click measurements in the list to add them to the chart.'));
            return;
        }
        const range = document.getElementById('histRange'), every = document.getElementById('histEvery');
        const said = names.map(n => this._labelWord(((this._histRegMeta || {})[n] || {}).label || n, n));
        const device = this._viewDeviceQS('&');              // the one the measurements were picked on
        await this.askValues({
            title: this.t('csv.histTitle', 'Save the history'),
            message: said.join(', '),
            confirmLabel: this.t('csv.save', 'Save the file'),
            fields: [
                { name: 'from', kind: 'date', required: false, label: this.t('csv.from', 'From day'),
                    hint: this.t('csv.fromHint', 'Empty: the period on the chart ({range})', { range: range?.selectedOptions[0]?.textContent.trim() || '' }) },
                { name: 'to', kind: 'date', required: false, label: this.t('csv.to', 'To day, included'),
                    hint: this.t('csv.toHint', 'Empty: until now'),
                    validate: (v, o) => (v && !o.from ? this.t('csv.fromFirst', 'Choose the first day too')
                        : v && v < o.from ? this.t('csv.order', 'It is before the first day') : '') },
                { name: 'every', kind: 'select', label: this.t('csv.every', 'One row every'), initial: every?.value || '5m',
                    options: [...(every?.options || [])].map(o => ({ value: o.value, label: o.textContent.trim() })) },
                { name: 'fn', kind: 'select', label: this.t('csv.values', 'Values'), options: [
                    { value: 'mean', label: this.t('csv.mean', 'Average') },
                    { value: 'all', label: this.t('csv.all', 'Average, lowest and highest') },
                    { value: 'last', label: this.t('csv.last', 'Last value read') }] },
                this._csvField(),
            ],
            stop: () => this._csvStop?.abort(),
            submit: (v) => this._saveCsv('/api/history.csv?' + names.map(n => 'name=' + encodeURIComponent(n)).join('&')
                + `&start=${encodeURIComponent(v.from || range?.value || '-6h')}${v.from && v.to ? '&stop=' + v.to : ''}`
                + `&every=${v.every}&fn=${v.fn}&format=${v.format}${device}`),
        });
    },

    async openEnergyCsv() {
        const month = document.getElementById('energyMonth')?.value || '';
        if (!month) {
            this.showToast('info', this.t('csv.energyTitle', 'Save the energy'), this.t('energy.pickMonth', 'Choose a month.'));
            return;
        }
        const [y, m] = month.split('-').map(Number);
        const said = new Date(y, m - 1, 1).toLocaleDateString(this._loc(), { month: 'long', year: 'numeric' });
        const device = this._viewDeviceQS('&');
        await this.askValues({
            title: this.t('csv.energyTitle', 'Save the energy'),
            confirmLabel: this.t('csv.save', 'Save the file'),
            fields: [
                { name: 'what', kind: 'select', label: this.t('csv.what', 'What to save'), options: [
                    { value: `&month=${m}&by=day`, label: this.t('csv.monthDays', '{month}, day by day', { month: said }) },
                    { value: '&by=day', label: this.t('csv.yearDays', '{year}, day by day', { year: y }) },
                    { value: '&by=month', label: this.t('csv.yearMonths', '{year}, month by month', { year: y }) }] },
                this._csvField(),
            ],
            stop: () => this._csvStop?.abort(),
            submit: (v) => this._saveCsv(`/api/energy.csv?year=${y}${v.what}&format=${v.format}${device}`),
        });
    },

    // fetched, not linked: a refusal is said, and a file that broke off half way is never saved
    async _saveCsv(url) {
        let blob, name;
        const stop = this._csvStop = new AbortController();
        try {
            const r = await fetch(url, { signal: stop.signal });
            if (!r.ok) return this._csvWhy(r, await r.json().catch(() => ({})));
            name = (/filename="([^"]+)"/.exec(r.headers.get('Content-Disposition') || '') || [])[1] || 'multibus.csv';
            blob = await r.blob();
        } catch (e) {
            if (stop.signal.aborted) return this.t('csv.stopped', 'Stopped. Nothing was saved.');
            return this.t('csv.broken', 'The file did not arrive whole, so it was not saved. Try again, or ask for a shorter period.');
        }
        const a = document.createElement('a');
        a.href = URL.createObjectURL(blob);
        a.download = name;
        document.body.appendChild(a); a.click(); a.remove();
        setTimeout(() => URL.revokeObjectURL(a.href), 60000);
        this.showToast('success', this.t('csv.saved', 'File saved'), name);
        return null;
    },

    _csvWhy(r, d) {
        const det = (d && d.detail) || {};
        if (r.status === 503) return this.t('history.notConfigured', 'InfluxDB is not configured.');
        if (det.code === 'too_many') return this.t('csv.tooMany', '{rows} rows are too many, at most {limit} in a file. Choose a shorter period or a longer step.',
            { rows: Number(det.rows).toLocaleString(this._loc()), limit: Number(det.limit).toLocaleString(this._loc()) });
        if (det.code === 'too_much') return this.t('csv.tooMuch', '{points} stored values would have to be read, at most {limit} for one file. Choose a shorter period or fewer measurements.',
            { points: Number(det.points).toLocaleString(this._loc()), limit: Number(det.limit).toLocaleString(this._loc()) });
        if (det.code === 'names') return this.t('csv.tooManyNames', 'At most {limit} measurements in a file. Remove some from the chart.', { limit: det.limit });
        if (det.code === 'empty') return this.t('csv.emptyRange', 'Nothing in this period: it has not begun yet.');
        if (det.code === 'no_counters') return this.t('csv.noCounters', 'This device has no energy counter to save.');
        if (det.code === 'unknown') return this.t('csv.unknown', 'No history is kept any more of: {names}', { names: (det.names || []).join(', ') });
        return this._respError(r, d);
    },
});
