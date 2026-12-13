"""Seeding the range band's history from Influx replies (#142). No Influx needed."""

from __future__ import annotations

import pytest

from bigair.range_seed import SeedMinute, minutes_from_influx, seed_steps


def _reply(rows: list[list[object]]) -> dict[str, object]:
    return {"results": [{"series": [{"values": rows}]}]}


def test_minutes_join_speed_and_fuel_on_the_minute() -> None:
    speed = _reply([[60, 60.0, 55], [120, 30.0, 50], [180, 0.0, 52]])
    fuel = _reply([[60, 1.0], [180, 1.2]])  # no fuel row at 120
    assert minutes_from_influx(speed, fuel) == [
        SeedMinute(60, 60.0, 55, 1.0),
        SeedMinute(180, 0.0, 52, 1.2),
    ]


def test_empty_replies_give_no_minutes() -> None:
    assert minutes_from_influx({"results": [{}]}, {"results": [{}]}) == []


def test_steps_are_miles_and_counter_deltas_of_consecutive_covered_minutes() -> None:
    mins = [SeedMinute(60 * i, 60.0, 55, 0.0667 * i) for i in range(4)]  # 1 mi/min at 15 mpg
    steps = seed_steps(mins)
    assert len(steps) == 3
    for miles, gal in steps:
        assert miles == pytest.approx(1.0)
        assert gal == pytest.approx(0.0667)


def test_thin_minutes_and_breaks_are_skipped() -> None:
    mins = [
        SeedMinute(0, 60.0, 55, 0.0),
        SeedMinute(60, 60.0, 10, 0.07),  # dropout: a gap estimate could hide here
        SeedMinute(120, 60.0, 55, 0.14),
        SeedMinute(300, 60.0, 55, 0.5),  # not the next minute
        SeedMinute(360, 60.0, 55, 0.57),
    ]
    assert seed_steps(mins) == [(1.0, pytest.approx(0.07))]


def test_counter_resets_and_jumps_are_not_driving() -> None:
    mins = [
        SeedMinute(0, 60.0, 55, 30.0),
        SeedMinute(60, 60.0, 55, 0.05),  # a fill reset the counter
        SeedMinute(120, 60.0, 55, 168.0),  # a hand repair (#107)
        SeedMinute(180, 60.0, 55, 168.07),
    ]
    assert seed_steps(mins) == [(1.0, pytest.approx(0.07))]
