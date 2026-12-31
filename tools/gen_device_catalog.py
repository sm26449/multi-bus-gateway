#!/usr/bin/env python3
# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.
#
"""Generate docs/device-catalog.md from the bundled device templates.

Single source of truth = multibus/device_templates/*.json. This tool renders a
human-readable reference (register maps + provenance) so we always have the
maps and their sources on hand. Re-run after adding or editing any template:

    python tools/gen_device_catalog.py

The register tables are derived from the JSON; the narrative/provenance comes
from each template's `description` + `source_document`. Huge built-in maps
(e.g. the Janitza primary) are summarised, not dumped row-by-row.
"""
from __future__ import annotations

import json
import os
from glob import glob

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
TPL_DIR = os.path.join(ROOT, "multibus", "device_templates")
OUT = os.path.join(ROOT, "docs", "device-catalog.md")

# Above this register count we summarise instead of dumping every row.
DUMP_LIMIT = 200
# Render the primary Janitza built-in first, then the rest alphabetically.
PRIMARY_ID = "janitza_umg512_pro"

FC_BY_TYPE = {"holding": "FC03 (read holding registers)",
              "input": "FC04 (read input registers)",
              "coil": "FC01 (read coils)",
              "discrete": "FC02 (read discrete inputs)"}
ORDER_LABEL = {"big": "big-endian, high word first (ABCD)",
               "little": "little-endian, low word first (CDAB / word-swapped)",
               "badc": "byte-swapped (BADC)",
               "dcba": "full little-endian (DCBA)"}


def _load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)["device_template"]


def _fc_summary(regs):
    kinds = sorted({r.get("register_type", "holding") for r in regs})
    return ", ".join(FC_BY_TYPE.get(k, k) for k in kinds) or FC_BY_TYPE["holding"]


def _transport(tpl):
    """The map's transport, decided like the app does (device_template.
    template_transport): declared transports first, else the register shape."""
    tr = [str(x).lower() for x in ((tpl.get("protocol") or {}).get("transports") or [])]
    regs = tpl.get("registers", [])
    if "mqtt" in tr or (not tr and any(r.get("topic") for r in regs)):
        return "mqtt"
    if any(x in ("can", "can_tap") for x in tr) or (not tr and any(r.get("can_id") for r in regs)):
        return "can"
    if "rtu_tap" in tr:
        return "rtu_tap"
    if any(x.startswith("seplos_v2") for x in tr):
        return "seplos_v2"
    if any(x in ("tcp", "rtu", "rtu-tcp") for x in tr):
        return "modbus"
    if "http" in tr or (regs and all(r.get("json_path") for r in regs)):
        return "http"
    return "modbus"


def _transport_long(tpl):
    regs = tpl.get("registers", [])
    bo = (tpl.get("protocol", {}) or {}).get("byte_order", "big")
    kind = _transport(tpl)
    if kind == "http":
        return "HTTP/JSON — values by `json_path`"
    if kind == "mqtt":
        return "MQTT — values by `json_path` from the subscribed payload"
    if kind == "can":
        br = (tpl.get("protocol", {}) or {}).get("bitrate")
        return ("CAN **listen-only** — signals by frame id and bits, DBC semantics"
                + (f" · {br // 1000} kbit/s" if br else ""))
    if kind == "seplos_v2":
        how = ("**listen only** (the inter-pack tap)" if (tpl.get("protocol") or {}).get("listen_only")
               else "poll or listen")
        return (f"Seplos V2 ASCII protocol (read-only; {how}) — rows read the "
                f"driver's fixed virtual input map · byte order **{ORDER_LABEL.get(bo, bo)}**")
    fc = _fc_summary(regs)
    pre = "Modbus RTU **listen-only tap** (decodes another master's exchanges): " if kind == "rtu_tap" else ""
    return f"{pre}{fc} · byte order **{ORDER_LABEL.get(bo, bo)}**"


def _transport_short(tpl):
    regs = tpl.get("registers", [])
    bo = (tpl.get("protocol", {}) or {}).get("byte_order", "big")
    kind = _transport(tpl)
    if kind == "http":
        return "HTTP/JSON"
    if kind == "mqtt":
        return "MQTT"
    if kind == "seplos_v2":
        return "Seplos V2 ASCII (virtual map)"
    if kind == "can":
        return "CAN (listen-only)"
    fcs = "+".join(FC_BY_TYPE.get(k, k).split(" ")[0]
                   for k in sorted({r.get("register_type", "holding") for r in regs})) or "FC03"
    return f"{'RTU tap ' if kind == 'rtu_tap' else ''}{fcs} / {bo}"


def _reg_table(regs):
    rows = ["| Address (dec / hex) | Name | Description | Type | Scale | Unit | Poll |",
            "|---|---|---|---|---|---|---|"]
    for r in sorted(regs, key=lambda x: (x.get("register_type", "holding"), x["address"])):
        addr = r["address"]
        rows.append("| {dec} / 0x{hx:04X} | `{name}` | {label} | {dt} | {sc} | {unit} | {pg} |".format(
            dec=addr, hx=addr, name=r.get("name", ""), label=r.get("label", ""),
            dt=r.get("data_type", ""), sc=r.get("scale", 1),
            unit=(r.get("unit") or "—"), pg=r.get("poll_group", "")))
    return "\n".join(rows)


def _can_table(regs):
    rows = ["| CAN id | Bits (start+length, order) | Name | Description | Type | Scale | Unit |",
            "|---|---|---|---|---|---|---|"]

    def cid(r):
        v = r.get("can_id")
        return int(v, 0) if isinstance(v, str) else int(v)
    for r in sorted(regs, key=lambda x: (cid(x), x.get("start_bit", 0))):
        rows.append("| 0x{id:X}{ext} | {sb}+{bl} {bo} | `{name}` | {label} | {dt} | {sc} | {unit} |".format(
            id=cid(r), ext=" (29-bit)" if r.get("can_id_extended") else "",
            sb=r.get("start_bit"), bl=r.get("bit_length"), bo=r.get("byte_order", "little"),
            name=r.get("name", ""), label=r.get("label", ""), dt=r.get("data_type", ""),
            sc=r.get("scale", 1), unit=(r.get("unit") or "—")))
    return "\n".join(rows)


def _section(tpl):
    regs = tpl.get("registers", [])
    lines = []
    lines.append(f"## {tpl.get('name', tpl['id'])}")
    lines.append("")
    meta = [f"**id** `{tpl['id']}`", f"**vendor** {tpl.get('vendor', '—')}",
            f"**model** {tpl.get('model', '—')}", f"**version** {tpl.get('version', '—')}",
            f"**registers** {len(regs)}"]
    lines.append(" · ".join(meta))
    lines.append("")
    if tpl.get("maturity") == "preview":
        lines.append("- **Preview, untested:** made from published register maps, not yet tried on a device")
    lines.append(f"- **Transport:** {_transport_long(tpl)}")
    if tpl.get("source_document"):
        lines.append(f"- **Source / provenance:** {tpl['source_document']}")
    if tpl.get("description"):
        lines.append("")
        lines.append(f"> {tpl['description']}")
    lines.append("")
    if len(regs) > DUMP_LIMIT:
        cats = {}
        for r in regs:
            cats[r.get("category", "?")] = cats.get(r.get("category", "?"), 0) + 1
        top = ", ".join(f"{k} ({v})" for k, v in sorted(cats.items(), key=lambda kv: -kv[1])[:10])
        lines.append(f"_Large built-in map ({len(regs)} registers) — not dumped here._ "
                     f"Categories: {top}.")
    elif _transport(tpl) == "can":
        lines.append(_can_table(regs))
    else:
        lines.append(_reg_table(regs))
    calcs = tpl.get("calculated") or []
    if calcs:
        lines.append("")
        lines.append("**Derived measurements** — computed from the registers "
                     "above and seeded into every device made from this "
                     "template, so each unit publishes them identically.")
        lines.append("")
        lines.append("| Name | MQTT topic | Formula | Decoded |")
        lines.append("|---|---|---|---|")
        for c in calcs:
            enum = c.get("enum") or {}
            decoded = (f"{len(enum)} states" if enum else "—")
            lines.append("| `{n}` | `{t}` | `{e}` | {d} |".format(
                n=c.get("name", ""), t=c.get("topic", "") or c.get("name", ""),
                e=str(c.get("expr", "")).replace("|", "\\|"), d=decoded))
    for key, comp in (tpl.get("components") or {}).items():
        lines.append("")
        lines.append(f"### Component `{key}` — {comp.get('name', key)}")
        lines.append("")
        lines.append(f"Added to a device of this template any number of times, by instance "
                     f"(`{{instance}}` in its topics), and read through that device's "
                     f"connection. Its own template id is `{tpl['id']}:{key}`.")
        if comp.get("description"):
            lines.append("")
            lines.append(f"> {comp['description']}")
        inst = comp.get("instance") or {}
        if inst.get("hint"):
            lines.append("")
            lines.append(f"- **{inst.get('label') or 'Instance'}:** {inst['hint']}")
        if (comp.get("discover") or {}).get("topic"):
            lines.append(f"- **Found on the device** through `{comp['discover']['topic']}`.")
        lines.append("")
        lines.append(_reg_table(comp.get("registers") or []))
        ccalcs = comp.get("calculated") or []
        if ccalcs:
            lines.append("")
            lines.append("| Derived | MQTT topic | Formula |")
            lines.append("|---|---|---|")
            for c in ccalcs:
                lines.append("| `{n}` | `{t}` | `{e}` |".format(
                    n=c.get("name", ""), t=c.get("topic", "") or c.get("name", ""),
                    e=str(c.get("expr", "")).replace("|", "\\|")))
    lines.append("")
    return "\n".join(lines)


def main():
    paths = sorted(glob(os.path.join(TPL_DIR, "*.json")))
    tpls = {}
    for p in paths:
        try:
            t = _load(p)
            tpls[t["id"]] = t
        except Exception as e:  # pragma: no cover - defensive
            print(f"skip {p}: {e}")
    ordered = ([tpls[PRIMARY_ID]] if PRIMARY_ID in tpls else []) + \
              [tpls[k] for k in sorted(tpls) if k != PRIMARY_ID]

    out = []
    out.append("# Device catalog — bundled register maps & provenance")
    out.append("")
    out.append("> **Generated** by `tools/gen_device_catalog.py` from "
               "`multibus/device_templates/*.json`. Do not edit by hand — "
               "re-run the generator after changing a template.")
    out.append("")
    out.append("Every built-in device map, with its Modbus transport (function code + "
               "byte/word order), the exact register table, and the **source it was "
               "verified against**. We do not fabricate maps — each entry cites its "
               "provenance. **Confidence varies by entry:** some are *vendor-verified* "
               "(confirmed against the manufacturer manual or a field-tested driver — "
               "e.g. ABB B23 vs the ABB manual, Schneider iEM3000 vs volkszaehler/mbmd, "
               "Carlo Gavazzi EM24 vs Victron), while others are *community-sourced* and "
               "their description says to verify against your specific unit's manual "
               "before billing-grade use (e.g. the Eastron SDM entries). Read each "
               "entry's Source line. `scale` is a divisor — engineering value = raw / scale.")
    out.append("")
    out.append(f"**{len(ordered)} device maps.**")
    out.append("")
    out.append("| Map | Vendor | Model | Registers | Transport |")
    out.append("|---|---|---|---|---|")
    for t in ordered:
        regs = t.get("registers", [])
        out.append(f"| [{t.get('name', t['id'])}](#{_anchor(t.get('name', t['id']))}) "
                   f"| {t.get('vendor', '—')} | {t.get('model', '—')} | {len(regs)} "
                   f"| {_transport_short(t)} |")
    out.append("")
    out.append("---")
    out.append("")
    for t in ordered:
        out.append(_section(t))
    with open(OUT, "w", encoding="utf-8") as f:
        f.write("\n".join(out).rstrip() + "\n")
    print(f"wrote {OUT} ({len(ordered)} devices)")


def _anchor(title):
    return "".join(c for c in title.lower().replace(" ", "-") if c.isalnum() or c == "-")


if __name__ == "__main__":
    main()
