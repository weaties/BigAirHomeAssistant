"""Mosquitto logins and topic limits (#19): the ACL must allow exactly what each client
uses. Topics come from the code, the HA packages and the Dial firmware, so adding a topic
without an ACL line fails here instead of silently on the van (Mosquitto drops a denied
publish without telling the client)."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
import yaml

from bigair.fill_prompt import CANDIDATE_TOPIC, EXPIRED_TOPIC
from bigair.ha_discovery import (
    AVAILABILITY_TOPIC,
    CLIMATE_STATE_TOPIC,
    ELECTRICAL_STATE_TOPIC,
    FILL_RESPONSE_TOPIC,
    FILL_RESULT_TOPIC,
    FUEL_STATE_TOPIC,
    KENNEL_ARMED_TOPIC,
    KENNEL_STATE_TOPIC,
    MANUAL_FILL_TOPIC,
    RETIRED_DISCOVERY_TOPICS,
    TRIP_RESET_TOPIC,
    VAN_STATE_TOPIC,
    discovery_messages,
)
from bigair.main import BRIEFING_TOPIC

ROOT = Path(__file__).parents[1]
ACL = ROOT / "deploy" / "mosquitto" / "acl"
CONF = ROOT / "deploy" / "mosquitto" / "mosquitto.conf"
COMPOSE = ROOT / "deploy" / "docker-compose.yml"
DIAL = ROOT / "esphome" / "m5dial.yaml"
HA_PACKAGES = ROOT / "homeassistant" / "packages"
USERS = {"bigair", "planner", "homeassistant", "dial"}


def _rules() -> dict[str | None, list[tuple[str, str]]]:
    """user (None = anonymous) → [(access, pattern)], per Mosquitto's acl_file syntax."""
    rules: dict[str | None, list[tuple[str, str]]] = {}
    user: str | None = None
    for raw in ACL.read_text().splitlines():
        line = raw.strip()  # Mosquitto has whole-line comments only; '#' is also a wildcard
        if not line or line.startswith("#"):
            continue
        words = line.split()
        if words[0] == "user":
            user = words[1]
            rules.setdefault(user, [])
        elif words[0] == "topic":
            access, pattern = (words[1], words[2]) if len(words) == 3 else ("readwrite", words[1])
            assert access in {"read", "write", "readwrite", "deny"}, line
            rules.setdefault(user, []).append((access, pattern))
        else:
            pytest.fail(f"unexpected ACL line: {raw!r}")
    return rules


def _matches(pattern: str, topic: str) -> bool:
    p, t = pattern.split("/"), topic.split("/")
    for i, part in enumerate(p):
        if part == "#":
            return True
        if i >= len(t) or (part != "+" and part != t[i]):
            return False
    return len(p) == len(t)


def _can(user: str, op: str, topic: str) -> bool:
    for access, pattern in _rules().get(user, []):
        if _matches(pattern, topic):
            if access == "deny":
                return False
            if access == "readwrite" or access == op:
                return True
    return False


def _discovery() -> list[tuple[str, dict[str, object]]]:
    return [(topic, json.loads(payload)) for topic, payload in discovery_messages()]


def _ha_package_topics() -> tuple[set[str], set[str]]:
    """(published by HA via mqtt.publish, subscribed by HA's YAML mqtt entities/triggers)."""
    published, subscribed = set(), set()
    for path in sorted(HA_PACKAGES.glob("*.yaml")):
        text = path.read_text()
        for m in re.finditer(r"action: mqtt\.publish\s+data:\s+topic: (\S+)", text):
            published.add(m.group(1))
        for m in re.finditer(r"^\s+(?:state_)?topic: (\S+)", text, re.M):
            if m.group(1) not in published:
                subscribed.add(m.group(1))
    return published, subscribed


def _dial_topics() -> tuple[set[str], set[str]]:
    """(published by the Dial, subscribed by the Dial) from esphome/m5dial.yaml."""
    text = DIAL.read_text()
    published = set(re.findall(r"- mqtt\.publish:\s+topic: (\S+)", text))
    every = set(re.findall(r"^\s+(?:- )?topic: (\S+)", text, re.M))
    return published, every - published


def test_acl_has_every_client_and_no_anonymous_section() -> None:
    rules = _rules()
    assert set(rules) == USERS, "bootstrap adds the anonymous section only while it's allowed"


@pytest.mark.parametrize(
    "topic",
    [
        AVAILABILITY_TOPIC,
        FUEL_STATE_TOPIC,
        VAN_STATE_TOPIC,
        ELECTRICAL_STATE_TOPIC,
        CLIMATE_STATE_TOPIC,
        KENNEL_STATE_TOPIC,
        FILL_RESULT_TOPIC,
        CANDIDATE_TOPIC,
        EXPIRED_TOPIC,
        *RETIRED_DISCOVERY_TOPICS,
    ],
)
def test_bigair_can_publish_its_state(topic: str) -> None:
    assert _can("bigair", "write", topic)


def test_bigair_can_publish_discovery_and_read_commands() -> None:
    for topic, _ in _discovery():
        assert _can("bigair", "write", topic), topic
    for topic in (MANUAL_FILL_TOPIC, FILL_RESPONSE_TOPIC, KENNEL_ARMED_TOPIC, TRIP_RESET_TOPIC):
        assert _can("bigair", "read", topic), topic


def test_homeassistant_reads_discovery_and_state_and_sends_commands() -> None:
    assert _can("homeassistant", "read", "homeassistant/sensor/bigair/tank_gal/config")
    assert _can("homeassistant", "write", "homeassistant/status")  # HA's birth message
    for _, payload in _discovery():
        for key, topic in payload.items():
            if key == "command_topic":
                assert _can("homeassistant", "write", str(topic)), topic
            elif key.endswith("topic"):
                assert _can("homeassistant", "read", str(topic)), topic
        for avail in payload.get("availability", []):  # type: ignore[attr-defined]
            assert _can("homeassistant", "read", avail["topic"])
    published, subscribed = _ha_package_topics()
    assert FILL_RESPONSE_TOPIC in published  # the parser still finds the fill form's reply
    assert {CANDIDATE_TOPIC, BRIEFING_TOPIC} <= subscribed
    for topic in published:
        assert _can("homeassistant", "write", topic), topic
    for topic in subscribed:
        assert _can("homeassistant", "read", topic), topic


def test_dial_reads_bigair_and_sends_only_its_two_commands() -> None:
    published, subscribed = _dial_topics()
    assert published == {KENNEL_ARMED_TOPIC, TRIP_RESET_TOPIC}
    assert FUEL_STATE_TOPIC in subscribed
    for topic in published:
        assert _can("dial", "write", topic), topic
    for topic in subscribed:
        assert _can("dial", "read", topic), topic
    # ESPHome's own birth/will and log topics live under its topic_prefix.
    assert re.search(r"topic_prefix: bigair-dial\b", DIAL.read_text())
    assert _can("dial", "write", "bigair-dial/status")
    assert _can("dial", "write", "bigair-dial/debug")


def test_planner_reads_the_tank_and_sends_only_the_briefing() -> None:
    assert _can("planner", "read", FUEL_STATE_TOPIC)
    assert _can("planner", "write", BRIEFING_TOPIC)


@pytest.mark.parametrize(
    ("user", "topic"),
    [
        ("dial", FUEL_STATE_TOPIC),
        ("dial", FILL_RESPONSE_TOPIC),
        ("dial", "homeassistant/sensor/bigair/tank_gal/config"),
        ("planner", FILL_RESPONSE_TOPIC),
        ("planner", MANUAL_FILL_TOPIC),
        ("planner", FUEL_STATE_TOPIC),
        ("homeassistant", FUEL_STATE_TOPIC),
        ("homeassistant", FILL_RESULT_TOPIC),
        ("homeassistant", AVAILABILITY_TOPIC),
    ],
)
def test_clients_cannot_forge_what_isnt_theirs(user: str, topic: str) -> None:
    assert not _can(user, "write", topic)


def test_broker_config_takes_auth_from_bootstrap() -> None:
    conf = CONF.read_text()
    assert not re.search(r"^\s*allow_anonymous", conf, re.M), "bootstrap writes it (auth.conf)"
    assert re.search(r"^include_dir /mosquitto/auth$", conf, re.M)
    compose = yaml.safe_load(COMPOSE.read_text())["services"]
    assert "./volumes/mosquitto/auth:/mosquitto/auth:ro" in compose["mosquitto"]["volumes"]


@pytest.mark.parametrize(("service", "user"), [("bigair", "bigair"), ("planner", "planner")])
def test_compose_gives_each_service_its_own_login(service: str, user: str) -> None:
    env = yaml.safe_load(COMPOSE.read_text())["services"][service]["environment"]
    assert env["MQTT_USERNAME"] == user
    assert env["MQTT_PASSWORD"] == f"${{MQTT_{user.upper()}_PASSWORD:-}}"
