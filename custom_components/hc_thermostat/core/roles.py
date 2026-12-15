"""Roles: who may do what with HC – shared by the Home Assistant integration and hcd.

Four roles, from the most to the least:

    owner      (tulajdonos)  everything, also who has which role
    installer  (szerelő)     every setting, tests that write (a Modbus probe), export, diagnostics
    service    (szerviz)     reads everything: the panel, diagnostics, export – changes nothing
    resident   (lakó)        only the targets (the thermostats themselves), no panel

An assignment may end (`until`, a local date or an ISO time): after it the person has no role at all – a service
partner's access for a week, an installer's until the hand-over.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Any, Iterable, Mapping

OWNER, INSTALLER, SERVICE, RESIDENT = "owner", "installer", "service", "resident"
ROLES = (OWNER, INSTALLER, SERVICE, RESIDENT)  # most first

# what a role may do
VIEW = "view"          # the panel, the status page, history, diagnostics
EXPORT = "export"      # the one-click export
SETTINGS = "settings"  # change an instance's settings, a house, the week program
WRITE_TEST = "write_test"  # a write that goes to a device by hand (the Modbus probe)
MANAGE = "manage"      # who has which role
TARGET = "target"      # set the targets

CAN: dict[str, frozenset[str]] = {
    OWNER: frozenset({VIEW, EXPORT, SETTINGS, WRITE_TEST, MANAGE, TARGET}),
    INSTALLER: frozenset({VIEW, EXPORT, SETTINGS, WRITE_TEST, TARGET}),
    SERVICE: frozenset({VIEW, EXPORT}),
    RESIDENT: frozenset({TARGET}),
}

NAMES = {
    "hu": {OWNER: "Tulajdonos", INSTALLER: "Szerelő", SERVICE: "Szerviz", RESIDENT: "Lakó"},
    "en": {OWNER: "Owner", INSTALLER: "Installer", SERVICE: "Service", RESIDENT: "Resident"},
}


def can(role: str | None, what: str) -> bool:
    return bool(role) and what in CAN.get(role, frozenset())


def _until(value: Any) -> datetime | None:
    """`until` as an aware UTC time; a date alone lasts to the end of that day (UTC – a day's grace is no harm)."""
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day, 23, 59, 59, tzinfo=timezone.utc)
    text = str(value).strip()
    try:
        if len(text) == 10:
            d = date.fromisoformat(text)
            return datetime(d.year, d.month, d.day, 23, 59, 59, tzinfo=timezone.utc)
        when = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError(f"not a date or time: {value!r}") from None
    return when if when.tzinfo else when.replace(tzinfo=timezone.utc)


@dataclass(frozen=True)
class Grant:
    """One person's role. `who`: a Home Assistant user id, or hcd's user name."""

    who: str
    role: str
    until: datetime | None = None
    name: str | None = None  # shown only (who it is)
    note: str | None = None  # shown only ("boiler service, Kft.")

    def active(self, now: datetime | None = None) -> bool:
        now = now or datetime.now(timezone.utc)
        return self.until is None or now <= self.until

    def as_dict(self) -> dict[str, Any]:
        return {"who": self.who, "role": self.role, "until": self.until.isoformat() if self.until else None,
                "name": self.name, "note": self.note}


def grant(raw: Mapping[str, Any]) -> Grant:
    who = str(raw.get("who") or "").strip()
    role = str(raw.get("role") or "").strip()
    if not who:
        raise ValueError("a role needs a person (`who`)")
    if role not in ROLES:
        raise ValueError(f"unknown role {role!r} (one of {', '.join(ROLES)})")
    return Grant(who, role, _until(raw.get("until")), (raw.get("name") or None), (raw.get("note") or None))


def grants(raws: Iterable[Mapping[str, Any]]) -> list[Grant]:
    out: dict[str, Grant] = {}
    for raw in raws or ():
        g = grant(raw)
        out[g.who] = g  # one role a person; the later one wins
    return list(out.values())


def role_of(who: str | None, table: Iterable[Grant], *, admin: bool = False, now: datetime | None = None) -> str | None:
    """The person's role now. A Home Assistant administrator with no assignment is the owner, as before roles existed
    (`admin`); with one, the assignment decides – an installer who is an administrator stays an installer in HC.
    An ended assignment is no role (an administrator's falls back to nothing too: the owner set an end on purpose)."""
    for g in table:
        if g.who == who:
            return g.role if g.active(now) else None
    return OWNER if admin else None


def check_change(table: list[Grant], new: list[Grant], *, by: str | None, admin_ids: Iterable[str] = ()) -> None:
    """A new role table must leave the house an owner: at least one active owner assignment, or an administrator
    with no assignment (who is the owner by default). Raises ValueError when it would lock everyone out."""
    now = datetime.now(timezone.utc)
    assigned = {g.who for g in new}
    if any(g.role == OWNER and g.active(now) for g in new):
        return
    if any(a not in assigned for a in admin_ids):
        return
    raise ValueError("no owner would be left – keep at least one owner")


def summary(table: Iterable[Grant], lang: str = "hu", now: datetime | None = None) -> list[dict[str, Any]]:
    names = NAMES.get(lang, NAMES["en"])
    return [{**g.as_dict(), "role_name": names[g.role], "active": g.active(now)} for g in table]
