# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""What the walk through the shell, the measurements and the template pages found (2026-12-25)."""
import re

import pytest

from tests.ui.test_ui_one_edit import HTML, _js, _method


def test_the_device_on_the_dashboard_is_in_the_address():
    js = _js("app-dashboard.js")
    assert "this.openFleetDevice(r.dataset.id)" in js                 # the routed way, from the switcher too
    assert "follow('openFleetDevice', true)" in _js("app-router.js")


def test_a_language_change_draws_the_page_again():
    js = _js("app-core.js")
    assert "this._redrawPage()" in _method(js, "setLanguage")
    assert "_ddvEditDirty()" in _method(js, "_redrawPage")            # unsaved edits are not thrown away


def test_the_dashboard_keeps_its_rows_until_the_gateway_took_the_new_ones():
    save = _method(_js("app-registers.js"), "saveRegisterEdit")
    assert "fromDash ? this._dashCopy()" in save and "this._saveDashRegisters(rows)" in save
    body = _js("app-dashboard.js").split("async _saveDashRegisters(", 1)[1].split("\n    },", 1)[0]
    assert body.index("throw new Error") < body.index("this.dashRegisters = rows")


def test_a_refused_import_keeps_what_was_pasted():
    js = _js("app-templates.js")
    assert "if (done) this.closeModal('csvImportModal')" in _method(js, "csvImport")
    assert "return true;" in _method(js, "_tplUploadPost")
    assert "return true;" in _method(_js("app-registers.js"), "_uploadMapAndAssign")
    assert "this._csvTemplate = null" in _method(js, "_csvStale")     # an edit after Preview asks for another


def test_a_row_added_to_a_long_map_is_drawn():
    js = _js("app-templates.js")
    assert "k < MAX || e.added?.has(r)" in _method(js, "_tplEditorRender")
    assert ".add(row)" in _method(js, "tplAddRow")


def test_states_are_checked_before_the_old_ones_go():
    body = _method(_js("app-templates.js"), "enumBuilderApply")
    assert body.rindex("return fail(") < body.index("delete reg.enum")
    assert "fail(`" not in body and "fail('" not in body               # every refusal is translated


def test_typed_json_is_applied_or_asked_about_never_dropped():
    adv = _js("app-tpl-advanced.js")
    assert "await this._advTextCommit()" in _method(adv, "_advTab")
    save = _method(_js("app-templates.js"), "_tplSaveNow")
    assert save.index("_advTextCommit()") < save.index("_tplCollectMeta()")
    assert "_tplSaving" in _method(_js("app-templates.js"), "tplSave")


def test_a_command_made_an_alias_by_mistake_comes_back_whole():
    body = _method(_js("app-tpl-advanced.js"), "_advCmdAlias")
    assert "this._tplEdit.unalias" in body and "Object.assign(c, was)" in body


def test_the_word_order_is_asked_about_with_the_devices_it_changes():
    body = _method(_js("app-diagnostics.js"), "applyProbeOrder")
    assert body.index("confirmAction(") < body.index("method: 'POST'")
    assert "details: users.map" in body and "needs_gateway_restart" in body


def test_captured_frames_open_from_the_keyboard_and_a_refused_clear_keeps_them():
    js = _js("app-diagnostics.js")
    assert 'tabindex="0" aria-expanded=' in js and "e.key !== 'Enter' && e.key !== ' '" in _method(js, "_wireDiagControls")
    clear = _method(js, "_clearBusTrace")
    assert clear.index("return;") < clear.index("this._diagRows = []")


@pytest.mark.parametrize("field", ["editScale", "editOffset", "editUnit", "addOffsetInput", "queryRegType"])
def test_how_a_value_is_read_is_in_the_dialogs(field):
    assert f'id="{field}"' in HTML and f"'{field}'" in _js("app-registers.js")


def test_a_custom_measurement_can_be_a_bit_or_a_double():
    sel = re.search(r'<select id="addRegType".*?</select>', HTML, re.S).group(0)
    assert 'value="coil"' in sel and 'value="discrete"' in sel
    assert 'value="double"' in re.search(r'<select id="addDataTypeInput".*?</select>', HTML, re.S).group(0)


def test_a_coil_takes_only_on_or_off():
    body = _method(_js("app-registers.js"), "submitWrite")
    assert "['0', 'false', 'off'].includes" in body and "write.coilValue" in body


def test_a_reason_the_gateway_gave_is_shown():
    js = _js("app-registers.js")
    for name in ("_queryRegisterNow", "queryRegister"):
        assert "this._respError(response, data)" in _method(js, name)
    assert "'Query failed'" not in js
    assert "loadErrors[k]" in _js("app-templates.js")


def test_the_field_form_survives_a_search():
    body = _method(_js("app-templates.js"), "renderFieldsPanel")
    assert "_tfFormDraft()" in body and "_loadFailed(" in body and "catch (e) {}" not in body


def test_a_calculated_value_says_where_it_goes():
    body = _method(_js("app-calculated.js"), "_calcEditorHtml")
    assert all(f'id="{x}"' in body for x in ("calcMqtt", "calcInflux", "calcTopic"))


def test_the_monitor_lists_a_calculated_value_once():
    assert "listed.has(addr)" in _method(_js("app-monitor.js"), "_monCalcRegs")


def test_a_map_is_uploaded_as_json_only():
    assert re.search(r'id="devTplUploadInput" accept="\.json,application/json"', HTML)


def test_a_reading_difference_is_applied_only_when_ticked():
    js = _js("app-template-update.js")
    assert "[data-tplu-read]:checked" in _method(js, "_tplUpdateRead")
    assert not re.search(r"data-tplu-read=[^>]*\bchecked\b", js)
