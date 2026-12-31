# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Settings, rules, sequences, virtual meters, Virtual BMS, outputs, installations and
login: nothing typed is lost without a question, a refresh does not take the page away
from the reader, a failure says so, and one click is one request."""
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[2]
UI = ROOT / "ui" / "js"
HTML = (ROOT / "ui" / "templates" / "index.html").read_text(encoding="utf-8")


def _js(name):
    return (UI / name).read_text(encoding="utf-8")


def _method(src, name):
    """The body of a prototype method up to its end."""
    m = re.search(r"\n    (?:async )?" + re.escape(name) + r"\([^\n]*\)\s*\{\n(.*?)\n    \},", src, re.S)
    assert m, name
    return m.group(1)


def _tag(el_id):
    m = re.search(r'<[^>]*\bid="' + re.escape(el_id) + r'"[^>]*>', HTML)
    assert m, el_id
    return m.group(0)


# ── settings ────────────────────────────────────────────────────────────────

def test_one_dirty_check_for_the_page_the_tab_and_a_reload():
    js = _js("app-settings.js")
    assert "_cfgDirtyForms()" in _method(js, "switchConfigTab") and "_cfgAskLeave()" in _method(js, "switchConfigTab")
    nav = _js("app-core.js")
    assert "_cfgDirtyForms" in nav and "_cfgAskLeave" in nav
    assert js.count("'beforeunload'") == 1
    assert "_cfgDirtyForms().length" in js[js.index("'beforeunload'"):][:200]


def test_mqtt_writes_have_a_switch_that_asks_and_is_stored_with_the_broker():
    save = _method(_js("app-settings.js"), "saveSecurity")
    assert "mqttOn && !mqttWas && !await this.confirmAction(" in save
    assert "'/api/config/mqtt', { allow_write_entities: mqttOn }" in save
    assert 'type="checkbox"' in _tag("cfgAllowWriteEntities")


def test_a_new_password_is_typed_twice_and_a_rename_asks():
    save = _method(_js("app-settings.js"), "saveSecurity")
    assert "this._secPassword(id)" in save and "'security.renameTitle'" in save
    for el in ("cfgAuthPass2", "cfgViewerPass2", "cfgOperatorPass2"):
        assert 'type="password"' in _tag(el)


def test_a_stored_secret_is_said_and_can_be_removed():
    js = _js("app-settings.js")
    assert "'common.phStored'" in _method(js, "_secretShow")
    assert "[field]: ''" in _method(js, "removeSecret") and "confirmAction" in _method(js, "removeSecret")
    for el in ("cfgMqttPasswordRemove", "cfgInfluxTokenRemove"):
        assert "data-admin" in _tag(el)


def test_a_backup_is_announced_only_when_it_was_made():
    body = _method(_js("app-settings.js"), "exportConfig")
    assert body.index("!r.ok") < body.index("'backup.exportFail'") < body.index("'backup.exported'")


# ── a refresh keeps the menu, the focus and the selection ───────────────────

def test_pages_that_refresh_change_only_what_changed():
    assert "this._morph(el, this._rulesListHtml(rules))" in _js("app-rules.js")
    assert "innerHTML" not in _method(_js("app-rule-page.js"), "_drawRulePage")
    assert "this._morph(el, items.map(" in _js("app-sequences.js")
    load = _method(_js("app-vbms.js"), "_loadVbms")
    assert "_morph(" in load and "innerHTML" not in load


def test_virtual_meters_follow_the_gateway_without_a_redraw():
    js = _js("app-vmeters.js")
    refresh = _method(js, "_vmRefresh")
    assert refresh.count("this._morph(card.querySelector(") == 4 and "_markOld(" in refresh
    assert refresh.count("this._vmBusy(el)") == 2                 # before asking, and before drawing
    assert "this.currentPage !== 'vmeters'" in _method(js, "_vmFollow")
    draw = _method(js, "renderVirtualMeters")
    assert draw.index("this._vmOpenState(el)") < draw.index("el.innerHTML = `\n            <style>") < draw.index("this._vmRestoreState(el, kept)")


# ── Virtual BMS ─────────────────────────────────────────────────────────────

def test_a_held_pack_says_why_and_an_administrator_readmits_it():
    js = _js("app-vbms.js")
    chip = _method(js, "_vbmsPackHtml")
    assert "'vbms.pack.heldTip'" in chip and "data-admin" in chip and "'readmitVbmsPack'" in chip
    act = _method(js, "readmitVbmsPack")
    assert "confirmAction(" in act and "/clear`" in act


def test_an_emptied_virtual_bms_field_is_sent_as_null():
    save = _method(_js("app-vbms.js"), "saveVbmsModal")
    assert "(editing ? null : undefined)" in save
    for field in ("name: text(", "manufacturer: text(", "inverter: text("):
        assert field in save


# ── outputs, installations, login ───────────────────────────────────────────

def test_the_push_test_never_saves():
    js = _js("app-outputs.js")
    test = _method(js, "testRestPush")
    assert "saveRestPush" not in test and "_restPushPayload" not in test and "/rest-push/test`" in test
    assert "'rest.testSaved'" in _method(js, "_outRestBody")


def test_one_click_is_one_request_in_the_installation_dialog():
    js = _js("app-endpoints.js")
    once = _method(js, "_endpointOnce")
    assert once.index("if (this._epSending) return") < once.index("await send()") < once.index("this._epSending = false")
    for call in ("this._runCommandNow(dryRun)", "this._saveEndpointNow()", "this._endpointPutNow(id, extra)"):
        assert "this._endpointOnce(() => " + call in js


def test_switching_a_group_off_asks_and_a_no_puts_the_switch_back():
    body = _method(_js("app-endpoints.js"), "toggleGroup")
    assert body.index("confirmAction(") < body.index("el.checked = true; return;")


def test_writes_off_opens_the_guided_dialog():
    assert "_resolvePrerequisites(need)" in _method(_js("app-endpoints.js"), "_postCommand")
    assert "_resolvePrerequisites(need)" in _method(_js("app-rules.js"), "_ruleArmOp")
    assert "_resolvePrerequisites(" in _method(_js("app-settings.js"), "switchCanMode")


def test_only_a_401_is_a_wrong_password():
    body = _method(_js("app-auth.js"), "_doLogin")
    assert "r.status === 401 ? this.t('login.invalid'" in body and "'login.failed'" in body
