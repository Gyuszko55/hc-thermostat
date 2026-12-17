"""0.115: what the heating used and what it cost – running totals that survive a restart.

Per instance one counter in the unit the heat source is paid in (the "fuel": m³ of gas, kWh of electricity, kg of
pellet…, the same unit the energy factor and the price are given in), the heat it gave (kWh) and its cost (in the
currency of the price). Where the numbers come from, best first:
- measured: the instance's energy meter (`heat_energy_entity`) – its increase is the fuel;
- power: the heat source's own power reading (W/kW) integrated over time – an electric heater, a heat pump;
- estimated: the run time × the rated output (`boiler_power_kw`), the fuel = that heat ÷ the energy factor.
The cost is booked with the price at the time of use, so a price that changes (an allowance used up, a time-of-day
tariff) is followed. The totals only grow; a day and a month are kept for "today" and "this month".
Nothing here changes the regulation.
"""

from __future__ import annotations

from datetime import datetime

MAX_GAP_S = 600.0  # a longer gap between two looks (a restart) is not counted at all
MAX_STEP = 1000.0  # a meter jumping more than this in one look is a replaced or reset meter, not use
KEEP_DAYS = 400
ELECTRIC = ("electric_heater", "electric_boiler", "storage_heater")  # 1 kWh in = 1 kWh of heat
COP_TYPED = ("heat_pump", "air_conditioner")  # the heat is the electricity × a COP
COP_RANGE, COP_DEFAULT = (1.5, 7.0), 3.0  # a typed factor outside the range is no COP: a typical one instead


class HeatEnergy:
    def __init__(self) -> None:
        self.fuel = 0.0
        self.heat_kwh = 0.0
        self.cost = 0.0
        self.days: dict[str, dict] = {}
        self.last_meter: float | None = None
        self.since: datetime | None = None
        self.how: str | None = None

    # --- the three ways in ---------------------------------------------------------------------------------------
    def meter(self, now: datetime, value: float | None, factor: float, price: float | None) -> None:
        """A cumulative meter in the fuel's unit: its increase since the last look is the use."""
        if value is None:
            return
        last, self.last_meter = self.last_meter, value
        self.how = "measured"
        if last is None or value < last or value - last > MAX_STEP:  # first look, reset or replaced meter
            return
        self._book(now, value - last, factor, price)

    def power(self, now: datetime, kw: float | None, factor: float, price: float | None) -> None:
        """A power reading in kW (electric use): integrated over the time since the last look."""
        dt = self._step(now, kw is not None and kw > 0)
        self.how = "power"
        if dt and kw:
            self._book(now, kw * dt / 3600.0, factor, price)

    def run(self, now: datetime, on: bool | None, rated_kw: float, factor: float, price: float | None,
            electric: bool) -> None:
        """Run time × rated output: the heat; the fuel is the heat ÷ the factor (electric: the heat itself)."""
        dt = self._step(now, bool(on))
        self.how = "estimated"
        if dt and rated_kw > 0:
            heat = rated_kw * dt / 3600.0
            if electric:
                self._book(now, heat, 1.0, price)
            elif factor > 0:
                self._book(now, heat / factor, factor, price)

    # --- the totals -------------------------------------------------------------------------------------------------
    def _step(self, now: datetime, on: bool) -> float:
        """the seconds since the last look, counted only while it ran and the gap is short."""
        last, self.since = self.since, (now if on else None)
        if last is None:
            return 0.0
        dt = (now - last).total_seconds()
        return dt if 0.0 < dt <= MAX_GAP_S else 0.0  # a longer gap is a restart or a lost reading: not counted

    def _book(self, now: datetime, fuel: float, factor: float, price: float | None) -> None:
        if not fuel > 0:
            return
        heat = fuel * factor if factor > 0 else 0.0
        cost = fuel * price if price else 0.0
        self.fuel += fuel
        self.heat_kwh += heat
        self.cost += cost
        day = self.days.setdefault(now.date().isoformat(), {"fuel": 0.0, "heat": 0.0, "cost": 0.0})
        day["fuel"] += fuel
        day["heat"] += heat
        day["cost"] += cost
        if len(self.days) > KEEP_DAYS:
            for k in sorted(self.days)[:-KEEP_DAYS]:
                del self.days[k]

    def summary(self, now: datetime) -> dict:
        today, month = now.date().isoformat(), now.date().isoformat()[:7]
        t = self.days.get(today, {"fuel": 0.0, "heat": 0.0, "cost": 0.0})
        m = [v for k, v in self.days.items() if k.startswith(month)]
        return {"fuel_total": round(self.fuel, 3), "heat_total_kwh": round(self.heat_kwh, 2),
                "cost_total": round(self.cost, 2),
                "fuel_today": round(t["fuel"], 3), "heat_today_kwh": round(t["heat"], 2), "cost_today": round(t["cost"], 2),
                "fuel_month": round(sum(v["fuel"] for v in m), 3),
                "heat_month_kwh": round(sum(v["heat"] for v in m), 2),
                "cost_month": round(sum(v["cost"] for v in m), 2), "how": self.how}

    # --- persistence ------------------------------------------------------------------------------------------------
    def state(self) -> dict:
        return {"fuel": self.fuel, "heat": self.heat_kwh, "cost": self.cost, "days": self.days,
                "last_meter": self.last_meter}

    def restore(self, data) -> None:
        if not isinstance(data, dict):
            return
        num = lambda v: float(v) if isinstance(v, (int, float)) and v == v and 0 <= v < 1e12 else 0.0
        self.fuel, self.heat_kwh, self.cost = num(data.get("fuel")), num(data.get("heat")), num(data.get("cost"))
        days = data.get("days")
        if isinstance(days, dict):
            self.days = {k: {f: num(v.get(f)) for f in ("fuel", "heat", "cost")}
                         for k, v in days.items() if isinstance(k, str) and isinstance(v, dict)}
        lm = data.get("last_meter")
        self.last_meter = float(lm) if isinstance(lm, (int, float)) and lm == lm else None
