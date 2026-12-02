"""Edge: BLE advertisements: Victron Instant Readout (#109) and BTHome (#126).

bleak talks to the host's BlueZ over D-Bus (the container mounts /run/dbus). Only
advertisements from the configured MACs are passed on: Victron manufacturer data
(company 0x02E1) and BTHome service data (UUID 0xFCD2, the Shelly BLU H&T), stamped
with wall and monotonic time. Decoding happens in victron_ble.py and bthome.py. HA's
Bluetooth integration stays off. One scanner serves every device, so the radio's time
away from the GPS doesn't grow with the device count.

**Scans in bursts** (5 s every 30 s by default). The XGPS160's NMEA comes over the
same radio (Decision #28). Measured on the van on 2026-11-26, continuous scanning
delayed it by about 0.5 s (chrony's GPS offset went from +6–19 ms to +340–550 ms),
and GPS is the clock offline (Decision #24). Victron devices advertise about once a
second, so a 5 s window still catches each device.
"""

from __future__ import annotations

import asyncio
import contextlib
import random
import time
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from bleak import BleakScanner
from loguru import logger

from bigair.bthome import SERVICE_UUID
from bigair.victron_ble import COMPANY_ID

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Collection

    from bleak.backends.device import BLEDevice
    from bleak.backends.scanner import AdvertisementData

VICTRON = "victron"
BTHOME = "bthome"
# (kind, MAC, manufacturer or service data, ts UTC, monotonic s)
Advert = tuple[str, str, bytes, datetime, float]


def jittered(pause_s: float, spread: float = 0.2) -> float:
    """`pause_s` ± `spread`, so scan windows drift across a periodic sensor's phase."""
    return pause_s * random.uniform(1 - spread, 1 + spread)  # noqa: S311 — not crypto


async def ble_adverts(
    victron_macs: Collection[str],
    bthome_macs: Collection[str] = (),
    scan_s: float = 5.0,
    pause_s: float = 25.0,
    retry_s: float = 15.0,
    queue_max: int = 200,
) -> AsyncGenerator[Advert]:
    """Yield advertisements from the wanted devices, scanning `scan_s` of every
    `scan_s + pause_s` (jittered) seconds and rescanning after errors."""
    victron = {m.upper() for m in victron_macs}
    bthome = {m.upper() for m in bthome_macs}
    queue: asyncio.Queue[Advert] = asyncio.Queue(maxsize=queue_max)

    def put(kind: str, mac: str, data: bytes) -> None:
        with contextlib.suppress(asyncio.QueueFull):  # drop rather than block BlueZ
            queue.put_nowait((kind, mac, bytes(data), datetime.now(UTC), time.monotonic()))

    def seen(device: BLEDevice, adv: AdvertisementData) -> None:
        mac = device.address.upper()
        if mac in victron and (data := adv.manufacturer_data.get(COMPANY_ID)) is not None:
            put(VICTRON, mac, data)
        elif mac in bthome and (data := adv.service_data.get(SERVICE_UUID)) is not None:
            put(BTHOME, mac, data)

    logger.info(
        "BLE: {} Victron and {} BTHome devices, scanning {:.0f} s every ~{:.0f} s",
        len(victron),
        len(bthome),
        scan_s,
        scan_s + pause_s,
    )
    while True:
        try:
            async with BleakScanner(detection_callback=seen):
                end = time.monotonic() + scan_s
                while (left := end - time.monotonic()) > 0:
                    try:
                        item = await asyncio.wait_for(queue.get(), left)
                    except TimeoutError:
                        break
                    yield item
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001 — BlueZ/D-Bus errors vary; keep retrying
            logger.warning("BLE scan failed: {}; retrying in {:.0f} s", e, retry_s)
            await asyncio.sleep(retry_s)
            continue
        while not queue.empty():  # late callbacks from the window that just closed
            yield queue.get_nowait()
        await asyncio.sleep(jittered(pause_s))
