# HC daemon (hcd) – local add-on

HC Thermostat's decision core running outside Home Assistant's core. Phase F2: **shadow mode** – every minute it
decides as the HC integration would, compares, and switches nothing. Its page is in the sidebar (ingress).

- Settings: `/share/hcd/hcd.yaml` (made by `hcd.import_ha` from an HC instance's diagnostics, then each source bound
  to its feed: `ha`, `z2m`, `shelly_rpc`; `mqtt: {host: supervisor}` takes the broker from the Supervisor).
- State and comparison: the add-on's `/data` (`state.json`, `compare.sqlite`); `seed_state` starts from the
  integration's state.
- Security (0.1.3): the page answers only the Supervisor's ingress proxy (no port is published, other add-ons get
  `403`); the service runs as the unprivileged `hcd` user with a private copy of the settings in `/data`
  (`/share` is mapped read-only); fixed package versions. `homeassistant_api` stays on – hcd reads states over the
  Core API, and the Supervisor has no read-only scope for that.
- `web_allow` (option): addresses or add-on host names (e.g. another add-on's `xxxxxxxx-name`) let in besides the
  ingress proxy – host names are resolved, so a restarted container still gets in.
- Run by hand (`python -m hcd --config …`) the page listens on `127.0.0.1` only; `web_host` / `web_allow` in the
  settings (or `--web-host` / `--web-allow`) open it deliberately.
- Installing: copy this folder to the `addons` Samba share as `hcd`, then Add-on store → ⋮ → Check for updates →
  Local add-ons → HC daemon (hcd).

## Modbus (0.2.0)

hcd reads Modbus TCP and Modbus RTU (a USB–RS485 adapter; the add-on has `uart: true`) directly, with pymodbus
3.16.3. Connections are named under `modbus:`; a source of `kind: modbus` names its connection:

```yaml
modbus:
  plc: {type: tcp, host: 192.0.2.20, port: 502, timeout_s: 3, poll_s: 10}
  hp: {type: rtu, port: /dev/ttyUSB0, baudrate: 9600, parity: N, stopbits: 1, bytesize: 8, poll_s: 15}
sources:
  sensor.buffer_top: {kind: modbus, conn: plc, unit: 1, table: holding, address: 100, type: int16, scale: 0.1}
  sensor.heat_energy: {kind: modbus, conn: hp, unit: 2, table: input, address: 30, type: uint32,
                       word_order: little, unit_of_measurement: kWh}
  binary_sensor.burner: {kind: modbus, conn: plc, unit: 1, table: discrete, address: 3}
  binary_sensor.flame: {kind: modbus, conn: plc, unit: 1, table: input, address: 12, above: 115}
outputs:
  relay: {kind: modbus, conn: plc, unit: 1, table: coil, address: 5}
  watchdog: {kind: modbus, conn: plc, unit: 1, table: holding, address: 200, every_s: 30}
mode: shadow             # live: the outputs are written
modbus_probe_write: false
```

- `table`: `holding`, `input`, `coil`, `discrete`; `type` (registers only): `int16`, `uint16`, `int32`, `uint32`,
  `float32` – the 32-bit ones take two registers, `word_order: big` (default) means the first is the high word.
  The value is `raw × scale + offset`; `above: x` makes it on/off (on at or above x); `invert` flips an on/off.
  Coils and discrete inputs are bits: `type`, `scale`, `offset` do not apply to them. A `sensor.` register carries
  `°C` unless `unit_of_measurement` says otherwise (`""` for none). Addresses are 0-based protocol addresses.
- Touching addresses of one unit and table are read together. A failed read makes the sources `unavailable`; the
  connection is reopened after a back-off (1 s doubling to 60 s). `/api/status` → `modbus.connections` shows each
  connection (connected, last good read, errors, last error).
- **Outputs.** `relay` follows the decision's output (a coil, or a holding register 1/0; `invert: true` for a
  normally-closed wiring): written on a change and again every 5 minutes. `watchdog` writes a counter 0…65535, one
  up every `every_s`, for the PLC to watch – it stops when hcd stops deciding (no decision for three steps), so the
  PLC can fall back on its own control. In `mode: shadow` (the default) nothing is sent: the writes hcd would make
  are listed on the page and in `/api/status` (`modbus.outputs.would_write`, the last 50). `mode: live` needs
  `outputs`.
- **Probe** for commissioning: `GET /api/modbus/read?conn=plc&unit=1&table=holding&address=100&count=2&type=float32`
  returns the raw registers (or bits) and the decoded value (needs *view*). `POST /api/modbus/write` with a JSON body
  `{"conn": "plc", "unit": 1, "table": "coil", "address": 5, "value": true}` writes one coil or holding register –
  only with `modbus_probe_write: true` and a role that may write tests (owner, installer); every probe write is
  logged with the user's name. The probe writes in shadow mode too: it is a deliberate act.

## Users and roles (0.2.0)

- Through Home Assistant (the sidebar panel, ingress) you are the **owner** – only Home Assistant administrators
  reach it; the page shows your Home Assistant user name.
- Anyone else logs in at `/login` with a user from the settings. Roles: `owner`, `installer` (everything but
  managing roles, also the write probe), `service` (view and export), `resident` (a small page: temperature, target,
  decision). `until` ends an assignment (a date: the end of that day).

```yaml
users:
  - {name: szerelo1, role: installer, password_hash: "scrypt$16384$8$1$...", until: 2027-01-31}
  - {name: szerviz, role: service, password_hash: "scrypt$..."}
```

- Make a hash with `python -m hcd hash-password` (asks twice, or reads one line from stdin) and paste only the hash;
  hcd never keeps or logs a password. Sessions live in memory for 12 hours (a restart logs everyone out); the cookie is
  `HttpOnly`, `SameSite=Strict`, and `Secure` over https. 5 failed logins for a name or from an address lock it for
  5 minutes.
- `web_allow` stays the outer gate: an address not on it is refused before any login. **With no `users:`** the
  `web_allow` addresses (another add-on reading `/api/status`, say) keep working as before 0.2.0 – they count as
  *service* (view and export). Once `users:` is set, they must log in too.
- The add-on publishes no port: the login is for hcd run on its own (`python -m hcd`, `web_host` / `web_allow` set),
  or for addresses / add-ons put on `web_allow`.
- `GET /api/me` → `{name, role, can: [...]}`.

## Export (0.2.0)

`GET /api/export?start=2026-12-01&end=2026-12-07&format=xlsx` (or `csv`: a ZIP of CSV files) – the last 7 days by
default, at most 366 – also from the form on the page (roles that may export). Sheets: *Összefoglaló* (name,
period, export time, version, mode, user), *Lépések* (every compared step, local time), *Napi összevetés* (burn
minutes hcd / HA and agreement per day) and, with Modbus sources, *Modbus* (current values and connection status).
