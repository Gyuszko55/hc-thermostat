"""0.116: price-following preheat for electric heat (heat pump, air conditioner, direct electric).

The price curve is the quarter-hourly curve of an energy-billing integration (e.g. Rezsikövető's "Árgörbe": a list of
{t, ar}). In a cheap quarter-hour – the lower quarter of the next 24 hours – with a dear one coming within the hours the
house holds its heat, the regulation runs a little above the target; in a dear quarter-hour a little below. A solar
surplus that earns less exported than it costs to buy counts as cheap. A flat price (A1 tariff) changes nothing.

Pure: no Home Assistant. The supervisor never lets the shifted target fall below the eco target or the frost guard.
"""

from __future__ import annotations

from datetime import datetime, timedelta

QUARTER = timedelta(minutes=15)
FLAT = 0.005  # the curve's spread below this share of its mean is a flat price
CHEAP_Q, DEAR_Q = 0.25, 0.75
PRICE_FOLLOW_SOURCES = ("heat_pump", "air_conditioner", "electric_heater", "electric_boiler", "storage_heater")


def _q(values: list[float], share: float) -> float:
    return values[min(int(len(values) * share), len(values) - 1)]


def price_shift(points: list[tuple[datetime, float]], now: datetime, *, up: float = 0.5, down: float = 0.5,
                hold_h: float = 3.0, surplus_kw: float | None = None, surplus_price: float | None = None,
                buy_price: float | None = None, surplus_min_kw: float = 0.5) -> tuple[float, str]:
    """(°C to add to the regulated target, why). why: surplus | cheap | dear | flat | normal | no_curve."""
    if (surplus_kw is not None and surplus_kw >= surplus_min_kw and surplus_price is not None
            and buy_price is not None and surplus_price < buy_price):
        return up, "surplus"
    ahead = sorted((t, p) for t, p in points if p is not None and t + QUARTER > now and t < now + timedelta(hours=24))
    if not ahead:
        return 0.0, "no_curve"
    prices = sorted(p for _, p in ahead)
    mean = sum(prices) / len(prices)
    if mean <= 0 or (prices[-1] - prices[0]) <= FLAT * mean:
        return 0.0, "flat"
    cheap, dear = _q(prices, CHEAP_Q), _q(prices, DEAR_Q)
    p0 = ahead[0][1]
    if p0 <= cheap and p0 < dear:
        if any(p >= dear and p > p0 for t, p in ahead if t < now + timedelta(hours=hold_h)):
            return up, "cheap"
        return 0.0, "normal"
    if p0 >= dear and p0 > cheap:
        return -down, "dear"
    return 0.0, "normal"


def curve_points(attr_points: list | None, parse) -> list[tuple[datetime, float]]:
    """The curve sensor's `pontok` attribute ([{t, ar}]) as (time, price) pairs; parse turns the ISO time into a
    datetime comparable with `now`."""
    out = []
    for p in attr_points or []:
        try:
            t = parse(p["t"])
            if t is not None and p.get("ar") is not None:
                out.append((t, float(p["ar"])))
        except (KeyError, TypeError, ValueError):
            continue
    return out
