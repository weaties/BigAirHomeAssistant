"""Manual trip reset from the Dial or HA (#146)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

from bigair.ha_discovery import TRIP_RESET_TOPIC, discovery_messages
from bigair.service import FuelService, ServiceConfig
from bigair.signals import ObdSample
from bigair.trip import TripMpg

if TYPE_CHECKING:
    from pathlib import Path

T0 = datetime(2026, 12, 14, 3, 0, tzinfo=UTC)


def _sample(i: int) -> ObdSample:
    return ObdSample(ts=T0 + timedelta(seconds=i), ignition=True, speed_mph=60.0, fuel_rate_gph=4.0)


def test_reset_zeroes_the_trip_and_starts_it_now() -> None:
    trip = TripMpg()
    for i in range(361):
        trip.update(_sample(i))
    assert trip.trip_miles > 5.9
    now = T0 + timedelta(seconds=400)
    trip.reset(now)
    assert trip.trip_miles == 0.0
    assert trip.trip_gal == 0.0
    assert trip.buckets == ()
    assert trip.trip_start == now
    # The next sample continues the new trip rather than restarting it.
    trip.update(_sample(401))
    assert trip.trip_start == now
    trip.update(_sample(402))
    assert trip.trip_miles > 0.0


def test_reset_command_via_the_service(tmp_path: Path) -> None:
    svc = FuelService.start(ServiceConfig(state_path=tmp_path / "s.json"))
    for i in range(361):
        svc.handle_sample(_sample(i))
    now = T0 + timedelta(seconds=400)
    assert svc.handle_command(TRIP_RESET_TOPIC, b"reset", now)
    payload = json.loads(svc.van_state(now)[1])
    assert payload["trip_mi"] == 0.0
    assert payload["trip_start"] == "2026-12-14T03:06:40Z"


def test_reset_trip_button_is_discovered() -> None:
    by_topic = {t: json.loads(p) for t, p in discovery_messages()}
    button = by_topic["homeassistant/button/bigair/reset_trip/config"]
    assert button["name"] == "Reset trip"
    assert button["command_topic"] == TRIP_RESET_TOPIC
    assert button["payload_press"] == "reset"


def test_a_reset_trip_still_restarts_after_a_long_park() -> None:
    trip = TripMpg()
    trip.reset(T0)
    morning = T0 + timedelta(hours=10)
    trip.update(ObdSample(ts=morning, ignition=True, speed_mph=0.0, fuel_rate_gph=0.3))
    assert trip.trip_start == morning
