"""0.113.0: the Energy view – energy against the outdoor temperature, for every heat source."""

from __future__ import annotations

import asyncio
import importlib
import sys
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components"))

ec = importlib.import_module("hc_thermostat.core.energy_curve")
eh = importlib.import_module("hc_thermostat.energy_curve")

ROOT = Path(__file__).resolve().parents[1] / "custom_components" / "hc_thermostat"


def _rows(n=20, a=60.0, b=-3.0, key="heat_kwh"):
    out = []
    for i in range(n):
        t = -5 + i * 0.8
        out.append({"day": f"2026-11-{i + 1:02d}", "t_out": t, key: max(0.0, a + b * t)})
    return out


# --- the pure part -----------------------------------------------------------------------------------------------
def test_the_line_and_the_heating_limit():
    f = ec.fit_line([(t, 60 - 3 * t) for t in range(-5, 10)])
    assert abs(f.a - 60) < 1e-9 and abs(f.b + 3) < 1e-9 and abs(f.r2 - 1) < 1e-9
    assert abs(f.zero_at - 20) < 1e-9 and f.at(25) == 0.0 and f.at(25, None) < 0


def test_too_few_days_or_one_temperature_give_no_line():
    assert ec.fit_line([(1, 2)] * 4) is None
    assert ec.fit_line([(3, v) for v in range(10)]) is None


def test_wood_estimated_and_no_heating_days_are_kept_apart():
    rows = _rows()
    rows[0]["wood"] = True
    rows[1]["estimated"] = True
    rows.append({"day": "2026-11-30", "t_out": 12.0, "heat_kwh": 0.0})
    rows.append({"day": "2026-07-01", "t_out": 24.0, "heat_kwh": 3.0})  # hot water / cooling on a warm day
    s = ec.series(rows, "heat_kwh")
    whys = {p["day"]: p["why"] for p in s["other"]}
    assert whys == {"2026-11-01": "wood", "2026-11-02": "estimated", "2026-11-30": "no_heating", "2026-07-01": "no_heating"}
    assert s["fit"]["n"] == 18 and abs(s["fit"]["b"] + 3) < 1e-6


def test_the_day_cop_is_heat_over_electricity():
    rows = ec.cop_rows([{"day": "d1", "heat_kwh": 30, "el_kwh": 10}, {"day": "d2", "heat_kwh": 1, "el_kwh": 0.2},
                        {"day": "d3", "heat_kwh": None, "el_kwh": 5}])
    assert [r["cop"] for r in rows] == [3.0, None, None]


def test_the_house_adds_its_sources_on_common_days_only():
    a = [{"day": "d1", "t_out": 0, "heat_kwh": 10}, {"day": "d2", "t_out": 1, "heat_kwh": 8}]
    b = [{"day": "d1", "t_out": None, "heat_kwh": 5, "wood": True}, {"day": "d3", "t_out": 2, "heat_kwh": 4}]
    h = ec.house_rows({"boiler": a, "ac": b})
    assert h == [{"day": "d1", "t_out": 0, "house_kwh": 15, "wood": True, "estimated": False, "est_share": 0.0, "heat_kwh": 15}]
    # an air conditioner's estimate is counted, its share told
    ac = [{"day": "d1", "heat_kwh": 2, "estimated": True}, {"day": "d2", "heat_kwh": 8, "estimated": True}]
    h = ec.house_rows({"boiler": a, "ac": ac})
    assert [(r["day"], r["estimated"], r["est_share"]) for r in h] == [("d1", False, 0.167), ("d2", False, 0.5)]
    assert ec.est_share(h) == round(10 / 28, 3)


def test_the_model_line_and_the_summary():
    ml = ec.model_line(0.116, 0.3, 21.0, temps=(0, 30))
    assert ml == [{"t": 0, "v": round((0.116 * 21 - 0.3) * 24, 2)}, {"t": 30, "v": 0.0}]
    assert ec.model_line(None, 0, 21) == []
    s = ec.series(_rows(b=-2.4), "heat_kwh")
    sm = ec.summary(s, None, None, None)
    assert sm["heat"]["per_k"] == 2.4 and sm["loss_w_k"] == 100  # 2.4 kWh/day per K = 100 W/K
    assert ec.table(s["_fit"])[0] == {"t": 10, "v": 36.0}


# --- the Home Assistant part -------------------------------------------------------------------------------------
class _St:
    def __init__(self, unit=None):
        self.attributes = {"unit_of_measurement": unit} if unit else {}


def _hass(units):
    return SimpleNamespace(states=SimpleNamespace(get=lambda e: _St(units[e]) if e in units else None),
                           config_entries=SimpleNamespace(async_entries=lambda d: []))


def _entry(eid="e1", title="Kazán", **conf):
    return SimpleNamespace(entry_id=eid, title=title, data={"role": conf.pop("role", "standalone"), **conf}, options={},
                           domain="hc_thermostat")


def _day_stats(values, field):
    base = datetime(2026, 11, 1, tzinfo=UTC) - timedelta(hours=1)  # local midnight (CET)
    return [{"start": (base + timedelta(days=i)).timestamp(), field: v} for i, v in enumerate(values)]


def _run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


def _patch(monkeypatch, stats):
    async def fake(hass, ids, start, end):
        return {i: stats[i] for i in ids if i in stats}
    monkeypatch.setattr(eh, "_stats", fake)
    import homeassistant.util.dt as dt_util
    monkeypatch.setattr(dt_util, "DEFAULT_TIME_ZONE", timezone(timedelta(hours=1)))


def test_a_gas_boiler_gives_m3_and_heat(monkeypatch):
    hass = _hass({"sensor.gas": "m³"})
    e = _entry(heat_source="onoff_boiler", heat_energy_entity="sensor.gas", energy_factor=8.5, outdoor_entity="sensor.out")
    spec = eh.spec_of(hass, e)
    assert spec["meter"] == "sensor.gas" and not spec["electric"] and spec["missing"] == []
    _patch(monkeypatch, {"sensor.out": _day_stats([0, 5], "mean"), "sensor.gas": _day_stats([4.0, 2.0], "change")})
    rows = _run(eh.daily_rows(hass, spec, None, None))
    assert [(r["day"], r["t_out"], r["input"], r["heat_kwh"]) for r in rows] == [("2026-11-01", 0, 4.0, 34.0), ("2026-11-02", 5, 2.0, 17.0)]
    assert "el_kwh" not in rows[0]


def test_an_electric_heater_and_a_heat_meter_in_gj(monkeypatch):
    hass = _hass({"sensor.el": "kWh", "sensor.hm": "GJ"})
    _patch(monkeypatch, {"sensor.out": _day_stats([1], "mean"), "sensor.el": _day_stats([12.0], "change"),
                         "sensor.hm": _day_stats([0.18], "change")})
    el = eh.spec_of(hass, _entry(heat_source="electric_heater", heat_energy_entity="sensor.el", energy_factor=1.0, outdoor_entity="sensor.out"))
    r = _run(eh.daily_rows(hass, el, None, None))[0]
    assert r["el_kwh"] == 12.0 and r["heat_kwh"] == 12.0 and not r["estimated"]
    dh = eh.spec_of(hass, _entry(heat_source="district_heating", heat_energy_entity="sensor.hm", energy_factor=277.8, outdoor_entity="sensor.out"))
    r = _run(eh.daily_rows(hass, dh, None, None))[0]
    assert abs(r["heat_kwh"] - 50.0) < 0.1 and "el_kwh" not in r


def test_an_air_conditioner_heat_is_an_estimate(monkeypatch):
    hass = _hass({"sensor.ac_kwh": "kWh"})
    spec = eh.spec_of(hass, _entry(heat_source="air_conditioner", heat_energy_entity="sensor.ac_kwh", energy_factor=3.2, outdoor_entity="sensor.out"))
    assert spec["estimated"] and spec["cop"] == 3.2
    # the old default factor (8.55) is no COP: a typical one is used; a power reading stands for the energy
    s2 = eh.spec_of(hass, _entry(heat_source="air_conditioner", energy_factor=8.55, boiler_power_entity="sensor.ac_w", outdoor_entity="sensor.out"))
    assert s2["cop"] == eh.COP_DEFAULT and s2["power"] == "sensor.ac_w"
    # a burner's power entity is its electronics, never its energy
    s3 = eh.spec_of(hass, _entry(heat_source="onoff_boiler", boiler_power_entity="sensor.plug", outdoor_entity="sensor.out"))
    assert s3["power"] is None and s3["missing"] == ["meter"]
    _patch(monkeypatch, {"sensor.out": _day_stats([3], "mean"), "sensor.ac_kwh": _day_stats([5.0], "change")})
    r = _run(eh.daily_rows(hass, spec, None, None))[0]
    assert r["el_kwh"] == 5.0 and r["heat_kwh"] == 16.0 and r["estimated"]
    assert ec.series([{**r, "day": f"d{i}", "t_out": i} for i in range(6)], "heat_kwh")["fit"] is None  # never fitted


def test_the_heat_pump_coordination_gives_heat_electricity_cop_and_wood_days(monkeypatch):
    hass = _hass({"sensor.hp_kwh": "kWh", "sensor.wood_t": "°C"})
    reg = SimpleNamespace(async_get_entity_id=lambda dom, d, uid: f"sensor.{uid}")
    import homeassistant.helpers.entity_registry as er
    monkeypatch.setattr(er, "async_get", lambda h: reg)
    spec = eh.spec_of(hass, _entry(role="hp_coord", hp_energy_entity="sensor.hp_kwh", wood_temp_entity="sensor.wood_t",
                                   outdoor_entity="sensor.out"))
    assert spec["heat"] == "sensor.e1_hp_heat_energy" and spec["missing"] == []
    _patch(monkeypatch, {"sensor.out": _day_stats([0, -4], "mean"), "sensor.e1_hp_heat_energy": _day_stats([30.0, 20.0], "change"),
                         "sensor.hp_kwh": _day_stats([10.0, 8.0], "change"), "sensor.wood_t": _day_stats([40.0, 78.0], "max")})
    rows = _run(eh.daily_rows(hass, spec, None, None))
    assert [(r["cop"], r["wood"]) for r in rows] == [(3.0, False), (2.5, True)]
    assert ec.series(rows, "cop")["other"] == [] and ec.series(rows, "el_kwh")["other"][0]["why"] == "wood"


def test_a_heat_pump_without_an_electricity_counter_uses_the_power_mean(monkeypatch):
    hass = _hass({"sensor.hp_w": "W"})
    import homeassistant.helpers.entity_registry as er
    monkeypatch.setattr(er, "async_get", lambda h: SimpleNamespace(async_get_entity_id=lambda *a: None))
    spec = eh.spec_of(hass, _entry(role="hp_coord", hp_power_entity="sensor.hp_w", outdoor_entity="sensor.out"))
    assert spec["power"] == "sensor.hp_w" and spec["missing"] == ["heat_meter"]
    _patch(monkeypatch, {"sensor.out": _day_stats([2], "mean"), "sensor.hp_w": _day_stats([500.0], "mean")})
    r = _run(eh.daily_rows(hass, spec, None, None))[0]
    assert r["el_kwh"] == 12.0 and r["cop"] is None


def test_missing_meter_outdoor_and_a_role_without_energy_are_named():
    hass = _hass({})
    assert eh.spec_of(hass, _entry(heat_source="onoff_boiler"))["missing"] == ["meter", "outdoor"]
    assert "role" in eh.spec_of(hass, _entry(role="buffer", outdoor_entity="sensor.out"))["missing"]


def test_the_command_is_registered_and_the_view_is_on_the_panel():
    init = (ROOT / "__init__.py").read_text()
    assert "ws_energy_curve" in init
    panel = (ROOT / "www" / "hc-info-panel.js").read_text()
    assert "hc-energy-view.js" in panel and '["energy", this._hu ? "Energia" : "Energy"]' in panel
    view = (ROOT / "www" / "hc-energy-view.js").read_text()
    assert 'type: "hc_thermostat/energy_curve"' in view and 'customElements.define("hc-energy-view"' in view


def test_the_heat_pump_coordination_view_is_the_house_on_days_without_wood(monkeypatch):
    hass = _hass({"sensor.hp_kwh": "kWh"})
    hass.config_entries = SimpleNamespace(async_entries=lambda d: [], async_get_entry=lambda i: None)
    import homeassistant.helpers.entity_registry as er
    monkeypatch.setattr(er, "async_get", lambda h: SimpleNamespace(async_get_entity_id=lambda dom, d, uid: f"sensor.{uid}"))
    zone = SimpleNamespace(entry_id="z", title="Zóna", data={"role": "zone"}, options={},
                           runtime_data=SimpleNamespace(data=SimpleNamespace(loss_kw_per_k=0.1),
                                                        supervisor=SimpleNamespace(heat_need=SimpleNamespace(gains_kw=0.0)),
                                                        cfg=SimpleNamespace(target_home=21.0)))
    e = _entry(role="hp_coord", hp_energy_entity="sensor.hp_kwh", outdoor_entity="sensor.out")
    monkeypatch.setattr(eh, "_members", lambda h, en: [zone, en])
    days = 8
    _patch(monkeypatch, {"sensor.out": _day_stats([i - 3 for i in range(days)], "mean"),
                         "sensor.e1_hp_heat_energy": _day_stats([60 - 3 * (i - 3) for i in range(days)], "change"),
                         "sensor.hp_kwh": _day_stats([20 - (i - 3) for i in range(days)], "change")})
    import homeassistant.util.dt as dt_util
    monkeypatch.setattr(dt_util, "start_of_local_day", lambda *a: datetime(2026, 11, 20, tzinfo=timezone(timedelta(hours=1))))
    out = _run(eh.energy_curve(hass, e, 30))
    assert out["hp_house"] and out["house"] is None and out["model"][0]["v"] > 0
    assert out["measures"]["heat_kwh"]["fit"]["n"] == days and abs(out["measures"]["heat_kwh"]["fit"]["b"] + 3) < 1e-6
    assert out["measures"]["cop"]["points"] and out["summary"]["loss_w_k"] == 125


def test_a_room_of_the_central_system_points_to_the_heat_source():
    hass = _hass({})
    assert eh.spec_of(hass, _entry(role="zone", heat_source="external_heat", outdoor_entity="sensor.out"))["missing"] == ["external"]
    view = (ROOT / "www" / "hc-energy-view.js").read_text()
    assert "external:" in view


# --- 0.113.1: the averaged curve and the outliers ------------------------------------------------------------------
def test_an_outlier_day_is_left_out_and_the_line_refitted():
    rows = _rows(n=20)
    for i, r in enumerate(rows):
        r["heat_kwh"] += (1.5 if i % 2 else -1.5)  # ordinary scatter
    rows[3]["heat_kwh"] = 5.0  # a meter swap day: far too little
    s = ec.series(rows, "heat_kwh")
    assert [p["day"] for p in s["other"] if p["why"] == "outlier"] == [rows[3]["day"]]
    assert s["fit"]["n"] == 19 and abs(s["fit"]["b"] + 3) < 0.2


def test_no_outlier_test_on_few_days_or_a_perfect_line():
    rows = _rows(n=6)
    rows[2]["heat_kwh"] = 0.5
    assert not [p for p in ec.series(rows, "heat_kwh")["other"] if p["why"] == "outlier"]
    assert not [p for p in ec.series(_rows(), "heat_kwh")["other"] if p["why"] == "outlier"]


def test_the_bins_average_the_days_in_2_degree_bands():
    pts = [{"day": "a", "t": -3.0, "v": 10}, {"day": "b", "t": -2.5, "v": 14}, {"day": "c", "t": 0.5, "v": 7}]
    assert ec.bins(pts) == [{"lo": -4.0, "hi": -2.0, "t": -2.75, "v": 12.0, "n": 2, "min": 10, "max": 14},
                            {"lo": 0.0, "hi": 2.0, "t": 0.5, "v": 7.0, "n": 1, "min": 7, "max": 7}]
    rows = _rows()
    rows[0]["wood"] = True
    s = ec.series(rows, "heat_kwh")
    assert sum(b["n"] for b in s["bins"]) == 19 and s["bins_other"]["wood"][0]["n"] == 1


def test_an_outlier_of_one_heat_source_is_left_out_of_the_house(monkeypatch):
    hass = _hass({"sensor.gas": "m³", "sensor.ac": "kWh"})
    a = _entry("a", "Kazán", heat_source="onoff_boiler", heat_energy_entity="sensor.gas", energy_factor=10.0, outdoor_entity="sensor.out")
    b = _entry("b", "Klíma", heat_source="air_conditioner", heat_energy_entity="sensor.ac", energy_factor=3.0, outdoor_entity="sensor.out")
    for e in (a, b):
        e.runtime_data = None
    monkeypatch.setattr(eh, "_members", lambda h, en: [a, b])
    n = 20
    temps = [-5 + i * 0.8 for i in range(n)]
    gas = [max(0.0, 6 - 0.3 * t) + (0.15 if i % 2 else -0.15) for i, t in enumerate(temps)]
    gas[4] = 0.4  # the meter swap day
    _patch(monkeypatch, {"sensor.out": _day_stats(temps, "mean"), "sensor.gas": _day_stats(gas, "change"),
                         "sensor.ac": _day_stats([10.0] * n, "change")})
    import homeassistant.util.dt as dt_util
    monkeypatch.setattr(dt_util, "start_of_local_day", lambda *a: datetime(2026, 12, 1, tzinfo=timezone(timedelta(hours=1))))
    out = _run(eh.energy_curve(hass, a, 60))
    assert [p["day"] for p in out["measures"]["heat_kwh"]["other"] if p["why"] == "outlier"] == ["2026-11-05"]
    assert [p["day"] for p in out["house"]["other"] if p["why"] == "outlier"] == ["2026-11-05"]
    assert out["house"]["fit"]["n"] == n - 1 and out["house"]["bins"]


def test_residuals_of_two_values_are_no_outliers():
    rows = _rows(n=20)
    for i, r in enumerate(rows):
        r["heat_kwh"] += 1.5 if i % 2 else -1.5
    rows.append({"day": "2026-11-29", "t_out": 1.0, "heat_kwh": 64.5})  # one more on the high side: the median is +1.5
    assert not [p for p in ec.series(rows, "heat_kwh")["other"] if p["why"] == "outlier"]
