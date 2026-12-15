"""Modbus (TCP and RTU) for hcd 0.2.0: sources read into the sample table, outputs written (the relay and a PLC
watchdog), and a probe for commissioning. Uses pymodbus 3.x's async clients (pinned in the add-on).

A connection is opened on first use and kept; after a failure it is closed, its sources read `unavailable`, and it is
tried again after a back-off (1, 2, 4 … 60 s). A Modbus exception answer (an illegal address, say) keeps the
connection – only that read fails.
"""

from __future__ import annotations

import asyncio
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
import logging
import math
import struct
import time
from typing import Any, Callable, Iterable

from hc_core.inputs import SampleTable

from .config import BIT_TABLES, TABLES, TYPES, WIDE_TYPES, Config, ModbusConn, Output, Source

_LOGGER = logging.getLogger(__name__)
READ_FN = {"holding": "read_holding_registers", "input": "read_input_registers", "coil": "read_coils",
           "discrete": "read_discrete_inputs"}
MAX_REGS = 120  # one read (the protocol allows 125 registers / 2000 bits)
MAX_BITS = 1000
BACKOFF_MAX_S = 60.0
RELAY_REASSERT_S = 300.0  # live: the relay's state is written again every 5 minutes, also without a change


class ModbusError(Exception):
    pass


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# --- values ------------------------------------------------------------------------------------------------------
def decode(regs: list[int], data_type: str, word_order: str = "big") -> float:
    """Registers as a number: 16-bit from one register, 32-bit from two (`big`: the first is the high word)."""
    if data_type in WIDE_TYPES:
        if len(regs) < 2:
            raise ValueError(f"{data_type} needs two registers")
        hi, lo = (regs[0], regs[1]) if word_order == "big" else (regs[1], regs[0])
        raw = struct.pack(">HH", hi & 0xFFFF, lo & 0xFFFF)
        return struct.unpack({"int32": ">i", "uint32": ">I", "float32": ">f"}[data_type], raw)[0]
    r = regs[0] & 0xFFFF
    if data_type == "int16":
        return r - 0x10000 if r >= 0x8000 else r
    return r


def _text(v: float) -> str:
    if float(v).is_integer() and abs(v) < 1e15:
        return str(int(v))
    return str(round(float(v), 6))


def value_of(src: Source, raw: list) -> tuple[str, dict[str, Any]]:
    """A source's state text and attributes from its registers (or bit)."""
    if src.table in BIT_TABLES:
        on = bool(raw[0])
        return ("on" if on != src.invert else "off"), {}
    v = decode(raw, src.data_type, src.word_order)
    if isinstance(v, float) and not math.isfinite(v):
        return "unavailable", {}
    v = v * src.scale + src.offset
    if src.above is not None:
        on = v >= src.above
        return ("on" if on != src.invert else "off"), {}
    return _text(v), ({"unit_of_measurement": src.unit_of_measurement} if src.unit_of_measurement else {})


@dataclass
class Batch:
    unit: int
    table: str
    start: int
    end: int  # exclusive
    sources: list[Source] = field(default_factory=list)

    @property
    def count(self) -> int:
        return self.end - self.start


def batches(sources: Iterable[Source]) -> list[Batch]:
    """One read for the sources of a (unit, table) whose addresses touch or overlap – a gap is not read over (an
    address in it may not exist on the device)."""
    out: list[Batch] = []
    groups: dict[tuple[int, str], list[Source]] = {}
    for s in sources:
        groups.setdefault((s.unit, s.table), []).append(s)
    for (unit, table), group in sorted(groups.items()):
        limit = MAX_BITS if table in BIT_TABLES else MAX_REGS
        cur: Batch | None = None
        for s in sorted(group, key=lambda x: (x.address, x.count())):
            end = s.address + s.count()
            if cur is not None and s.address <= cur.end and max(cur.end, end) - cur.start <= limit:
                cur.end = max(cur.end, end)
                cur.sources.append(s)
            else:
                cur = Batch(unit, table, s.address, end, [s])
                out.append(cur)
    return out


# --- connections -------------------------------------------------------------------------------------------------
def make_client(conn: ModbusConn):
    """The pymodbus client of a connection (to be called in the running loop – pymodbus binds it there).
    pymodbus' own reconnect is off (reconnect_delay=0): hcd reconnects itself, with a back-off."""
    from pymodbus.client import AsyncModbusSerialClient, AsyncModbusTcpClient
    if conn.type == "tcp":
        return AsyncModbusTcpClient(conn.host, port=int(conn.port), timeout=conn.timeout_s, retries=1,
                                    reconnect_delay=0)
    return AsyncModbusSerialClient(str(conn.port), baudrate=conn.baudrate, bytesize=conn.bytesize, parity=conn.parity,
                                   stopbits=conn.stopbits, timeout=conn.timeout_s, retries=1, reconnect_delay=0)


class Link:
    """One connection: its client, one request at a time (a serial line takes no more), its status."""

    def __init__(self, conn: ModbusConn, clock: Callable[[], float] = time.monotonic) -> None:
        self.conn, self.clock = conn, clock
        self.client = None
        self.lock = asyncio.Lock()
        self.connected = False
        self.last_ok: str | None = None
        self.errors = 0
        self.last_error: str | None = None
        self.retry_at = 0.0
        self.backoff = 0.0

    def status(self) -> dict[str, Any]:
        return {"type": self.conn.type, "where": self.conn.where(), "connected": self.connected,
                "last_ok": self.last_ok, "errors": self.errors, "last_error": self.last_error}

    def _drop(self, exc: BaseException | str) -> None:
        self.errors += 1
        self.last_error = str(exc) or type(exc).__name__
        if self.client is not None:
            try:
                self.client.close()
            except Exception:  # noqa: BLE001
                pass
        self.client = None
        self.connected = False
        self.backoff = min(BACKOFF_MAX_S, max(1.0, self.backoff * 2))
        self.retry_at = self.clock() + self.backoff
        _LOGGER.warning("Modbus %s (%s): %s – again in %.0f s", self.conn.name, self.conn.where(), self.last_error,
                        self.backoff)

    async def _ensure(self) -> Any:
        if self.client is not None and self.connected:
            return self.client
        if self.clock() < self.retry_at:
            raise ModbusError(f"{self.conn.name}: not connected (next try in {self.retry_at - self.clock():.0f} s)")
        self.client = make_client(self.conn)
        try:
            ok = await self.client.connect()
        except Exception as exc:  # noqa: BLE001 – a serial port that is not there, …
            self._drop(exc)
            raise ModbusError(f"{self.conn.name}: {self.last_error}") from None
        if not ok:
            self._drop("cannot connect")
            raise ModbusError(f"{self.conn.name}: cannot connect to {self.conn.where()}")
        self.connected = True
        return self.client

    async def _call(self, fn: str, *args, **kwargs) -> Any:
        async with self.lock:
            client = await self._ensure()
            try:
                rr = await getattr(client, fn)(*args, **kwargs)
            except Exception as exc:  # noqa: BLE001 – a timeout, a dropped line: reconnect later
                self._drop(exc)
                raise ModbusError(f"{self.conn.name}: {self.last_error}") from None
            if rr.isError():  # the device answered with an exception: the line is fine
                self.errors += 1
                self.last_error = f"{fn}: exception code {getattr(rr, 'exception_code', '?')}"
                raise ModbusError(f"{self.conn.name}: {self.last_error}")
            self.backoff = 0.0
            self.last_ok = _now_iso()
            return rr

    async def read(self, unit: int, table: str, address: int, count: int) -> list:
        rr = await self._call(READ_FN[table], address, count=count, device_id=unit)
        if table in BIT_TABLES:
            return [bool(b) for b in rr.bits[:count]]  # pymodbus pads the bits to a whole byte
        return list(rr.registers[:count])

    async def write(self, unit: int, table: str, address: int, value: int | bool) -> None:
        if table == "coil":
            await self._call("write_coil", address, bool(value), device_id=unit)
        elif table == "holding":
            await self._call("write_register", address, int(value) & 0xFFFF, device_id=unit)
        else:
            raise ModbusError(f"{table} cannot be written (coil or holding)")

    def close(self) -> None:
        if self.client is not None:
            try:
                self.client.close()
            except Exception:  # noqa: BLE001
                pass
        self.client, self.connected = None, False


class ModbusHub:
    def __init__(self, conns: dict[str, ModbusConn], clock: Callable[[], float] = time.monotonic) -> None:
        self.links = {name: Link(c, clock) for name, c in conns.items()}

    def link(self, name: str) -> Link:
        if name not in self.links:
            raise ModbusError(f"no Modbus connection {name!r}")
        return self.links[name]

    async def read(self, conn: str, unit: int, table: str, address: int, count: int) -> list:
        return await self.link(conn).read(unit, table, address, count)

    async def write(self, conn: str, unit: int, table: str, address: int, value: int | bool) -> None:
        await self.link(conn).write(unit, table, address, value)

    def status(self) -> dict[str, dict[str, Any]]:
        return {name: link.status() for name, link in self.links.items()}

    def close(self) -> None:
        for link in self.links.values():
            link.close()


# --- sources -----------------------------------------------------------------------------------------------------
class ModbusFeed:
    """Polls each connection's sources every `poll_s` into the sample table."""

    def __init__(self, cfg: Config, table: SampleTable, hub: ModbusHub) -> None:
        self.cfg, self.table, self.hub = cfg, table, hub
        self.sources = [s for s in cfg.sources.values() if s.kind == "modbus"]
        self.batches = {name: batches([s for s in self.sources if s.conn == name]) for name in cfg.modbus}

    async def poll(self, conn: str) -> None:
        for b in self.batches.get(conn) or ():
            now = datetime.now(timezone.utc)
            try:
                raw = await self.hub.read(conn, b.unit, b.table, b.start, b.count)
            except ModbusError as exc:
                _LOGGER.debug("Modbus read %s unit %d %s %d+%d: %s", conn, b.unit, b.table, b.start, b.count, exc)
                for s in b.sources:
                    self.table.put(s.entity_id, "unavailable", now)
                continue
            for s in b.sources:
                i = s.address - b.start
                try:
                    state, attrs = value_of(s, raw[i:i + s.count()])
                except (ValueError, IndexError, struct.error):
                    state, attrs = "unavailable", {}
                self.table.put(s.entity_id, state, now, attrs)

    async def run(self) -> None:
        async def one(name: str) -> None:
            while True:
                try:
                    await self.poll(name)
                except Exception:  # noqa: BLE001 – never let a poll loop die
                    _LOGGER.exception("Modbus poll %s", name)
                await asyncio.sleep(self.cfg.modbus[name].poll_s)
        names = [n for n, b in self.batches.items() if b]
        if names:
            await asyncio.gather(*(one(n) for n in names))

    def values(self) -> list[dict[str, Any]]:
        out = []
        for s in self.sources:
            sample = self.table.get(s.entity_id)
            out.append({"entity_id": s.entity_id, "conn": s.conn, "unit": s.unit, "table": s.table,
                        "address": s.address, "type": None if s.table in BIT_TABLES else s.data_type,
                        "state": None if sample is None else sample.state,
                        "unit_of_measurement": s.unit_of_measurement,
                        "at": None if sample is None else sample.last_reported.isoformat(timespec="seconds")})
        return out


# --- outputs -----------------------------------------------------------------------------------------------------
class Outputs:
    """What hcd writes. `relay`: the decision's output, on a change and every 5 minutes again. `watchdog`: a counter
    0..65535, one up every `every_s`, which the PLC watches – it stops when hcd stops deciding (no decision for three
    steps), so the PLC falls back on its own. In shadow nothing is sent: the writes are listed as "would write"."""

    def __init__(self, cfg: Config, hub: ModbusHub | None, clock: Callable[[], float] = time.monotonic) -> None:
        self.mode = cfg.mode
        self.hub, self.clock = hub, clock
        self.relay: Output | None = cfg.outputs.get("relay")
        self.watchdog: Output | None = cfg.outputs.get("watchdog")
        self.stale_s = 3 * cfg.step_s
        self.would: deque[dict[str, Any]] = deque(maxlen=50)
        self.written: deque[dict[str, Any]] = deque(maxlen=50)
        self.relay_on: bool | None = None  # what was last written (or would have been)
        self.relay_at = 0.0
        self.counter = 0
        self.decided_at: float | None = None

    @property
    def live(self) -> bool:
        return self.mode == "live"

    @staticmethod
    def _log(lines: deque, entry: dict[str, Any]) -> None:
        """the watchdog's beats in a row are one line – they would push the relay's lines out of the list"""
        if entry["output"] == "watchdog" and lines and lines[-1]["output"] == "watchdog":
            lines[-1] = entry
        else:
            lines.append(entry)

    async def _write(self, out: Output, value: int | bool, why: str) -> bool:
        entry = {"at": _now_iso(), "output": out.name, "conn": out.conn, "unit": out.unit, "table": out.table,
                 "address": out.address, "value": value, "why": why}
        if not self.live:
            self._log(self.would, entry)
            (_LOGGER.debug if out.name == "watchdog" else _LOGGER.info)(
                "shadow – would write %s: %s %d %s %d = %s (%s)", out.name, out.conn, out.unit, out.table, out.address,
                value, why)
            return True
        try:
            await self.hub.write(out.conn, out.unit, out.table, out.address, value)
        except ModbusError as exc:
            entry["error"] = str(exc)
            self._log(self.written, entry)
            _LOGGER.warning("write %s failed: %s", out.name, exc)
            return False
        self._log(self.written, entry)
        (_LOGGER.debug if out.name == "watchdog" else _LOGGER.info)("wrote %s = %s (%s)", out.name, value, why)
        return True

    async def follow(self, on: bool) -> None:
        """one decision step: the relay follows the decision's output."""
        self.decided_at = self.clock()
        r = self.relay
        if r is None:
            return
        now = self.clock()
        if self.relay_on is not None and on == self.relay_on and now - self.relay_at < RELAY_REASSERT_S:
            return
        why = "change" if self.relay_on is None or on != self.relay_on else "re-assert"
        bit = (not on) if r.invert else bool(on)
        value: int | bool = bit if r.table == "coil" else int(bit)
        if await self._write(r, value, why):
            self.relay_on, self.relay_at = bool(on), now
        else:
            self.relay_on = None  # written again at the next step

    def alive(self) -> bool:
        return self.decided_at is not None and self.clock() - self.decided_at <= self.stale_s

    async def tick(self) -> bool:
        """one watchdog beat (when hcd is deciding); True when it was written."""
        w = self.watchdog
        if w is None or not self.alive():
            return False
        if await self._write(w, self.counter, "watchdog"):
            self.counter = (self.counter + 1) % 0x10000
            return True
        return False

    async def run_watchdog(self) -> None:
        if self.watchdog is None:
            return
        while True:
            try:
                await self.tick()
            except Exception:  # noqa: BLE001
                _LOGGER.exception("watchdog")
            await asyncio.sleep(self.watchdog.every_s)

    def status(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "relay": None if self.relay is None else {"on": self.relay_on, "conn": self.relay.conn,
                                                      "table": self.relay.table, "address": self.relay.address},
            "watchdog": None if self.watchdog is None else {"next": self.counter, "every_s": self.watchdog.every_s,
                                                            "alive": self.alive()},
            "would_write": list(reversed(self.would)),
            "writes": list(reversed(self.written)),
        }


# --- the commissioning probe -------------------------------------------------------------------------------------
def _qint(q: dict, key: str, default: int | None, lo: int, hi: int) -> int:
    raw = q.get(key)
    if raw in (None, ""):
        if default is None:
            raise ValueError(f"`{key}` is needed")
        return default
    try:
        v = int(str(raw), 0)
    except ValueError:
        raise ValueError(f"`{key}`: a whole number") from None
    if not lo <= v <= hi:
        raise ValueError(f"`{key}`: {lo}..{hi}")
    return v


class Probe:
    """Read any register by hand (VIEW); write one coil / holding register (WRITE_TEST and `modbus_probe_write`)."""

    def __init__(self, hub: ModbusHub, write_enabled: bool = False) -> None:
        self.hub, self.write_enabled = hub, write_enabled
        self.writes: deque[dict[str, Any]] = deque(maxlen=50)

    def _where(self, q: dict) -> tuple[str, int, str, int]:
        conn = str(q.get("conn") or "")
        if conn not in self.hub.links:
            raise ValueError(f"unknown connection {conn!r}")
        table = str(q.get("table") or "holding")
        if table not in TABLES:
            raise ValueError(f"`table`: one of {', '.join(TABLES)}")
        return conn, _qint(q, "unit", 1, 0, 247), table, _qint(q, "address", None, 0, 65535)

    async def read(self, q: dict) -> dict[str, Any]:
        conn, unit, table, address = self._where(q)
        data_type = str(q.get("type") or "uint16")
        if data_type not in TYPES:
            raise ValueError(f"`type`: one of {', '.join(TYPES)}")
        word_order = str(q.get("word_order") or "big")
        if word_order not in ("big", "little"):
            raise ValueError("`word_order`: big or little")
        need = 2 if table not in BIT_TABLES and data_type in WIDE_TYPES else 1
        count = _qint(q, "count", need, 1, MAX_BITS if table in BIT_TABLES else MAX_REGS)
        if address + count > 65536:
            raise ValueError("the range runs past address 65535")
        raw = await self.hub.read(conn, unit, table, address, count)
        out: dict[str, Any] = {"conn": conn, "unit": unit, "table": table, "address": address, "count": count}
        if table in BIT_TABLES:
            out.update(bits=raw, value=raw[0])
        else:
            out.update(registers=raw, type=data_type, word_order=word_order,
                       value=decode(raw, data_type, word_order) if len(raw) >= need else None)
        return out

    async def write(self, q: dict, user: str) -> dict[str, Any]:
        if not self.write_enabled:
            raise PermissionError("the write probe is off (`modbus_probe_write: true` in the settings)")
        conn, unit, table, address = self._where(q)
        if table not in ("coil", "holding"):
            raise ValueError("`table`: coil or holding")
        raw = q.get("value")
        if table == "coil":
            if raw in (True, 1, "1", "true", "on"):
                value: int | bool = True
            elif raw in (False, 0, "0", "false", "off"):
                value = False
            else:
                raise ValueError("`value`: true or false")
        else:
            value = _qint({"value": raw}, "value", None, -32768, 65535)
        entry = {"at": _now_iso(), "user": user, "conn": conn, "unit": unit, "table": table, "address": address,
                 "value": value}
        _LOGGER.warning("Modbus probe write by %s: %s unit %d %s %d = %s", user, conn, unit, table, address, value)
        try:
            await self.hub.write(conn, unit, table, address, value)
        except ModbusError as exc:
            entry["error"] = str(exc)
            self.writes.append(entry)
            raise
        self.writes.append(entry)
        return {**entry, "ok": True}
