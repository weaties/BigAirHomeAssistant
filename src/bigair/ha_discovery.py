"""Home Assistant MQTT discovery for bigair's derived sensors (#13).

Pure: builds (topic, payload) pairs; the MQTT edge publishes them retained.
Availability is bigair's LWT topic (unavailable when bigair dies). Tank and
range additionally go unavailable while the fuel state is stale — a wrong
fuel number is worse than no number (CLAUDE.md).

A null value in the state payload renders as "None", which HA's MQTT sensor
treats as unknown.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping
    from datetime import datetime

DISCOVERY_PREFIX = "homeassistant"
NODE_ID = "bigair"
AVAILABILITY_TOPIC = "bigair/status"  # LWT: bigair sets the will to OFFLINE, retained
FUEL_STATE_TOPIC = "bigair/fuel/state"  # retained JSON; display copy only (Decision #22)
MANUAL_FILL_TOPIC = "bigair/fill_up/manual"  # HA button → bigair ("full")
FILL_RESPONSE_TOPIC = "bigair/fill_up/response"  # HA form / notification reply → bigair
FILL_RESULT_TOPIC = "bigair/fill_up/result"  # bigair → HA: what was logged, or why not
VAN_STATE_TOPIC = "bigair/van/state"  # retained JSON: trip, battery, freshness (#64)
ELECTRICAL_STATE_TOPIC = "bigair/electrical/state"  # retained JSON: Victron devices (#109)
CLIMATE_STATE_TOPIC = "bigair/climate/state"  # retained JSON: BTHome sensors (#126)
KENNEL_STATE_TOPIC = "bigair/kennel/state"  # retained JSON: Dog aboard + alarm (#146)
KENNEL_ARMED_TOPIC = "bigair/kennel/armed"  # HA switch / Dial → bigair ("on" | "off")
TRIP_RESET_TOPIC = "bigair/trip/reset"  # HA button / Dial → bigair ("reset")
ONLINE = "online"
OFFLINE = "offline"

DEVICE = {
    "identifiers": ["bigair"],
    "name": "BigAir van",
    "manufacturer": "BigAir",
    "model": "Sprinter telemetry",
}

_ONLINE = {
    "topic": AVAILABILITY_TOPIC,
    "payload_available": ONLINE,
    "payload_not_available": OFFLINE,
}
_NOT_STALE = {
    "topic": FUEL_STATE_TOPIC,
    "value_template": "{{ 'offline' if value_json.stale else 'online' }}",
    "payload_available": ONLINE,
    "payload_not_available": OFFLINE,
}


@dataclass(frozen=True)
class _Sensor:
    object_id: str
    name: str
    unit: str
    precision: int
    device_class: str | None = None
    icon: str | None = None
    stale_gated: bool = False
    state_topic: str = FUEL_STATE_TOPIC
    state_class: str = "measurement"
    numeric: bool = True  # False: a text state (no unit, no state class)


SENSORS = (
    _Sensor("tank_gal", "Fuel tank", "gal", 1, "volume_storage", stale_gated=True),
    _Sensor("range_mi", "Range", "mi", 0, "distance", stale_gated=True),
    # Range band (#142): tank × p10 / p90 of past driving mpg; unknown until enough history.
    _Sensor("range_low_mi", "Range (pessimistic)", "mi", 0, "distance", stale_gated=True),
    _Sensor("range_high_mi", "Range (optimistic)", "mi", 0, "distance", stale_gated=True),
    _Sensor("mpg_rolling", "Fuel economy (150 mi)", "mpg", 1, icon="mdi:gas-station"),
    _Sensor("mpg_instant_30s", "Fuel economy (30 s)", "mpg", 1, icon="mdi:speedometer"),
    _Sensor("mpg_since_full", "Fuel economy (last fill)", "mpg", 1, icon="mdi:fuel"),
)

# The phone dash's Trip and Van rows (#64): the same values as the LilyGo's screens,
# taken from the gauge feed. Timestamps let HA show "2 minutes ago", which is the
# freshness check. Position stays out of HA on purpose.
VAN_SENSORS = (
    _Sensor("trip_mi", "Trip distance", "mi", 1, "distance", state_topic=VAN_STATE_TOPIC),
    # HA rejects "measurement" for volume; the trip counter only grows, then resets.
    _Sensor(
        "trip_gal",
        "Trip fuel",
        "gal",
        2,
        "volume",
        state_topic=VAN_STATE_TOPIC,
        state_class="total_increasing",
    ),
    _Sensor(
        "trip_mpg",
        "Trip economy",
        "mpg",
        1,
        icon="mdi:map-marker-path",
        state_topic=VAN_STATE_TOPIC,
    ),
    _Sensor("van_battery_v", "Battery", "V", 2, "voltage", state_topic=VAN_STATE_TOPIC),
    _Sensor("trip_start", "Trip started", "", 0, "timestamp", state_topic=VAN_STATE_TOPIC),
    _Sensor("obd_ts", "Engine last seen", "", 0, "timestamp", state_topic=VAN_STATE_TOPIC),
    _Sensor(
        "gps_ts",
        "GPS last fix",
        "",
        0,
        "timestamp",
        icon="mdi:crosshairs-gps",
        state_topic=VAN_STATE_TOPIC,
    ),
)
# sun_up: is it day at the van's last fix (#144)? It dims the M5 Dial at night;
# HA gets no entity for it, and the position itself never goes on MQTT.
VAN_KEYS = (*(s.object_id for s in VAN_SENSORS), "ignition", "sun_up")

# House electrical from the Victron devices over BLE (#109). Keys match
# ElectricalTracker.KEYS; a device that's gone quiet publishes null (unknown).
_E = ELECTRICAL_STATE_TOPIC
ELECTRICAL_SENSORS = (
    _Sensor("house_soc_pct", "House battery", "%", 1, "battery", state_topic=_E),
    _Sensor("house_voltage_v", "House voltage", "V", 2, "voltage", state_topic=_E),
    _Sensor("house_current_a", "House current", "A", 2, "current", state_topic=_E),
    _Sensor("house_power_w", "House power", "W", 0, "power", state_topic=_E),
    _Sensor(
        "house_consumed_ah", "House consumed", "Ah", 1, icon="mdi:battery-minus", state_topic=_E
    ),
    _Sensor("house_time_to_go_min", "House time to go", "min", 0, "duration", state_topic=_E),
    _Sensor("solar_power_w", "Solar power", "W", 0, "power", state_topic=_E),
    _Sensor(
        "solar_yield_today_wh",
        "Solar today",
        "Wh",
        0,
        "energy",
        state_topic=_E,
        state_class="total_increasing",  # resets at midnight, which HA allows
    ),
    _Sensor("solar_current_a", "Solar charge current", "A", 1, "current", state_topic=_E),
    _Sensor(
        "solar_state", "Solar charger", "", 0, icon="mdi:solar-power", state_topic=_E, numeric=False
    ),
    _Sensor(
        "dcdc_state",
        "Alternator charger",
        "",
        0,
        icon="mdi:car-battery",
        state_topic=_E,
        numeric=False,
    ),
    _Sensor("dcdc_input_voltage_v", "Starter battery", "V", 2, "voltage", state_topic=_E),
    _Sensor(
        "dcdc_output_voltage_v", "Alternator charger output", "V", 2, "voltage", state_topic=_E
    ),
    # Energy (#113): bigair's integration of the flows above. Loads and alternator are
    # estimates while the Orion charges (see energy.py).
    _Sensor("loads_w", "House loads", "W", 0, "power", state_topic=_E),
    _Sensor("alternator_w", "Alternator power", "W", 0, "power", state_topic=_E),
    *(
        _Sensor(key, name, "Wh", 0, "energy", state_topic=_E, state_class="total_increasing")
        for key, name in (
            ("solar_today_wh", "Solar to battery today"),
            ("alternator_today_wh", "Alternator today"),
            ("loads_today_wh", "Loads today"),
            ("battery_in_today_wh", "Battery charged today"),
            ("battery_out_today_wh", "Battery used today"),
        )
    ),
    # Engine charge time to 100 % (#152): null with a reason in the status sensor.
    _Sensor("engine_charge_min", "Engine charge to full", "min", 0, "duration", state_topic=_E),
    _Sensor(
        "engine_charge_status",
        "Engine charge status",
        "",
        0,
        icon="mdi:battery-clock",
        state_topic=_E,
        numeric=False,
    ),
    _Sensor("orion_output_a", "Alternator charger current", "A", 1, "current", state_topic=_E),
    _Sensor("expected_loads_w", "Expected house loads", "W", 0, "power", state_topic=_E),
)

# Temperature and humidity from BTHome sensors (#126). A location here gets HA sensors;
# its MAC goes in deploy/.env as BTHOME_<LOCATION>_MAC. Keys match ClimateTracker's
# payload. HA shows °C or °F by its unit system. Renaming a location renames the
# entities, which breaks the Van dashboard (tests/test_ha_dashboard.py catches it).
# #133: the first sensor moved from the cabin to the kennel; the second sits at bed
# level above the battery monitor.
CLIMATE_LOCATIONS = ("kennel", "bed")
CLIMATE_SENSORS = tuple(
    _Sensor(f"{loc}_{key}", f"{loc.capitalize()} {name}", unit, precision, device_class,
            state_topic=CLIMATE_STATE_TOPIC)
    for loc in CLIMATE_LOCATIONS
    for key, name, unit, precision, device_class in (
        ("temperature_c", "temperature", "°C", 1, "temperature"),
        ("humidity_pct", "humidity", "%", 0, "humidity"),
        ("battery_pct", "sensor battery", "%", 0, "battery"),
    )
)  # fmt: skip

_ROUNDING = {
    "tank_gal": 2,
    "range_mi": 0,
    "range_low_mi": 0,
    "range_high_mi": 0,
    "mpg_rolling": 2,
    "mpg_instant_30s": 2,
    "mpg_since_full": 2,
}


def _sensor_config(s: _Sensor) -> dict[str, object]:
    config: dict[str, object] = {
        "name": s.name,
        "object_id": s.object_id,
        "unique_id": f"bigair_{s.object_id}",
        "state_topic": s.state_topic,
        "value_template": f"{{{{ value_json.{s.object_id} }}}}",
        "device": DEVICE,
        "availability": [_ONLINE, _NOT_STALE] if s.stale_gated else [_ONLINE],
        "availability_mode": "all",
    }
    if s.device_class != "timestamp" and s.numeric:
        config["unit_of_measurement"] = s.unit
        config["state_class"] = s.state_class
        config["suggested_display_precision"] = s.precision
    if s.device_class:
        config["device_class"] = s.device_class
    if s.icon:
        config["icon"] = s.icon
    return config


def _stale_config() -> dict[str, object]:
    return {
        "name": "Fuel data stale",
        "object_id": "fuel_stale",
        "unique_id": "bigair_fuel_stale",
        "state_topic": FUEL_STATE_TOPIC,
        "value_template": "{{ 'ON' if value_json.stale else 'OFF' }}",
        "device_class": "problem",
        "device": DEVICE,
        "availability": [_ONLINE],
        "availability_mode": "all",
    }


def _calibrating_config() -> dict[str, object]:
    return {
        "name": "Fuel rate calibrating",
        "object_id": "fuel_calibrating",
        "unique_id": "bigair_fuel_calibrating",
        "state_topic": FUEL_STATE_TOPIC,
        "value_template": "{{ 'ON' if value_json.calibrating else 'OFF' }}",
        "icon": "mdi:scale-balance",
        "device": DEVICE,
        "availability": [_ONLINE],
        "availability_mode": "all",
    }


def _fill_pending_config() -> dict[str, object]:
    return {
        "name": "Fill-up pending",
        "object_id": "fill_pending",
        "unique_id": "bigair_fill_pending",
        "state_topic": FUEL_STATE_TOPIC,
        "value_template": "{{ 'ON' if value_json.fill_pending else 'OFF' }}",
        "icon": "mdi:gas-station-outline",
        "device": DEVICE,
        "availability": [_ONLINE],
        "availability_mode": "all",
    }


def _last_fill_config() -> dict[str, object]:
    return {
        "name": "Last fill-up",
        "object_id": "last_fill_up",
        "unique_id": "bigair_last_fill_up",
        "state_topic": FILL_RESULT_TOPIC,
        "value_template": "{{ value_json.message[:250] }}",
        "json_attributes_topic": FILL_RESULT_TOPIC,
        "icon": "mdi:receipt-text",
        "device": DEVICE,
        "availability": [_ONLINE],
        "availability_mode": "all",
    }


def _ignition_config() -> dict[str, object]:
    return {
        "name": "Ignition",
        "object_id": "ignition",
        "unique_id": "bigair_ignition",
        "state_topic": VAN_STATE_TOPIC,
        # null (no OBD sample yet) → "None" → unknown, not "off".
        "value_template": (
            "{% if value_json.ignition is none %}None"
            "{% elif value_json.ignition %}ON{% else %}OFF{% endif %}"
        ),
        "device_class": "power",
        "icon": "mdi:engine",
        "device": DEVICE,
        "availability": [_ONLINE],
        "availability_mode": "all",
    }


def _filled_to_full_config() -> dict[str, object]:
    return {
        "name": "Filled to full",
        "object_id": "filled_to_full",
        "unique_id": "bigair_filled_to_full",
        "command_topic": MANUAL_FILL_TOPIC,
        "payload_press": "full",
        "icon": "mdi:gas-station",
        "device": DEVICE,
        "availability": [_ONLINE],
        "availability_mode": "all",
    }


def _dog_aboard_config() -> dict[str, object]:
    """Arms the kennel alarm (#146). bigair keeps the flag across restarts."""
    return {
        "name": "Dog aboard",
        "object_id": "dog_aboard",
        "unique_id": "bigair_dog_aboard",
        "command_topic": KENNEL_ARMED_TOPIC,
        "payload_on": "on",
        "payload_off": "off",
        "state_topic": KENNEL_STATE_TOPIC,
        "value_template": "{{ 'on' if value_json.armed else 'off' }}",
        "state_on": "on",
        "state_off": "off",
        "icon": "mdi:dog-side",
        "device": DEVICE,
        "availability": [_ONLINE],
        "availability_mode": "all",
    }


def _kennel_alarm_config() -> dict[str, object]:
    """On while armed and the kennel is hot, cold or its sensor is silent (#146)."""
    return {
        "name": "Kennel alarm",
        "object_id": "kennel_alarm",
        "unique_id": "bigair_kennel_alarm",
        "state_topic": KENNEL_STATE_TOPIC,
        "value_template": "{{ 'ON' if value_json.alarm else 'OFF' }}",
        "json_attributes_topic": KENNEL_STATE_TOPIC,
        "device_class": "problem",
        "icon": "mdi:thermometer-alert",
        "device": DEVICE,
        "availability": [_ONLINE],
        "availability_mode": "all",
    }


def _reset_trip_config() -> dict[str, object]:
    return {
        "name": "Reset trip",
        "object_id": "reset_trip",
        "unique_id": "bigair_reset_trip",
        "command_topic": TRIP_RESET_TOPIC,
        "payload_press": "reset",
        "icon": "mdi:map-marker-path",
        "device": DEVICE,
        "availability": [_ONLINE],
        "availability_mode": "all",
    }


# Configs bigair once published and no longer does. The MQTT edge publishes an empty
# retained payload to each, which makes HA remove the entity (#133: cabin → kennel).
RETIRED_DISCOVERY_TOPICS = tuple(
    f"{DISCOVERY_PREFIX}/sensor/{NODE_ID}/cabin_{key}/config"
    for key in ("temperature_c", "humidity_pct", "battery_pct")
)


def discovery_messages() -> list[tuple[str, str]]:
    """Retained discovery configs: (topic, JSON payload)."""
    out = [
        (
            f"{DISCOVERY_PREFIX}/sensor/{NODE_ID}/{s.object_id}/config",
            json.dumps(_sensor_config(s), sort_keys=True),
        )
        for s in (*SENSORS, *VAN_SENSORS, *ELECTRICAL_SENSORS, *CLIMATE_SENSORS)
    ]
    out.append(
        (
            f"{DISCOVERY_PREFIX}/binary_sensor/{NODE_ID}/ignition/config",
            json.dumps(_ignition_config(), sort_keys=True),
        )
    )
    out.append(
        (
            f"{DISCOVERY_PREFIX}/binary_sensor/{NODE_ID}/fuel_stale/config",
            json.dumps(_stale_config(), sort_keys=True),
        )
    )
    out.append(
        (
            f"{DISCOVERY_PREFIX}/binary_sensor/{NODE_ID}/fuel_calibrating/config",
            json.dumps(_calibrating_config(), sort_keys=True),
        )
    )
    out.append(
        (
            f"{DISCOVERY_PREFIX}/binary_sensor/{NODE_ID}/fill_pending/config",
            json.dumps(_fill_pending_config(), sort_keys=True),
        )
    )
    out.append(
        (
            f"{DISCOVERY_PREFIX}/sensor/{NODE_ID}/last_fill_up/config",
            json.dumps(_last_fill_config(), sort_keys=True),
        )
    )
    out.append(
        (
            f"{DISCOVERY_PREFIX}/button/{NODE_ID}/filled_to_full/config",
            json.dumps(_filled_to_full_config(), sort_keys=True),
        )
    )
    for component, object_id, config in (
        ("switch", "dog_aboard", _dog_aboard_config()),
        ("binary_sensor", "kennel_alarm", _kennel_alarm_config()),
        ("button", "reset_trip", _reset_trip_config()),
    ):
        out.append(
            (
                f"{DISCOVERY_PREFIX}/{component}/{NODE_ID}/{object_id}/config",
                json.dumps(config, sort_keys=True),
            )
        )
    return out


def fuel_state_payload(
    ts: datetime,
    tank_gal: float | None,
    range_mi: float | None,
    mpg_rolling: float | None,
    mpg_instant_30s: float | None,
    mpg_since_full: float | None,
    stale: bool,
    *,
    calibrating: bool = False,
    fill_pending: bool = False,
    range_band_mi: tuple[float, float] | None = None,
) -> str:
    """The retained JSON on FUEL_STATE_TOPIC (keys match the sensor object_ids)."""
    low, high = range_band_mi if range_band_mi is not None else (None, None)
    values = {
        "tank_gal": tank_gal,
        "range_mi": range_mi,
        "range_low_mi": low,
        "range_high_mi": high,
        "mpg_rolling": mpg_rolling,
        "mpg_instant_30s": mpg_instant_30s,
        "mpg_since_full": mpg_since_full,
    }
    payload: dict[str, object] = {
        k: None if v is None else round(float(v), _ROUNDING[k]) for k, v in values.items()
    }
    payload["ts"] = ts.isoformat()
    payload["stale"] = stale
    payload["calibrating"] = calibrating  # 5E not yet VERIFIED (Decision #32)
    payload["fill_pending"] = fill_pending  # a detected fill awaits Dan's answer (#11)
    return json.dumps(payload, sort_keys=True)


def van_state_payload(feed: Mapping[str, object]) -> str:
    """The retained JSON on VAN_STATE_TOPIC: the van keys of the gauge feed, nulls kept."""
    return json.dumps({k: feed.get(k) for k in VAN_KEYS}, sort_keys=True)
