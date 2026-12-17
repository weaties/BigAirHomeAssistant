# PID / signal register

The single source of truth for **which vehicle and device signals are trusted**.
Nothing is decoded in production code unless it appears here, and nothing is
**VERIFIED** without evidence from *this* van (2017 Sprinter W906, US, OM642
3.0 V6, 4x4) or *this* device.

Procedure for adding and promoting rows: `/pid-discovery` (OBD/UDS) and
`/can-sniffing` (raw CAN). Evidence files live in `docs/scans/` as redacted
summaries. Raw captures stay out of git (`scans/raw/` is gitignored) because
they can contain the VIN.

## Status values

| Status | Meaning |
|---|---|
| `UNVERIFIED` | Nothing on this van yet. Comes from the SAE standard, another vehicle, a forum or a guess. Never shown to the driver as fact. |
| `RESPONDS` | The van answers the request, but the scaling hasn't been checked against a reference. |
| `VERIFIED` | Scaling checked against an independent reference (dash, Xentry/scan tool, GPS, multimeter, pump receipt). Evidence is linked. |
| `ABSENT` | Requested on the van and got no answer, or the bit isn't set in the supported-PIDs bitmap. Evidence is linked. |

## Standard OBD-II PIDs (mode 01, SAE J1979)

The formulas are the published SAE J1979 definitions. The first scan
(2026-11-20) shows which ones the engine ECU answers; none is VERIFIED yet.

| Signal | Field | PID | Formula (SAE) | Status | Evidence | Notes |
|---|---|---|---|---|---|---|
| Supported PIDs 01–20 / 21–40 / 41–60 / 61–80 / 81–A0 | — | `00` `20` `40` `60` `80` | bitmap | RESPONDS | [2026-11-20 scan](scans/2026-11-20-pid-bitmaps.md) | Engine ECU `7E8` answers through `8B`; `7E9` and `7EC` answer small sets |
| Engine load | `engine.engine_load_pct` | `04` | A·100/255 | RESPONDS | [2026-11-20 scan](scans/2026-11-20-pid-bitmaps.md) | 25 % at warm-up idle |
| Coolant temp | `engine.coolant_temp_c` | `05` | A − 40 | RESPONDS | [2026-11-20 scan](scans/2026-11-20-pid-bitmaps.md) | 54 °C after 16 min idle. Logged for history every ~10 s (#79); Engine history → Engine temperatures |
| Intake MAP (boost) | `engine.boost_kpa` | `0B` | A kPa (absolute) | ABSENT | [2026-11-20 scan](scans/2026-11-20-pid-bitmaps.md) | Bitmap bit clear; `NO DATA`. Look for an extended boost PID (`70`/`87` are in the `7E8` bitmap) or a DID |
| RPM | `engine.rpm` | `0C` | (256A+B)/4 | RESPONDS | [2026-11-20 scan](scans/2026-11-20-pid-bitmaps.md) | 862 rpm at warm-up idle; compare with the tach |
| Vehicle speed | `vehicle.speed_mph` | `0D` | A km/h → ×0.621371 | VERIFIED | [2026-11-20 drive](scans/2026-11-20-drive-speed.md) | Within ±2 % of GPS at steady ~25 mph (+0.6 %) and ~40 mph (−0.2 %); integrated distance −0.06 % over 5 mi. Whole-km/h resolution: compare means, not single samples |
| Intake air temp | `engine.intake_air_temp_c` | `0F` | A − 40 | ABSENT | [2026-11-20 scan](scans/2026-11-20-pid-bitmaps.md) | Bitmap bit clear. Extended IAT `68` is in the `7E8` bitmap |
| MAF | `engine.maf_g_s` | `10` | (256A+B)/100 g/s | ABSENT | [2026-11-20 scan](scans/2026-11-20-pid-bitmaps.md) | Bitmap bit clear. Extended MAF `66` responds instead (row below) |
| MAF (extended, sensor A) | `engine.maf_g_s` | `66` | (256B+C)/32 g/s, A = sensor-support bits | RESPONDS | [2026-11-20 scan](scans/2026-11-20-pid-bitmaps.md) | 23.8 g/s at warm-up idle |
| Throttle position | `driver.throttle_pct` | `11` | A·100/255 | UNVERIFIED | — | On a diesel this may be the intake throttle valve, not the pedal. Prefer `49`. |
| Run time since start | — | `1F` | 256A+B s | RESPONDS | [2026-11-20 scan](scans/2026-11-20-pid-bitmaps.md) | 973 s, consistent with the WiCAN's wake time. Engine-hours helper |
| O2 sensor 1, equivalence ratio | `engine.faer_ratio` | `24` | 2·(256A+B)/65536 | RESPONDS | [2026-11-20 scan](scans/2026-11-20-pid-bitmaps.md) | Saturated (`FF FF` → 2.0) at idle: no use as FAER there. Moot while `5E` works |
| Fuel tank level | — | `2F` | A·100/255 % | RESPONDS | [2026-11-20 scan](scans/2026-11-20-pid-bitmaps.md) | 24.7 %. Stock sender moved to the 47-gal tank: delta detector for #10 only, through a learned table (Decision #31) |
| Barometric pressure | — | `33` | A kPa | RESPONDS | [2026-11-20 scan](scans/2026-11-20-pid-bitmaps.md) | 100 kPa |
| Control module voltage | `vehicle.battery_v` | `42` | (256A+B)/1000 V | UNVERIFIED | — | In the `7E8` bitmap; not sampled yet. History dashboard #3 |
| Ambient air temp | `vehicle.ambient_temp_c` | `46` | A − 40 | RESPONDS | [2026-11-20 scan](scans/2026-11-20-pid-bitmaps.md) | 6 °C on a cold morning. Logged for history (#79) |
| Accelerator pedal D | `driver.throttle_pct` | `49` | A·100/255 | RESPONDS | [2026-11-20 scan](scans/2026-11-20-pid-bitmaps.md) | 5.1 % foot off. Preferred driver-throttle signal |
| Engine fuel rate | `engine.fuel_rate_lph` | `5E` | (256A+B)/20 L/h | VERIFIED | [2026-11-20 scan](scans/2026-11-20-pid-bitmaps.md); full-to-full pump ÷ model per interval: 1.112 (~170 mi), 0.968 (~440 mi), 1.019 (~520 mi, no gap estimates); **pooled 1.016** over ~1,130 mi, Nov–Dec 2026 (#130; receipts stay on the Pi). December trip: 1.103 (~510 mi) and 1.045 (~480 mi), both after cold nights with the Webasto running; fitting pumped = k × model + heater hours gives k ≈ 1.006 and ≈ 0.083 gal/h of heater fuel, so the excess is the heater, not `5E` (#137, #138) | **Present on this van.** 1.55 L/h at warm-up idle. Gate: full-to-full within 5 % over ≥ 100 mi. The single intervals swing with how full each "full" is; the pool is the evidence. No correction applied (k = 1.0). Heater fuel isn't metered, so Webasto use counts toward the gap: up to 3.4 gal in one cold interval (#137). The 0.083 gal/h fit is a lead, not a burn rate |
| Fuel type | — | `51` | enum | RESPONDS | [2026-11-20 scan](scans/2026-11-20-pid-bitmaps.md) | `04` = diesel ✓ (matches the vehicle) |
| Oil temp | `engine.oil_temp_c` | `5C` | A − 40 | RESPONDS | [2026-11-20 scan](scans/2026-11-20-pid-bitmaps.md) | 50 °C while warming. Logged for history (#79) |
| Odometer | `vehicle.odometer_mi` | `A6` | (A·2²⁴+B·2¹⁶+C·2⁸+D)/10 km | ABSENT | [2026-11-20 scan](scans/2026-11-20-pid-bitmaps.md) | `80` bitmap's last bit clear: nothing above `A0`. Integrate speed and correct at each fill from the dash (#23) |

## Mercedes-specific UDS DIDs (mode 22) for OM642

None known. The only published W906 DID set (`mcgyver78/WiCAN_W906`) is for
the OM651 (Delphi CRD3), and its author says OM642 is not covered. Treat its
DIDs as hints for what to look for, never as values to copy.

| Signal | Field | ECU req→resp | DID | Formula | Status | Evidence | Notes |
|---|---|---|---|---|---|---|---|
| Injection quantity | — | TBD | TBD | TBD | UNVERIFIED | — | Would enable fuel-rate method 2 |
| Fuel tank level | — | TBD | TBD | TBD | UNVERIFIED | — | OM651 analogue is `6038` (L, stock sender). Not transferable. |
| Odometer | — | TBD | TBD | TBD | UNVERIFIED | — | OM651 `601F` is only the five-digit part of the reading (see the fork's docs) |
| DPF soot load / regen | — | TBD | TBD | TBD | UNVERIFIED | — | Later dashboard candidate |

## Raw CAN broadcast signals

| Signal | Field | Bus / pins | CAN ID | Bytes / bits | Scaling | Status | Evidence |
|---|---|---|---|---|---|---|---|
| Cruise active | `driver.cruise_active` | TBD | TBD | TBD | bool | UNVERIFIED | — |
| Cruise set speed | `driver.cruise_set_mph` | TBD | TBD | TBD | TBD | UNVERIFIED | — |
| Brake pedal | `driver.brake_active` | TBD | TBD | TBD | bool | UNVERIFIED | — |

## Devices

| Device | Signal | Source | Status | Evidence | Notes |
|---|---|---|---|---|---|
| WiCAN | **WiCAN-OBD-PRO**, firmware 4.50 (git v4.50p); ELM327 v2.3 emulation on TCP 35000 | web UI About page, 2026-11-20 | VERIFIED | [2026-11-20 scan](scans/2026-11-20-pid-bitmaps.md) | Sleeps with the engine off (woke on start). v6.0.0 offered; update after a baseline on 4.50 |
| WiCAN | Battery voltage at OBD pin 16 (`ATRV`, adapter command) → `vehicle.battery_v` | ELM327 over TCP | RESPONDS | [2026-11-20 scan](scans/2026-11-20-pid-bitmaps.md) | 14.1–14.2 V engine running. Check against a multimeter (±0.2 V) at rest and charging before VERIFIED. Power debugging and history only |
| GPS receiver | Dual XGPS160, Bluetooth SPP ch 1, NMEA 10 Hz, GPS+GLONASS | host `gpsd -b -n` on `/dev/rfcomm0` | RESPONDS | `docs/scans/2026-11-19-xgps160-trial.md` | Adopted (Decision #28). Reboot test passed. VERIFIED after the 24 h and drive tests. Fallback: u-blox M8 USB with an active antenna. |
| Webasto Air Top 2000 STC D (diesel), 12 V | variant | heater label + installation manual | VERIFIED | Factory label duplicate photographed 2026-12-16 (Dan's vault): "Air Top 2000 ST, 12 V / Diesel 2.0 kW", type approvals E1 122R-00 0216 and 10R-04 1085, which match the Air Top 2000 STC installation manual's Technical data (§16). The front sticker reads "Air Top 2000 STC" | Under the front passenger seat. The serial stays off the repo. The manual is Webasto's (not committed) |
| Webasto Air Top 2000 STC D | fuel consumption over the control range | installation manual §16, STC D column | VERIFIED | **0.10–0.21 kg/h = 0.12–0.24 L/h (0.032–0.063 gal/h)** at 0.9–2.0 kW heat output | Endpoints only: no per-level table. Start-up and after-run fuel aren't given. An average over a run above 0.063 gal/h means the runtime was undercounted (the #137 fit's 0.083 gal/h does this) |
| Webasto Air Top 2000 STC D | electrical draw over the control range | installation manual §16 | VERIFIED | **14–29 W** (≈ 1.1–2.3 A at 12.8 V), plus the glow plug at start; shuts down below 10.5 V | The same control range as the fuel figures, so the draw marks the power level |
| Webasto DP42 dosing pump | fuel volume per stroke | datasheet / bench | UNVERIFIED | Not in the installation manual (it names the DP42 only) | Needed to turn pump pulses into fuel (`/heater-accounting`) |
| Webasto Air Top 2000 STC | W-Bus messages (state, power, pump Hz) | X9 diagnosis plug | UNVERIFIED | Manual: X9 = "W-bus diagnosis, SmartControl/MultiControl" | Protocol details from community docs are leads only |
| Victron BMV-712 Smart (model id 0xA383) | Instant Readout, battery monitor record 0x02: voltage, current, SOC, consumed Ah, TTG, aux | BLE advertisement (company 0x02E1), AES-CTR | VERIFIED | Victron "Extra manufacturer data" spec (2022-12-14); 2026-11-26 decode 13.27 V / −3.663 A / 99.2 % vs VictronConnect 13.30 V / −3.53 A / 99 % (minutes apart); late Nov 2026 (drive home from Thanksgiving), Dan's same-moment side-by-side with VictronConnect lined up, including while charging (#109) | Aux input is off (mode 3) |
| Victron SmartSolar MPPT 100/30 | Instant Readout, solar charger record 0x01: state, battery V/A, yield today, PV W | BLE advertisement | VERIFIED | Victron spec; 2026-11-26 live decode bulk / 13.28 V / 60 Wh matches VictronConnect; late Nov 2026 (drive home from Thanksgiving), Dan's same-moment side-by-side with VictronConnect lined up (#109) | — |
| Victron Orion-Tr Smart 12/12-30 Isolated | Instant Readout, DC/DC record 0x04: state, input V, output V, off reason | BLE advertisement | VERIFIED | Victron spec; 2026-11-26 decode off / 12.71 V in vs VictronConnect 12.72 V; late Nov 2026 (drive home from Thanksgiving), Dan's same-moment side-by-side with VictronConnect lined up, engine running (#109) | — |
| Shelly BLU H&T ("SBHT-203C", kennel; cabin until 2026-12-12) | BTHome v2 service data 0xFCD2, unencrypted: packet id 0x00, battery 0x01 (%), humidity 0x2E (uint8 %), temperature 0x45 (sint16 × 0.1 °C), button 0x3A | BLE advertisement | RESPONDS | bthome.io/format (read 2026-12-02); 2026-12-02 scan `4000b501642e3f456f00` = 100 % / 63 % / 11.1 °C, about every 60 s, repeated ~1 s | VERIFIED after a side-by-side with the sensor's own display or the Shelly app |
| Shelly BLU H&T ("SBHT-103C", bed level) | BTHome v2 service data 0xFCD2, unencrypted: packet id 0x00, battery 0x01 (%), binary 0x1E (1 byte, ignored), humidity 0x2E (uint8 %), temperature 0x45 (sint16 × 0.1 °C) | BLE advertisement | RESPONDS | bthome.io/format; 2026-12-12 scan `40001c01641e002e33452e00` = 100 % / 51 % / 4.6 °C, 6 adverts in 70 s (#133) | VERIFIED after a side-by-side with the Shelly app |
| Victron shore charger | model, BLE instant readout | label / VictronConnect | UNVERIFIED | — | Not seen in BLE scans |
| Dash display | LilyGo T5 ePaper S3 PRO: ESP32-S3 rev v0.2, 16 MB flash, 8 MB PSRAM, 960×540 parallel e-paper | esptool `flash_id`, boot log | VERIFIED | esptool + eink-screen boot log, 2026-11-19 | Runs the eink-screen firmware (epdiy V7), Decision #29 |
