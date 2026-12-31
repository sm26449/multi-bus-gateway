# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Quick actions over MQTT (ADR-0082): one that says ``mqtt: true`` has topics of its own, so Home
Assistant, Node-RED or a wall panel presses it by name and never knows the device, its registers or
its values.

    mbg/actions/<id>/set      in:  ON · OFF (a switch) · PRESS · STOP (a button), or JSON
                                   {"do": "on", "id": "<8..64, one for each press>", "source": "ha"}
    mbg/actions/<id>/state    out, retained: what the gateway knows (JSON), on every change
    mbg/actions/<id>/result   out, not retained: how each request ended, a refusal included

It is no new way to write. The gates are those of every command that comes from the broker (writes
on, writes over MQTT on, a broker that asks for a login), then a press goes the way of a press on
the page. A retained message is never obeyed, and "toggle" does not exist: one delivered twice
would undo itself. No question is asked here, whatever the action's own ``confirm`` says.

For each action the last word wins, in the order the broker gave them: what comes while a press is
being sent waits for it, a later one takes its place, and STOP does not wait at all.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

from multibus.control.quick_actions import QuickActions, is_switch
from multibus.core import role as gateway_role

logger = logging.getLogger(__name__)

_ID = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_-]*$')      # what may stand in a topic
ROOT = 'mbg/actions'
TICK_S = 2.0
PATIENCE_S = 120.0                                # how long a press waits for one that came another way
_WORDS = {'on': 'on', 'off': 'off', 'press': 'press', 'stop': 'stop'}


def parse(payload: str) -> Tuple[Optional[str], Optional[str], str, Optional[str]]:
    """(what to do, the press's id, who, why not) of one message."""
    text = str(payload).strip()
    body: Any = {'do': text}
    if text.startswith('{'):
        try:
            body = json.loads(text)
        except ValueError:
            return None, None, 'mqtt', "not JSON"
    pid = body.get('id')
    pid = str(pid) if isinstance(pid, (str, int)) and not isinstance(pid, bool) else None
    who = str(body.get('source') or 'mqtt')[:64]
    do = _WORDS.get(str(body.get('do') or '').strip().lower())
    return do, pid, who, None if do else "expected ON or OFF for a switch, PRESS or STOP for a button"


class _Turn:
    """What is under way for one action: at most one press, one stop, and the press that waits for both."""
    __slots__ = ('press', 'stop', 'waits')

    def __init__(self) -> None:
        self.press: Optional[Tuple] = None        # (do, press id, who)
        self.stop: Optional[Tuple] = None
        self.waits: Optional[Tuple] = None

    def last_word(self) -> Optional[str]:
        item = self.waits or self.stop or self.press
        return item[0] if item else None


class QuickMqtt:
    def __init__(self, quick: QuickActions, rows: Callable[[], List[Dict]], publisher: Callable[[], Any],
                 refused: Callable[[], Optional[str]], *, audit: Any = None, clock: Callable[[], float] = time.time):
        self._q, self._load, self._pub, self._refused = quick, rows, publisher, refused
        self._audit_log, self._clock = audit, clock
        self._lock = threading.RLock()
        self._rows: List[Dict] = []
        self._topics: set = set()                 # command topics registered on the publisher
        self._owner: Any = None                   # …and which publisher that was
        self._said: Dict[str, Tuple] = {}         # state topic → what was said last
        self._told: Dict[str, str] = {}           # discovery topic → its configuration
        self._conn: Any = None
        self._turns: Dict[str, _Turn] = {}
        self._turn_lock = threading.Condition()
        self._wake, self._over = threading.Event(), threading.Event()
        self._thread: Optional[threading.Thread] = None

    # ── life ──
    def sync(self) -> None:
        """After a change of the list, of the publisher or of the configuration."""
        with self._lock:
            pub = self._pub()
            # a row edited by hand may be broken: it is left out, the others go on
            self._rows = [r for r in self._load() if r.get('mqtt') is True and _ID.match(str(r.get('id') or ''))]
            if self._owner is not None:
                for t in self._topics:
                    self._owner.unregister_command(t)
            self._topics, self._owner = set(), None
            if pub is not None and hasattr(pub, 'unregister_command'):
                self._owner = pub
                for r in self._rows:
                    t = f"{ROOT}/{r['id']}/set"
                    pub.register_command(t, lambda payload, aid=r['id']: self._heard(aid, payload))
                    self._topics.add(t)
        self.tick()

    def start(self) -> None:
        if self._thread is None:
            self._thread = threading.Thread(target=self._loop, name='quick-actions-mqtt', daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._over.set()
        self._wake.set()
        if self._thread is not None:
            self._thread.join(3)

    def _loop(self) -> None:
        while not self._over.is_set():
            self._wake.wait(TICK_S)
            self._wake.clear()
            if self._over.is_set():
                return
            try:
                self.tick()
            except Exception:  # noqa: BLE001 — the next turn tries again
                logger.exception("quick actions over MQTT")

    # ── in ──
    def _admit(self, aid: str, do: str) -> Tuple[Optional[Dict], Optional[str]]:
        """The action, or why this message is not obeyed. Asked when it arrives and again at its turn."""
        raw = next((r for r in self._load() if r.get('id') == aid and r.get('mqtt') is True), None)
        if raw is None:
            return None, "this action does not exist or is not offered over MQTT"
        why = self._refused()
        if not why and (do in ('on', 'off')) != is_switch(raw) and not (do == 'stop' and raw.get('pause_s')):
            why = "this action is a switch: ON or OFF" if is_switch(raw) else "this action is a button: PRESS or STOP"
        if not why and do != 'stop':
            why = self._q.mqtt_shut(raw)          # an end is never held back by it
        return (None, why) if why else (raw, None)

    def _refuse(self, aid: str, item: Tuple, status: str, why: str) -> None:
        do, pid, who = item
        if status == 'rejected':
            logger.warning("quick action %s over MQTT: %s", aid, why)
        self._answer(aid, {'do': do, **({'id': pid} if pid else {}), 'status': status, 'reason': why, 'by': who})

    def _heard(self, aid: str, payload: str) -> None:
        """On the publisher's command worker: a device may take half a minute to answer, so the wait is
        a thread of its own and the next command does not queue behind it. Two threads at most for an
        action: its press and its stop."""
        if not str(payload).strip() or gateway_role.is_active() is False:
            return                                # a standby hears the same broker: it never answers for the active one
        do, pid, who, bad = parse(payload)
        item = (do, pid, who)
        why = bad or self._admit(aid, do)[1]
        if why:
            self._refuse(aid, item, 'rejected', why)
            return
        lost = None
        with self._turn_lock:
            turn = self._turns.setdefault(aid, _Turn())
            again = turn.last_word() == do
            if not again:
                lost, turn.waits = turn.waits, None
                if do == 'stop':
                    turn.stop = item
                else:
                    turn.waits = item
                self._turn_lock.notify_all()
        if again:
            self._refuse(aid, item, 'sending', "the same is being sent now; this message did nothing")
            return
        if lost:
            self._refuse(aid, lost, 'superseded', "another message came before its turn: this one was not sent")
        if do == 'stop':
            self._begin(aid, item, 'stop')
        else:
            self._next(aid)

    def _next(self, aid: str) -> None:
        """The press that waits, once nothing is under way."""
        with self._turn_lock:
            turn = self._turns.get(aid)
            if turn is None or turn.press or turn.stop:
                return
            if turn.waits is None:
                del self._turns[aid]
                return
            item, turn.waits = turn.waits, None
            turn.press = item
        self._begin(aid, item, 'press')

    def _begin(self, aid: str, item: Tuple, kind: str) -> None:
        def run() -> None:
            try:
                self._do(aid, item)
            except Exception:  # noqa: BLE001
                logger.exception("quick action %s over MQTT", aid)
                self._refuse(aid, item, 'failed', "the gateway failed while sending: look at the device")
            finally:
                self._ended(aid, kind)
        try:
            threading.Thread(target=run, name=f'quick-mqtt-{kind}-{aid}', daemon=True).start()
        except RuntimeError:                      # no thread to be had: nothing was sent, and the turn is free again
            self._refuse(aid, item, 'rejected', "the gateway is too busy: nothing written")
            self._ended(aid, kind)

    def _ended(self, aid: str, kind: str) -> None:
        with self._turn_lock:
            turn = self._turns.get(aid)
            if turn is not None:
                setattr(turn, kind, None)
            self._turn_lock.notify_all()
        self._next(aid)

    def _under_way(self, aid: str, kind: str) -> bool:
        turn = self._turns.get(aid)
        return turn is not None and getattr(turn, kind) is not None

    def take(self, aid: str, payload: str) -> None:
        """One message, start to end, for a caller that waits."""
        if gateway_role.is_active() is False:
            return
        do, pid, who, bad = parse(payload)
        if bad:
            self._refuse(aid, (do, pid, who), 'rejected', bad)
        else:
            self._do(aid, (do, pid, who))

    def _do(self, aid: str, item: Tuple) -> None:
        do, pid, who = item
        if gateway_role.is_active() is False:
            return
        raw, why = self._admit(aid, do)
        if raw is None:
            self._refuse(aid, item, 'rejected', str(why))
            return
        by = f"mqtt:{who}" if who != 'mqtt' else who
        if do == 'stop':
            res = self._stop(aid, raw, by)
        else:
            res = self._press(aid, raw, do, pid, by)
            if res is None:
                self._refuse(aid, item, 'superseded', "another message came before its turn: this one was not sent")
                return
        self._answer(aid, {'do': do, **({'id': pid} if pid else {}),
                           **{k: res[k] for k in ('status', 'reason', 'code', 'repeated', 'at', 'by') if k in res}})
        self._wake.set()

    def _press(self, aid: str, raw: Dict, do: str, pid: Optional[str], by: str) -> Optional[Dict]:
        """A switch told the other way while a press from the page is still being sent waits for it: an OFF
        that is thrown away leaves the device on. A button pressed twice is pressed once."""
        until = time.monotonic() + PATIENCE_S
        while True:
            _code, res = self._q.press(raw, press_id=pid, who=by, ip='mqtt', do=do if do != 'press' else None)
            held = res.get('status') == 'sending' or res.get('code') == 'changing'
            if not (held and is_switch(raw)) or time.monotonic() > until or self._over.is_set():
                return res
            with self._turn_lock:
                self._turn_lock.wait(0.2)
                turn = self._turns.get(aid)
                if turn is not None and turn.waits is not None:
                    return None                   # a later message has the last word
            fresh, why = self._admit(aid, do)     # it waited: the gates are asked again
            if fresh is None:
                return {'status': 'rejected', 'reason': why}
            raw = fresh

    def _stop(self, aid: str, raw: Dict, by: str) -> Dict:
        """The press it follows may not have reached the gateway's lock yet, or be a sequence about to
        start: "not active" is believed only when no press is under way."""
        before = None                                 # what an earlier press had paused
        while True:
            pressing = self._under_way(aid, 'press')
            _code, res = self._q.stop(raw, who=by)
            if res.get('status') == 'resumed':
                before = res
            if res.get('status') not in ('rejected', 'sending', 'resumed') or not pressing or self._over.is_set():
                break
            with self._turn_lock:
                self._turn_lock.wait(0.1)
        if before is not None and res.get('status') == 'rejected':
            res = before
        if self._audit_log is not None:
            self._audit_log.append(user=by, ip='mqtt', action='quick action stopped', target=aid,
                                   status='ok' if res.get('status') in ('stopped', 'stopping', 'resumed') else 'failed', detail={'result': res.get('status')})
        return res

    def _answer(self, aid: str, body: Dict) -> None:
        self._send(f"{ROOT}/{aid}/result", json.dumps({**body, 'at': body.get('at') or round(self._clock(), 3)}), retain=False)

    def _send(self, topic: str, payload: str, retain: bool) -> bool:
        pub = self._pub()
        if pub is None or not getattr(pub, 'connected', False):
            return False
        try:
            return bool(pub.publish_topic(topic, payload, retain=retain))   # its books: a clear still owed here is settled by it
        except Exception:  # noqa: BLE001
            return False

    # ── out ──
    def tick(self) -> None:
        pub = self._pub()
        if pub is None or not gateway_role.is_active():
            self._conn = None                     # the partner speaks meanwhile: everything is said again after
            return
        with self._lock:
            conn = (id(pub), getattr(pub, 'connects', 0))
            if conn != self._conn:                # a broker that restarted may have lost what was retained
                self._conn = conn
                self._said = dict.fromkeys(self._said, ())
                self._told = dict.fromkeys(self._told, '')
            want = {}
            if getattr(pub.config, 'ha_discovery_enabled', False):
                want = {self._ha_topic(pub, r): json.dumps(self._ha(pub, r), sort_keys=True) for r in self._rows}
            states = {f"{ROOT}/{r['id']}/state": r for r in self._rows}
            gone = (set(self._told) - set(want)) | (set(self._said) - set(states))
            if gone:
                pub.clear_topics(gone)
                for t in gone:
                    self._told.pop(t, None)
                    self._said.pop(t, None)
            refused = self._refused()
            for t, r in states.items():
                try:
                    body = self.state(r, refused)
                except Exception:  # noqa: BLE001 — one that cannot be read does not silence the others
                    logger.debug("quick action %s over MQTT", r['id'], exc_info=True)
                    continue
                ends = body.get('ends_at')
                sig = (json.dumps({k: v for k, v in body.items() if k not in ('ends_at', 'ts')}, sort_keys=True, default=str), ends)
                was = self._said.setdefault(t, ())
                # the end is counted from a time left: it wavers by a moment, and that is no news
                if was and was[0] == sig[0] and (was[1] == ends or (was[1] and ends and abs(was[1] - ends) <= 3)):
                    continue
                if self._send(t, json.dumps(body, default=str), retain=True):
                    self._said[t] = sig
            for t, text in want.items():
                if self._told.setdefault(t, '') != text and self._send(t, text, retain=True):
                    self._told[t] = text

    def state(self, raw: Dict, refused: Optional[str]) -> Dict[str, Any]:
        """What a subscriber reads. ``state`` is ON, OFF or null: a switch from its device's reading,
        a button from whether it is active now."""
        v = self._q.view(raw)
        sw, live, last = v.get('switch'), v.get('active'), v.get('last') or {}
        on = sw['on'] if sw else None if is_switch(raw) else v['state'] == 'active'
        why = refused or (v['problem'] or {}).get('text') or self._q.mqtt_shut(raw)
        body = {'id': raw['id'], 'label': raw.get('label') or raw['id'], 'type': v['type'], 'state': None if on is None else 'ON' if on else 'OFF',
                'status': v['state'], 'available': not why, 'reason': why or None,
                'ends_at': round(self._clock() + live['remaining_s']) if live and live.get('remaining_s') else None,
                'last': {k: last[k] for k in ('do', 'status', 'reason', 'code', 'at', 'by') if last.get(k) is not None} or None,
                'ts': round(self._clock(), 3)}
        if sw and sw['why']:
            body['unknown'] = sw['why']
        if v.get('holding'):
            body['rules_paused'], body['rules_paused_until'] = v['holding']['rules'], v['holding']['until']
        return body

    # ── Home Assistant ──
    @staticmethod
    def _stops(raw: Dict) -> bool:
        return bool(raw.get('duration_s'))        # a button with a time is on until it ends, and can be ended

    def _ha_topic(self, pub: Any, raw: Dict) -> str:
        kind = 'switch' if is_switch(raw) or self._stops(raw) else 'button'
        return f"{pub.config.ha_discovery_prefix}/{kind}/mbg_actions/{raw['id']}/config"

    def _ha(self, pub: Any, raw: Dict) -> Dict[str, Any]:
        base = f"{ROOT}/{raw['id']}"
        out: Dict[str, Any] = {
            'name': raw.get('label') or raw['id'], 'unique_id': f"mbg_action_{raw['id']}", 'command_topic': f"{base}/set",
            'json_attributes_topic': f"{base}/state",
            'availability_mode': 'all', 'availability': [
                {'topic': f"{pub.config.topic_prefix}/status"},
                {'topic': f"{base}/state", 'value_template': "{{ 'online' if value_json.available else 'offline' }}"}],
            'device': {'identifiers': ['mbg_actions'], 'name': 'Multi-Bus Gateway actions', 'manufacturer': 'multi-bus-gateway'}}
        if is_switch(raw) or self._stops(raw):
            out.update(state_topic=f"{base}/state", value_template="{{ value_json.state or 'None' }}", state_on='ON', state_off='OFF',
                       payload_on='ON' if is_switch(raw) else 'PRESS', payload_off='OFF' if is_switch(raw) else 'STOP', optimistic=False)
        else:
            out['payload_press'] = 'PRESS'
        return out
