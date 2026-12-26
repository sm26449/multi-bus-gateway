# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""What every listen-only reader does the same way, whatever it decodes (rtu_tap, seplos_v2)."""
import socket


def open_quiet_serial(path: str, *, baudrate: int, parity: str, stopbits, bytesize: int, timeout: float):
    """A serial port that never drives the bus: RTS and DTR are set low BEFORE it opens, so an
    adapter whose driver-enable follows RTS stays a listener (SV2-13, AUD-ACQ-1)."""
    import serial
    s = serial.Serial(baudrate=baudrate, parity=parity, stopbits=stopbits, bytesize=bytesize, timeout=timeout)
    s.rts = False
    s.dtr = False
    s.port = path
    s.open()
    return s


def notice_a_dead_peer(sock: socket.socket) -> None:
    """A listener sends nothing, so a bridge that lost power looks like a quiet bus for ever. The
    kernel asks after 30 s of silence and gives the connection up a minute later (AUD-ACQ-2)."""
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
        for name, value in (('TCP_KEEPIDLE', 30), ('TCP_KEEPINTVL', 10), ('TCP_KEEPCNT', 3)):
            if hasattr(socket, name):
                sock.setsockopt(socket.IPPROTO_TCP, getattr(socket, name), value)
    except (OSError, AttributeError):          # not a TCP socket (a test's fake)
        pass


def quiet(e: Exception) -> bool:
    """A read that timed out on a quiet bus — not the kernel giving the connection up: that ETIMEDOUT
    is the same exception class, and carries its errno."""
    return getattr(e, 'errno', None) is None
