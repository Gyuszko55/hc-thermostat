"""energy against the outdoor temperature – the daily used energy, the heat given off, a heat pump's COP and the
house's heat demand, each day one point, with a least-squares line through the heating days.

Pure: the HA side (energy_curve.py) reads the recorder's daily statistics and hands over one row per day:
{"day", "t_out", "input", "heat_kwh", "el_kwh", "wood", "estimated"}. Nothing here changes the regulation.

- `fit_line`: y = a + b·x over the points (at least MIN_DAYS), with R² and – for a falling line – the temperature
  where it reaches zero (the heating limit, "balance point").
- `series`: the per-day points of one measure, the heating days only (a day with no heat at all, warmer than the
  heating limit, says nothing about the slope); wood days and estimated days are kept apart, not fitted.
- `table`: the line read at a few outdoor temperatures.
- `house_rows`: the house total of several heat sources, a day counted only when every measured source has its value;
  an estimated part (an air conditioner's electricity × COP) is counted, its share told (`est_share`).
"""

from __future__ import annotations

from dataclasses import dataclass
import math

MIN_DAYS = 5  # fewer heating days than this: no line
BIN_K = 2.0  # the averaged curve: days in 2 °C wide bands
OUTLIER_Z = 3.5  # a day this many robust deviations (1.4826 × MAD) off the line is an outlier (a meter swap, a gap)
OUTLIER_MIN_DAYS = 8  # fewer fitted days: no outlier test
TABLE_TEMPS = (10, 0, -5, -10)
MIN_EL_KWH = 0.5  # a day's COP only above this much electricity
HEATING_MIN_KWH = 0.2  # a day with less heat than this was no heating day
WARM_DAY = 18.0  # a day this warm (daily mean) is no heating day: hot water, an air conditioner cooling
MIN_R2_LOSS = 0.3  # a looser line gives no loss factor
MAX_EST_LOSS = 0.25  # a house line with more estimated heat than this gives no loss factor


@dataclass(frozen=True)
class Fit:
    a: float  # value at 0 °C
    b: float  # change per 1 °C
    n: int
    r2: float | None

    @property
    def zero_at(self) -> float | None:
        """The outdoor temperature where a falling line reaches zero (the heating limit)."""
        return None if self.b >= 0 else -self.a / self.b

    def at(self, t: float, floor: float | None = 0.0) -> float:
        v = self.a + self.b * t
        return v if floor is None else max(floor, v)

    def plain(self) -> dict:
        z = self.zero_at
        return {"a": round(self.a, 4), "b": round(self.b, 4), "n": self.n,
                "r2": None if self.r2 is None else round(self.r2, 3), "zero_at": None if z is None else round(z, 1)}


def fit_line(points: list[tuple[float, float]]) -> Fit | None:
    pts = [(float(x), float(y)) for x, y in points if x is not None and y is not None]
    n = len(pts)
    if n < MIN_DAYS:
        return None
    mx = sum(p[0] for p in pts) / n
    my = sum(p[1] for p in pts) / n
    sxx = sum((x - mx) ** 2 for x, _ in pts)
    if sxx <= 1e-9:  # every day at one temperature: no slope to tell
        return None
    b = sum((x - mx) * (y - my) for x, y in pts) / sxx
    a = my - b * mx
    syy = sum((y - my) ** 2 for _, y in pts)
    sse = sum((y - (a + b * x)) ** 2 for x, y in pts)
    return Fit(a=a, b=b, n=n, r2=None if syy <= 1e-12 else 1 - sse / syy)


def _heating(row: dict) -> bool:
    if row.get("t_out") is not None and row["t_out"] >= WARM_DAY:
        return False
    h = row.get("heat_kwh")
    if h is None:
        h = row.get("el_kwh")
    return h is not None and h >= HEATING_MIN_KWH


def series(rows: list[dict], key: str) -> dict:
    """The points of one measure (`input`, `heat_kwh`, `el_kwh`, `cop`): fitted ones and the rest apart, and the line."""
    fit_pts, other = [], []
    for r in rows:
        t, v = r.get("t_out"), r.get(key)
        if t is None or v is None:
            continue
        p = {"day": r["day"], "t": round(t, 2), "v": round(v, 3)}
        if r.get("wood") and key != "cop":  # the COP does not depend on the wood; the heat and electricity do
            other.append({**p, "why": "wood"})
        elif not _heating(r):  # before "estimated": an air conditioner cooling on a warm day is no heat
            other.append({**p, "why": "no_heating"})
        elif r.get("estimated") and key in ("heat_kwh", "house_kwh"):
            other.append({**p, "why": "estimated"})
        else:
            fit_pts.append(p)
    f = fit_line([(p["t"], p["v"]) for p in fit_pts])
    if f is not None and len(fit_pts) >= OUTLIER_MIN_DAYS:
        keep, out = outliers(fit_pts, f)
        if out:
            fit_pts = keep
            other.extend({**p, "why": "outlier"} for p in out)
            f = fit_line([(p["t"], p["v"]) for p in fit_pts])
    groups = {"wood": [p for p in other if p["why"] == "wood"], "estimated": [p for p in other if p["why"] == "estimated"]}
    return {"points": fit_pts, "other": other, "fit": None if f is None else f.plain(), "_fit": f,
            "bins": bins(fit_pts), "bins_other": {k: bins(v) for k, v in groups.items() if v}}


def outliers(points: list[dict], f: Fit) -> tuple[list[dict], list[dict]]:
    """The days far off the line (a robust z over OUTLIER_Z): one pass, against the line of all the days."""
    res = [p["v"] - (f.a + f.b * p["t"]) for p in points]
    # measured from the line itself (a least-squares line's residuals average 0): a median of a lopsided set of
    # few distinct values (a meter counting in steps) would put half the days at a deviation of nothing
    dev = sorted(abs(r) for r in res)
    mid = len(dev) // 2
    mad = (dev[mid] if len(dev) % 2 else (dev[mid - 1] + dev[mid]) / 2) * 1.4826
    sd = math.sqrt(sum(r * r for r in res) / len(res))
    mad = max(mad, 0.5 * sd)  # a floor: most days right on the line leave a MAD of nearly nothing
    if mad <= 1e-9:
        return points, []
    keep, out = [], []
    for p, r in zip(points, res):
        (out if abs(r) > OUTLIER_Z * mad else keep).append(p)
    return keep, out


def bins(points: list[dict], width: float = BIN_K) -> list[dict]:
    """The averaged curve: the days in `width` °C bands, each band's mean temperature and mean value, and its days."""
    by: dict[int, list[dict]] = {}
    for p in points:
        by.setdefault(int(math.floor(p["t"] / width)), []).append(p)
    out = []
    for k in sorted(by):
        ps = by[k]
        out.append({"lo": k * width, "hi": (k + 1) * width, "t": round(sum(p["t"] for p in ps) / len(ps), 2),
                    "v": round(sum(p["v"] for p in ps) / len(ps), 3), "n": len(ps),
                    "min": round(min(p["v"] for p in ps), 3), "max": round(max(p["v"] for p in ps), 3)})
    return out


def table(f: Fit | None, temps=TABLE_TEMPS, floor: float | None = 0.0) -> list[dict]:
    if f is None:
        return []
    return [{"t": t, "v": round(f.at(t, floor), 2)} for t in temps]


def cop_rows(rows: list[dict]) -> list[dict]:
    """A day's COP: its heat over its electricity (not a mean of momentary COPs); only with enough electricity."""
    out = []
    for r in rows:
        h, e = r.get("heat_kwh"), r.get("el_kwh")
        cop = round(h / e, 2) if h is not None and e is not None and e >= MIN_EL_KWH and h > 0 else None
        out.append({**r, "cop": cop})
    return out


def est_share(rows: list[dict]) -> float:
    """The estimated part of the house's heat over the fitted days (0–1)."""
    tot = sum(r["house_kwh"] for r in rows if not r.get("wood"))
    est = sum(r["house_kwh"] * r.get("est_share", 0) for r in rows if not r.get("wood"))
    return round(est / tot, 3) if tot > 0 else 0.0


def house_rows(per_source: dict[str, list[dict]]) -> list[dict]:
    """The house's heat per day: the sum of every source's heat; a day missing any source's value is left out,
    a day with wood (or any estimated part) is marked so."""
    by_day: dict[str, dict] = {}
    names = list(per_source)
    for name, rows in per_source.items():
        for r in rows:
            d = by_day.setdefault(r["day"], {"day": r["day"], "t_out": r.get("t_out"), "parts": {}, "wood": False,
                                             "est_kwh": 0.0})
            if d.get("t_out") is None:
                d["t_out"] = r.get("t_out")
            d["parts"][name] = r.get("heat_kwh")
            d["wood"] = d["wood"] or bool(r.get("wood"))
            if r.get("estimated") and r.get("heat_kwh"):
                d["est_kwh"] += r["heat_kwh"]
    out = []
    for day in sorted(by_day):
        d = by_day[day]
        parts = d["parts"]
        if any(parts.get(n) is None for n in names):
            continue
        total = sum(parts.values())
        out.append({"day": day, "t_out": d["t_out"], "house_kwh": round(total, 3), "wood": d["wood"], "estimated": False,
                    "est_share": round(d["est_kwh"] / total, 3) if total > 0 else 0.0, "heat_kwh": round(total, 3)})
    return out


def model_line(loss_kw_per_k: float | None, gains_kw: float | None, target: float | None,
               temps=(-15, -10, -5, 0, 5, 10, 15, 20)) -> list[dict]:
    """The house model's daily heat demand (kWh/day) at a few outdoor temperatures: 24 h × (loss × (target − T) − free heat)."""
    if not loss_kw_per_k or target is None:
        return []
    g = gains_kw or 0.0
    return [{"t": t, "v": round(max(0.0, loss_kw_per_k * (target - t) - g) * 24, 2)} for t in temps]


def summary(heat: dict, el: dict | None, inp: dict | None, house: dict | None, house_est: float = 0.0) -> dict:
    """The headline numbers: per 1 °C colder, the heating limit, and the loss factor (W/K) from a measured heat line –
    the house's while its estimated part is at most MAX_EST_LOSS of it, else this instance's own."""
    out: dict = {}
    for key, s in (("heat", heat), ("el", el), ("input", inp), ("house", house)):
        f = (s or {}).get("_fit")
        if f is None:
            continue
        out[key] = {"per_k": round(-f.b, 3), "zero_at": None if f.zero_at is None else round(f.zero_at, 1),
                    "at_0": round(f.at(0), 2), "r2": None if f.r2 is None else round(f.r2, 2), "n": f.n}
    base = (house or {}).get("_fit") if house_est <= MAX_EST_LOSS else None
    base = base or (heat or {}).get("_fit")
    if base is not None and base.b < 0 and (base.r2 or 0) >= MIN_R2_LOSS:
        out["loss_w_k"] = round(-base.b * 1000 / 24)  # kWh/day per K -> W/K
    return out
