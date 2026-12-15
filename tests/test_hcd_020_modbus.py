"""hcd 0.2.0: direct Modbus – settings, reading every table / type from a real (in-process) pymodbus TCP server,
unavailable + recovery, the outputs (shadow lists, live writes the relay and the watchdog), the probe."""

import asyncio
import logging
import socket

import pytest

pytest.importorskip("pymodbus")

from pymodbus.server import ModbusTcpServer  # noqa: E402
from pymodbus.simulator import DataType, SimData, SimDevice  # noqa: E402

from hc_core.inputs import SampleTable  # noqa: E402

from hcd import config as cfg_  # noqa: E402
from hcd import modbus as mb  # noqa: E402

logging.getLogger("pymodbus").setLevel(logging.CRITICAL)

HC = {"name": "B", "system": "radiator_single", "heat_source": "onoff_boiler", "control": "tpi",
      "indoor_entity": "sensor.ht", "outdoor_entity": "sensor.out"}
FC_COIL, FC_DISCRETE, FC_HOLDING, FC_INPUT = 1, 2, 3, 4


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class Server:
    """a pymodbus TCP server on 127.0.0.1 – unit 1, 1000 registers of each kind, 1024 coils / discrete inputs"""

    def __init__(self, port: int | None = None) -> None:
        self.port = port or free_port()
        self.srv = None

    async def start(self) -> "Server":
        regs = lambda: [SimData(0, count=1000, values=0, datatype=DataType.REGISTERS)]  # noqa: E731
        bits = lambda: [SimData(0, count=64, values=0, datatype=DataType.BITS)]  # noqa: E731
        self.srv = ModbusTcpServer(SimDevice(1, simdata=(bits(), bits(), regs(), regs())),
                                   address=("127.0.0.1", self.port))
        await self.srv.serve_forever(background=True)
        return self

    async def set(self, fc: int, address: int, values: list) -> None:
        await self.srv.context.async_setValues(1, fc, address, values)

    async def get(self, fc: int, address: int, count: int = 1) -> list:
        return list(await self.srv.context.async_getValues(1, fc, address, count))[:count]

    async def stop(self) -> None:
        await self.srv.shutdown()


def config(port: int, sources: dict | None = None, **extra) -> cfg_.Config:
    return cfg_.parse({"hc": HC, "modbus": {"plc": {"type": "tcp", "host": "127.0.0.1", "port": port, "timeout_s": 1,
                                                    "poll_s": 1}},
                       "sources": sources or {}, **extra})


SOURCES = {
    "sensor.buffer_top": {"kind": "modbus", "conn": "plc", "unit": 1, "table": "holding", "address": 100,
                          "type": "int16", "scale": 0.1},
    "sensor.raw": {"kind": "modbus", "conn": "plc", "table": "holding", "address": 101, "type": "uint16",
                   "unit_of_measurement": ""},
    "sensor.energy": {"kind": "modbus", "conn": "plc", "table": "holding", "address": 102, "type": "int32",
                      "unit_of_measurement": "kWh"},
    "sensor.flow": {"kind": "modbus", "conn": "plc", "table": "holding", "address": 104, "type": "float32",
                    "word_order": "little", "offset": -1.0},
    "sensor.hours": {"kind": "modbus", "conn": "plc", "table": "input", "address": 10, "type": "uint32",
                     "scale": 0.5, "unit_of_measurement": "h"},
    "binary_sensor.pump": {"kind": "modbus", "conn": "plc", "table": "coil", "address": 3, "type": "float32",
                           "scale": 9},  # type / scale do not apply to a bit
    "binary_sensor.door": {"kind": "modbus", "conn": "plc", "table": "discrete", "address": 7, "invert": True},
    "binary_sensor.flame": {"kind": "modbus", "conn": "plc", "table": "input", "address": 20, "above": 115},
    "binary_sensor.cold": {"kind": "modbus", "conn": "plc", "table": "input", "address": 21, "above": 5,
                           "invert": True},
}


# --- settings -----------------------------------------------------------------------------------------------------
def test_settings_parse():
    c = config(502, SOURCES, outputs={"relay": {"kind": "modbus", "conn": "plc", "unit": 1, "table": "coil",
                                                "address": 5},
                                      "watchdog": {"conn": "plc", "table": "holding", "address": 200, "every_s": 30}})
    s = c.sources["sensor.buffer_top"]
    assert (s.kind, s.conn, s.unit, s.table, s.address, s.data_type, s.scale) == \
        ("modbus", "plc", 1, "holding", 100, "int16", 0.1)
    assert s.unit_of_measurement == "°C" and c.sources["sensor.raw"].unit_of_measurement is None
    assert c.sources["sensor.energy"].count() == 2 and c.sources["binary_sensor.pump"].count() == 1
    assert c.modbus["plc"].type == "tcp" and c.modbus["plc"].poll_s == 1
    assert c.outputs["relay"].table == "coil" and c.outputs["watchdog"].every_s == 30
    assert c.mode == "shadow" and c.modbus_probe_write is False and c.users == []
    rtu = cfg_.parse({"hc": HC, "modbus": {"hp": {"type": "rtu", "port": "/dev/ttyUSB0", "baudrate": 9600,
                                                  "parity": "E", "stopbits": 2, "bytesize": 7, "poll_s": 15}}})
    hp = rtu.modbus["hp"]
    assert (hp.type, hp.port, hp.baudrate, hp.parity, hp.stopbits, hp.bytesize, hp.poll_s) == \
        ("rtu", "/dev/ttyUSB0", 9600, "E", 2, 7, 15.0)


@pytest.mark.parametrize("bad, words", [
    ({"sources": {"sensor.x": {"kind": "modbus", "conn": "plc", "address": 1, "bogus": 1}}}, "bogus"),
    ({"sources": {"sensor.x": {"kind": "modbus", "address": 1}}}, "needs `conn`"),
    ({"sources": {"sensor.x": {"kind": "modbus", "conn": "nope", "address": 1}}}, "no Modbus connection"),
    ({"sources": {"sensor.x": {"kind": "modbus", "conn": "plc"}}}, "address"),
    ({"sources": {"sensor.x": {"kind": "modbus", "conn": "plc", "address": 1, "table": "x"}}}, "table"),
    ({"sources": {"sensor.x": {"kind": "modbus", "conn": "plc", "address": 1, "type": "int64"}}}, "type"),
    ({"sources": {"sensor.x": {"kind": "modbus", "conn": "plc", "address": 65535, "type": "float32"}}}, "two"),
    ({"sources": {"sensor.x": {"kind": "modbus", "conn": "plc", "address": 70000}}}, "address"),
    ({"sources": {"sensor.x": {"kind": "modbus", "conn": "plc", "address": 1, "word_order": "mid"}}}, "word_order"),
    ({"sources": {"sensor.x": {"kind": "modbus", "conn": "plc", "address": 1, "unit": 300}}}, "unit"),
    ({"outputs": {"pump": {"conn": "plc", "address": 1}}}, "unknown output"),
    ({"outputs": {"watchdog": {"conn": "plc", "table": "coil", "address": 1}}}, "table"),
    ({"outputs": {"relay": {"conn": "plc", "table": "input", "address": 1}}}, "table"),
    ({"outputs": {"relay": {"conn": "plc", "address": 1, "every_s": 3}}}, "every_s"),
    ({"mode": "auto"}, "mode"),
    ({"mode": "live"}, "outputs"),
    ({"modbus_probe_write": "yes"}, "modbus_probe_write"),
])
def test_settings_are_checked(bad, words):
    raw = {"hc": HC, "modbus": {"plc": {"type": "tcp", "host": "h"}}, **bad}
    with pytest.raises(cfg_.ConfigError, match=words):
        cfg_.parse(raw)


@pytest.mark.parametrize("conn, words", [
    ({"type": "tcp"}, "host"), ({"type": "rtu"}, "port"), ({"type": "udp", "host": "h"}, "tcp or rtu"),
    ({"type": "rtu", "port": "/dev/x", "parity": "X"}, "parity"), ({"type": "rtu", "port": "/dev/x", "stopbits": 3},
                                                                    "stopbits"),
    ({"type": "tcp", "host": "h", "poll_s": 0}, "poll_s"), ({"type": "tcp", "host": "h", "bogus": 1}, "bogus"),
])
def test_connections_are_checked(conn, words):
    with pytest.raises(cfg_.ConfigError, match=words):
        cfg_.parse({"hc": HC, "modbus": {"c": conn}})


def test_rtu_client_is_built_with_the_line_settings():
    pytest.importorskip("serial")
    from pymodbus.client import AsyncModbusSerialClient
    c = cfg_.parse({"hc": HC, "modbus": {"hp": {"type": "rtu", "port": "/dev/ttyUSB0", "baudrate": 19200,
                                                "parity": "E", "stopbits": 1, "bytesize": 8, "timeout_s": 2}}})

    async def build():
        return mb.make_client(c.modbus["hp"])
    client = asyncio.run(build())
    assert isinstance(client, AsyncModbusSerialClient)
    p = client.comm_params
    assert (p.host, p.baudrate, p.parity, p.stopbits, p.bytesize, p.timeout_connect) == \
        ("/dev/ttyUSB0", 19200, "E", 1, 8, 2)
    assert not p.reconnect_delay  # hcd reconnects itself


# --- values -------------------------------------------------------------------------------------------------------
def test_decode():
    assert mb.decode([0xFFFB], "int16") == -5 and mb.decode([0xFFFB], "uint16") == 65531
    assert mb.decode([0x0001, 0x0002], "int32") == 65538
    assert mb.decode([0x0002, 0x0001], "int32", "little") == 65538
    assert mb.decode([0xFFFF, 0xFFFE], "int32") == -2 and mb.decode([0xFFFF, 0xFFFE], "uint32") == 0xFFFFFFFE
    assert mb.decode([0x41AC, 0x0000], "float32") == 21.5 and mb.decode([0x0000, 0x41AC], "float32", "little") == 21.5


def test_batches_join_touching_addresses_only():
    c = config(502, SOURCES)
    got = {(b.unit, b.table, b.start, b.count): sorted(s.entity_id for s in b.sources)
           for b in mb.batches(c.sources.values())}
    assert got[(1, "holding", 100, 6)] == ["sensor.buffer_top", "sensor.energy", "sensor.flow", "sensor.raw"]
    assert got[(1, "input", 10, 2)] == ["sensor.hours"]
    assert got[(1, "input", 20, 2)] == ["binary_sensor.cold", "binary_sensor.flame"]
    assert (1, "coil", 3, 1) in got and (1, "discrete", 7, 1) in got


# --- reading from a server ----------------------------------------------------------------------------------------
def test_reads_every_table_and_type():
    async def run():
        srv = await Server().start()
        try:
            await srv.set(FC_HOLDING, 100, [0xFFFB & 0xFFFF, 4242, 0x0001, 0x0002, 0x0000, 0x41AC])  # -5, …, 21.5 (LE)
            await srv.set(FC_INPUT, 10, [0x0000, 0x0064])  # 100
            await srv.set(FC_INPUT, 20, [120, 3])
            await srv.set(FC_COIL, 3, [True])
            await srv.set(FC_DISCRETE, 7, [True])
            c = config(srv.port, SOURCES)
            table = SampleTable()
            hub = mb.ModbusHub(c.modbus)
            feed = mb.ModbusFeed(c, table, hub)
            reads = []
            real = hub.read

            async def spy(*a):
                reads.append(a)
                return await real(*a)
            hub.read = spy
            await feed.poll("plc")
            st = dict(hub.status()["plc"])
            st["values"] = {v["entity_id"]: v for v in feed.values()}
            hub.close()
            return table, reads, st
        finally:
            await srv.stop()

    table, reads, st = asyncio.run(run())
    state = lambda e: table.get(e).state  # noqa: E731
    assert state("sensor.buffer_top") == "-0.5"
    assert table.get("sensor.buffer_top").attributes == {"unit_of_measurement": "°C"}
    assert state("sensor.raw") == "4242" and table.get("sensor.raw").attributes == {}
    assert state("sensor.energy") == "65538" and table.get("sensor.energy").attributes["unit_of_measurement"] == "kWh"
    assert state("sensor.flow") == "20.5"  # float32, little word order, offset -1
    assert state("sensor.hours") == "50"  # uint32 × 0.5
    assert state("binary_sensor.pump") == "on"
    assert state("binary_sensor.door") == "off"  # inverted
    assert state("binary_sensor.flame") == "on" and state("binary_sensor.cold") == "on"  # 3 < 5, inverted
    assert len(reads) == 5  # one read for the four holding registers' sources
    assert st["connected"] and st["last_ok"] and st["errors"] == 0
    v = st["values"]["sensor.buffer_top"]
    assert (v["state"], v["conn"], v["table"], v["address"], v["type"]) == ("-0.5", "plc", "holding", 100, "int16")
    assert v["at"] and st["values"]["binary_sensor.pump"]["type"] is None


def test_a_dead_connection_reads_unavailable_and_recovers():
    port = free_port()
    clock = [1000.0]

    async def run():
        c = config(port, {"sensor.t": SOURCES["sensor.buffer_top"]})
        table = SampleTable()
        hub = mb.ModbusHub(c.modbus, clock=lambda: clock[0])
        feed = mb.ModbusFeed(c, table, hub)
        await feed.poll("plc")  # nobody listens
        first = (table.get("sensor.t").state, dict(hub.status()["plc"]))
        link = hub.links["plc"]
        await feed.poll("plc")  # backing off: no new attempt
        second = (table.get("sensor.t").state, link.errors)
        srv = await Server(port).start()
        try:
            await srv.set(FC_HOLDING, 100, [215])
            await feed.poll("plc")  # still in the back-off
            third = table.get("sensor.t").state
            clock[0] += 61
            await feed.poll("plc")
            fourth = (table.get("sensor.t").state, dict(hub.status()["plc"]))
            await srv.stop()
            await asyncio.sleep(0.05)
            await feed.poll("plc")  # the server went away
            fifth = (table.get("sensor.t").state, dict(hub.status()["plc"]))
        finally:
            hub.close()
            try:
                await srv.stop()
            except Exception:  # noqa: BLE001
                pass
        return first, second, third, fourth, fifth

    first, second, third, fourth, fifth = asyncio.run(run())
    assert first[0] == "unavailable" and not first[1]["connected"] and first[1]["errors"] == 1
    assert first[1]["last_error"] and first[1]["last_ok"] is None
    assert second == ("unavailable", 1)
    assert third == "unavailable"
    assert fourth[0] == "21.5" and fourth[1]["connected"] and fourth[1]["last_ok"]
    assert fifth[0] == "unavailable" and not fifth[1]["connected"] and fifth[1]["errors"] == 2


def test_an_exception_answer_keeps_the_connection():
    async def run():
        srv = await Server().start()
        try:
            c = config(srv.port, {"sensor.far": {"kind": "modbus", "conn": "plc", "address": 5000}})
            table, hub = SampleTable(), None
            hub = mb.ModbusHub(c.modbus)
            await mb.ModbusFeed(c, table, hub).poll("plc")
            hub.close()
            return table.get("sensor.far").state, hub.links["plc"]
        finally:
            await srv.stop()
    state, link = asyncio.run(run())
    assert state == "unavailable" and link.errors == 1 and "exception code" in link.last_error


# --- outputs ------------------------------------------------------------------------------------------------------
OUTPUTS = {"relay": {"kind": "modbus", "conn": "plc", "unit": 1, "table": "coil", "address": 5},
           "watchdog": {"kind": "modbus", "conn": "plc", "unit": 1, "table": "holding", "address": 200, "every_s": 30}}


def test_shadow_writes_nothing_and_lists_what_it_would():
    async def run():
        srv = await Server().start()
        try:
            c = config(srv.port, outputs=OUTPUTS)
            hub = mb.ModbusHub(c.modbus)
            out = mb.Outputs(c, hub)
            await out.follow(True)
            await out.tick()
            await out.tick()
            await out.follow(False)
            got = await srv.get(FC_COIL, 5), await srv.get(FC_HOLDING, 200)
            hub.close()
            return out, got, hub.links["plc"]
        finally:
            await srv.stop()
    out, got, link = asyncio.run(run())
    assert got == ([False], [0])  # nothing sent
    assert link.client is None and link.last_ok is None  # not even connected
    st = out.status()
    assert st["mode"] == "shadow" and st["writes"] == []
    ww = st["would_write"]  # newest first; the two watchdog ticks are one line
    assert [(w["output"], w["value"]) for w in ww] == [("relay", False), ("watchdog", 1), ("relay", True)]
    assert ww[2]["why"] == "change" and ww[2]["table"] == "coil" and ww[2]["address"] == 5


def test_live_relay_follows_the_decision_on_change_and_reasserts():
    clock = [0.0]

    async def run():
        srv = await Server().start()
        try:
            c = config(srv.port, outputs={"relay": OUTPUTS["relay"]}, mode="live")
            hub = mb.ModbusHub(c.modbus)
            out = mb.Outputs(c, hub, clock=lambda: clock[0])
            seen = []
            await out.follow(True)
            seen.append(await srv.get(FC_COIL, 5))
            await srv.set(FC_COIL, 5, [False])  # someone switched it off by hand
            clock[0] += 60
            await out.follow(True)  # no change: not written
            seen.append(await srv.get(FC_COIL, 5))
            clock[0] += 300
            await out.follow(True)  # 5 minutes: written again
            seen.append(await srv.get(FC_COIL, 5))
            await out.follow(False)
            seen.append(await srv.get(FC_COIL, 5))
            hub.close()
            return seen, out.status()
        finally:
            await srv.stop()
    seen, st = asyncio.run(run())
    assert seen == [[True], [False], [True], [False]]
    assert [(w["value"], w["why"]) for w in reversed(st["writes"])] == [(True, "change"), (True, "re-assert"),
                                                                         (False, "change")]
    assert st["would_write"] == [] and st["relay"]["on"] is False


def test_live_relay_on_a_holding_register_inverted_and_a_failed_write_retries():
    clock = [0.0]

    async def run():
        port = free_port()
        c = config(port, outputs={"relay": {"conn": "plc", "table": "holding", "address": 7, "invert": True}},
                   mode="live")
        hub = mb.ModbusHub(c.modbus, clock=lambda: clock[0])
        out = mb.Outputs(c, hub, clock=lambda: clock[0])
        await out.follow(True)  # nobody listens
        failed = (out.relay_on, out.status()["writes"][0].get("error"))
        srv = await Server(port).start()
        try:
            clock[0] += 61
            await out.follow(True)  # the same decision, written now
            got = await srv.get(FC_HOLDING, 7)
            hub.close()
            return failed, got, out.relay_on
        finally:
            await srv.stop()
    failed, got, on = asyncio.run(run())
    assert failed[0] is None and failed[1]
    assert got == [0] and on is True  # on, inverted: 0


def test_watchdog_counts_while_deciding():
    clock = [0.0]

    async def run():
        srv = await Server().start()
        try:
            c = config(srv.port, outputs={"watchdog": OUTPUTS["watchdog"]}, mode="live", step_s=60)
            hub = mb.ModbusHub(c.modbus)
            out = mb.Outputs(c, hub, clock=lambda: clock[0])
            seen = [await out.tick()]  # no decision yet: no beat
            await out.follow(True)  # a decision (no relay configured)
            for _ in range(3):
                seen.append(await out.tick())
                seen.append((await srv.get(FC_HOLDING, 200))[0])
            out.counter = 65535
            await out.tick()
            seen.append((await srv.get(FC_HOLDING, 200))[0])
            seen.append(out.counter)
            clock[0] += 181  # three steps without a decision: the PLC should notice
            seen.append(await out.tick())
            hub.close()
            return seen, out.status()["writes"]
        finally:
            await srv.stop()
    seen, writes = asyncio.run(run())
    assert seen == [False, True, 0, True, 1, True, 2, 65535, 0, False]
    assert [(w["output"], w["value"]) for w in writes] == [("watchdog", 65535)]  # the beats are one line


def test_addon_0_2_0_has_the_serial_port_and_pinned_pymodbus():
    from pathlib import Path
    import hcd
    root = Path(__file__).resolve().parents[1] / "hcd" / "addon"
    conf = (root / "config.yaml").read_text()
    assert 'version: "0.2.0"' in conf and "uart: true" in conf and hcd.__version__ == "0.2.0"
    docker = (root / "Dockerfile").read_text()
    assert '"pymodbus==3.16.3"' in docker and '"pyserial==3.5"' in docker and "addgroup hcd dialout" in docker
    import pymodbus
    assert pymodbus.__version__ == "3.16.3"  # the tests ran against the version the add-on installs
    readme = (root / "README.md").read_text()
    assert "## Modbus" in readme and "hash-password" in readme and "/api/export" in readme
