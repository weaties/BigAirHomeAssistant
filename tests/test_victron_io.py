"""BLE edge: Victron (#109) and BTHome (#126), with bleak's scanner faked at the import site."""

from __future__ import annotations

import time
from types import SimpleNamespace
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from collections.abc import Callable

from bigair import victron_io

MAC = "F1:DB:C7:00:00:01"  # synthetic
SHELLY = "C0:2C:ED:00:00:01"  # synthetic
BTHOME_UUID = "0000fcd2-0000-1000-8000-00805f9b34fb"


class FakeScanner:
    adverts: list[
        tuple[str, dict[int, bytes]] | tuple[str, dict[int, bytes], dict[str, bytes]]
    ] = []
    fail_first = False
    starts = 0

    def __init__(self, detection_callback: Callable[[object, object], None]) -> None:
        self.cb = detection_callback

    async def __aenter__(self) -> FakeScanner:
        FakeScanner.starts += 1
        if FakeScanner.fail_first and FakeScanner.starts == 1:
            raise OSError("org.bluez.Error.NotReady")
        for mac, mfr, *svc in self.adverts:
            adv = SimpleNamespace(manufacturer_data=mfr, service_data=svc[0] if svc else {})
            self.cb(SimpleNamespace(address=mac), adv)
        return self

    async def __aexit__(self, *a: object) -> None:
        return None


@pytest.fixture(autouse=True)
def fake(monkeypatch: pytest.MonkeyPatch) -> type[FakeScanner]:
    FakeScanner.starts = 0
    FakeScanner.fail_first = False
    monkeypatch.setattr(victron_io, "BleakScanner", FakeScanner)
    return FakeScanner


async def test_only_wanted_victron_adverts_pass() -> None:
    FakeScanner.adverts = [
        ("AA:BB:CC:DD:EE:FF", {0x02E1: b"\x10other"}),  # not ours
        (MAC.lower(), {0x004C: b"apple"}),  # ours, but not Victron data
        (MAC.lower(), {0x02E1: b"\x10ours"}),
    ]
    before = time.monotonic()
    gen = victron_io.ble_adverts([MAC.lower()], scan_s=0.5, pause_s=0.01)
    kind, mac, data, ts, mono = await anext(gen)
    await gen.aclose()
    assert (kind, mac, data) == (victron_io.VICTRON, MAC, b"\x10ours")
    assert ts.tzinfo is not None
    assert before <= mono <= time.monotonic()


async def test_a_failed_scan_start_is_retried() -> None:
    FakeScanner.fail_first = True
    FakeScanner.adverts = [(MAC, {0x02E1: b"\x10ours"})]
    gen = victron_io.ble_adverts([MAC], scan_s=0.5, pause_s=0.01, retry_s=0.01)
    assert (await anext(gen))[2] == b"\x10ours"
    await gen.aclose()
    assert FakeScanner.starts == 2


async def test_scans_in_bursts_so_the_gps_keeps_the_radio() -> None:
    """Each window opens the scanner afresh; between windows it's closed."""
    FakeScanner.adverts = [(MAC, {0x02E1: b"\x10ours"})]
    gen = victron_io.ble_adverts([MAC], scan_s=0.05, pause_s=0.01)
    for _ in range(3):
        assert (await anext(gen))[2] == b"\x10ours"
    await gen.aclose()
    assert FakeScanner.starts == 3


async def test_bthome_service_data_from_wanted_sensors_passes() -> None:
    """One scanner serves both: the radio's time is shared with the GPS (Decision #45)."""
    FakeScanner.adverts = [
        ("AA:BB:CC:DD:EE:FF", {}, {BTHOME_UUID: b"\x40other"}),  # not ours
        (SHELLY.lower(), {}, {"0000180f-0000-1000-8000-00805f9b34fb": b"\x64"}),  # not BTHome
        (SHELLY.lower(), {}, {BTHOME_UUID: b"\x40ours"}),
        (MAC, {0x02E1: b"\x10ours"}),
    ]
    gen = victron_io.ble_adverts([MAC], [SHELLY], scan_s=0.5, pause_s=0.01)
    first = await anext(gen)
    second = await anext(gen)
    await gen.aclose()
    assert first[:3] == (victron_io.BTHOME, SHELLY, b"\x40ours")
    assert second[:3] == (victron_io.VICTRON, MAC, b"\x10ours")


def test_pause_is_jittered_so_windows_dont_lock_to_the_sensor() -> None:
    """The BLU H&T reports every ~60 s for ~1 s; fixed 30 s windows could miss it for hours."""
    pauses = {victron_io.jittered(25.0) for _ in range(50)}
    assert len(pauses) > 1
    assert all(20.0 <= p <= 30.0 for p in pauses)
