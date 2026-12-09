"""0.106.0 (M4a) – what one module offers the others through hass.data, so the display does not reach into the
diagnostics, the settings or the designer (docs/MODULES.md). The owner offers a function at setup; a reader asks for
it by name and gets None (or its default) while it is not offered – the reader then shows less, it never fails.

Names in use: "house_links" (system_ha), "home_plan" (home_ha), "system_model" / "system_summary" (system_ha).
"""

from __future__ import annotations

from typing import Any, Callable

from .const import DOMAIN

_KEY = f"{DOMAIN}_providers"


def offer(hass, name: str, fn: Callable[..., Any]) -> None:
    hass.data.setdefault(_KEY, {})[name] = fn


def ask(hass, name: str, default: Callable[..., Any] | None = None) -> Callable[..., Any] | None:
    return (getattr(hass, "data", None) or {}).get(_KEY, {}).get(name, default)
