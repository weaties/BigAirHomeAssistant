"""Kennel temperature alarm (#146): armed by Dog aboard, hot/cold with hysteresis,
and a silent sensor alarms rather than reading as safe."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import pytest

from bigair.ha_discovery import KENNEL_ARMED_TOPIC, KENNEL_STATE_TOPIC, discovery_messages
from bigair.kennel import KennelAlarm, f_to_c

if TYPE_CHECKING:
    from pathlib import Path

T0 = datetime(2026, 12, 14, 3, 0, tzinfo=UTC)


def _armed(tmp_path: Path, mono: float = 0.0) -> KennelAlarm:
    k = KennelAlarm.start(tmp_path / "kennel.json", mono, T0)
    k.handle_command(KENNEL_ARMED_TOPIC, b"on", mono, T0)
    return k


def _state(k: KennelAlarm) -> dict[str, object]:
    topic, raw = k.state()
    assert topic == KENNEL_STATE_TOPIC
    return dict(json.loads(raw))


def test_disarmed_never_alarms(tmp_path: Path) -> None:
    k = KennelAlarm.start(tmp_path / "kennel.json", 0.0, T0)
    k.update(f_to_c(95), 10.0, T0)
    assert _state(k)["alarm"] is None
    assert _state(k)["armed"] is False
    k.update(None, 99999.0, T0)  # no sensor, but no dog either
    assert _state(k)["alarm"] is None


@pytest.mark.parametrize(
    ("temps_f", "expected"),
    [
        ([79.9], None),
        ([80.0], "hot"),
        ([81, 79], "hot"),  # inside the 2 °F hysteresis: still hot
        ([81, 78], None),  # cleared at 78
        ([40.1], None),
        ([40.0], "cold"),
        ([39, 41], "cold"),
        ([39, 42], None),
        ([81, 30], "cold"),  # hot straight to cold
    ],
)
def test_thresholds_and_hysteresis(
    tmp_path: Path, temps_f: list[float], expected: str | None
) -> None:
    k = _armed(tmp_path)
    for i, t in enumerate(temps_f):
        k.update(f_to_c(t), 10.0 + i, T0)
    assert _state(k)["alarm"] == expected


def test_silent_sensor_alarms_after_grace(tmp_path: Path) -> None:
    k = _armed(tmp_path, mono=100.0)
    k.update(None, 100.0 + 1799, T0)  # just armed / just started: the scan hasn't caught it yet
    assert _state(k)["alarm"] is None
    k.update(None, 100.0 + 1800, T0)
    assert _state(k)["alarm"] == "no_sensor"
    k.update(f_to_c(60), 2000.0, T0)  # it's back and fine
    assert _state(k)["alarm"] is None


def test_hot_then_sensor_lost_is_no_sensor(tmp_path: Path) -> None:
    k = _armed(tmp_path)
    k.update(f_to_c(85), 10.0, T0)
    k.update(None, 5000.0, T0)
    assert _state(k)["alarm"] == "no_sensor"


def test_since_marks_the_alarm_start(tmp_path: Path) -> None:
    k = _armed(tmp_path)
    k.update(f_to_c(85), 10.0, T0)
    k.update(f_to_c(86), 20.0, T0 + timedelta(minutes=5))
    s = _state(k)
    assert s["since"] == "2026-12-14T03:00:00Z"
    assert s["temperature_c"] == pytest.approx(f_to_c(86), abs=0.01)


def test_disarming_clears_the_alarm(tmp_path: Path) -> None:
    k = _armed(tmp_path)
    k.update(f_to_c(85), 10.0, T0)
    assert k.handle_command(KENNEL_ARMED_TOPIC, b"off", 20.0, T0)
    assert _state(k)["alarm"] is None


def test_armed_survives_a_restart(tmp_path: Path) -> None:
    path = tmp_path / "kennel.json"
    _armed(tmp_path)
    k = KennelAlarm.start(path, 0.0, T0)
    assert _state(k)["armed"] is True
    k.handle_command(KENNEL_ARMED_TOPIC, b"off", 1.0, T0)
    assert _state(KennelAlarm.start(path, 0.0, T0))["armed"] is False


def test_unreadable_state_file_starts_disarmed(tmp_path: Path) -> None:
    path = tmp_path / "kennel.json"
    path.write_text("{not json")
    assert _state(KennelAlarm.start(path, 0.0, T0))["armed"] is False


def test_other_topics_and_bad_payloads_are_ignored(tmp_path: Path) -> None:
    k = KennelAlarm.start(tmp_path / "kennel.json", 0.0, T0)
    assert not k.handle_command("bigair/fill_up/manual", b"on", 0.0, T0)
    assert k.handle_command(KENNEL_ARMED_TOPIC, b"maybe", 0.0, T0)  # ours, but refused
    assert _state(k)["armed"] is False


def test_discovery_has_dog_aboard_switch_and_alarm() -> None:
    by_topic = {t: json.loads(p) for t, p in discovery_messages()}
    switch = by_topic["homeassistant/switch/bigair/dog_aboard/config"]
    assert switch["name"] == "Dog aboard"
    assert switch["command_topic"] == KENNEL_ARMED_TOPIC
    assert (switch["payload_on"], switch["payload_off"]) == ("on", "off")
    assert switch["state_topic"] == KENNEL_STATE_TOPIC
    alarm = by_topic["homeassistant/binary_sensor/bigair/kennel_alarm/config"]
    assert alarm["name"] == "Kennel alarm"
    assert alarm["json_attributes_topic"] == KENNEL_STATE_TOPIC


def test_kennel_templates_read_the_payload_keys(tmp_path: Path) -> None:
    payload = _state(_armed(tmp_path))
    by_topic = {t: json.loads(p) for t, p in discovery_messages()}
    switch = by_topic["homeassistant/switch/bigair/dog_aboard/config"]
    alarm = by_topic["homeassistant/binary_sensor/bigair/kennel_alarm/config"]
    assert "value_json.armed" in switch["value_template"]
    assert "value_json.alarm" in alarm["value_template"]
    assert {"armed", "alarm", "temperature_c", "since"} == set(payload)
