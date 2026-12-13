"""Seed the range band's mpg history from Influx after an upgrade (#142).

The band needs about 900 mi of measured driving before it shows. Rather than
wait, `bigair seed-range-history` rebuilds the history once from `van_raw`:
per minute, OBD speed (mean, sample count) and the fuel model's own
`engine_used_gal` counter. Only fully covered minutes count, so gap estimates,
which happen only when OBD samples are missing, stay out, as they do live.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Iterable

MIN_SAMPLES_PER_MIN = 40  # a covered minute has ~50–60 OBD samples
MAX_GAL_PER_MIN = 0.5  # 30 gph; a bigger step is a fill reset or a repair, not driving

SPEED_Q = (
    "SELECT mean(speed_mph), count(speed_mph) FROM vehicle "
    "WHERE time > now() - {days}d GROUP BY time(1m) fill(none)"
)
FUEL_Q = (
    "SELECT last(engine_used_gal) FROM fuel "
    "WHERE time > now() - {days}d GROUP BY time(1m) fill(none)"
)


@dataclass(frozen=True)
class SeedMinute:
    t_s: int  # minute start, epoch seconds
    speed_mph: float
    samples: int
    engine_used_gal: float


def _values(body: dict[str, Any]) -> list[list[Any]]:
    """Rows of the first series of an InfluxQL JSON reply; [] when there's none."""
    results = body.get("results") or [{}]
    series = results[0].get("series") or []
    return list(series[0]["values"]) if series else []


def minutes_from_influx(speed: dict[str, Any], fuel: dict[str, Any]) -> list[SeedMinute]:
    """Join the SPEED_Q and FUEL_Q replies (epoch seconds) into per-minute rows."""
    used = {int(t): float(v) for t, v in _values(fuel) if v is not None}
    out = []
    for t, mph, n in _values(speed):
        t = int(t)
        if mph is not None and t in used:
            out.append(SeedMinute(t, float(mph), int(n), used[t]))
    return sorted(out, key=lambda m: m.t_s)


def seed_steps(minutes: Iterable[SeedMinute]) -> list[tuple[float, float]]:
    """(miles, gallons) per fully covered minute that follows a covered minute."""
    steps = []
    prev: SeedMinute | None = None
    for m in minutes:
        ok = (
            prev is not None
            and m.t_s - prev.t_s == 60
            and m.samples >= MIN_SAMPLES_PER_MIN
            and prev.samples >= MIN_SAMPLES_PER_MIN
        )
        if ok and prev is not None:
            gal = m.engine_used_gal - prev.engine_used_gal
            if 0.0 <= gal < MAX_GAL_PER_MIN:
                steps.append((m.speed_mph / 60.0, gal))
        prev = m
    return steps
