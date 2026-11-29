"""0.77.0: one life-safety latch for every HC instance that watches safety inputs (core/safety.py). Kept in hass.data,
saved at once when it trips or clears, announced by an event, a persistent notification and a Repairs entry."""

from __future__ import annotations

from datetime import datetime
import logging

from homeassistant.core import callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .core.safety import ALARM_STATES, SafetyLatch

_LOGGER = logging.getLogger(__name__)
EVENT_STOP = f"{DOMAIN}_safety_stop"
EVENT_CLEAR = f"{DOMAIN}_safety_clear"
ISSUE_ID = "safety_stop"
LOST_ISSUE_ID = "safety_input_lost"  # 0.78.2
NOTE_ID = f"{DOMAIN}_safety_stop"


class SafetyHub:
    def __init__(self, hass) -> None:
        self.hass = hass
        self.latch = SafetyLatch()
        self.watched: dict[str, list[str]] = {}  # entry_id → its inputs
        self._store = Store(hass, 1, f"{DOMAIN}.safety")
        self._loaded = False
        self._announced = False
        self._lost_shown: tuple[str, ...] = ()

    async def async_load(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        self.latch.restore(await self._store.async_load() or {})
        self._announced = self.latch.tripped  # a stop from before the restart was announced then

    def watch(self, entry_id: str, entities: list[str]) -> None:
        if entities:
            self.watched[entry_id] = list(entities)
        else:
            self.watched.pop(entry_id, None)
        self._listen()

    def _listen(self) -> None:
        """0.92.1 (audit HC-125): an input's change wakes every HC instance at once (its next decision checks the latch)
        instead of waiting up to 30 s for the next step. The wired chain stays the real stop."""
        unsub = getattr(self, "_unsub", None)
        if unsub is not None:
            unsub()
            self._unsub = None
        ids = self.inputs()
        if not ids:
            return
        try:
            from homeassistant.helpers.event import async_track_state_change_event
            self._unsub = async_track_state_change_event(self.hass, ids, self._changed)
        except Exception:  # noqa: BLE001 – without the event the 30 s step still checks
            _LOGGER.debug("Could not listen to the safety inputs", exc_info=True)

    @callback  # 0.93.1 (review): in the event loop – unmarked, HA ran it in a worker thread and async_create_task failed there
    def _changed(self, event) -> None:
        new = event.data.get("new_state")
        if new is None or new.state not in ALARM_STATES:
            return  # only an alarm hurries; a clear input waits for the acknowledgement anyway
        self._wake_all()

    def _wake_all(self) -> None:
        entries = getattr(self.hass, "config_entries", None)
        if entries is None:  # a bare hass (tests)
            return
        for entry in entries.async_entries(DOMAIN):
            coord = getattr(entry, "runtime_data", None)
            if coord is not None and hasattr(coord, "async_request_refresh"):
                self.hass.async_create_task(coord.async_request_refresh())

    def inputs(self) -> list[str]:
        return sorted({e for es in self.watched.values() for e in es})

    def check(self, now: datetime) -> bool:
        states = {}
        # 0.92.1 (audit HC-130): while the stop holds, the inputs that tripped it are read too – taking one out of the
        # settings cannot let the stop go with that detector still in alarm (or unread)
        ids = sorted(set(self.inputs()) | (set(self.latch.by) if self.latch.tripped else set()))
        for eid in ids:
            st = self.hass.states.get(eid)
            states[eid] = None if st is None else st.state
        was, was_by = self.latch.tripped, list(getattr(self.latch, "by", []) or [])
        held = self.latch.check(now, states)
        grew = held and was and sorted(getattr(self.latch, "by", []) or []) != sorted(was_by)
        if (held and not was) or grew:
            # 0.92.1 (audit HC-110): a further alarm during a held stop is saved and announced too (the stop itself
            # holds either way; the record says every source)
            self.hass.async_create_task(self._store.async_save(self.latch.state()))
        if held and (not self._announced or grew):
            self._announced = True
            self._announce_stop()
        elif held and getattr(self, "_notice_retry", False):
            self._notices()
        self._sync_lost(now)
        return held

    def _sync_lost(self, now: datetime) -> None:
        """0.78.2 (security review): a safety input without a reading does not trip the stop (the wired chain is the
        real stop) – but after UNKNOWN_REPORT_S it is a Repairs entry, so nobody believes it is watched."""
        lost = tuple(self.latch.lost(now))
        if lost == self._lost_shown:
            return
        self._lost_shown = lost
        try:
            if not lost:
                ir.async_delete_issue(self.hass, DOMAIN, LOST_ISSUE_ID)
                return
            ir.async_create_issue(self.hass, DOMAIN, LOST_ISSUE_ID, is_fixable=False, is_persistent=False,
                                  severity=ir.IssueSeverity.ERROR, translation_key="safety_input_lost",
                                  translation_placeholders={"inputs": self._names(list(lost))})
        except Exception:
            _LOGGER.debug("The lost safety input's Repairs entry could not be updated", exc_info=True)

    def acknowledge(self, who: str | None = None) -> bool:
        now = dt_util.now()
        self.check(now)  # a fresh reading before letting go
        if not self.latch.tripped:
            return True
        if not self.latch.acknowledge(now, who):
            return False
        self._announced = False
        self.hass.async_create_task(self._store.async_save(self.latch.state()))
        self.hass.bus.async_fire(EVENT_CLEAR, {"by": who, "at": now.isoformat()})
        self._wake_all()  # 0.92.1 (audit HC-128): every instance back together, not at its own next step
        try:
            ir.async_delete_issue(self.hass, DOMAIN, ISSUE_ID)
            from homeassistant.components import persistent_notification
            persistent_notification.async_dismiss(self.hass, NOTE_ID)
        except Exception:
            _LOGGER.debug("The safety notices could not be cleared", exc_info=True)
        return True

    def _names(self, entities: list[str]) -> str:
        out = []
        for eid in entities:
            st = self.hass.states.get(eid)
            out.append((st.attributes.get("friendly_name") if st is not None else None) or eid)
        return ", ".join(out)

    def _announce_stop(self) -> None:
        info = self.latch.info()
        self.hass.bus.async_fire(EVENT_STOP, {"by": info["by"], "since": info["since"]})
        _LOGGER.warning("Life-safety stop: %s", self._names(info["by"]))
        self._notices()

    def _notices(self) -> None:
        """The Repairs entry and the notification of a held stop. 0.92.1 (audit HC-142): one that could not be made is
        made again on the next check (the event is not sent again)."""
        info = self.latch.info()
        hu = str(getattr(self.hass.config, "language", "") or "").startswith("hu")
        names = self._names(info["by"])
        self._notice_retry = False
        try:
            ir.async_create_issue(self.hass, DOMAIN, ISSUE_ID, is_fixable=False, is_persistent=True,
                                  severity=ir.IssueSeverity.CRITICAL, translation_key="safety_stop",
                                  translation_placeholders={"by": names})
            from homeassistant.components import persistent_notification
            persistent_notification.async_create(
                self.hass,
                (f"Életvédelmi leállítás: {names}. Minden HC-példány kikapcsolta a hőtermelőjét (a valódi leállítás a "
                 "bekötött biztonsági láncé). Újraindítás csak kézi nyugtázással "
                 "(Életvédelmi leállítás nyugtázása gomb), ha minden érzékelő újra nyugalmi állapotban van.") if hu else
                (f"Life-safety stop: {names}. Every HC instance switched its heat output off (the wired safety chain "
                 "does the real stop). It restarts only when acknowledged "
                 "(Acknowledge the life-safety stop button) with every detector clear again."),
                title="HC – ÉLETVÉDELMI LEÁLLÍTÁS" if hu else "HC – LIFE-SAFETY STOP", notification_id=NOTE_ID)
        except Exception:
            self._notice_retry = True
            _LOGGER.warning("The life-safety stop's notices could not be created – tried again", exc_info=True)


def sync_source_problem(hass, entry, entity: str | None, error: str | None, owner) -> None:
    """0.92.1 (audit HC-171 / 172): a heat source HC switches directly (central boiler, buffer) that cannot be switched –
    the call raises, or the entity is unavailable – for three steps in a row is a Repairs entry ("write_error"); it
    goes when a switch works again. `owner` keeps the streak and what is shown."""
    owner._src_streak = (getattr(owner, "_src_streak", 0) + 1) if error else 0
    show, shown = owner._src_streak >= 3, getattr(owner, "_src_err_shown", False)
    if show == shown or not entity:
        return
    issue_id = f"write_error_{entry.entry_id}_{entity}"
    try:
        if show:
            ir.async_create_issue(hass, DOMAIN, issue_id, is_fixable=False, is_persistent=False,
                                  severity=ir.IssueSeverity.ERROR, translation_key="write_error",
                                  translation_placeholders={"name": entry.title, "entity": entity,
                                                            "error": str(error)[:200]})
        else:
            ir.async_delete_issue(hass, DOMAIN, issue_id)
    except Exception:  # a report – it must never stop the switching
        _LOGGER.debug("The heat source Repairs entry could not be updated", exc_info=True)
        return
    owner._src_err_shown = show


def sync_stop_unconfirmed(hass, entry, stop: bool, entity: str | None, owner) -> None:
    """0.92.1 (audit HC-116): a life-safety stop whose heat source HC cannot see off (unavailable, unknown, gone, or
    still on after the command) for two steps in a row is a Repairs entry – the decision is off, the device is not
    confirmed. `owner` (the coordinator) keeps the streak and what is shown."""
    state = hass.states.get(entity) if entity else None
    bad = bool(stop and entity and (state is None or state.state != "off"))
    owner._stop_streak = (getattr(owner, "_stop_streak", 0) + 1) if bad else 0
    show, shown = owner._stop_streak >= 2, getattr(owner, "_stop_unconfirmed", False)
    if show == shown:
        return
    issue_id = f"safety_unconfirmed_{entry.entry_id}"
    try:
        if show:
            ir.async_create_issue(hass, DOMAIN, issue_id, is_fixable=False, is_persistent=False,
                                  severity=ir.IssueSeverity.CRITICAL, translation_key="safety_unconfirmed",
                                  translation_placeholders={"name": entry.title, "entity": entity,
                                                            "state": state.state if state is not None else "–"})
        else:
            ir.async_delete_issue(hass, DOMAIN, issue_id)
    except Exception:  # a report – it must never stop the stop (tried again next step)
        _LOGGER.debug("The unconfirmed-stop Repairs entry could not be updated", exc_info=True)
        return
    owner._stop_unconfirmed = show


def stop_hub(hass, own: SafetyHub | None = None) -> SafetyHub | None:
    """0.78.2 (security review M3): the latch an instance has to honour – its own (it watches safety inputs), else the
    shared one whenever any HC instance watches inputs or the latch holds. A central boiler, a buffer, a circuit or a
    room without inputs of its own stops with the house all the same."""
    if own is not None:
        return own
    hub = hass.data.get(f"{DOMAIN}_safety") if hass is not None and hasattr(hass, "data") else None
    if hub is None or not (hub.watched or hub.latch.tripped):
        return None
    return hub


def stop_held(hass, now: datetime, own: SafetyHub | None = None) -> tuple[bool, list[str]]:
    """0.78.2: (the stop holds?, the inputs that tripped it); a check that fails counts as what the latch last knew –
    unknown as tripped."""
    hub = stop_hub(hass, own)
    if hub is None:
        return False, []
    try:
        held = bool(hub.check(now))
    except Exception:
        held = bool(getattr(hub.latch, "tripped", True))
    return held, list(getattr(hub.latch, "by", []) or [])


def hub_of(hass) -> SafetyHub:
    hub = hass.data.get(f"{DOMAIN}_safety")
    if hub is None:
        hub = hass.data[f"{DOMAIN}_safety"] = SafetyHub(hass)
    return hub
