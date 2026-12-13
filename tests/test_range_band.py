"""Optimistic and pessimistic range from the spread of past driving mpg (#142).

Band = tank × the 10th and 90th percentile of measured driving mpg over windows
as long as the current range (25–300 mi), from a 3,000 mi history of 10 mi
chunks. Unknown until the history covers three windows. Rules:
.claude/skills/fuel-model/SKILL.md.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from bigair.fuel_model import FuelModel, FuelModelConfig
from bigair.signals import FillType, FuelState, ObdSample
from tests.support import Drive, parse_ts

T0 = datetime(2026, 6, 1, 15, 0, tzinfo=UTC)


def _model(tank: float = 47.0, prior_mpg: float = 15.0) -> FuelModel:
    state = FuelState(
        ts=T0,
        gal_after_last_fill=tank,
        engine_used_gal=0.0,
        heater_used_gal=0.0,
        last_fill_type=FillType.FULL,
    )
    return FuelModel(FuelModelConfig(prior_mpg=prior_mpg), state)


def _chunks(*mpgs: float) -> list[tuple[float, float]]:
    """10 mi chunks driven at the given mpgs, as (miles, gallons)."""
    return [(10.0, 10.0 / mpg) for mpg in mpgs]


def test_no_history_means_no_band() -> None:
    assert _model().range_band_mi is None


def test_band_is_unknown_until_history_covers_three_windows() -> None:
    m = _model()  # 47 gal × 15 mpg prior = 705 mi → window capped at 300 mi
    m.seed_history(_chunks(*[15.0] * 89))  # 890 mi
    assert m.range_band_mi is None
    m2 = _model()
    m2.seed_history(_chunks(*[15.0] * 91))  # 910 mi: 900 closed, three windows
    assert m2.range_band_mi == pytest.approx((705.0, 705.0))


def test_band_is_tank_times_p10_and_p90_of_window_mpg() -> None:
    """Worked example: 1,200 mi at 12 mpg, then 1,200 mi at 18 mpg.

    Window 300 mi = 30 chunks; 211 windows: 91 all-12, 91 all-18, 29 mixed.
    The 10th percentile falls among the all-12 windows and the 90th among the
    all-18 ones, so the band is 47 × 12 = 564 to 47 × 18 = 846 around 705.
    """
    m = _model()
    m.seed_history(_chunks(*([12.0] * 120 + [18.0] * 120)))
    assert m.range_band_mi == pytest.approx((564.0, 846.0))


def test_short_range_uses_short_windows_and_a_wider_spread() -> None:
    """Worked example: chunks alternate 12 and 18 mpg; 2 gal × 15 = 30 mi → 3-chunk windows.

    Windows are 12-18-12 (30 / (10/12 + 10/18 + 10/12) = 13.50 mpg) or
    18-12-18 (30 / (10/18 + 10/12 + 10/18) = 15.43 mpg), half each:
    band 2 × 13.50 = 27.0 to 2 × 15.43 = 30.86.
    """
    m = _model(tank=2.0)
    m.seed_history(_chunks(*([12.0, 18.0] * 50)))
    low, high = m.range_band_mi or (0.0, 0.0)
    assert low == pytest.approx(27.0, abs=0.01)
    assert high == pytest.approx(2 * 30 / (20 / 18 + 10 / 12), abs=0.01)


def test_long_windows_average_out_the_same_alternation() -> None:
    """The same 12/18 history over 300 mi windows: every window is 15 chunks of each."""
    m = _model()
    m.seed_history(_chunks(*([12.0, 18.0] * 150)))
    mpg = 300 / (150 / 12 + 150 / 18)  # 14.4
    low, high = m.range_band_mi or (0.0, 0.0)
    assert low == pytest.approx(min(47 * mpg, 705.0), abs=0.01)
    assert high == pytest.approx(705.0, abs=0.01)  # centre (prior 15) is above the spread


def test_band_always_contains_the_centre_range() -> None:
    """History all at 12 mpg; centre uses the 15 mpg prior: band stretches to include it."""
    m = _model()
    m.seed_history(_chunks(*[12.0] * 100))
    assert m.range_band_mi == pytest.approx((564.0, 705.0))


def test_empty_tank_band_is_zero() -> None:
    state = FuelState(
        ts=T0,
        gal_after_last_fill=5.0,
        engine_used_gal=6.0,
        heater_used_gal=0.0,
        last_fill_type=FillType.PARTIAL,
    )
    m = FuelModel(FuelModelConfig(), state)
    m.seed_history(_chunks(*[15.0] * 100))
    assert m.range_band_mi == (0.0, 0.0)


def test_history_keeps_the_most_recent_3000_miles() -> None:
    m = _model()
    m.seed_history(_chunks(*([30.0] * 100 + [15.0] * 300)))  # 4,000 mi
    assert m.history_mi == pytest.approx(3000.0, abs=10.0)
    assert m.range_band_mi == pytest.approx((705.0, 705.0))  # the 30 mpg stretch aged out


def test_seeding_only_fills_an_empty_history() -> None:
    m = _model()
    m.seed_history(_chunks(*[12.0] * 100))
    m.seed_history(_chunks(*[18.0] * 100))
    assert m.history_mi == pytest.approx(1000.0)


def _s(sec: float, gph: float | None, mph: float) -> ObdSample:
    return ObdSample(
        ts=T0 + timedelta(seconds=sec), ignition=True, speed_mph=mph, fuel_rate_gph=gph
    )


def test_driving_feeds_the_history_but_gap_estimates_do_not() -> None:
    m = _model()
    for i in range(601):  # 10 min at 60 mph, 4 gph: 10 mi measured
        m.update(_s(i, 4.0, 60.0))
    assert m.history_mi == pytest.approx(10.0, abs=1e-6)
    m.update(_s(600 + 600, 4.0, 60.0))  # a 10 min gap: estimated, not history
    assert m.state.gap_gal > 0
    assert m.history_mi == pytest.approx(10.0, abs=1e-6)


def test_history_survives_a_snapshot() -> None:
    m = _model()
    m.seed_history(_chunks(*([12.0] * 120 + [18.0] * 120)))
    restored = FuelModel.from_snapshot(FuelModelConfig(), m.snapshot())
    assert restored.history_mi == pytest.approx(m.history_mi)
    assert restored.range_band_mi == pytest.approx((564.0, 846.0))


def test_a_snapshot_from_before_the_band_restores_with_empty_history() -> None:
    data = _model().snapshot()
    del data["history"]
    restored = FuelModel.from_snapshot(FuelModelConfig(), data)
    assert restored.history_mi == 0.0
    assert restored.range_band_mi is None


# --- acceptance: the synthetic drive ------------------------------------------


def test_synthetic_drive_fills_history_with_measured_miles_and_no_band(drive: Drive) -> None:
    """115 mi of measured driving: all of it in the history, far short of 3 × 300 mi."""
    exp = drive.expected
    state = FuelState(
        ts=parse_ts(exp["times"]["start"]),
        gal_after_last_fill=exp["initial"]["tank_gal"],
        engine_used_gal=0.0,
        heater_used_gal=0.0,
        last_fill_type=FillType.FULL,
    )
    m = FuelModel(FuelModelConfig(prior_mpg=exp["initial"]["prior_mpg"]), state)
    for sample in drive.until(parse_ts(exp["times"]["end"])):
        if sample.ts >= m.state.ts:
            m.update(sample)
    assert m.history_mi == pytest.approx(exp["range_band"]["history_mi"], abs=0.05)
    assert m.range_band_mi is None
