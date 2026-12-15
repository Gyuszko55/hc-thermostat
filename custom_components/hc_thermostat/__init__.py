"""HC Thermostat: a heating supervisor above thermostats, with its own regulator."""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.storage import Store

from .buffer_coordinator import BufferCoordinator
from .central_coordinator import CentralCoordinator
from .circuit_coordinator import CircuitCoordinator
from .hp_coord_coordinator import HpCoordCoordinator
from .const import CENTRAL_PLATFORMS, CIRCUIT_PLATFORMS, CONF_ROLE, DOMAIN, HP_COORD_PLATFORMS, LITE_PLATFORMS, PLATFORMS
from .coordinator import HcCoordinator, note_ha_start
from .rename import async_track_renames
from .rooms_ha import auto_humidity
from .wizard import async_register_panels, async_remove_panels, async_setup_wizard

_LOGGER = logging.getLogger(__name__)
AUTO_HUMIDITY_DONE = "humidity_auto"

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """The setup wizard panel ("HC setup" in the sidebar), available at any time."""
    note_ha_start(hass)  # the restart protection counts from here
    _setup_shared(hass)  # M6a: before the wizard, which asks for the go-live checklist
    from .roles_ha import async_setup_roles  # 0.114.0: roles, before any command or panel is used
    await async_setup_roles(hass)
    from .export_ha import async_setup_export  # 0.114.0: the one-click export
    async_setup_export(hass)
    await async_setup_wizard(hass)
    from .diag_ha import async_setup_diag  # M5: the Diagnostics tab's data
    async_setup_diag(hass)
    from .lite import async_register_actions
    async_register_actions(hass)  # HC Lite comfort / vacation
    return True


def _setup_shared(hass: HomeAssistant) -> None:
    """M6a: what one module needs of another, offered here (the one place that knows them all), and the
    commands the setup wizard used to register for the others. Once per Home Assistant run."""
    if hass.data.get(f"{DOMAIN}_shared"):
        return
    hass.data[f"{DOMAIN}_shared"] = True
    from homeassistant.components import websocket_api
    from .info import ws_ai_report_run, ws_hp_history, ws_info, ws_info_list, ws_week_set
    from .energy_curve import ws_energy_curve
    from .providers import offer
    from .readiness import async_check, outputs_of, static_check, ws_readiness
    from .tuning_ha import ws_advice
    offer(hass, "readiness_check", async_check)  # the settings: going live waits for it
    offer(hass, "static_check", static_check)  # the setup wizard: a new or changed instance
    offer(hass, "outputs_of", outputs_of)  # the settings: did a restore change the outputs
    for cmd in (ws_info_list, ws_hp_history, ws_info, ws_ai_report_run, ws_week_set,  # the info page
                ws_readiness,  # the go-live checklist
                ws_advice,  # advice from the last days' numbers
                ws_energy_curve):  # the Energy view: energy against the outdoor temperature
        websocket_api.async_register_command(hass, cmd)


def _central(entry: ConfigEntry) -> bool:
    """A central boiler, a buffer tank or a mixing circuit: no thermostat of its own, only its decision entities."""
    return entry.data.get(CONF_ROLE) in ("central", "buffer", "circuit", "hp_coord", "lite")


def _platforms(entry: ConfigEntry) -> list[str]:
    role = entry.data.get(CONF_ROLE)
    if role == "lite":
        return LITE_PLATFORMS
    return HP_COORD_PLATFORMS if role == "hp_coord" else CIRCUIT_PLATFORMS if role == "circuit" else CENTRAL_PLATFORMS


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    await async_register_panels(hass)  # back after the last instance was deleted
    if _central(entry):
        if entry.data.get(CONF_ROLE) == "lite":  # HC Lite – a Shelly script heats, HA manages it
            from .lite import LiteCoordinator
            central = LiteCoordinator(hass, entry)
            await central.async_load()  # the settings revision of the last sync
        elif entry.data.get(CONF_ROLE) == "buffer":
            central = BufferCoordinator(hass, entry)
            await central.async_load()
        elif entry.data.get(CONF_ROLE) in ("circuit", "hp_coord"):  # shadow only
            central = (CircuitCoordinator if entry.data.get(CONF_ROLE) == "circuit" else HpCoordCoordinator)(hass, entry)
            await central.async_load()

            async def _save_circuit(_event) -> None:
                await central.async_save()

            entry.async_on_unload(hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, _save_circuit))
        else:
            central = CentralCoordinator(hass, entry)
            await central.async_load()  # when the pump last ran (pump exercise, 0.39.0)
        await central.async_config_entry_first_refresh()
        entry.runtime_data = central
        await hass.config_entries.async_forward_entry_setups(entry, _platforms(entry))
        entry.async_on_unload(entry.add_update_listener(_async_reload))
        entry.async_on_unload(async_track_renames(hass, entry))  # a renamed entity is followed
        return True
    _auto_humidity(hass, entry)
    coordinator = HcCoordinator(hass, entry)
    await coordinator.async_load()
    await coordinator.async_backfill()
    await coordinator.async_backfill_rooms()
    await coordinator.async_refresh_climate()  # the energy rating's year of outdoor means
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    entry.async_on_unload(coordinator.async_track_target_source())
    entry.async_on_unload(coordinator.async_track_runs())  # heating runs counted on the relay's switch-on
    entry.async_on_unload(coordinator.async_track_managed())  # two-way with the managed thermostat
    entry.async_on_unload(coordinator.async_track_room_presence())  # room presence sources
    # the house's AI analysis – kept over a restart, made daily when an AI Task entity is given
    from .ai_report import AiReporter
    coordinator.ai = AiReporter(hass, entry)
    await coordinator.ai.async_load()
    if coordinator.ai.ai_entity:
        from homeassistant.helpers.event import async_track_time_change
        hour, minute, second = coordinator.ai.daily_time()

        async def _daily(_now) -> None:
            await coordinator.ai.async_run()
            coordinator.async_update_listeners()

        entry.async_on_unload(async_track_time_change(hass, _daily, hour=hour, minute=minute, second=second))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    entry.async_on_unload(async_track_renames(hass, entry))  # a renamed entity is followed
    # the instance's Repairs entry goes with it (a reload builds it again when the problem is still there)
    entry.async_on_unload(lambda: ir.async_delete_issue(hass, DOMAIN, f"sensor_problem_{entry.entry_id}"))
    entry.async_on_unload(lambda: ir.async_delete_issue(hass, DOMAIN, f"source_problem_{entry.entry_id}"))

    async def _save(_event) -> None:
        await coordinator.async_save()

    entry.async_on_unload(hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, _save))
    return True


def _auto_humidity(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """once per instance, the humidity sensors of the rooms' thermometers go into the settings (the user can
    untick them in the rooms form; they are not added back)."""
    if entry.options.get(AUTO_HUMIDITY_DONE):
        return
    try:
        found = auto_humidity(hass, {**entry.data, **entry.options}, entry.entry_id) or {}
    except Exception:  # a convenience: the instance starts without it
        _LOGGER.debug("No humidity sensors found for the rooms", exc_info=True)
        found = {}
    # before the update listener is set: no reload
    hass.config_entries.async_update_entry(entry, options={**entry.options, **found, AUTO_HUMIDITY_DONE: True})
    if found:
        _LOGGER.info("%s: humidity sensors of the rooms added to the settings", entry.title)


async def _async_reload(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """The instance is deleted: its store goes. TRV heads and the managed thermostat keep the last target HC wrote
    (nothing is written back – README "Removing an instance"). The last instance takes the panels with it."""
    await Store(hass, 1, f"{DOMAIN}.{entry.entry_id}").async_remove()
    await Store(hass, 1, f"{DOMAIN}.{entry.entry_id}.history").async_remove()  # the settings history
    if not [e for e in hass.config_entries.async_entries(DOMAIN) if e.entry_id != entry.entry_id]:
        async_remove_panels(hass)


def _release(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """audit HC-003 / 009 / 083: an unloaded instance (removed, reloaded) no longer watches its safety inputs
    for the shared life-safety latch, and its own Repairs entries go with it – a reload builds them again when the
    problem is still there."""
    hub = hass.data.get(f"{DOMAIN}_safety")
    if hub is not None:
        try:
            hub.watch(entry.entry_id, [])
        except Exception:  # noqa: BLE001
            _LOGGER.debug("Could not release the safety inputs", exc_info=True)
    try:
        reg = ir.async_get(hass)
        for dom, issue_id in list(reg.issues):
            if dom == DOMAIN and entry.entry_id in issue_id:
                ir.async_delete_issue(hass, DOMAIN, issue_id)
    except Exception:  # noqa: BLE001
        _LOGGER.debug("Could not clear the instance's Repairs entries", exc_info=True)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    if _central(entry):
        if entry.data.get(CONF_ROLE) in ("central", "circuit", "hp_coord"):
            await entry.runtime_data.async_save()
        ok = await hass.config_entries.async_unload_platforms(entry, _platforms(entry))
    else:
        await entry.runtime_data.async_save()
        if (load := entry.runtime_data.supervisor.load) is not None:
            load.manager.release(load.name)  # free its room at once (options changed, removed)
        ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if ok:
        _release(hass, entry)
    return ok
