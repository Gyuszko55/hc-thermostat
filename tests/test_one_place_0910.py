"""0.91.0: one place for the settings – the HC setup panel's home, an instance's tasks and the settings flow run
inside the panel (the same options flow as Settings → Integrations, drawn with Home Assistant's own form)."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "custom_components" / "hc_thermostat"
PANEL = (BASE / "www" / "hc-wizard-panel.js").read_text()


def test_the_panel_runs_the_options_flow_itself():
    for k in ('"config/config_entries/options/flow"', "frontend/get_translations", 'document.createElement("ha-form")',
              "computeLabel", "computeHelper", "localizeValue", "_renderHome", "_renderInst", "_renderFlow", "data-tile",
              "show_advanced_options", "options.error.", "confirm_changes" if False else "_setFlow"):
        assert k in PANEL, k
    # a read-only page that went back to the menu, and an instance without a menu (its one page) are handled
    assert 'if (r.type === "menu") { this._flowDrop(r.flow_id); this._openInst(this._inst); return; }' in PANEL
    assert "} else { this._setFlow(r); return; }" in PANEL
    # leaving a page drops its flow, nothing half done stays open
    assert PANEL.count("this._flowDrop(") >= 4


def test_the_wizard_and_the_buffer_system_are_on_the_home_page():
    assert 'id="wiz-new"' in PANEL and 'id="sysopen"' in PANEL and 'id="wiz-edit"' in PANEL
    assert 'if (this._step === 0) { this._view = "home"; this._render(); return; }' in PANEL


def test_the_settings_menu_points_to_the_panel_and_cancel_is_said():
    for lang, word, cancel in (("hu", "HC beállítás", "Mégse"), ("en", "HC setup", "Cancel")):
        st = json.loads((BASE / "translations" / f"{lang}.json").read_text())["options"]["step"]
        assert word in st["init"]["description"] and "{status}" in st["init"]["description"]
        assert cancel in st["confirm_changes"]["description"] and cancel in st["goal_preview"]["description"]
