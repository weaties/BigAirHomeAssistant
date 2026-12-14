"""Climate from BTHome sensors (#126, #133): the Shelly BLU H&Ts.

Keeps the latest reading per location. It gives the MQTT state that HA reads
(`CLIMATE_STATE_TOPIC`, retained) and one `climate` point per new reading for
InfluxDB. The sensor repeats each reading for about a second and bleak reports every
copy, so a reading is new when its packet id changes, or when it arrives well after
the last one (the id is one byte, and a reboot can reuse it). Freshness uses the edge's
monotonic time (#107). A quiet sensor reads as unknown, never as its last value.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from bigair.influx_io import Point

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from bigair.signals import ClimateSample

# The BLU H&T reports about every 60 s. The BLE scan listens 5 s in every ~30 s, so it
# catches roughly one reading in five; 30 min of nothing means the sensor is gone.
STALE_AFTER_S = 1800.0
REPEAT_WINDOW_S = 30.0  # copies of one reading arrive within ~1.5 s
FIELDS = ("temperature_c", "humidity_pct", "battery_pct")


class ClimateTracker:
    def __init__(self, locations: Iterable[str]) -> None:
        self.locations = tuple(locations)
        self.latest: dict[str, ClimateSample] = {}

    def update(self, s: ClimateSample) -> list[Point]:
        """Record a reading; return its Influx point if it's a new reading."""
        last = self.latest.get(s.location)
        self.latest[s.location] = s
        repeat = (
            last is not None
            and s.packet_id is not None
            and s.packet_id == last.packet_id
            and s.mono_s - last.mono_s < REPEAT_WINDOW_S
        )
        if repeat and last is not None:
            self.latest[s.location] = last  # keep the first copy's time for dedupe
            return []
        values = {f: getattr(s, f) for f in FIELDS}
        fields = {k: v for k, v in values.items() if v is not None}
        if not fields:
            return []
        return [Point("climate", s.ts, tags={"location": s.location}, fields=fields)]

    def fresh_value(self, location: str, field: str, mono_now: float) -> float | None:
        """One field of a location's latest reading, or None once it's stale (#146)."""
        s = self.latest.get(location)
        if s is None or mono_now - s.mono_s > STALE_AFTER_S:
            return None
        value = getattr(s, field)
        return None if value is None else float(value)

    def state_payload(self, mono_now: float) -> str:
        out: dict[str, object] = {}
        for loc in sorted({*self.locations, *self.latest}):
            s = self.latest.get(loc)
            fresh = s is not None and mono_now - s.mono_s <= STALE_AFTER_S
            for f in FIELDS:
                out[f"{loc}_{f}"] = getattr(s, f) if fresh else None
        return json.dumps(out, sort_keys=True)


def bthome_sensors(env: Mapping[str, str]) -> tuple[dict[str, str], list[str]]:
    """{MAC: location} from BTHOME_<LOCATION>_MAC entries, plus problems.

    A malformed MAC is skipped and reported, never guessed at.
    """
    sensors: dict[str, str] = {}
    problems: list[str] = []
    for var in sorted(k for k in env if k.startswith("BTHOME_") and k.endswith("_MAC")):
        mac = env[var].strip().upper()
        parts = mac.split(":")
        if len(parts) != 6 or not all(
            len(p) == 2 and all(c in "0123456789ABCDEF" for c in p) for p in parts
        ):
            problems.append(f"{var} isn't a MAC address")
            continue
        sensors[mac] = var[len("BTHOME_") : -len("_MAC")].lower()
    return sensors, problems
