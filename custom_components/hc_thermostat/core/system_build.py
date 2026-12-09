"""0.103.0 (M1) – the system model (core/system.py) built from today's settings and the home plans.

Input: one `InstanceIn` per HC instance (what its settings say: role, heat source, hydraulics, rooms, the instances
it is linked to) and the home plans (core/home_plan.py parse_plan form). The houses are the ones core/house.py finds
(the info panel's houses), so the model and the panels agree on what one house is.

Per role:
- standalone / lite: a source; a water source gets a `direct` circuit to the instance's heated rooms, a room unit
  (AC, electric or storage heater) heats its leading room directly;
- central: a source, every zone instance listed under it a `zone` circuit on it;
- buffer: the tank (a source that stores), its relay-driven charger, its zones;
- circuit: a `mixing` circuit on its tank; the zones it lists hang on it (`parents`);
- hp_coord: a heat pump charging its tank; a wood signal on it or on the tank adds a wood boiler;
- zone: a `zone` circuit; with nobody listing it, without a source (a note says so).
The home plan adds the rooms' size, the unheated rooms, the heating types (a stove HC never switches) and the drawn
boiler / heat pump / AC units. Notes list what looks incomplete; they never change anything.
"""

from __future__ import annotations

from dataclasses import dataclass

from .house import Facts, houses
from .emitter_profiles import profile
from .matrix import ROOM_SOURCES
from .system import (BUFFER_TANK, DIRECT, INFO, MIXING, WARN, WOOD_BOILER, ZONE, Circuit, Emitter, House, Instance,
                     Note, Room, Source, SystemModel)


@dataclass(frozen=True)
class RoomIn:
    key: str
    name: str = ""
    area: str | None = None
    heated: bool = True
    thermometers: tuple[str, ...] = ()
    trvs: tuple[str, ...] = ()
    windows: tuple[str, ...] = ()


@dataclass(frozen=True)
class InstanceIn:
    entry_id: str
    title: str = ""
    role: str = "standalone"
    mode: str = "shadow"
    heat_source: str | None = None
    system: str | None = None
    control: str | None = None
    rooms: tuple[RoomIn, ...] = ()
    leading: str | None = None  # the leading room's key
    zone_area: str | None = None  # the separate zone behind a door (a terrace)
    zone_entries: tuple[str, ...] = ()  # central / buffer / circuit: the zone instances it lists
    feeds_from: tuple[str, ...] = ()  # circuit / hp_coord: its tank's entry id
    link: str = "auto"
    home_name: str = ""
    circuit_kind: str | None = None  # mixing circuit: radiator / floor
    charger: bool = False  # buffer: a relay that charges the tank (a boiler)
    wood: bool = False  # buffer / hp_coord: a wood boiler signal or thermometer


 # 0.104.0 (M2c): the heating types a hydraulic system means for its rooms come from the emitter profiles
ROOM_UNIT_EMITTER = {"air_conditioner": "air_conditioner", "electric_heater": "electric",
                     "storage_heater": "storage_heater"}
# home plan markers (core/home_plan.py MARKER_ID) -> the source kinds that answer them
PLAN_MARKERS = {
    "boiler": ("onoff_boiler", "modulating_boiler", "electric_boiler", "pellet_boiler", BUFFER_TANK),
    "hp": ("heat_pump",), "acin": ("air_conditioner",), "acout": ("air_conditioner",),
}
PLAN_MARKER_NAMES = {"boiler": ("kazán", "boiler"), "hp": ("hőszivattyú", "heat pump"),
                     "acin": ("klíma beltéri egység", "AC indoor unit"), "acout": ("klíma kültéri egység", "AC outdoor unit")}

NOTE_TEXT = {
    "room_no_emitter": ("{room}: fűtött helyiség, de nincs hozzá hőleadó.",
                        "{room}: a heated room without a heat emitter."),
    "circuit_no_source": ("{circuit}: a kör nem kap hőt egyetlen hőtermelőtől sem (nem szerepel központi, puffer vagy "
                          "keverőkör zónái között).",
                          "{circuit}: the circuit gets heat from no source (no central boiler, tank or mixing "
                          "circuit lists it)."),
    "room_not_controlled": ("{room}: az otthon-terv szerint fűtött, de egyik HC-példány sem fűti.",
                            "{room}: heated on the home plan, but no HC instance heats it."),
    "room_two_leaders": ("{room}: két élő példány referencia-helyisége ({who}) – ugyanazt a helyiséget két szabályozó "
                         "tartja.", "{room}: the leading room of two live instances ({who}) – two controllers hold "
                         "the same room."),
    "plan_marker_unmatched": ("Az otthon-tervre rajzolt {what} egyik HC-példányhoz sem tartozik.",
                              "The {what} drawn on the home plan belongs to no HC instance."),
    "no_plan": ("Ehhez a házhoz nincs otthon-terv: a helyiségek mérete és a nem vezérelt fűtések (kályha) nem "
                "ismertek.", "This house has no home plan: the rooms' sizes and the heating HC does not switch (a "
                "stove) are unknown."),
}


def _note(code: str, level: str, refs: list[str], **kw) -> Note:
    hu, en = NOTE_TEXT[code]
    return Note(code=code, level=level, text_hu=hu.format(**kw), text_en=en.format(**kw), refs=refs)


def _norm(text: str | None) -> str:
    return " ".join(str(text or "").split()).casefold()


def _add(lst: list, items) -> None:
    for x in items:
        if x and x not in lst:
            lst.append(x)


def build(instances: list[InstanceIn], plans: dict[str, dict] | None = None,
          area_names: dict[str, str] | None = None) -> SystemModel:
    plans = plans or {}
    area_names = area_names or {}
    by_id = {i.entry_id: i for i in instances}
    facts = [Facts(entry_id=i.entry_id, title=i.title, role=i.role, link=i.link or "auto", home_name=i.home_name,
                   rooms=tuple((r.key, r.area) for r in i.rooms),
                   leading_area=next((r.area for r in i.rooms if r.key == i.leading), None),
                   zone_area=i.zone_area, zone_entries=tuple(z for z in i.zone_entries if z in by_id),
                   feeds_from=tuple(t for t in i.feeds_from if t in by_id)) for i in instances]
    links = houses(facts)
    # the plant is one house: core/house.py's houses, joined along the pipes (a zone listed by a central boiler,
    # a tank or a mixing circuit; a circuit / heat pump on its tank) – rule 5 of house.py may leave zones apart
    parent = {i.entry_id: links[i.entry_id].host for i in instances}

    def root(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def join(a: str, b: str) -> None:
        ra, rb = root(a), root(b)
        if ra != rb:
            keep, drop = (ra, rb) if order[ra] <= order[rb] else (rb, ra)
            parent[drop] = keep

    order = {i.entry_id: n for n, i in enumerate(instances)}
    for i in instances:
        for other in (*i.zone_entries, *i.feeds_from):
            if other in by_id:
                join(i.entry_id, other)
    groups: dict[str, list[str]] = {}
    for i in instances:
        groups.setdefault(root(i.entry_id), []).append(i.entry_id)
    model = SystemModel()
    rank = {"central": 0, "buffer": 0, "standalone": 1, "lite": 1, "hp_coord": 2, "circuit": 2, "zone": 3}
    for host, members in groups.items():
        if by_id[host].role == "zone":  # a zone never leads a house with a plant in it
            host = min(members, key=lambda m: (rank.get(by_id[m].role, 3), order[m]))
        members.sort(key=lambda m: (m != host, order[m]))
        model.houses.append(_house([by_id[m] for m in members], plans, area_names))
    return model


def _plan_for(ms: list[InstanceIn], plans: dict[str, dict]) -> tuple[str | None, dict | None]:
    ids = {m.entry_id for m in ms}
    for pid, p in plans.items():
        if p.get("host") in ids:
            return pid, p
    names = {_norm(m.home_name) for m in ms if _norm(m.home_name)}
    for pid, p in plans.items():
        if not p.get("host") and _norm(p.get("name")) in names:
            return pid, p
    return None, None


def _house(ms: list[InstanceIn], plans: dict[str, dict], area_names: dict[str, str]) -> House:
    host = ms[0]
    pid, plan = _plan_for(ms, plans)
    name = (plan or {}).get("name") or next((m.home_name for m in ms if m.home_name), "") or host.title
    h = House(id=host.entry_id, name=name, plan=pid,
              instances=[Instance(m.entry_id, m.title, m.role, m.mode) for m in ms])
    rooms: dict[str, Room] = {}
    room_of: dict[tuple[str, str], str] = {}  # (entry id, room key) -> room id

    def room(rid: str, name: str = "", area: str | None = None) -> Room:
        if rid not in rooms:
            rooms[rid] = Room(id=rid, name=name or area_names.get(area or "", "") or rid, area=area)
        elif name and rooms[rid].name == rid:
            rooms[rid].name = name
        return rooms[rid]

    for m in ms:
        for r in m.rooms:
            rid = r.area or f"{m.entry_id}:{r.key}"
            room_of[(m.entry_id, r.key)] = rid
            own = r.name if r.name and r.name != r.key else m.title  # a room without its own name: the instance's
            ro = room(rid, area_names.get(r.area or "", "") or own, r.area)
            _add(ro.controlled_by if r.heated else ro.measured_by, [m.entry_id])
            if r.key == m.leading:
                _add(ro.leading_for, [m.entry_id])
            _add(ro.thermometers, r.thermometers)
            _add(ro.trvs, r.trvs)
            _add(ro.windows, r.windows)
        if m.zone_area:
            _add(room(m.zone_area, area=m.zone_area).zone_of, [m.entry_id])

    def heated_rooms(m: InstanceIn) -> list[str]:
        return [room_of[(m.entry_id, r.key)] for r in m.rooms if r.heated]

    def leading_room(m: InstanceIn) -> str | None:
        key = m.leading or (m.rooms[0].key if m.rooms else None)
        return room_of.get((m.entry_id, key)) if key else None

    src_of: dict[str, str] = {}  # entry id -> the source id it drives (central, standalone) or the tank
    circ_of: dict[str, str] = {}  # zone / circuit entry id -> circuit id
    ids = {m.entry_id for m in ms}

    # sources
    for m in ms:
        if m.role in ("standalone", "lite", "central"):
            kind = m.heat_source or "onoff_boiler"
            s = Source(id=f"src:{m.entry_id}", kind=kind, name=m.title, entry_id=m.entry_id)
            if kind in ROOM_SOURCES:
                s.room = leading_room(m)
            h.sources.append(s)
            src_of[m.entry_id] = s.id
        elif m.role == "buffer":
            tank = Source(id=f"tank:{m.entry_id}", kind=BUFFER_TANK, name=m.title, entry_id=m.entry_id)
            h.sources.append(tank)
            src_of[m.entry_id] = tank.id
            if m.charger:
                h.sources.append(Source(id=f"chg:{m.entry_id}", kind=m.heat_source or "onoff_boiler",
                                        name=m.title, entry_id=m.entry_id, charges=tank.id))
    for m in ms:
        tank = next((f"tank:{t}" for t in m.feeds_from if t in ids), None)
        if m.role == "hp_coord":
            h.sources.append(Source(id=f"hp:{m.entry_id}", kind="heat_pump", name=m.title, entry_id=m.entry_id,
                                    charges=tank))
        if m.wood and m.role in ("hp_coord", "buffer"):
            target = tank if m.role == "hp_coord" else f"tank:{m.entry_id}"
            if not any(s.kind == WOOD_BOILER and s.charges == target for s in h.sources):
                h.sources.append(Source(id=f"wood:{m.entry_id}", kind=WOOD_BOILER, entry_id=None, charges=target))

    # circuits
    for m in ms:
        if m.role in ("standalone", "lite") and (m.heat_source or "onoff_boiler") not in ROOM_SOURCES:
            c = Circuit(id=f"circ:{m.entry_id}", kind=DIRECT, name=m.title, entry_id=m.entry_id,
                        sources=[src_of[m.entry_id]], rooms=heated_rooms(m), system=m.system)
            h.circuits.append(c)
        elif m.role == "circuit":
            c = Circuit(id=f"mix:{m.entry_id}", kind=MIXING, name=m.title, entry_id=m.entry_id,
                        sources=[f"tank:{t}" for t in m.feeds_from if t in ids], system=m.circuit_kind or "radiator")
            h.circuits.append(c)
            circ_of[m.entry_id] = c.id
    for m in ms:
        if m.role == "zone":
            c = Circuit(id=f"zone:{m.entry_id}", kind=ZONE, name=m.title, entry_id=m.entry_id, rooms=heated_rooms(m),
                        system=m.system)
            h.circuits.append(c)
            circ_of[m.entry_id] = c.id
    for m in ms:  # who lists which zone
        for z in m.zone_entries:
            zc = next((c for c in h.circuits if c.id == circ_of.get(z) and c.kind == ZONE), None)
            if zc is None:
                continue
            if m.role in ("central", "buffer"):
                _add(zc.sources, [src_of[m.entry_id]])
            elif m.role == "circuit":
                _add(zc.parents, [circ_of[m.entry_id]])
    for c in h.circuits:  # a zone on mixing circuits gets its heat through them, not straight from their tank
        if c.parents:
            via = {sid for p in h.circuits if p.id in c.parents for sid in p.sources}
            c.sources = [sid for sid in c.sources if sid not in via]
    for c in h.circuits:  # a mixing circuit serves its zones' rooms
        if c.kind == MIXING:
            for z in h.circuits:
                if c.id in z.parents:
                    _add(c.rooms, z.rooms)

    # emitters from the settings
    def emit(kind: str, rid: str, **kw) -> None:
        if any(e.kind == kind and e.room == rid for e in h.emitters):
            return
        r = rooms.get(rid)
        trvs = list(r.trvs) if r and kind == "radiator" else []
        h.emitters.append(Emitter(id=f"em:{kind}:{rid}", kind=kind, room=rid, trvs=trvs, **kw))

    for c in h.circuits:
        if c.kind == MIXING:
            continue  # its zones carry the emitters
        parents = [p for p in h.circuits if p.id in c.parents]
        kinds = [k for p in parents for k in (("floor",) if p.system == "floor" else ("radiator",))] \
            or list(profile(c.system).kinds or ("radiator",))
        for rid in c.rooms:
            for k in dict.fromkeys(kinds):
                emit(k, rid, circuit=c.id)
    for s in h.sources:
        if s.kind in ROOM_UNIT_EMITTER and s.room:
            emit(ROOM_UNIT_EMITTER[s.kind], s.room, source=s.id)

    # the home plan
    if plan:
        areas = plan.get("areas") or {}
        for area, st in areas.items():
            if st not in ("heated", "unheated"):
                continue
            pr = (plan.get("rooms") or {}).get(area) or {}
            ro = room(area, area_names.get(area, ""), area)
            ro.heated = st == "heated"
            ro.area_m2 = pr.get("area_m2", ro.area_m2)
            ro.height_m = pr.get("height_m", ro.height_m)
            ro.plan_types = list(pr.get("types") or [])
            for t in ro.plan_types:
                if not any(e.kind == t and e.room == area for e in h.emitters):
                    h.emitters.append(Emitter(id=f"em:{t}:{area}", kind=t, room=area, controlled=t != "uncontrolled"
                                              and bool(ro.controlled_by), from_plan=True))
        drawn = {str(mk.get("id", "")).split(":")[0] for mk in plan.get("markers") or []}
        for kind in ("boiler", "hp", "acin", "acout"):
            if kind in drawn and not any(s.kind in PLAN_MARKERS[kind] for s in h.sources):
                hu, en = PLAN_MARKER_NAMES[kind]
                h.notes.append(Note("plan_marker_unmatched", INFO,
                                    NOTE_TEXT["plan_marker_unmatched"][0].format(what=hu),
                                    NOTE_TEXT["plan_marker_unmatched"][1].format(what=en), [pid]))
    else:
        h.notes.append(_note("no_plan", INFO, [h.id]))

    h.rooms = list(rooms.values())
    # notes
    for r in h.rooms:
        if r.heated and (r.controlled_by or r.plan_types) and not any(e.room == r.id for e in h.emitters):
            h.notes.append(_note("room_no_emitter", WARN, [r.id], room=r.name))
        if plan and r.heated and r.plan_types and not r.controlled_by \
                and any(t != "uncontrolled" for t in r.plan_types) and not r.zone_of:
            h.notes.append(_note("room_not_controlled", INFO, [r.id], room=r.name))
        live = [e for e in r.leading_for if next((m.mode for m in ms if m.entry_id == e), "") == "active"]
        if len(live) > 1:
            who = ", ".join(next(m.title for m in ms if m.entry_id == e) for e in live)
            h.notes.append(_note("room_two_leaders", INFO, [r.id, *live], room=r.name, who=who))
    for c in h.circuits:
        if c.kind != MIXING and not c.sources and not c.parents:
            h.notes.append(_note("circuit_no_source", WARN, [c.id], circuit=c.name))
        if c.kind == MIXING and not c.sources:
            h.notes.append(_note("circuit_no_source", WARN, [c.id], circuit=c.name))
    return h
