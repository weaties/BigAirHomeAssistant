"""What the M5Stack Dial reads from bigair's MQTT topics (#144).

The Dial is a thin ESPHome client: bigair decides what's known and when it's dark.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import pytest

from bigair.day_plan import sun_up
from bigair.service import FuelService, ServiceConfig
from bigair.signals import GpsFix, ObdSample

if TYPE_CHECKING:
    from pathlib import Path

SEATTLE = (47.61, -122.33)  # 2026-12-13: sunrise ≈ 15:53 UTC, sunset ≈ 00:19 UTC (Dec 14)
T0 = datetime(2026, 11, 21, 18, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        (datetime(2026, 12, 13, 20, 0, tzinfo=UTC), True),  # local noon
        (datetime(2026, 12, 14, 0, 0, tzinfo=UTC), True),  # 16:00 PST, before sunset
        (datetime(2026, 12, 14, 1, 0, tzinfo=UTC), False),  # 17:00 PST, after sunset
        (datetime(2026, 12, 14, 6, 0, tzinfo=UTC), False),  # 22:00 PST
        (datetime(2026, 12, 13, 15, 30, tzinfo=UTC), False),  # 07:30 PST, before sunrise
        (datetime(2026, 12, 13, 16, 15, tzinfo=UTC), True),  # 08:15 PST, after sunrise
    ],
)
def test_sun_up_across_the_utc_date_line(now: datetime, expected: bool) -> None:
    assert sun_up(*SEATTLE, now) is expected


def test_sun_up_in_polar_night_and_midnight_sun() -> None:
    assert sun_up(80.0, 15.0, datetime(2026, 12, 21, 12, 0, tzinfo=UTC)) is False
    assert sun_up(80.0, 15.0, datetime(2026, 6, 21, 0, 0, tzinfo=UTC)) is True


def _drive(svc: FuelService, start: datetime, seconds: int) -> datetime:
    """60 mph at 4 gph (15 mpg), one sample a second; returns the last sample time."""
    for i in range(seconds + 1):
        svc.handle_sample(
            ObdSample(ts=start + timedelta(seconds=i), ignition=True, speed_mph=60.0,
                      fuel_rate_gph=4.0)
        )  # fmt: skip
    return start + timedelta(seconds=seconds)


def test_van_state_sun_up_is_unknown_without_a_fix(tmp_path: Path) -> None:
    svc = FuelService.start(ServiceConfig(state_path=tmp_path / "s.json"))
    _topic, raw = svc.van_state(T0)
    assert json.loads(raw)["sun_up"] is None


def test_van_state_sun_up_follows_the_last_fix(tmp_path: Path) -> None:
    svc = FuelService.start(ServiceConfig(state_path=tmp_path / "s.json"))
    noon = datetime(2026, 12, 13, 20, 0, tzinfo=UTC)
    svc.handle_fix(GpsFix(ts=noon, lat=SEATTLE[0], lon=SEATTLE[1], speed_mph=0.0))
    assert json.loads(svc.van_state(noon)[1])["sun_up"] is True
    # The fix ages but stays the best position; night follows the clock.
    night = noon + timedelta(hours=10)
    payload = json.loads(svc.van_state(night)[1])
    assert payload["sun_up"] is False
    assert "gps_lat" not in payload  # position never goes on MQTT


def test_fuel_state_mpg_rolling_is_null_until_measured(tmp_path: Path) -> None:
    svc = FuelService.start(ServiceConfig(state_path=tmp_path / "s.json"))
    svc.handle_manual_full(T0)
    last = _drive(svc, T0, 600)  # 10 mi: mpg_rolling is still the 15 mpg prior
    assert json.loads(svc.state_payload(last))["mpg_rolling"] is None
    last = _drive(svc, last + timedelta(seconds=1), 3600)  # +60 mi, measured
    assert json.loads(svc.state_payload(last))["mpg_rolling"] == pytest.approx(15.0, abs=0.1)
