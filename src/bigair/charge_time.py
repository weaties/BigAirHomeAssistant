"""How long the engine alone would take to bring the house battery to 100 % (#152).

time = Ah below full ÷ (Orion output − expected loads)

- **Ah below full** is the BMV's consumed Ah (≤ 0, Victron's sign). The BMV resets it
  to 0 when it syncs at full, so it is measured against the same 100 % it reports.
- **Orion output** is learned on this van, never taken from the datasheet: the Orion's
  Instant Readout has no current, so while it is in **bulk** (full output; it tapers in
  absorption) its output is battery current + loads current − solar current. Loads in
  that sum are energy.py's held estimate. It's an exponential mean on monotonic time,
  kept in the energy state file, and unknown until `ORION_MIN_BULK_S` of bulk.
- **Expected loads** are the time-weighted mean of energy.py's loads over the last
  `LOADS_WINDOW_S`, never bridging a gap over `MAX_GAP_S`, and unknown with less than
  `LOADS_MIN_COVERAGE_S` of it. Solar is left out: this is the engine alone.

Known bias: near full the battery takes less than bulk current (absorption), so the
last few percent take longer than this says.
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from bigair.energy import Flows
    from bigair.signals import VictronSample

MAX_GAP_S = 120.0  # as energy.py: BLE bursts are 30 s apart
STALE_S = 120.0  # battery monitor silent this long → unknown
LOADS_WINDOW_S = 3 * 3600.0
LOADS_MIN_COVERAGE_S = 1800.0
ORION_TAU_S = 1800.0
ORION_MIN_BULK_S = 300.0
MIN_NET_A = 0.5  # less than this into the battery: it never gets there
FULL_AH = 0.05


@dataclass(frozen=True)
class ChargeEstimate:
    # ok | full | learning (Orion output not yet seen) | no_loads | loads_exceed | unknown
    status: str
    minutes: float | None = None
    net_a: float | None = None
    orion_a: float | None = None
    loads_w: float | None = None


class EngineCharge:
    def __init__(self, saved: dict[str, Any] | None = None) -> None:
        self._orion_a: float | None = None
        self._bulk_s = 0.0
        if saved:
            a, s = saved.get("orion_output_a"), saved.get("orion_bulk_s")
            if isinstance(a, int | float) and isinstance(s, int | float) and math.isfinite(a):
                self._orion_a, self._bulk_s = float(a), float(s)
        self._loads: deque[tuple[float, float, float]] = deque()  # (end mono, dt, mean W)
        self._last_loads: tuple[float, float] | None = None  # (mono, W)
        self._last_bulk: float | None = None
        self._bmv: VictronSample | None = None

    @property
    def orion_output_a(self) -> float | None:
        return self._orion_a if self._bulk_s >= ORION_MIN_BULK_S else None

    def update(
        self, bmv: VictronSample, flows: Flows, solar_a: float | None, dcdc_state: str | None
    ) -> None:
        """One battery-monitor reading, with energy.py's flows at that moment, the
        MPPT's battery-side current (None if not heard) and the Orion's state."""
        now = bmv.mono_s
        self._bmv = bmv
        if flows.loads_w is not None:
            last = self._last_loads
            if last is not None and 0 < (dt := now - last[0]) <= MAX_GAP_S:
                self._loads.append((now, dt, (last[1] + flows.loads_w) / 2))
            self._last_loads = (now, flows.loads_w)
        while self._loads and self._loads[0][0] < now - LOADS_WINDOW_S:
            self._loads.popleft()

        v, i = bmv.voltage_v, bmv.current_a
        if dcdc_state != "bulk" or flows.loads_w is None or solar_a is None or not v or i is None:
            self._last_bulk = None
            return
        out = i + flows.loads_w / v - solar_a
        prev, self._last_bulk = self._last_bulk, now
        if self._orion_a is None:
            self._orion_a = out
            return
        if prev is None or not 0 < (dt := now - prev) <= MAX_GAP_S:
            return
        self._orion_a += (out - self._orion_a) * (1 - math.exp(-dt / ORION_TAU_S))
        self._bulk_s += dt

    def loads_w(self) -> float | None:
        covered = sum(dt for _, dt, _ in self._loads)
        if covered < LOADS_MIN_COVERAGE_S:
            return None
        return sum(dt * w for _, dt, w in self._loads) / covered

    def estimate(self, now_mono: float) -> ChargeEstimate:
        bmv = self._bmv
        if bmv is None or now_mono - bmv.mono_s > STALE_S or bmv.consumed_ah is None:
            return ChargeEstimate("unknown")
        loads = self.loads_w()
        orion = self.orion_output_a
        ah = max(-bmv.consumed_ah, 0.0)
        if ah <= FULL_AH:
            return ChargeEstimate("full", 0.0, None, orion, loads)
        if orion is None:
            return ChargeEstimate("learning", loads_w=loads)
        if loads is None or not bmv.voltage_v:
            return ChargeEstimate("no_loads", orion_a=orion)
        net = orion - loads / bmv.voltage_v
        if net < MIN_NET_A:
            return ChargeEstimate("loads_exceed", None, net, orion, loads)
        return ChargeEstimate("ok", ah / net * 60, net, orion, loads)

    def to_state(self) -> dict[str, Any]:
        return {"orion_output_a": self._orion_a, "orion_bulk_s": self._bulk_s}
