"""BTHome v2 decoder (#126), from bthome.io/format and packets captured on the van."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING

import pytest

from bigair.bthome import BTHomeDecodeError, BTHomeEncrypted, decode

if TYPE_CHECKING:
    from bigair.signals import ClimateSample

TS = datetime(2026, 12, 2, 18, 0, tzinfo=UTC)


def _decode(hex_data: str) -> ClimateSample:
    return decode(bytes.fromhex(hex_data), "cabin", TS, 100.0)


def test_shelly_blu_ht_packet_captured_on_the_van() -> None:
    """2026-12-02 scan: 40 | 00 b5 | 01 64 | 2e 3f | 45 6f00."""
    s = _decode("4000b501642e3f456f00")
    assert s.location == "cabin"
    assert (s.ts, s.mono_s) == (TS, 100.0)
    assert s.packet_id == 0xB5
    assert s.battery_pct == 100
    assert s.humidity_pct == 63
    assert s.temperature_c == pytest.approx(11.1)


def test_a_button_press_event_doesnt_stop_the_reading() -> None:
    """Captured after a press: 3a 01 (press) sits between humidity and temperature."""
    s = _decode("4000b601642e423a01456e00")
    assert (s.packet_id, s.humidity_pct, s.temperature_c) == (0xB6, 66, pytest.approx(11.0))


def test_sbht_103c_packet_with_a_binary_flag_captured_on_the_van() -> None:
    """2026-12-12 scan of the bed-level sensor (#133): 40 | 00 1c | 01 64 | 1e 00 |
    2e 33 | 45 2e00. The 0x1E binary flag is skipped without losing what follows."""
    s = _decode("40001c01641e002e33452e00")
    assert (s.packet_id, s.battery_pct, s.humidity_pct) == (0x1C, 100, 51)
    assert s.temperature_c == pytest.approx(4.6)


def test_high_resolution_objects_from_the_spec_example() -> None:
    """bthome.io/encryption plaintext 02CA09 03BF13: 25.06 °C, 50.55 %."""
    s = _decode("4002ca0903bf13")
    assert s.temperature_c == pytest.approx(25.06)
    assert s.humidity_pct == pytest.approx(50.55)
    assert s.battery_pct is None
    assert s.packet_id is None


def test_temperature_below_freezing() -> None:
    s = _decode("4045cbff")  # sint16 −53 × 0.1
    assert s.temperature_c == pytest.approx(-5.3)


def test_parsing_stops_at_an_unknown_object_id() -> None:
    """The spec: receivers stop at the first id they don't support (lengths unknown)."""
    s = _decode("402e3ffe0102456f00")
    assert s.humidity_pct == 63
    assert s.temperature_c is None


def test_encrypted_packets_are_refused_not_guessed() -> None:
    with pytest.raises(BTHomeEncrypted):
        _decode("41e445f3c9962b332211006c7c4519")


@pytest.mark.parametrize(
    "hex_data",
    [
        "",  # empty
        "2002ca09",  # version 1
        "4045cb",  # temperature cut short
    ],
)
def test_malformed_packets_raise(hex_data: str) -> None:
    with pytest.raises(BTHomeDecodeError):
        _decode(hex_data)
