"""Interim heater fuel from the battery monitor's load current (#137).

Synthetic current traces with hand-derived answers. Shapes from the December 2026
data: baseline 0.6 A; the fridge steps +2.4 A for up to ~70 min, with a ≤ 60 s
start bump to ~+3.7 A; the heater's glow plug adds ~+5.5 A for 105–155 s, then
it runs at +1.1 to +3.4 A, pausing at ~+0.5 A between restarts (each restart glows
again). Fuel is counted at the datasheet maximum, 0.24 L/h = 0.0634 gal/h.
"""

from __future__ import annotations

import pytest

from bigair.heater import MAX_GPH, HeaterEstimator

BASE = 0.6
STEP = 30.0  # BLE bursts


def run(
    est: HeaterEstimator, start: float, seconds: float, amps: float, charging: bool = False
) -> float:
    """Constant load for `seconds`, sampled every 30 s; returns the next time."""
    t = start
    while t < start + seconds:
        est.update(t, None if charging else amps, charging)
        t += STEP
    return t


def glow(est: HeaterEstimator, t: float, base: float = BASE) -> float:
    return run(est, t, 150, base + 5.5)


def test_max_rate_is_the_datasheet_top_of_range() -> None:
    assert abs(MAX_GPH - 0.24 / 3.785411784) < 1e-12


def test_quiet_van_burns_nothing() -> None:
    e = HeaterEstimator()
    run(e, 0, 6 * 3600, BASE)
    assert e.drain_gal() == 0.0
    assert not e.running


def test_fridge_cycles_are_not_the_heater() -> None:
    """Long fridge runs (70 min) with their start bump never open a session."""
    e = HeaterEstimator()
    t = run(e, 0, 3600, BASE)
    for _ in range(6):
        t = run(e, t, 30, BASE + 3.7)  # compressor start, 30 s
        t = run(e, t, 70 * 60, BASE + 2.4)
        t = run(e, t, 80 * 60, BASE)
    assert e.drain_gal() == 0.0


def test_a_heating_night() -> None:
    """Glow at t=1 h, then 4 h running: 150 s glow + 4 h = 4.0417 h at max."""
    e = HeaterEstimator()
    t = run(e, 0, 3600, BASE)
    t = glow(e, t)
    t = run(e, t, 4 * 3600, BASE + 1.8)
    assert e.running  # confirmed by the first reading after the glow
    gal = e.drain_gal()
    assert gal == pytest.approx((150 + 4 * 3600) / 3600 * MAX_GPH, rel=0.01)
    # back to baseline: the session ends after 30 min and that half hour isn't counted
    run(e, t, 3600, BASE)
    assert e.drain_gal() == 0.0
    assert not e.running


def test_pauses_between_restarts_count() -> None:
    """Burn 20 min, pause 10 min at +0.5 A, glow again: the pause is part of the
    session (conservative). 3 × (150 s + 20 min) + 2 × 10 min."""
    e = HeaterEstimator()
    t = run(e, 0, 3600, BASE)
    for i in range(3):
        t = glow(e, t)
        t = run(e, t, 20 * 60, BASE + 3.0)
        if i < 2:
            t = run(e, t, 10 * 60, BASE + 0.5)
    expected = (3 * (150 + 20 * 60) + 2 * 10 * 60) / 3600 * MAX_GPH
    assert e.drain_gal() == pytest.approx(expected, rel=0.01)


def test_fridge_on_at_glow_time() -> None:
    """The glow is measured against the load just before it, so a running fridge
    doesn't hide it."""
    e = HeaterEstimator()
    t = run(e, 0, 3600, BASE)
    t = run(e, t, 600, BASE + 2.4)
    t = glow(e, t, base=BASE + 2.4)
    run(e, t, 60, BASE + 2.4 + 1.8)
    assert e.running


def test_a_long_high_draw_is_not_a_glow() -> None:
    """+5.5 A for 10 min (an inverter load, say) is too long for a glow plug."""
    e = HeaterEstimator()
    t = run(e, 0, 3600, BASE)
    run(e, t, 600, BASE + 5.5)
    assert not e.running
    assert e.drain_gal() == 0.0


def test_a_drive_keeps_the_session_but_counts_nothing() -> None:
    """Heating, a 1 h drive (Orion on: loads unknown), still heating after: the
    session survives without a new glow, but the drive hour isn't counted.
    150 s + 1 h + 1 h."""
    e = HeaterEstimator()
    t = run(e, 0, 3600, BASE)
    t = glow(e, t)
    t = run(e, t, 3600, BASE + 1.8)
    t = run(e, t, 3600, 0.0, charging=True)
    t = run(e, t, 3600, BASE + 1.8)
    assert e.running
    assert e.drain_gal() == pytest.approx((150 + 2 * 3600) / 3600 * MAX_GPH, rel=0.01)


def test_engine_charging_not_bridged_when_heater_is_off_after() -> None:
    e = HeaterEstimator()
    t = run(e, 0, 3600, BASE)
    t = glow(e, t)
    t = run(e, t, 3600, BASE + 1.8)
    t = run(e, t, 3600, 0.0, charging=True)
    run(e, t, 3600, BASE)
    assert e.drain_gal() == pytest.approx((150 + 3600) / 3600 * MAX_GPH, rel=0.01)
    assert not e.running


def test_a_data_gap_ends_the_session() -> None:
    """Nothing is counted across a gap (Pi off, BLE silent)."""
    e = HeaterEstimator()
    t = run(e, 0, 3600, BASE)
    t = glow(e, t)
    t = run(e, t, 3600, BASE + 1.8)
    e.drain_gal()
    run(e, t + 7200, 3600, BASE + 1.8)  # 2 h later, still elevated, but no glow seen
    assert e.drain_gal() == 0.0
    assert not e.running


def test_drain_returns_each_gallon_once() -> None:
    e = HeaterEstimator()
    t = run(e, 0, 3600, BASE)
    t = glow(e, t)
    run(e, t, 3600, BASE + 1.8)
    first = e.drain_gal()
    assert first > 0
    assert e.drain_gal() == 0.0
