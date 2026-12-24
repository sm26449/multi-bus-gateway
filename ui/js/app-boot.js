/* Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
 * Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>
 * SPDX-License-Identifier: AGPL-3.0-or-later
 */
// boot: instantiate the app


// Initialize app
document.addEventListener('DOMContentLoaded', () => {
    window.app = new JanitzaMonitor();
    // 1,5 in a number field is 1.5, never 15 (ADR-0064); dialogs drawn later included
    document.addEventListener('beforeinput', e => window.app._numComma(e), true);
    // a device write refused because the device changed elsewhere (ADR-0030)
    if (window.DeviceStore) window.DeviceStore.onConflict = c => window.app._ddvOnConflict(c);
    if (window.DeviceStore) window.DeviceStore.onLeases = det => window.app._leaseAsk(det);
});
