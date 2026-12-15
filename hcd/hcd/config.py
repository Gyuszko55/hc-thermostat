"""hcd's settings: one HC instance (the same keys as the Home Assistant integration's options) and where each of its
sources is read from.

    name: Boiler
    timezone: Europe/Budapest
    step_s: 60
    hc: {...}                       # the instance's settings, as HC keeps them (import_ha writes them)
    sources:                        # every entity the settings name, bound to a feed
      sensor.living_room_temperature: {kind: ha, seen_from: sensor.living_room_last_seen}
      sensor.kitchen_temperature: {kind: z2m, device: Kitchen TH, field: temperature}
      binary_sensor.zone_door: {kind: z2m, device: Door_1, field: contact, invert: true}
      binary_sensor.boiler_flame: {kind: z2m, device: Plug_boiler, field: power, above: 115}
      switch.boiler: {kind: shelly_rpc, host: 192.0.2.10, switch: 0}  # a documentation address (RFC 5737)
    ha: {url: http://supervisor/core, token_env: SUPERVISOR_TOKEN}
    mqtt: {host: core-mosquitto, port: 1883, username: ..., password: ..., base_topic: zigbee2mqtt}
    compare: {decision: sensor.boiler_hc_decision, climate: climate.boiler_hc, relay: switch.boiler}

0.2.0 – Modbus (TCP / RTU), outputs, users:

    modbus:                         # named connections
      plc: {type: tcp, host: 192.0.2.20, port: 502, timeout_s: 3, poll_s: 10}
      hp: {type: rtu, port: /dev/ttyUSB0, baudrate: 9600, parity: N, stopbits: 1, bytesize: 8, poll_s: 15}
    sources:
      sensor.buffer_top: {kind: modbus, conn: plc, unit: 1, table: holding, address: 100, type: int16, scale: 0.1}
      binary_sensor.burner: {kind: modbus, conn: plc, unit: 1, table: discrete, address: 3}
    outputs:                        # what hcd writes (only in `mode: live`; in shadow it lists what it would write)
      relay: {kind: modbus, conn: plc, unit: 1, table: coil, address: 5}
      watchdog: {kind: modbus, conn: plc, unit: 1, table: holding, address: 200, every_s: 30}
    mode: shadow                    # shadow | live
    modbus_probe_write: false       # the commissioning write probe (POST /api/modbus/write)
    users:                          # who may log in (no list: the `web_allow` addresses read as "service")
      - {name: szerelo1, role: installer, password_hash: "scrypt$...", until: 2027-01-31}
"""

from __future__ import annotations

from dataclasses import dataclass, field
import os
from pathlib import Path
from typing import Any

import yaml

KINDS = ("ha", "z2m", "shelly_rpc", "modbus")
MODES = ("shadow", "live")
TABLES = ("holding", "input", "coil", "discrete")
BIT_TABLES = ("coil", "discrete")
TYPES = ("int16", "uint16", "int32", "uint32", "float32")
WIDE_TYPES = ("int32", "uint32", "float32")  # two registers
PARITIES = ("N", "E", "O")


@dataclass(frozen=True)
class Source:
    entity_id: str
    kind: str
    seen_from: str | None = None  # ha: a timestamp entity with the device's own "last seen" time
    device: str | None = None  # z2m: the device's friendly name (or IEEE address)
    field: str | None = None  # z2m: the payload field
    invert: bool = False  # z2m: a contact's "true" (closed) is "off" (not open)
    above: float | None = None  # z2m: a number at or above this is "on" (a power draw as a burner signal)
    host: str | None = None  # shelly_rpc
    switch: int = 0  # shelly_rpc: the switch id
    # modbus (0.2.0)
    conn: str | None = None  # the named connection (`modbus:`)
    unit: int = 1  # the device (slave) id
    table: str = "holding"  # holding | input | coil | discrete
    address: int = 0
    data_type: str = "int16"  # `type:` int16 | uint16 | int32 | uint32 | float32 (registers only)
    word_order: str = "big"  # 32-bit values: big – the first register is the high word
    scale: float = 1.0
    offset: float = 0.0
    unit_of_measurement: str | None = None

    def count(self) -> int:
        """registers (or bits) the source reads"""
        return 2 if self.table not in BIT_TABLES and self.data_type in WIDE_TYPES else 1


@dataclass(frozen=True)
class ModbusConn:
    name: str
    type: str  # tcp | rtu
    host: str | None = None  # tcp
    port: int | str = 502  # tcp: the TCP port; rtu: the serial device (/dev/ttyUSB0)
    timeout_s: float = 3.0
    poll_s: float = 10.0
    baudrate: int = 9600  # rtu
    parity: str = "N"
    stopbits: int = 1
    bytesize: int = 8

    def where(self) -> str:
        return f"{self.host}:{self.port}" if self.type == "tcp" else str(self.port)


@dataclass(frozen=True)
class Output:
    """A value hcd writes: `relay` follows the decision's output, `watchdog` counts up every `every_s`."""
    name: str
    kind: str
    conn: str
    unit: int = 1
    table: str = "coil"  # relay: coil | holding; watchdog: holding
    address: int = 0
    invert: bool = False  # relay
    every_s: float = 30.0  # watchdog


@dataclass(frozen=True)
class User:
    name: str
    role: str
    password_hash: str
    until: Any = None  # a date / ISO time (core.roles reads it)

@dataclass
class Config:
    name: str
    hc: dict[str, Any]
    sources: dict[str, Source]
    timezone: str = "UTC"
    step_s: float = 60.0
    ha_url: str | None = None
    ha_token: str | None = None
    mqtt: dict[str, Any] = field(default_factory=dict)
    compare: dict[str, str] = field(default_factory=dict)
    data_dir: str = "/data"
    web_port: int = 8099
    web_host: str = "127.0.0.1"  # security review: only this machine by default – the page has no login
    web_allow: list[str] = field(default_factory=list)  # remote addresses let in (empty: everyone who reaches it)
    seed_state: str | None = None  # a state file to start from when hcd has none (import_ha --state)
    # in shadow the house follows the integration's relay, not hcd's – so hcd's own lessons would come from
    # results of decisions it never made and drift away. With an HC entry id here, hcd takes the integration's learned
    # values (its learner state, from the entry's diagnostics) at start and every `learned_every_s`.
    learned_from: str | None = None
    learned_every_s: float = 900.0
    # with `learned_from` hcd also takes the integration's decision settings (targets, night window, timing …)
    # from the same diagnostics – a change made in Home Assistant reaches hcd by itself. `settings_keep`: keys hcd
    # keeps its own value of.
    follow_settings: bool = True
    settings_keep: tuple = ()
    # 0.2.0
    modbus: dict[str, ModbusConn] = field(default_factory=dict)
    outputs: dict[str, Output] = field(default_factory=dict)
    mode: str = "shadow"
    modbus_probe_write: bool = False
    users: list[User] = field(default_factory=list)

    def kinds(self) -> set[str]:
        return {s.kind for s in self.sources.values()}


class ConfigError(ValueError):
    pass


def parse(raw: dict[str, Any], env: dict[str, str] | None = None) -> Config:
    env = os.environ if env is None else env
    if not isinstance(raw, dict) or not isinstance(raw.get("hc"), dict):
        raise ConfigError("the settings need an `hc` mapping (the instance's settings)")
    conns = _modbus_conns(raw.get("modbus"))
    sources: dict[str, Source] = {}
    for entity_id, spec in (raw.get("sources") or {}).items():
        spec = dict(spec or {})
        kind = spec.pop("kind", "ha")
        if kind not in KINDS:
            raise ConfigError(f"{entity_id}: unknown source kind {kind!r} (one of {', '.join(KINDS)})")
        if kind == "modbus":
            sources[entity_id] = _modbus_source(entity_id, spec, conns)
            continue
        if kind == "z2m" and not (spec.get("device") and spec.get("field")):
            raise ConfigError(f"{entity_id}: a z2m source needs `device` and `field`")
        if kind == "shelly_rpc" and not spec.get("host"):
            raise ConfigError(f"{entity_id}: a shelly_rpc source needs `host`")
        unknown = set(spec) - {"seen_from", "device", "field", "invert", "above", "host", "switch"}
        if unknown:
            raise ConfigError(f"{entity_id}: unknown setting(s) {', '.join(sorted(unknown))}")
        sources[entity_id] = Source(entity_id, kind, **spec)
    ha = raw.get("ha") or {}
    token = ha.get("token") or env.get(ha.get("token_env") or "SUPERVISOR_TOKEN")
    cfg = Config(
        name=str(raw.get("name") or raw["hc"].get("name") or "HC"),
        hc=dict(raw["hc"]),
        sources=sources,
        timezone=str(raw.get("timezone") or "UTC"),
        step_s=float(raw.get("step_s") or 60.0),
        ha_url=(ha.get("url") or None),
        ha_token=token,
        mqtt=dict(raw.get("mqtt") or {}),
        compare=dict(raw.get("compare") or {}),
        data_dir=str(raw.get("data_dir") or "/data"),
        web_port=int(raw.get("web_port") or 8099),
        web_host=str(raw.get("web_host") or "127.0.0.1"),
        web_allow=[str(a) for a in (raw.get("web_allow") or [])],
        seed_state=raw.get("seed_state") or None,
        learned_from=(str(raw["learned_from"]) if raw.get("learned_from") else None),
        learned_every_s=max(60.0, float(raw.get("learned_every_s") or 900.0)),
        follow_settings=bool(raw.get("follow_settings", True)),
        settings_keep=tuple(str(k) for k in (raw.get("settings_keep") or ())),
        modbus=conns,
        outputs=_outputs(raw.get("outputs"), conns),
        mode=str(raw.get("mode") or "shadow"),
        modbus_probe_write=_bool("modbus_probe_write", raw.get("modbus_probe_write", False)),
        users=_users(raw.get("users")),
    )
    if cfg.mode not in MODES:
        raise ConfigError(f"unknown mode {cfg.mode!r} (one of {', '.join(MODES)})")
    if "ha" in cfg.kinds() and not (cfg.ha_url and cfg.ha_token):
        raise ConfigError("`ha` sources need `ha.url` and a token")
    if cfg.learned_from and not (cfg.ha_url and cfg.ha_token):
        raise ConfigError("`learned_from` needs `ha.url` and a token")
    if cfg.mode == "live" and not cfg.outputs:
        raise ConfigError("`mode: live` needs `outputs` (what hcd switches)")
    if "z2m" in cfg.kinds() and not cfg.mqtt.get("host"):
        raise ConfigError("`z2m` sources need `mqtt.host` (or `host: supervisor` inside a Home Assistant add-on)")
    return cfg


def _bool(what: str, v: Any) -> bool:
    if not isinstance(v, bool):
        raise ConfigError(f"{what}: true or false")
    return v


def _int(what: str, v: Any, lo: int, hi: int) -> int:
    if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
        raise ConfigError(f"{what}: a whole number {lo}..{hi}")
    return v


def _num(what: str, v: Any, positive: bool = False) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or (positive and v <= 0):
        raise ConfigError(f"{what}: a {'positive ' if positive else ''}number")
    return float(v)


def _unknown(what: str, spec: dict, allowed: set[str]) -> None:
    unknown = set(spec) - allowed
    if unknown:
        raise ConfigError(f"{what}: unknown setting(s) {', '.join(sorted(unknown))}")


def _modbus_conns(raw: Any) -> dict[str, ModbusConn]:
    if raw in (None, {}):
        return {}
    if not isinstance(raw, dict):
        raise ConfigError("`modbus` is a mapping of named connections")
    out: dict[str, ModbusConn] = {}
    for name, spec in raw.items():
        what = f"modbus.{name}"
        if not isinstance(spec, dict):
            raise ConfigError(f"{what}: a mapping")
        kind = spec.get("type")
        common = {"type", "timeout_s", "poll_s", "port"}
        timing = {"timeout_s": _num(f"{what}.timeout_s", spec.get("timeout_s", 3.0), True),
                  "poll_s": _num(f"{what}.poll_s", spec.get("poll_s", 10.0), True)}
        if kind == "tcp":
            _unknown(what, spec, common | {"host"})
            if not spec.get("host"):
                raise ConfigError(f"{what}: a tcp connection needs `host`")
            out[name] = ModbusConn(str(name), "tcp", host=str(spec["host"]),
                                   port=_int(f"{what}.port", spec.get("port", 502), 1, 65535), **timing)
        elif kind == "rtu":
            _unknown(what, spec, common | {"baudrate", "parity", "stopbits", "bytesize"})
            if not spec.get("port") or not isinstance(spec["port"], str):
                raise ConfigError(f"{what}: an rtu connection needs `port` (the serial device, e.g. /dev/ttyUSB0)")
            parity = str(spec.get("parity", "N")).upper()
            if parity not in PARITIES:
                raise ConfigError(f"{what}.parity: one of {', '.join(PARITIES)}")
            stopbits = spec.get("stopbits", 1)
            bytesize = spec.get("bytesize", 8)
            if stopbits not in (1, 2) or bytesize not in (7, 8):
                raise ConfigError(f"{what}: stopbits 1 or 2, bytesize 7 or 8")
            out[name] = ModbusConn(str(name), "rtu", port=spec["port"],
                                   baudrate=_int(f"{what}.baudrate", spec.get("baudrate", 9600), 300, 1_000_000),
                                   parity=parity, stopbits=stopbits, bytesize=bytesize, **timing)
        else:
            raise ConfigError(f"{what}: `type` tcp or rtu")
    return out


def _target(what: str, spec: dict, conns: dict[str, ModbusConn], tables: tuple[str, ...]) -> dict[str, Any]:
    """conn, unit, table, address – shared by sources and outputs"""
    conn = spec.get("conn")
    if not conn:
        raise ConfigError(f"{what}: a modbus {'output' if what.startswith('outputs.') else 'source'} needs `conn`")
    if conn not in conns:
        raise ConfigError(f"{what}: no Modbus connection {conn!r} under `modbus:`")
    table = spec.get("table", "holding")
    if table not in tables:
        raise ConfigError(f"{what}: unknown table {table!r} (one of {', '.join(tables)})")
    if "address" not in spec:
        raise ConfigError(f"{what}: needs `address`")
    return {"conn": str(conn), "unit": _int(f"{what}.unit", spec.get("unit", 1), 0, 247), "table": table,
            "address": _int(f"{what}.address", spec["address"], 0, 65535)}


def _modbus_source(entity_id: str, spec: dict, conns: dict[str, ModbusConn]) -> Source:
    _unknown(entity_id, spec, {"conn", "unit", "table", "address", "type", "word_order", "scale", "offset", "above",
                               "invert", "unit_of_measurement"})
    where = _target(entity_id, spec, conns, TABLES)
    data_type = spec.get("type", "int16")
    if data_type not in TYPES:
        raise ConfigError(f"{entity_id}: unknown type {data_type!r} (one of {', '.join(TYPES)})")
    word_order = spec.get("word_order", "big")
    if word_order not in ("big", "little"):
        raise ConfigError(f"{entity_id}: word_order big or little")
    if where["table"] not in BIT_TABLES and data_type in WIDE_TYPES and where["address"] > 65534:
        raise ConfigError(f"{entity_id}: a {data_type} needs two registers – the address is the last one")
    above = spec.get("above")
    unit = spec.get("unit_of_measurement")
    if unit is None and entity_id.startswith("sensor.") and above is None and where["table"] not in BIT_TABLES:
        unit = "°C"  # a temperature, as the z2m temperatures carry it; `unit_of_measurement: ""` for none
    # a coil / discrete input is a bit: type, word order, scale, offset and above do not apply to it (ignored)
    return Source(entity_id, "modbus", **where, data_type=data_type, word_order=word_order,
                  scale=_num(f"{entity_id}.scale", spec.get("scale", 1.0)),
                  offset=_num(f"{entity_id}.offset", spec.get("offset", 0.0)),
                  above=None if above is None else _num(f"{entity_id}.above", above),
                  invert=_bool(f"{entity_id}.invert", spec.get("invert", False)),
                  unit_of_measurement=(str(unit) or None) if unit is not None else None)


def _outputs(raw: Any, conns: dict[str, ModbusConn]) -> dict[str, Output]:
    if raw in (None, {}):
        return {}
    if not isinstance(raw, dict):
        raise ConfigError("`outputs` is a mapping (relay, watchdog)")
    out: dict[str, Output] = {}
    for name, spec in raw.items():
        what = f"outputs.{name}"
        if name not in ("relay", "watchdog"):
            raise ConfigError(f"{what}: unknown output (relay or watchdog)")
        if not isinstance(spec, dict):
            raise ConfigError(f"{what}: a mapping")
        spec = dict(spec)
        if spec.pop("kind", "modbus") != "modbus":
            raise ConfigError(f"{what}: only `kind: modbus` outputs")
        if name == "relay":
            _unknown(what, spec, {"conn", "unit", "table", "address", "invert"})
            where = _target(what, {"table": "coil", **spec}, conns, ("coil", "holding"))
            out[name] = Output(name, "modbus", **where, invert=_bool(f"{what}.invert", spec.get("invert", False)))
        else:
            _unknown(what, spec, {"conn", "unit", "table", "address", "every_s"})
            where = _target(what, spec, conns, ("holding",))
            every = _num(f"{what}.every_s", spec.get("every_s", 30.0), True)
            out[name] = Output(name, "modbus", **where, every_s=max(1.0, every))
    return out


def _users(raw: Any) -> list[User]:
    from hc_core.roles import ROLES, _until
    if raw in (None, []):
        return []
    if not isinstance(raw, list):
        raise ConfigError("`users` is a list")
    out: list[User] = []
    for i, spec in enumerate(raw):
        what = f"users[{i}]"
        if not isinstance(spec, dict):
            raise ConfigError(f"{what}: a mapping")
        _unknown(what, spec, {"name", "role", "password_hash", "until"})
        name = str(spec.get("name") or "").strip()
        if not name:
            raise ConfigError(f"{what}: needs `name`")
        if spec.get("role") not in ROLES:
            raise ConfigError(f"{what} ({name}): `role` one of {', '.join(ROLES)}")
        h = spec.get("password_hash")
        if not (isinstance(h, str) and h.startswith("scrypt$")):
            raise ConfigError(f"{what} ({name}): `password_hash` from `python -m hcd hash-password` (never a password)")
        try:
            _until(spec.get("until"))
        except ValueError as exc:
            raise ConfigError(f"{what} ({name}): until – {exc}") from None
        if any(u.name == name for u in out):
            raise ConfigError(f"{what}: the name {name!r} twice")
        out.append(User(name, spec["role"], h, spec.get("until")))
    return out


def load(path: str | Path, env: dict[str, str] | None = None) -> Config:
    with open(path, encoding="utf-8") as f:
        return parse(yaml.safe_load(f) or {}, env)
