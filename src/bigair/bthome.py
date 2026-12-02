"""BTHome v2 (BLE service data 0xFCD2) decoder (#126): the Shelly BLU H&T.

Source: https://bthome.io/format/ (read 2026-12-02). The service data, after the
UUID:

    byte 0   device info: bit 0 encrypted, bit 2 trigger-based, bits 5–7 version (2)
    bytes 1… objects: an id byte, then a little-endian value of the id's fixed length

Objects come in ascending id order. A receiver stops at the first id it doesn't know,
because the length of what follows is unknown, so only what came before is kept.

The table below lists every fixed-length id from the spec up to 0x45 (the variable
command and dimmer events 0x3B/0x3C are left out). Anything after 0x45 can be cut off
safely, because it comes after everything we keep.

Captured on the van (2026-12-02, Shelly BLU H&T "SBHT-203C"):
`40 | 00 b5 | 01 64 | 2e 3f | 45 6f00` = unencrypted v2, packet 181, battery 100 %,
humidity 63 %, 11.1 °C. Encryption (AES-CCM) is off on that sensor and isn't supported.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from bigair.signals import ClimateSample

if TYPE_CHECKING:
    from datetime import datetime

UUID16 = 0xFCD2
SERVICE_UUID = "0000fcd2-0000-1000-8000-00805f9b34fb"  # as bleak keys service_data

# id → byte length, for every fixed-length object from 0x00 to 0x45.
_LENGTHS = {
    0x00: 1, 0x01: 1, 0x02: 2, 0x03: 2, 0x04: 3, 0x05: 3, 0x06: 2, 0x07: 2,
    0x08: 2, 0x09: 1, 0x0A: 3, 0x0B: 3, 0x0C: 2, 0x0D: 2, 0x0E: 2,
    **dict.fromkeys(range(0x0F, 0x12), 1),  # binary sensors
    0x12: 2, 0x13: 2, 0x14: 2,
    **dict.fromkeys(range(0x15, 0x2E), 1),  # binary sensors
    0x2E: 1, 0x2F: 1,
    0x3A: 1,  # button event
    0x3D: 2, 0x3E: 4, 0x3F: 2, 0x40: 2, 0x41: 2, 0x42: 3, 0x43: 2, 0x44: 2, 0x45: 2,
}  # fmt: skip


class BTHomeDecodeError(ValueError):
    """Not a decodable BTHome v2 packet."""


class BTHomeEncrypted(BTHomeDecodeError):
    """The sensor has encryption turned on; bigair doesn't hold BTHome keys."""


def _objects(body: bytes) -> dict[int, int]:
    """Raw unsigned values by object id, up to the first unknown id."""
    out: dict[int, int] = {}
    i = 0
    while i < len(body):
        obj = body[i]
        size = _LENGTHS.get(obj)
        if size is None:
            break
        raw = body[i + 1 : i + 1 + size]
        if len(raw) != size:
            raise BTHomeDecodeError(f"object {obj:#04x} cut short")
        out.setdefault(obj, int.from_bytes(raw, "little"))  # first of a repeated type
        i += 1 + size
    return out


def _signed16(v: int) -> int:
    return v - 0x10000 if v & 0x8000 else v


def decode(data: bytes, location: str, ts: datetime, mono_s: float) -> ClimateSample:
    """One ClimateSample from BTHome service data (without the UUID)."""
    if not data:
        raise BTHomeDecodeError("empty service data")
    info = data[0]
    if info >> 5 != 2:
        raise BTHomeDecodeError(f"BTHome version {info >> 5}, not 2")
    if info & 0x01:
        raise BTHomeEncrypted("encrypted BTHome packet (turn encryption off in the Shelly app)")
    obj = _objects(data[1:])
    temp: float | None = None
    if 0x02 in obj:
        temp = round(_signed16(obj[0x02]) * 0.01, 2)
    elif 0x45 in obj:
        temp = round(_signed16(obj[0x45]) * 0.1, 1)
    humidity: float | None = None
    if 0x03 in obj:
        humidity = round(obj[0x03] * 0.01, 2)
    elif 0x2E in obj:
        humidity = float(obj[0x2E])
    return ClimateSample(
        ts=ts,
        mono_s=mono_s,
        location=location,
        temperature_c=temp,
        humidity_pct=humidity,
        battery_pct=obj.get(0x01),
        packet_id=obj.get(0x00),
    )
