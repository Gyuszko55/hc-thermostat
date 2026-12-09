"""0.105.0 (M3) – one settings schema for every body of HC: the integration, hcd and the tools build an instance's
HcConfig the same way, and a second body can follow the first one's settings.

- `build_config(conf, *, demand_contact=None)` – an instance's settings (its entry's data + options) as the decision
  core gets them: the safety defaults by heat source and system, a zone's curve, the explicit settings, the floor
  flag and the wired-thermostat contact. The coordinator used to build this itself and hcd a copy of it; on 12-08 the
  two drifted (a night target changed in the integration stayed 21 °C in hcd's file for a week).
- `DECISION_KEYS` – every setting the decision core reads (the fields of HcConfig). Entity ids, names and the
  instance's links are not among them: each body reads its sensors its own way.
- `decision_settings(conf)` / `differences(a, b)` / `follow(mine, theirs, keep)` – the decision settings of a
  configuration, which of them differ, and `mine` with `theirs` taken over (except the `keep` keys). A redacted
  value (diagnostics) is never taken.
"""

from __future__ import annotations

from dataclasses import fields
from typing import Any, Iterable, Mapping

from .defaults import default_curve, floor_system, source_defaults
from .drives import drive
from .model import HcConfig

SCHEMA_VERSION = 1
DECISION_KEYS: frozenset[str] = frozenset(f.name for f in fields(HcConfig))
REDACTED = "**REDACTED**"


def build_config(conf: Mapping[str, Any], *, demand_contact: bool | None = None) -> HcConfig:
    """The HcConfig of an instance's settings – exactly as the integration's coordinator built it up to 0.104.

    `demand_contact`: None = by the settings (a wired thermostat's contact is the demand of a relay-driven instance);
    hcd passes False (it reads no contact)."""
    data = dict(conf)
    system, source = data.get("system"), data.get("heat_source")
    # a zone of a central modulating boiler asks for a flow by its own system's curve (floor: flat and low)
    curve = ({k: v for k, v in default_curve(system or "", source or "").items() if k != "heat_pump"}
             if data.get("role") == "zone" else {})
    if demand_contact is None:
        demand_contact = bool(data.get("demand_entity")) and drive(data.get("control", "tpi")).relay
    return HcConfig.from_mapping({**source_defaults(system, source), **curve, **data,
                                  "floor_system": floor_system(system), "demand_contact": demand_contact})


def decision_settings(conf: Mapping[str, Any]) -> dict[str, Any]:
    """The settings of `conf` the decision core reads (a redacted value left out)."""
    return {k: v for k, v in conf.items() if k in DECISION_KEYS and v != REDACTED}


def _same(a: Any, b: Any) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool) and not isinstance(b, bool):
        return abs(float(a) - float(b)) < 1e-9
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b))
    return a == b


def differences(mine: Mapping[str, Any], theirs: Mapping[str, Any]) -> list[str]:
    """The decision settings set in `theirs` whose value differs in `mine` (or `mine` does not have)."""
    t = decision_settings(theirs)
    return sorted(k for k, v in t.items() if k not in mine or not _same(mine[k], v))


def follow(mine: Mapping[str, Any], theirs: Mapping[str, Any], keep: Iterable[str] = ()) -> tuple[dict, list[str]]:
    """`mine` with the decision settings of `theirs` taken over, except `keep`; and the keys that changed."""
    keep = set(keep)
    changed = [k for k in differences(mine, theirs) if k not in keep]
    out = dict(mine)
    t = decision_settings(theirs)
    for k in changed:
        out[k] = t[k]
    return out, changed
