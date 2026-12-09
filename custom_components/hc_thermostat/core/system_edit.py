"""0.109.0 (M6b) – editing the system on its drawing: from a list of edits to the settings and home-plan changes they
mean, with what blocks them and what to look at. Pure: no Home Assistant; system_ha.py reads the settings, shows the
preview and saves.

An edit changes one thing the drawing shows, and each maps to one setting (or one home-plan field):

    {"op": "source_kind", "entry": id, "value": kind}        heat source kind      -> heat_source
    {"op": "system",      "entry": id, "value": system}      a circuit's emitters   -> system (mixing circuit: circuit_kind)
    {"op": "zone_feed",   "entry": zone, "value": [ids]}     who feeds a zone       -> zone_entities of the central /
                                                                                       tank / mixing circuit instances
    {"op": "tank",        "entry": id, "value": tank id}     a mixing circuit's / heat pump's tank
                                                                                    -> circuit_buffer / hp_buffer
    {"op": "room_heated", "plan": id, "area": a, "value": b} a room heated or not  -> the home plan's areas
    {"op": "room_types",  "plan": id, "area": a, "value": [types]}  its heating types -> the home plan's rooms

Decision A of 2026-12-09: an instance that is not in shadow mode is not changed here – "switch it to shadow mode
first". The home plan (heated / types) can be edited for every house: HC does not decide by it.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field, replace

from .home_plan import HEATING_TYPES, HEATED, UNHEATED
from .matrix import ROOM_SOURCES, SOURCES, SYSTEMS, Status, cell, controls
from .system import SystemModel

CIRCUIT_KINDS = ("radiator", "floor")  # core/circuit.py KINDS (a mixing circuit's emitters)
OPS = ("source_kind", "system", "zone_feed", "tank", "room_heated", "room_types")
SHADOW = "shadow"
FEEDERS = ("central", "buffer", "circuit")  # the roles that list zones (zone_entities)
TANK_KEY = {"circuit": "circuit_buffer", "hp_coord": "hp_buffer"}

TEXT = {
    "unknown_op": ("Ismeretlen módosítás.", "Unknown change."),
    "unknown": ("Nincs ilyen HC-példány.", "No such HC instance."),
    "live": ("{who}: élesen fut – előbb állítsd árnyék módba, utána módosítható itt.",
             "{who}: running live – switch it to shadow mode first, then it can be changed here."),
    "lite": ("{who}: HC Lite – a beállítása a Shellyn van, itt nem módosítható.",
             "{who}: HC Lite – its settings live on the Shelly, not changed here."),
    "role": ("{who}: ennél a szerepnél ez nem módosítható.", "{who}: this cannot be changed for this role."),
    "value": ("{who}: érvénytelen érték ({value}).", "{who}: not a valid value ({value})."),
    "control": ("{who}: a mostani vezérlés ({control}) ezzel nem működik – előbb a beállításban válts vezérlést "
                "({allowed}).",
                "{who}: its control ({control}) does not work with this – change the control in the settings first "
                "({allowed})."),
    "not_recommended": ("{who}: az ajánló táblázat szerint ez a párosítás nem ajánlott: {text}",
                        "{who}: the recommendation table does not recommend this pair: {text}"),
    "room_unit": ("{who}: helyiségi egység és vizes kör között vált – a körök és a hőleadók a rajzon átrendeződnek.",
                  "{who}: switches between a room unit and a water loop – the circuits and emitters are redrawn."),
    "timing": ("{who}: a ciklusidők és a fűtési görbe a régiek maradnak – a beállításban nézd át az ajánlottat.",
               "{who}: the cycle times and the heating curve stay as they are – check the recommended ones in the "
               "settings."),
    "no_zone_entity": ("{who}: a zónának nincs saját termosztát-entitása, nem lehet hozzárendelni.",
                       "{who}: the zone has no thermostat entity of its own, it cannot be assigned."),
    "other_house": ("{who}: másik házhoz tartozik.", "{who}: belongs to another house."),
    "no_plan": ("Nincs ilyen otthon-terv.", "No such home plan."),
    "no_area": ("A helyiség ({area}) nincs az otthon-tervben.", "The room ({area}) is not on the home plan."),
    "still_controlled": ("{room}: fűtetlennek jelölöd, de {who} továbbra is fűti – ezt a beállításban a helyiségeknél "
                         "lehet kivenni.",
                         "{room}: marked unheated, but {who} still heats it – take it out in the settings' rooms."),
}


@dataclass
class Result:
    settings: dict[str, dict] = field(default_factory=dict)  # entry id -> {key: new value}
    before: dict[str, dict] = field(default_factory=dict)  # entry id -> {key: old value}
    plans: dict[str, dict] = field(default_factory=dict)  # plan id -> the whole new plan
    plan_rows: list[dict] = field(default_factory=list)  # {"plan", "area", "what", "old", "new"}
    blocks: list[dict] = field(default_factory=list)
    warns: list[dict] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.blocks

    def as_dict(self) -> dict:
        return {"settings": self.settings, "before": self.before, "plans": list(self.plans), "plan_rows": self.plan_rows,
                "blocks": self.blocks, "warns": self.warns, "ok": self.ok}


def _msg(code: str, **kw) -> dict:
    hu, en = TEXT[code]
    return {"code": code, "text_hu": hu.format(**kw), "text_en": en.format(**kw), "refs": [str(v) for v in kw.values()
                                                                                         if isinstance(v, str)][:3]}


def _same(a, b) -> bool:
    """Equal settings; a list of names in any order is the same list (0.110.1: a list of anything else – the rooms
    are dicts – is compared as it is, never sorted)."""
    if isinstance(a, (list, tuple)) or isinstance(b, (list, tuple)):
        a, b = list(a or []), list(b or [])
        if all(isinstance(x, str) for x in a + b):
            return sorted(a) == sorted(b)
        return a == b
    return a == b


def plan_edits(model: SystemModel, confs: dict[str, dict], zone_entity: dict[str, str], plans: dict[str, dict],
               edits: list[dict], titles: dict[str, str] | None = None,
               entry_of_entity: dict[str, str] | None = None) -> Result:
    """What the edits change. `confs`: entry id -> its settings ({**data, **options}); `zone_entity`: a zone
    instance's entry id -> its own thermostat entity (what a feeder gets when the zone is added); `entry_of_entity`:
    any listed entity -> its instance (a feeder may list another thermostat of the zone); `plans`: plan id -> the
    stored plan."""
    entry_of = entry_of_entity or {}
    res = Result()
    work = {e: dict(c) for e, c in confs.items()}
    new_plans: dict[str, dict] = {}
    house_of = {i.entry_id: h.id for h in model.houses for i in h.instances}
    titles = titles or {i.entry_id: i.title for h in model.houses for i in h.instances}
    who = lambda e: titles.get(e) or e  # noqa: E731
    touched: dict[str, set[str]] = {}  # entry id -> the settings an edit set (0.110.1: only these are compared)

    def editable(eid: str) -> bool:
        if eid not in work:
            res.blocks.append(_msg("unknown"))
            return False
        c = work[eid]
        if c.get("role") == "lite":
            res.blocks.append(_msg("lite", who=who(eid)))
            return False
        if str(c.get("mode") or SHADOW) != SHADOW:
            res.blocks.append(_msg("live", who=who(eid)))
            return False
        return True

    def put(eid: str, key: str, value) -> None:
        touched.setdefault(eid, set()).add(key)
        work[eid][key] = value

    for ed in edits or []:
        op, eid, value = ed.get("op"), ed.get("entry"), ed.get("value")
        if op not in OPS:
            res.blocks.append(_msg("unknown_op"))
            continue
        if op == "source_kind":
            if not editable(eid):
                continue
            c = work[eid]
            role = c.get("role", "standalone")
            if role not in ("standalone", "central", "buffer") or (role == "buffer" and not c.get("boiler_entity")):
                res.blocks.append(_msg("role", who=who(eid)))
                continue
            if value not in SOURCES:
                res.blocks.append(_msg("value", who=who(eid), value=str(value)))
                continue
            old = c.get("heat_source") or "onoff_boiler"
            if value == old:
                continue
            system = c.get("system")
            if role == "standalone":
                allowed = controls(value, system)
                if c.get("control") not in allowed:
                    res.blocks.append(_msg("control", who=who(eid), control=str(c.get("control")),
                                           allowed=", ".join(allowed)))
                    continue
                if (value in ROOM_SOURCES) != (old in ROOM_SOURCES):
                    res.warns.append(_msg("room_unit", who=who(eid)))
            if system in SYSTEMS and cell(system, value).status == Status.NOT_RECOMMENDED:
                cl = cell(system, value)
                res.warns.append(_msg("not_recommended", who=who(eid), text=cl.text_hu) | {
                    "text_en": TEXT["not_recommended"][1].format(who=who(eid), text=cl.text_en)})
            res.warns.append(_msg("timing", who=who(eid)))
            put(eid, "heat_source", value)
        elif op == "system":
            if not editable(eid):
                continue
            c = work[eid]
            role = c.get("role", "standalone")
            if role == "circuit":
                if value not in CIRCUIT_KINDS:
                    res.blocks.append(_msg("value", who=who(eid), value=str(value)))
                    continue
                if value != (c.get("circuit_kind") or "radiator"):
                    put(eid, "circuit_kind", value)
                continue
            if role not in ("standalone", "zone") or (c.get("heat_source") or "onoff_boiler") in ROOM_SOURCES:
                res.blocks.append(_msg("role", who=who(eid)))
                continue
            if value not in SYSTEMS or value == "room_unit":
                res.blocks.append(_msg("value", who=who(eid), value=str(value)))
                continue
            if value == c.get("system"):
                continue
            source = c.get("heat_source") or "onoff_boiler"
            allowed = controls(source, value)
            if c.get("control") not in allowed:
                res.blocks.append(_msg("control", who=who(eid), control=str(c.get("control")),
                                       allowed=", ".join(allowed)))
                continue
            if cell(value, source).status == Status.NOT_RECOMMENDED:
                cl = cell(value, source)
                res.warns.append(_msg("not_recommended", who=who(eid), text=cl.text_hu) | {
                    "text_en": TEXT["not_recommended"][1].format(who=who(eid), text=cl.text_en)})
            put(eid, "system", value)
        elif op == "zone_feed":
            if eid not in work or work[eid].get("role") != "zone":
                res.blocks.append(_msg("role", who=who(eid)) if eid in work else _msg("unknown"))
                continue
            if not editable(eid):  # a live zone's heat is not rerouted here either (decision A)
                continue
            ent = zone_entity.get(eid)
            if not ent:
                res.blocks.append(_msg("no_zone_entity", who=who(eid)))
                continue
            want = [v for v in (value or []) if isinstance(v, str)]
            bad = False
            for f in want:
                if f not in work or work[f].get("role") not in FEEDERS:
                    res.blocks.append(_msg("role", who=who(f)) if f in work else _msg("unknown"))
                    bad = True
                elif house_of.get(f) is not None and house_of.get(f) != house_of.get(eid):
                    res.blocks.append(_msg("other_house", who=who(f)))
                    bad = True
            if bad:
                continue
            for f, c in work.items():
                if c.get("role") not in FEEDERS:
                    continue
                listed = [z for z in (c.get("zone_entities") or []) if isinstance(z, str)]
                mine = [z for z in listed if z == ent or entry_of.get(z) == eid]
                if bool(mine) == (f in want):
                    continue
                if not editable(f):
                    continue
                put(f, "zone_entities", [z for z in listed if z not in mine] if mine else listed + [ent])
        elif op == "tank":
            if not editable(eid):
                continue
            key = TANK_KEY.get(work[eid].get("role", ""))
            if key is None:
                res.blocks.append(_msg("role", who=who(eid)))
                continue
            if value not in work or work[value].get("role") != "buffer":
                res.blocks.append(_msg("value", who=who(eid), value=str(value)))
                continue
            if house_of.get(value) is not None and house_of.get(value) != house_of.get(eid):
                res.blocks.append(_msg("other_house", who=who(value)))  # 0.110.1: a tank of another house
                continue
            if value != work[eid].get(key):
                put(eid, key, value)
        else:  # the home plan
            pid, area = ed.get("plan"), ed.get("area")
            plan = new_plans.get(pid) or (copy.deepcopy(plans[pid]) if pid in plans else None)
            if plan is None:
                res.blocks.append(_msg("no_plan"))
                continue
            areas = plan.setdefault("areas", {})
            if areas.get(area) not in (HEATED, UNHEATED):
                res.blocks.append(_msg("no_area", area=str(area)))
                continue
            if op == "room_heated":
                new = HEATED if value else UNHEATED
                if new == areas[area]:
                    continue
                res.plan_rows.append({"plan": pid, "area": area, "what": "heated", "old": areas[area] == HEATED,
                                      "new": bool(value)})
                areas[area] = new
                if not value:
                    room = next((r for h in model.houses for r in h.rooms if r.id == area), None)
                    if room is not None and room.controlled_by:
                        res.warns.append(_msg("still_controlled", room=room.name,
                                              who=", ".join(who(e) for e in room.controlled_by)))
            else:
                types = [t for t in dict.fromkeys(value or []) if isinstance(t, str)]
                if any(t not in HEATING_TYPES for t in types):
                    res.blocks.append(_msg("value", who=str(area), value=",".join(types)))
                    continue
                rooms = plan.setdefault("rooms", {})
                old = list((rooms.get(area) or {}).get("types") or [])
                if _same(old, types):
                    continue
                res.plan_rows.append({"plan": pid, "area": area, "what": "types", "old": old, "new": types})
                rooms[area] = {**(rooms.get(area) or {}), "types": types}
            new_plans[pid] = plan

    for eid in sorted(touched):
        diff = {k: work[eid][k] for k in sorted(touched[eid]) if not _same(confs[eid].get(k), work[eid][k])}
        if diff:
            res.settings[eid] = diff
            res.before[eid] = {k: confs[eid].get(k) for k in diff}
    res.plans = {pid: p for pid, p in new_plans.items() if p != plans.get(pid)}
    return res


def instances_after(instances: list, settings: dict[str, dict], entry_of_entity: dict[str, str]) -> list:
    """The builder's inputs (core/system_build.py InstanceIn) with the changed settings – so the drawing after the save
    can be built (and tested) without Home Assistant."""
    out = []
    for m in instances:
        ch = settings.get(m.entry_id) or {}
        kw = {}
        if "heat_source" in ch:
            kw["heat_source"] = ch["heat_source"]
        if "system" in ch:
            kw["system"] = ch["system"]
        if "circuit_kind" in ch:
            kw["circuit_kind"] = ch["circuit_kind"]
        if "zone_entities" in ch:
            kw["zone_entries"] = tuple(e for e in (entry_of_entity.get(z) for z in ch["zone_entities"]) if e)
        if "circuit_buffer" in ch or "hp_buffer" in ch:
            kw["feeds_from"] = tuple(t for t in (ch.get("circuit_buffer"), ch.get("hp_buffer")) if t) or m.feeds_from
        out.append(replace(m, **kw) if kw else m)
    return out
