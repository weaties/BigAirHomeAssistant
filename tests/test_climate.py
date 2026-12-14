"""Cabin climate tracker (#126): dedupe repeated adverts, Influx points, HA state."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

from bigair.climate import STALE_AFTER_S, ClimateTracker, bthome_sensors
from bigair.signals import ClimateSample

T0 = datetime(2026, 12, 2, 18, 0, tzinfo=UTC)


def _s(mono: float, packet: int | None = 1, temp: float = 11.1) -> ClimateSample:
    return ClimateSample(
        ts=T0 + timedelta(seconds=mono),
        mono_s=mono,
        location="cabin",
        temperature_c=temp,
        humidity_pct=63.0,
        battery_pct=100,
        packet_id=packet,
    )


def test_one_point_per_reading_not_per_advert() -> None:
    """The sensor repeats each reading for about a second; bleak reports every copy."""
    t = ClimateTracker(["cabin"])
    first = t.update(_s(0.0))
    assert len(first) == 1
    p = first[0]
    assert p.measurement == "climate"
    assert p.tags == {"location": "cabin"}
    assert p.fields == {"temperature_c": 11.1, "humidity_pct": 63.0, "battery_pct": 100}
    assert p.ts == T0
    assert t.update(_s(0.4)) == []  # same packet id: a repeat
    assert len(t.update(_s(60.0, packet=2))) == 1


def test_same_packet_id_much_later_is_a_new_reading() -> None:
    """The id is one byte and the sensor may reboot; a repeat is never minutes apart."""
    t = ClimateTracker(["cabin"])
    t.update(_s(0.0, packet=7))
    assert len(t.update(_s(300.0, packet=7))) == 1


def test_missing_values_are_left_out_of_the_point() -> None:
    t = ClimateTracker(["cabin"])
    s = ClimateSample(ts=T0, mono_s=0.0, location="cabin", temperature_c=11.0)
    assert t.update(s)[0].fields == {"temperature_c": 11.0}


def test_state_payload_goes_unknown_when_the_sensor_is_quiet() -> None:
    t = ClimateTracker(["cabin", "garage"])
    t.update(_s(0.0))
    state = json.loads(t.state_payload(STALE_AFTER_S))
    assert state == {
        "cabin_temperature_c": 11.1,
        "cabin_humidity_pct": 63.0,
        "cabin_battery_pct": 100,
        "garage_temperature_c": None,  # configured, never heard
        "garage_humidity_pct": None,
        "garage_battery_pct": None,
    }
    stale = json.loads(t.state_payload(STALE_AFTER_S + 1))
    assert stale["cabin_temperature_c"] is None


def test_sensors_come_from_bthome_env_pairs() -> None:
    env = {
        "BTHOME_CABIN_MAC": "c0:2c:ed:00:00:01",  # synthetic
        "BTHOME_GARAGE_MAC": "not-a-mac",
        "VICTRON_BMV_MAC": "F1:DB:C7:00:00:01",
    }
    sensors, problems = bthome_sensors(env)
    assert sensors == {"C0:2C:ED:00:00:01": "cabin"}
    assert problems == ["BTHOME_GARAGE_MAC isn't a MAC address"]


def test_fresh_value_for_the_kennel_alarm() -> None:
    t = ClimateTracker(["kennel"])
    assert t.fresh_value("kennel", "temperature_c", 0.0) is None
    t.update(ClimateSample(ts=T0, mono_s=10.0, location="kennel", temperature_c=8.5))
    assert t.fresh_value("kennel", "temperature_c", 10.0 + STALE_AFTER_S) == 8.5
    assert t.fresh_value("kennel", "temperature_c", 10.0 + STALE_AFTER_S + 1) is None
    assert t.fresh_value("bed", "temperature_c", 10.0) is None
