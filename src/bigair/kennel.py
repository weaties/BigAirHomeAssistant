"""Kennel temperature alarm (#146): Python decides, the Dial and HA show it.

Armed only while "Dog aboard" is on (a Dial long press or HA's switch). The armed
flag survives restarts in a small state file. Limits are Dan's: hot at 80 °F
(clears at 78), cold at 40 °F (clears at 42). A sensor that has gone silent while
armed alarms as ``no_sensor``, so a dead battery never reads as a safe kennel.
The ClimateTracker already reports a reading as unknown after 30 min of silence;
a fresh start or a fresh arm waits the same 30 min before calling the sensor lost,
because the burst scan may take minutes to catch the first reading.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING

from loguru import logger

from bigair.ha_discovery import KENNEL_ARMED_TOPIC, KENNEL_STATE_TOPIC
from bigair.state_file import StateFileError, read_state, write_state

if TYPE_CHECKING:
    from datetime import datetime
    from pathlib import Path

HOT, COLD, NO_SENSOR = "hot", "cold", "no_sensor"


def f_to_c(f: float) -> float:
    return (f - 32.0) * 5.0 / 9.0


@dataclass(frozen=True)
class KennelConfig:
    hot_c: float = f_to_c(80.0)
    hot_clear_c: float = f_to_c(78.0)
    cold_c: float = f_to_c(40.0)
    cold_clear_c: float = f_to_c(42.0)
    no_sensor_after_s: float = 1800.0


class KennelAlarm:
    def __init__(
        self, path: Path, armed: bool, mono_now: float, config: KennelConfig | None = None
    ) -> None:
        self.path = path
        self.config = config or KennelConfig()
        self.armed = armed
        self.alarm: str | None = None
        self.since: datetime | None = None
        self.temperature_c: float | None = None
        self._ref_mono = mono_now  # start or arm time: the sensor's grace period

    @classmethod
    def start(
        cls, path: Path, mono_now: float, now: datetime, config: KennelConfig | None = None
    ) -> KennelAlarm:
        armed = False
        try:
            data = read_state(path)
            armed = bool(data and data.get("armed"))
        except StateFileError as e:
            logger.warning("kennel state unreadable, Dog aboard off: {}", e)
        return cls(path, armed, mono_now, config)

    def handle_command(self, topic: str, payload: bytes, mono_now: float, now: datetime) -> bool:
        """Dog aboard on/off. True if the topic is ours (even when the payload is refused)."""
        if topic != KENNEL_ARMED_TOPIC:
            return False
        value = payload.strip().lower()
        if value not in (b"on", b"off"):
            logger.warning("kennel: ignoring Dog aboard {!r}", payload[:20])
            return True
        armed = value == b"on"
        if armed != self.armed:
            self.armed = armed
            self._ref_mono = mono_now
            if not armed:
                self._set(None, now)
            try:
                write_state(self.path, {"armed": armed})
            except OSError as e:
                logger.error("kennel state write failed: {}", e)
            logger.info("Dog aboard {}", "on" if armed else "off")
        return True

    def update(self, temperature_c: float | None, mono_now: float, now: datetime) -> None:
        """Every publish (5 s): the kennel's fresh temperature, or None if unknown."""
        if temperature_c is not None:
            self.temperature_c = temperature_c
        if not self.armed:
            self._set(None, now)
            return
        if temperature_c is None:
            if mono_now - self._ref_mono >= self.config.no_sensor_after_s:
                self._set(NO_SENSOR, now)
            return
        c, t = self.config, temperature_c
        if self.alarm == HOT and t > c.hot_clear_c and t > c.cold_c:
            return
        if self.alarm == COLD and t < c.cold_clear_c and t < c.hot_c:
            return
        self._set(HOT if t >= c.hot_c else COLD if t <= c.cold_c else None, now)

    def _set(self, alarm: str | None, now: datetime) -> None:
        if alarm != self.alarm:
            if alarm is not None:
                logger.warning("kennel alarm: {}", alarm)
            elif self.alarm is not None:
                logger.info("kennel alarm cleared")
            self.alarm = alarm
            self.since = now if alarm is not None else None

    def state(self) -> tuple[str, str]:
        payload = {
            "armed": self.armed,
            "alarm": self.alarm,
            "temperature_c": None if self.temperature_c is None else round(self.temperature_c, 2),
            "since": None if self.since is None else self.since.strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        return KENNEL_STATE_TOPIC, json.dumps(payload, sort_keys=True)
