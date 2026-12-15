"""Engine charge time: how long the engine alone takes to fill the house battery (#152).

Hand-derived numbers. At 13.0 V a 52 W load is 4.0 A. With the Orion in bulk,
its output ≈ battery current + loads current − solar current (its record has no
current). Time = Ah below full ÷ (Orion A − expected loads A).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from bigair.charge_time import (
    LOADS_MIN_COVERAGE_S,
    ORION_MIN_BULK_S,
    EngineCharge,
)
from bigair.energy import Flows
from bigair.signals import VictronSample

T0 = datetime(2026, 12, 15, 18, 0, tzinfo=UTC)


def _bmv(
    sec: float, current_a: float, consumed_ah: float = -50.0, soc: float = 75.0
) -> VictronSample:
    return VictronSample(
        ts=T0 + timedelta(seconds=sec),
        mono_s=sec,
        device="bmv",
        voltage_v=13.0,
        current_a=current_a,
        power_w=current_a * 13.0,
        soc_pct=soc,
        consumed_ah=consumed_ah,
    )


def _parked(e: EngineCharge, start: float, seconds: float, loads_w: float, **bmv: float) -> float:
    """Parked, no sun: the battery supplies the loads. Samples every 30 s."""
    t = start
    while t <= start + seconds:
        net = -loads_w
        e.update(_bmv(t, net / 13.0, **bmv), Flows(net, 0.0, loads_w, 0.0), 0.0, "off")
        t += 30
    return t


def _bulk(
    e: EngineCharge, start: float, seconds: float, orion_a: float, loads_w: float, solar_a: float
) -> float:
    """Orion in bulk: battery current = Orion + solar − loads. Loads are held (estimated)."""
    t = start
    while t <= start + seconds:
        batt_a = orion_a + solar_a - loads_w / 13.0
        flows = Flows(batt_a * 13.0, solar_a * 13.0, loads_w, orion_a * 13.0, estimated=True)
        e.update(_bmv(t, batt_a), flows, solar_a, "bulk")
        t += 30
    return t


def test_unknown_until_orion_output_learned() -> None:
    e = EngineCharge()
    _parked(e, 0, 3600, 52.0)
    est = e.estimate(3600)
    assert est.status == "learning"
    assert est.minutes is None
    assert est.loads_w == pytest.approx(52.0)


def test_unknown_until_loads_cover_half_an_hour() -> None:
    e = EngineCharge({"orion_output_a": 25.0, "orion_bulk_s": 3600.0})
    _parked(e, 0, LOADS_MIN_COVERAGE_S - 120, 52.0)
    assert e.estimate(LOADS_MIN_COVERAGE_S - 120).status == "no_loads"


def test_worked_example() -> None:
    """Learned Orion 25 A, loads 52 W (4 A at 13 V): net 21 A. 50 Ah below full
    → 50 / 21 = 2.381 h = 142.9 min."""
    e = EngineCharge()
    t = _bulk(e, 0, 600, orion_a=25.0, loads_w=52.0, solar_a=3.0)
    assert e.orion_output_a == pytest.approx(25.0)
    _parked(e, t, 3600, 52.0, consumed_ah=-50.0)
    est = e.estimate(t + 3600)
    assert est.status == "ok"
    assert est.orion_a == pytest.approx(25.0)
    assert est.loads_w == pytest.approx(52.0)
    assert est.net_a == pytest.approx(21.0)
    assert est.minutes == pytest.approx(50 / 21 * 60)


def test_solar_does_not_count() -> None:
    """Engine alone: the same Orion output whatever the sun was doing while learning."""
    for solar_a in (0.0, 8.0):
        e = EngineCharge()
        _bulk(e, 0, 600, orion_a=20.0, loads_w=26.0, solar_a=solar_a)
        assert e.orion_output_a == pytest.approx(20.0)


def test_orion_needs_five_minutes_of_bulk() -> None:
    e = EngineCharge()
    _bulk(e, 0, ORION_MIN_BULK_S - 60, orion_a=25.0, loads_w=52.0, solar_a=0.0)
    assert e.orion_output_a is None


def test_absorption_and_float_are_not_learned() -> None:
    """The Orion tapers in absorption, so only bulk teaches its output."""
    e = EngineCharge()
    t = 0.0
    while t <= 1200:
        e.update(_bmv(t, 2.0), Flows(26.0, 0.0, 26.0, 52.0, True), 0.0, "absorption")
        t += 30
    assert e.orion_output_a is None


def test_learned_output_survives_restart() -> None:
    e = EngineCharge()
    _bulk(e, 0, 600, orion_a=25.0, loads_w=52.0, solar_a=0.0)
    again = EngineCharge(e.to_state())
    assert again.orion_output_a == pytest.approx(25.0)


def test_loads_at_or_above_orion_never_fill() -> None:
    e = EngineCharge({"orion_output_a": 10.0, "orion_bulk_s": 3600.0})
    _parked(e, 0, 3600, 130.0)  # 10 A
    est = e.estimate(3600)
    assert est.status == "loads_exceed"
    assert est.minutes is None


def test_full_battery_is_zero() -> None:
    e = EngineCharge({"orion_output_a": 25.0, "orion_bulk_s": 3600.0})
    _parked(e, 0, 3600, 52.0, consumed_ah=0.0, soc=100.0)
    est = e.estimate(3600)
    assert est.status == "full"
    assert est.minutes == 0.0


def test_loads_are_a_three_hour_mean() -> None:
    """Two hours at 26 W then an hour at 104 W: (2×26 + 104) / 3 = 52 W."""
    e = EngineCharge({"orion_output_a": 25.0, "orion_bulk_s": 3600.0})
    t = _parked(e, 0, 7200, 26.0)
    t = _parked(e, t, 3600, 104.0)
    assert e.estimate(t).loads_w == pytest.approx(52.0, abs=1.0)
    # four more hours at 104 W: the 26 W hours have aged out
    t = _parked(e, t, 4 * 3600, 104.0)
    assert e.estimate(t).loads_w == pytest.approx(104.0)


def test_gap_is_not_bridged() -> None:
    """A 2-hour outage adds no load time: coverage stays under half an hour."""
    e = EngineCharge({"orion_output_a": 25.0, "orion_bulk_s": 3600.0})
    _parked(e, 0, 900, 52.0)
    _parked(e, 900 + 7200, 600, 52.0)
    assert e.estimate(900 + 7800).status == "no_loads"


def test_stale_battery_monitor_is_unknown() -> None:
    e = EngineCharge({"orion_output_a": 25.0, "orion_bulk_s": 3600.0})
    _parked(e, 0, 3600, 52.0)
    est = e.estimate(3600 + 600)
    assert est.status == "unknown"
    assert est.minutes is None


def test_bad_saved_state_is_ignored() -> None:
    e = EngineCharge({"orion_output_a": "x", "orion_bulk_s": None})
    assert e.orion_output_a is None
