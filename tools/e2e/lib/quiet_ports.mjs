// Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
// Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
//
// The two halves of quiet_chromium.sh's way to the gateway: "out" listens on a unix socket
// per port and calls the host's 127.0.0.1; "in" listens on 127.0.0.1 and calls the socket.
//   node quiet_ports.mjs in|out DIR PORT…
import net from 'net';
import { writeFileSync } from 'fs';

const [side, dir, ...ports] = process.argv.slice(2);
let left = ports.length;
for (const port of ports) {
  const sock = `${dir}/${port}.sock`, here = { host: '127.0.0.1', port: +port };
  net.createServer({ allowHalfOpen: true }, a => {
    const b = net.connect({ allowHalfOpen: true, ...(side === 'out' ? here : { path: sock }) });
    a.pipe(b); b.pipe(a);
    for (const [x, y] of [[a, b], [b, a]]) { x.on('error', () => y.destroy()); x.on('close', () => y.destroy()); }
  }).listen(side === 'out' ? sock : here, () => { if (side === 'in' && !--left) writeFileSync(`${dir}/ready`, ''); });
}
