"""0.92.0 (audit HC-029 / 030 / 064 / 076 / 087): the cross-field rules of a configuration, in one place for the config
flow, the options flow and the setup wizard – each field alone may be in range while the combination cannot work."""

from __future__ import annotations

from typing import Any

from .const import CONF_BOILER, CONF_FLOW, CONF_PUMP, CONF_ROLE, CONF_ZONES


def _f(values: dict, key: str, default: float) -> float:
    try:
        return float(values.get(key, default))
    except (TypeError, ValueError):
        return default


def cross_errors(values: dict[str, Any]) -> dict[str, str]:
    """{field: error code} for the combinations that cannot work; {} when all is well."""
    out: dict[str, str] = {}
    if "cycle_s" in values and "min_on_s" in values:
        # HC-064: a minimum run longer than the cycle never fits – before 0.92.0 the PWM did not heat at all
        if _f(values, "min_on_s", 0) > _f(values, "cycle_s", 1800):
            out["min_on_s"] = "min_on_exceeds_cycle"
    if "central_flow_min" in values or "central_flow_max" in values:
        lo, hi = _f(values, "central_flow_min", 25.0), _f(values, "central_flow_max", 75.0)
        if hi <= lo:  # HC-029
            out["central_flow_max"] = "flow_order"
        elif "central_flow_default" in values and not lo <= _f(values, "central_flow_default", 55.0) <= hi:
            out["central_flow_default"] = "flow_default_range"
    if "hm_cop_min_s" in values and "hm_cop_window_s" in values:
        # HC-163: the COP needs this much running inside its window – more than the window never shows a COP
        if _f(values, "hm_cop_min_s", 600) > _f(values, "hm_cop_window_s", 900):
            out["hm_cop_min_s"] = "cop_min_exceeds_window"
    # HC-199: one meter as both the main heat and the other source's would be counted twice
    if values.get("heat_energy_entity") and values.get("heat_energy_entity") == values.get("extra_heat_entity"):
        out["extra_heat_entity"] = "extra_same_meter"
    if "central_min_zones" in values:
        zones = values.get(CONF_ZONES) or []
        n = len(zones) if isinstance(zones, list) else 1
        # HC-030: more zones asked for than chosen never starts the boiler (unless a summed demand does)
        if n and int(_f(values, "central_min_zones", 1)) > n and _f(values, "central_min_demand", 0.0) <= 0:
            out["central_min_zones"] = "min_zones_exceeds"
    return out


def taken_central_outputs(entries, entry_id: str | None, values: dict[str, Any]) -> list[tuple[str, str]]:
    """HC-076: the boiler relay, pump or flow setpoint another central boiler already drives: [(entity, its title)]."""
    keys = (CONF_BOILER, CONF_PUMP, CONF_FLOW)
    mine = {values.get(k) for k in keys if values.get(k)}
    found: list[tuple[str, str]] = []
    for e in entries:
        if e.entry_id == entry_id:
            continue
        oc = {**e.data, **e.options}
        if oc.get(CONF_ROLE) != "central":
            continue
        found += [(x, e.title) for x in sorted(mine & {oc.get(k) for k in keys if oc.get(k)})]
    return found
