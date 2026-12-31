# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Enum / bitfield decode — turn a raw status register into meaning.

Many registers are not measurements but **state**: an inverter operating state
(``4`` → ``MPPT``, ``7`` → ``Fault``), or a packed **status word** where each
bit is a flag (``0b1101`` → ``overvoltage, overcurrent, overtemp``). Served raw
they are useless to a human, to Home Assistant, and to the threshold engine.

Both decoders are pure and take the raw integer plus a map declared on the
register (``enum`` / ``bits``), returning a **string** that flows to MQTT /
InfluxDB / HA exactly like the existing string registers. A status word with
packed sub-fields is handled by ``mask`` + ``shift`` (extract ``(raw & mask) >>
shift`` before the enum lookup).
"""
from __future__ import annotations

import math
import re
from typing import Any, Dict, Optional


def _int_keys(m: Dict) -> Dict[int, str]:
    """Normalize a JSON-sourced map (string keys) to ``{int: str}``; entries
    whose key is not an integer are dropped rather than raising."""
    out: Dict[int, str] = {}
    for k, v in (m or {}).items():
        try:
            out[int(k)] = str(v)
        except (TypeError, ValueError):
            continue
    return out


def _extract(raw: int, mask: Optional[int], shift: int) -> int:
    v = int(raw)
    if mask is not None:
        v &= int(mask)
    if shift:
        v >>= int(shift)
    return v


def decode_enum(value: Any, enum_map: Dict, *, mask: Optional[int] = None,
                shift: int = 0, unknown: Optional[str] = None) -> Optional[str]:
    """Map a raw integer to its label. An unmapped value returns ``unknown`` if
    given, else ``"unknown (<n>)"`` — never silently wrong, and never the bare
    number (which would read as a measurement downstream)."""
    try:
        code = _extract(value, mask, shift)
    except (TypeError, ValueError):
        return None
    label = _int_keys(enum_map).get(code)
    if label is not None:
        return label
    return unknown if unknown is not None else f"unknown ({code})"


def decode_bits(value: Any, bit_map: Dict, *, glue: str = ", ",
                none_label: str = "") -> Optional[str]:
    """Expand a status word to the ``glue``-joined names of its set bits, in bit
    order. No bit set → ``none_label`` (default ``""``, i.e. the healthy/idle
    state). Keys are bit positions (``0`` = LSB)."""
    try:
        v = int(value)
    except (TypeError, ValueError):
        return None
    names = _int_keys(bit_map)
    active = [names[bit] for bit in sorted(names) if v & (1 << bit)]
    return glue.join(active) if active else none_label


# ── format: a number shown the way people write it (DEYE-FMT-1) ─────────────

FORMATS = ('hhmm',)                    # hour * 100 + minute, as a clock time
_CLOCK = re.compile(r'\s*(\d{1,2}):([0-5]\d)\s*')


class FormattedNumber(str):
    """The text of a formatted register ("05:55") with the number it came from
    (``.number``, 555). People, MQTT and the API get the text; whoever counts
    (a formula, a rule, a threshold, InfluxDB) takes ``numeric_value``, so a
    register that gains a format stays the number it was for them."""

    number: float

    def __new__(cls, text: str, number: float):
        self = super().__new__(cls, text)
        self.number = number
        return self

    def __getnewargs__(self):
        return str(self), self.number


def numeric_value(value: Any) -> Any:
    """The number behind a formatted text; any other value as it is."""
    return value.number if isinstance(value, FormattedNumber) else value


def num_field(value: Any) -> Dict[str, float]:
    """``{"num": 555}`` for a formatted "05:55", nothing for any other value: what a
    payload adds beside ``value``, so the browser counts with the number (HHMM-5)."""
    return {"num": value.number} if isinstance(value, FormattedNumber) else {}


def with_nums(values: Dict) -> Dict:
    """A copy of a live store (or a part of it) with ``num_field`` in each entry."""
    return {k: {**e, **num_field(e.get("value"))} for k, e in dict(values).items()}


def decode_hhmm(value: Any) -> Optional[FormattedNumber]:
    """555 → "05:55", 2400 → "24:00". What is no time of day is shown as the
    number it is, never hidden."""
    try:
        n = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(n):
        return None
    if not n.is_integer():
        return FormattedNumber(str(n), n)
    whole = int(n)
    h, m = divmod(whole, 100)
    good = whole == 2400 or (0 <= h <= 23 and m <= 59)
    return FormattedNumber(f"{h:02d}:{m:02d}" if good else str(whole), whole)


def parse_hhmm(value: Any) -> Any:
    """"05:55" → 555, "24:00" → 2400; anything else unchanged, for the caller
    to take as a number or refuse."""
    got = _CLOCK.fullmatch(value) if isinstance(value, str) else None
    if got is None:
        return value
    n = int(got[1]) * 100 + int(got[2])
    return n if n <= 2400 else value


def format_of(reg) -> str:
    """The register's ``format``, when it is one this gateway knows."""
    f = reg.get('format') if isinstance(reg, dict) else getattr(reg, 'format', None)
    return f if isinstance(f, str) and f in FORMATS else ''


def written_value(value: Any, reg) -> Any:
    """What a person or a program writes to a register, as its number: a
    formatted one takes its own text ("05:55") beside the plain number."""
    return parse_hhmm(value) if format_of(reg) else value


def decode_register(value: Any, reg) -> Any:
    """Apply whatever decode a register declares (``enum``, then ``bits``, then ``format``);
    return the value unchanged when neither is set or the value is missing.
    ``reg`` may be a dataclass or a dict-like — attributes are read defensively
    so this is safe on the poll path."""
    if value is None:
        return None

    def _f(name):
        if isinstance(reg, dict):
            return reg.get(name)
        return getattr(reg, name, None)

    enum_map = _f("enum")
    if enum_map:
        return decode_enum(value, enum_map, mask=_f("mask"), shift=_f("shift") or 0)
    bit_map = _f("bits")
    if bit_map:
        return decode_bits(value, bit_map)
    if format_of(reg):
        return decode_hhmm(value)
    return value


def is_textual(reg) -> bool:
    """True if the register decodes to text (enum/bits/format) — used to keep an
    invalid numeric HA state_class/device_class off a state sensor."""
    if isinstance(reg, dict):
        return bool(reg.get("enum") or reg.get("bits") or format_of(reg))
    return bool(getattr(reg, "enum", None) or getattr(reg, "bits", None) or format_of(reg))


# ── the ONE wire→value correction pipeline ───────────────────────────────────

def is_sentinel_value(value, data_type: str, nan) -> bool:
    """Not-available sentinel test, shared across transports — the same
    semantics as the Modbus parser (``nan`` is True → the standard sentinel
    for the type, a number, or a list of values)."""
    from .register_parser import RegisterParser
    if nan is True:
        s = RegisterParser._NOT_IMPLEMENTED.get(str(data_type).lower())
        return s is not None and value == s
    if isinstance(nan, (list, tuple, set)):
        return value in nan
    if isinstance(nan, (int, float)) and not isinstance(nan, bool):
        return value == nan
    return False


def valid_bound(v) -> Optional[float]:
    """A row's ``valid_min``/``valid_max`` as a float, or None (absent, or not
    a finite number — a file loaded leniently warns instead of refusing)."""
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        return None
    return float(v)


def scale_exponent(raw, reg) -> Optional[int]:
    """The exponent a scale factor register gives (engineering = raw × 10^SF), or
    None when it is not available: the register's own sentinel or valid range says
    so, or it is no whole number of at most 10. The ONE judge, for what is read and
    for what is written: a factor that does not count drops the value and refuses
    the command, it is never replaced by a guess (SF-NAN-1). 0 is a factor like any
    other (×1) unless the register's ``nan`` names it."""
    if isinstance(raw, bool) or not isinstance(raw, (int, float)) or not math.isfinite(raw):
        return None
    if abs(raw) > 10 or raw != int(raw) or apply_corrections(raw, reg) is None:
        return None
    return int(raw)


def apply_corrections(value, reg, *, counter_filter=None, info=None,
                      siblings=None, daily_filter=None, part_guard=None):
    """The wire→value correction pipeline, shared by every transport.

    This logic used to exist in six drifted copies (external audit's
    highest-leverage finding): the Modbus poll path had every stage, while
    HTTP/MQTT silently skipped nan/enum/monotonic and the diagnostic views
    skipped offset. The order matches the authoritative Modbus path exactly:

      1. ``nan`` sentinel on the RAW value → None (absence; the caller holds
         last-good). Compared BEFORE scaling, like the parser always did.
      2. ``enum``/``bits``/``format`` → text (scale/offset/monotonic are
         numeric-only, so they are skipped for such registers).
      3. engineering = raw/scale + offset — or, when the register declares
         ``scale_from`` (SunSpec dynamic scale factor), engineering =
         raw × 10^SF where SF is the referenced sibling's current raw value
         taken from ``siblings`` ({name: value}, supplied by polling callers
         from their own reads, judged by ``scale_exponent``). No valid SF
         (missing, non-numeric or |SF| > 10) → the value is MISSING — a
         wrongly-scaled reading is worse than no reading. Negative SF also
         rounds to −SF decimals to kill float noise (parity with the SunSpec
         collectors this replaces).
         A fixed ``scale`` MAY accompany ``scale_from``: it divides AFTER the
         exponent, as a pure unit conversion. SunSpec reports power factor as
         a PERCENTAGE, so ``scale: 100`` turns the spec's ±100 into the ±1
         fraction every other meter in the gateway publishes — without it,
         one device's power_factor/total means something different from the
         next one's.
      4. monotonic counter filter — STATEFUL: only POLLING callers own a
         per-register MonotonicFilter and pass it. Diagnostic reads
         (query/read-back/views) must NOT pass one — a debug read must never
         advance filter state.

    Every stage engages only when the register declares it; an undeclared
    register passes through unchanged — which is why extending a transport
    with this helper cannot change behavior for existing configs.

      3b. ``valid_min``/``valid_max`` plausibility on the engineering value (for a
         ``format``, on the number behind it): outside → None (stage
         ``implausible``). Stateless.
      3c. ``part_of`` (a polling caller's PartGuard): a part that reads the whole
         total → the last proved value again, or None when there is none yet
         (stage ``part_repeat``; ``part_wait`` while the total is not read).

    ``info`` (optional dict) reports WHY a None was returned
    (``stage``: ``sentinel`` | ``decode_failed`` | ``implausible`` |
    ``filter_drop``) so the
    polling callers keep their edge-triggered diagnostics (DP-6/DP-10).
    Returns the corrected value, or None meaning "treat as missing".
    """
    if value is None:
        return None

    def _f(name, default=None):
        if isinstance(reg, dict):
            return reg.get(name, default)
        return getattr(reg, name, default)

    nan = _f("nan")
    if (nan is not None and nan is not False
            and isinstance(value, (int, float)) and not isinstance(value, bool)
            and is_sentinel_value(value, _f("data_type") or "float", nan)):
        if info is not None:
            info["stage"] = "sentinel"
        return None

    def _implausible(v) -> bool:
        lo, hi = valid_bound(_f("valid_min")), valid_bound(_f("valid_max"))
        if (lo is not None and v < lo) or (hi is not None and v > hi):
            if info is not None:
                info["stage"] = "implausible"
            return True
        return False

    if _f("enum") or _f("bits") or format_of(reg):
        # a code or a set of flags has no range; a formatted number is a number (HHMM-2)
        if (not (_f("enum") or _f("bits")) and isinstance(value, (int, float)) and not isinstance(value, bool)
                and _implausible(value)):
            return None
        decoded = decode_register(value, reg)
        if decoded is None and info is not None:
            info["stage"] = "decode_failed"
        return decoded

    if isinstance(value, (int, float)) and not isinstance(value, bool):
        decimals = None            # digits the scaling chain settles the value at
        sf_ref = _f("scale_from", "") or ""
        if sf_ref:
            sf = (siblings or {}).get(sf_ref)
            if (not isinstance(sf, (int, float)) or isinstance(sf, bool)
                    or abs(sf) > 10):
                if info is not None:
                    info["stage"] = "sf_missing"
                return None
            sf = int(sf)
            value = value * (10.0 ** sf)
            # a negative exponent settles the value at −SF decimals; everything
            # past that is float noise from the multiply
            decimals = -sf if sf < 0 else None
        # A fixed scale applies to BOTH paths: on its own it is the whole
        # conversion, and on top of a dynamic SF it is the unit conversion the
        # exponent cannot express (percent → fraction).
        sc = _f("scale", 1.0) or 1.0
        if sc != 1.0:
            value = value / sc
            if decimals is not None:
                # dividing by a power of ten moves the decimal point, so the
                # value settles that many digits further out. Round ONCE, at the
                # end, or the divide re-introduces the noise the SF just killed
                # (99.99 / 100 = 0.9998999999999999). A scale that is not a
                # power of ten has no such natural precision — leave it alone,
                # exactly as the plain-scale path always has.
                lg = math.log10(abs(sc))
                decimals = decimals + int(lg) if lg == int(lg) else None
        if decimals is not None:
            value = round(value, decimals)
        off = _f("offset", 0.0) or 0.0
        if off:
            value = value + off
        # 3b. plausibility (``valid_min``/``valid_max``, engineering units,
        #     inclusive): a value the quantity cannot take is a decode of
        #     somebody else's bytes — missing, never published (TAP-PLAUS-1)
        if _implausible(value):
            return None

    # before the counter filter: the total must never become this counter's baseline
    verdict = ""
    if part_guard is not None and isinstance(value, (int, float)) and not isinstance(value, bool):
        verdict = part_guard.check(value)
        if verdict != "wait":
            if counter_filter is not None and (verdict == "repeat" or (part_guard.unproved and verdict == "ok")):
                counter_filter.restore(part_guard.good)      # what was let in unproved is no baseline
            part_guard.unproved = verdict == "unproved"
        if verdict in ("repeat", "wait"):
            if info is not None:
                info["stage"] = "part_" + verdict
            return part_guard.good

    if counter_filter is not None and _f("monotonic"):
        value = counter_filter.feed(value)
        if value is None and info is not None:
            info["stage"] = "filter_drop"
    if verdict == "ok" and value is not None:
        part_guard.good = value
    # 5. day counter (``daily: true``): hold the day's maximum through a
    #    source that recomputes the total from whatever is awake; adopt the
    #    midnight reset. STATEFUL like the monotonic filter — polling callers
    #    own one per register, diagnostic reads pass none.
    if value is not None and daily_filter is not None and _f("daily"):
        value = daily_filter.feed(value)
        if value is None and info is not None:
            info["stage"] = "filter_hold"
    return value
