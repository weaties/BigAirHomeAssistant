"""Webasto Air Top 2000 STC D fuel accounting — Critical tier.

Design: .claude/skills/heater-accounting/SKILL.md. The variant and its fuel range
(0.12–0.24 L/h over the control range) are VERIFIED in docs/pid-register.md; the
DP42's volume per stroke is not, so pump pulses can't be used yet (#160).

**Interim estimate from the battery monitor (#137, Decision #65).** Until the heater
node (#160) measures it, bigair finds the heater in the house load current:

- A session **opens on a glow-plug start**: the load jumps ≥ `GLOW_RISE_A` above the
  lowest load of the previous `PRE_S` and stays ≥ `GLOW_HOLD_A` above it for
  `GLOW_MIN_S`–`GLOW_MAX_S`. Nothing else in the van does that: the fridge's start
  bump is smaller and under a minute, so the fridge alone never opens a session.
- While open, the session counts fuel at the datasheet **maximum** (`MAX_GPH`), so
  the tank errs toward empty, as Dan chose.
- It stays open while the load is ≥ `ELEVATED_A` above the 24 h floor. Time below
  that is held as **pending**: it's counted if the heater draws again within
  `RESUME_S` (a pause between restarts) and dropped if not. While the Orion charges
  (driving: loads unknown) nothing is counted, but the session survives the drive.
  A data gap over `MAX_GAP_S` ends the session and nothing across it counts.
- Replayed over the December 2026 data, it gives 1.36× and 1.41× the fuel the two
  full-to-full intervals were short by, and nothing on fridge-only days.

Known misses: a heater started while the engine charges, or already running when
bigair starts, is found only at its next glow restart. A fridge run that outlasts
a session keeps it open for up to one fridge cycle, which errs toward empty.
"""

from __future__ import annotations

from collections import deque

L_PER_GAL = 3.785411784
MAX_GPH = 0.24 / L_PER_GAL  # datasheet top of the control range (VERIFIED range)

GLOW_RISE_A = 4.5
GLOW_HOLD_A = 4.0
GLOW_MIN_S = 80.0
GLOW_MAX_S = 240.0
PRE_S = 200.0
ELEVATED_A = 1.0  # the heater's own draw is 1.1–2.3 A over its range (14–29 W)
RESUME_S = 1800.0
MAX_GAP_S = 120.0
FLOOR_S = 86400.0


def gph_from_pump(pump_hz: float, ml_per_stroke: float) -> float:
    """Heater fuel rate from dosing-pump frequency."""
    raise NotImplementedError("#160: heater pulses")


def gph_from_runtime(power_level: int, burn_rate_gph: dict[int, float]) -> float:
    """Heater fuel rate from power level and the variant's datasheet table."""
    raise NotImplementedError("M2: heater runtime")


class HeaterEstimator:
    """Feed it every battery-monitor reading; drain the gallons the heater burned."""

    def __init__(self) -> None:
        self._prev_t: float | None = None
        self._recent: deque[tuple[float, float]] = deque()  # (t, A) for the glow baseline
        self._floor: deque[tuple[float, float]] = deque()  # monotonic min over FLOOR_S
        self._glow: tuple[float, float, float] | None = None  # (start, base, last high t)
        self._open = False
        self._pending_gal = 0.0
        self._below_since: float | None = None  # first non-charging sample below
        self._committed = 0.0

    @property
    def running(self) -> bool:
        return self._open

    @property
    def fuel_gph(self) -> float:
        return MAX_GPH if self._open else 0.0

    def drain_gal(self) -> float:
        out, self._committed = self._committed, 0.0
        return out

    def update(self, t: float, loads_a: float | None, charging: bool) -> None:
        """One reading: monotonic seconds, house loads in A (None if unknown) and
        whether the Orion is charging (energy.py holds loads then)."""
        prev, self._prev_t = self._prev_t, t
        if prev is not None and not 0 < t - prev <= MAX_GAP_S:
            if t > prev:  # a gap: end everything, count nothing across it
                self._end()
                self._recent.clear()
                self._glow = None
            if t <= prev:
                return
            prev = None
        dt = 0.0 if prev is None else t - prev
        known = not charging and loads_a is not None
        if known:
            assert loads_a is not None
            self._track_floor(t, loads_a)
            self._detect_glow(t, loads_a, prev)
        if self._open and dt > 0:
            gal = MAX_GPH * dt / 3600
            if known and loads_a is not None and loads_a >= self._floor_a() + ELEVATED_A:
                self._committed += self._pending_gal + gal
                self._pending_gal = 0.0
                self._below_since = None
            elif known:
                self._pending_gal += gal
                if self._below_since is None:
                    self._below_since = t
                elif t - self._below_since > RESUME_S:
                    self._end()
            else:
                # Orion charging: loads unknown. Drive time isn't counted (counting it
                # overshot both December intervals, 2.0x), but the session survives
                # it, and the resume clock starts when charging ends.
                self._below_since = None
        if known:
            assert loads_a is not None
            self._recent.append((t, loads_a))
            while self._recent and self._recent[0][0] < t - PRE_S:
                self._recent.popleft()

    def _end(self) -> None:
        self._open = False
        self._pending_gal = 0.0
        self._below_since = None

    def _track_floor(self, t: float, a: float) -> None:
        while self._floor and self._floor[-1][1] >= a:
            self._floor.pop()
        self._floor.append((t, a))
        while self._floor[0][0] < t - FLOOR_S:
            self._floor.popleft()

    def _floor_a(self) -> float:
        return self._floor[0][1] if self._floor else 0.0

    def _detect_glow(self, t: float, a: float, prev: float | None) -> None:
        g = self._glow
        if g is not None:
            start, base, last_high = g
            if a >= base + GLOW_HOLD_A:
                if t - start > GLOW_MAX_S:
                    self._glow = None  # too long for a glow plug
                else:
                    self._glow = (start, base, t)
                return
            self._glow = None
            if GLOW_MIN_S <= last_high - start <= GLOW_MAX_S:
                self._on_glow(start, prev if prev is not None else t)
            return
        if self._recent:
            base = min(x for _, x in self._recent)
            if a >= base + GLOW_RISE_A:
                self._glow = (t, base, t)

    def _on_glow(self, start: float, prev: float) -> None:
        """A glow that started at `start`, confirmed by the sample after `prev`."""
        if self._open:
            self._committed += self._pending_gal  # a restart: the pause was heating
        else:
            self._open = True
            # The glow itself, up to the previous sample; the session loop counts
            # from there.
            self._committed += MAX_GPH * max(prev - start, 0.0) / 3600
        self._pending_gal = 0.0
        self._below_since = None
