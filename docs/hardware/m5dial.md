# M5Stack Dial: second dash display (#144)

A round 240×240 display on the dash beside the stock gauge. The stock gauge
already follows bigair's tank (#139), so the Dial shows the numbers it can't:
gallons in the tank, gallons to fill, range with its band, and mpg. It runs
ESPHome (`esphome/m5dial.yaml`) as a thin MQTT client of bigair (Decision #56).

## Hardware

**M5Stack Dial v1.1**: Stamp-S3A (ESP32-S3, 8 MB flash, no PSRAM), 1.28" GC9A01
LCD, FT3267 touch, rotary encoder, under-screen button, buzzer, WS1850S RFID,
BM8563 RTC. Only the LCD, encoder, button and power-hold pin are used.

| Function | GPIO | Source |
|---|---|---|
| LCD DC/RS, MOSI, SCK, CS, RESET, BL | G4, G5, G6, G7, G8, G9 | M5Stack docs pin map (v1.1 page) |
| Encoder A / B | G41 / G40 in the docs; the YAML swaps them | With the docs' order, clockwise went backwards (2026-12-13) |
| Power hold | G46 | M5Stack docs ("HOLD (GPIO46)") and M5Unified `POWER_HOLD` |
| Button | G42 | Not in M5Stack's docs; **VERIFIED** on the Dial 2026-12-13 |

## Power: UNVERIFIED, not yet chosen

From M5Stack's v1.1 page (docs.m5stack.com/en/core/M5Dial V1.1), checked
2026-12-13:

- "Wide Voltage Input Range | DC 6 ~ 36V" on a green 2-pin terminal, "Model
  KF2EDGV-2.54-2P, straight pin design, 2.54mm pitch (2Pin)". The mating plug is
  in the box.
- USB-C at 5 V. Operating "USB supply: DC 5V@88.19mA", about 0.45 W. That's the
  vendor's figure, not measured in the van.
- Battery socket MX1.25-2P. No battery is listed in the box.

The two options:

1. **House 12 V into the 6–36 V terminal**, through its own fuse (1 A) from the
   DC panel. It's always on like the Pi (Decision #21), which is about 0.9 Ah/day
   at the vendor's figure. Don't feed it from raw ignition or alternator wiring:
   a 12 V vehicle bus can spike near the 36 V limit on a load dump. Mind the
   polarity: the docs don't say whether the input is reverse-protected.
2. **USB-C from a 12 V USB socket** near the mount. It's simplest, and the socket's
   converter takes the vehicle-bus stress.

Whichever is used, measure the draw in the van and record it here.

## What it shows

The knob pages between seven screens, and wraps. **Range is the home page** (#148):
one click clockwise is Kennel, one click counter-clockwise is Fuel. After 2 min
without input it goes back to Range, so a glance finds it. Clockwise from Range:

| Screen | Big number | Below | Long press (2 s) |
|---|---|---|---|
| Range (home) | range, mi | band (pessimistic–optimistic, #142) | |
| Kennel | kennel °F | humidity, Athena aboard | **toggle Athena aboard** |
| Battery | house state of charge, % | net watts (+ charging), time to go; engine time to 100 % after expected loads (#152) | |
| Energy | Solar / Loads / Alt Wh today | | |
| Trip (#146) | trip miles | trip gallons, trip mpg | **reset the trip** |
| Economy | rolling mpg (150 mi) | 30 s mpg, mpg since the last fill | |
| Fuel | gallons in tank | to fill = 47 − tank | |

Short press: silences a sounding kennel alarm, otherwise dismisses the Athena aboard
prompt, otherwise goes back to Range.

**Athena aboard at a glance (#150).** A ring round the screen edge on every page: green
while Athena aboard is on, grey while unknown (the kennel topic isn't live), none while
off. When the engine stops (bigair's `ignition` goes on → off) with Athena aboard known
to be off, the Dial chirps once and shows **"Athena aboard? hold to arm"** for 60 s. A
2 s hold on any page arms it; a short press dismisses it. Only an on → off change
starts it, so a restart while parked never does. It relies on the WiCAN staying awake
long enough to report the engine off, which it did on 2026-12-13. A long
press only asks bigair (`bigair/trip/reset`, `bigair/kennel/armed`); a toast at the
top confirms that the Dial sent it. Athena aboard toggles only while the kennel topic is
live, so a stale copy can't flip it the wrong way.

A status line on every screen shows OFFLINE, STALE, NO FUEL DATA or FILL PENDING.
FILL PENDING is display only: the answer stays on the phone, because a confirm
needs gallons pumped (`fill_input.py`), and those calibrate 5E.

## Kennel alarm (#146, Decision #57)

The dog is Athena: the Dial and HA say **Athena aboard**. The internal names keep
`dog_aboard` / `armed` (`switch.bigair_van_dog_aboard`, `bigair/kennel/armed`), so
the entity id and the topics are unchanged.

bigair decides (`src/bigair/kennel.py`). The alarm is armed only while **Athena aboard**
is on: a long press on the Kennel page, or HA's switch. The flag survives restarts in
`data/bigair/kennel_state.json`, which the nightly backup includes.

| Alarm | On | Off |
|---|---|---|
| `hot` | ≥ 80 °F | ≤ 78 °F |
| `cold` | ≤ 40 °F | ≥ 42 °F |
| `no_sensor` | armed and no kennel reading for 30 min | a reading arrives |

A dead sensor alarms rather than reading as safe. After a restart or a fresh arm,
bigair waits the same 30 min before calling the sensor lost, because the burst scan
can take minutes to catch the first reading.

- **Dial:** a red banner over every page, and the buzzer (G3) chirps every 10 s.
  A short press silences it until the alarm clears or changes kind (hot → no
  sensor sounds again).
- **Phone:** `homeassistant/packages/kennel.yaml` sends a critical push, which sounds
  through silent mode, and clears it when the alarm ends. It needs the van online. In
  the van the phone is often the router's uplink, so when the phone leaves with you
  the push may not arrive. The buzzer is the local half.

## Feed and freshness

| Topic | Use |
|---|---|
| `bigair/fuel/state` | Retained JSON, every 5 s: `tank_gal`, `range_mi`, `range_low_mi`, `range_high_mi`, `mpg_rolling` (null below 50 mi measured), `mpg_instant_30s`, `mpg_since_full`, `stale`, `fill_pending` |
| `bigair/status` | `online`, or the LWT `offline` (retained) |
| `bigair/van/state` | `sun_up`: is it day at the last GPS fix? Null without a fix, which reads as day. Also `trip_mi`, `trip_gal`, `trip_mpg`. |
| `bigair/electrical/state` | `house_soc_pct`, `house_power_w`, `house_time_to_go_min`, `solar_today_wh`, `loads_today_wh`, `alternator_today_wh`. bigair nulls a device silent for 2 min. |
| `bigair/climate/state` | `kennel_temperature_c`, `kennel_humidity_pct` (null after 30 min of silence) |
| `bigair/kennel/state` | `armed`, `alarm` (`hot` / `cold` / `no_sensor` / null), `temperature_c`, `since` |

Every topic gets the same rule below; the fuel topic also drives the status line.

A number is shown only when **all** of these hold (`esphome/m5dial/bigair_feed.h`,
tested by `tests/dial/test_feed.cpp`):

- MQTT is connected and bigair is `online`;
- bigair says `stale: false`;
- the message *before* the latest one arrived within 15 s.

The last rule is there because the retained copy outlives bigair. On every
(re)connect the Dial gets that copy at once, so one message proves nothing. With
two messages, a dead feed shows `--` within 15 s, and a live one shows numbers
about 5 s after boot. The payload's `ts` isn't used: it's the last OBD sample's
time, and it stays old while parked.

## Night dimming

bigair works out `sun_up` from its last GPS fix (`day_plan.sun_up`, NOAA
equations), so the Dial needs no clock or position, and the position stays off
MQTT. At night the backlight drops to 20 %. Turning the knob or pressing the
button raises it to 70 % for 30 s. All three levels are substitutions at the top
of the YAML.

## Bring-up

```bash
cp esphome/secrets.example.yaml esphome/secrets.yaml   # then edit: van Wi-Fi, Pi address, MQTT login
uvx esphome run esphome/m5dial.yaml --device /dev/cu.usbmodemXXXX
```

**Broker address.** ESPHome's MQTT client resolves the broker with plain DNS, so
`bigair-ha.local` fails (`DNS Resolve Error`), and the Pi runs no avahi anyway. Use
the Pi's van-LAN IP (192.168.8.155 on 2026-12-13), and give the Pi a **DHCP
reservation** on the GL.iNet router so it stays put. The Dial joins only `bigair`.
The Pi isn't on the home network, and the router's NAT hides it from that side.

**Broker login (#19).** The Dial logs in as `dial`. Its password is
`MQTT_DIAL_PASSWORD` in the Pi's `deploy/.env`; put it in `mqtt_password`. The broker
lets it read `bigair/#` and send only Athena aboard and trip reset
(`deploy/mosquitto/acl`). A wrong password shows as `not authorised` in the broker log,
and the Dial falls back to its offline face.

The first flash is over USB-C. Later ones go over the air:
`uvx esphome run esphome/m5dial.yaml --device bigair-dial.local`, or the Dial's IP
address, since mDNS may not cross the van router. If the USB port doesn't show up,
hold the Stamp's G0 button while plugging in, which enters download mode.

Check and record each item (date, ESPHome version) and turn its UNVERIFIED into
VERIFIED here and in the YAML:

- [x] Background is black (`lcd_invert: true`). 2026-12-13.
- [x] Status text is amber (`bgr`). 2026-12-13.
- [x] Clockwise goes Fuel → Range → Economy, one page per detent, after swapping
  the docs' pins. 2026-12-13.
- [x] Button press returns to Fuel (`button_pin` G42). 2026-12-13.
- [x] Live numbers match `bigair/fuel/state` (20.15 gal, 320 mi, 295–334 band, 15.87 / 14.37 mpg). 2026-12-13, on the bench on van Wi-Fi.
- [x] Stop bigair (`docker compose stop bigair`): OFFLINE at once (LWT), numbers `--`. Freshness confirmed by Dan, 2026-12-16.
- [x] Block bigair without the LWT (e.g. `docker pause`): `--` + STALE within 15 s. Freshness confirmed by Dan, 2026-12-16.
- [ ] Reboot the Dial while bigair is down: it never shows a number.
- [ ] After sunset the backlight dims, and the knob brightens it for 30 s.
- [ ] Power wired, draw measured.

### Screens and kennel alarm (#146)

- [x] Trip, Battery, Energy and Kennel pages show live values and fit the round
  screen. 2026-12-13.
- [x] Short press → Fuel; a 2 s hold on Trip shows the "Trip reset" toast. 2026-12-13.
- [ ] After the deploy: the hold on Trip zeroes the trip (HA "Trip distance" → 0).
- [ ] Athena aboard toggles from the Dial and from HA, and both show the same state.
- [ ] Alarm drill: arm, then warm the sensor in a hand or a pocket to ≥ 80 °F. The red
  banner shows, the buzzer chirps, a press silences it, and the phone gets the
  critical push, which clears once it cools to 78 °F.

### Athena aboard ring and prompt (#150)

- [x] Ring green while armed, gone when off, on every page; the hold hints moved up
  clear of it. 2026-12-14.
- [x] Engine-off prompt: park with Athena aboard off. One chirp and the prompt appear;
  a hold arms it (the ring turns green); on another stop, a short press dismisses it.
  Works in the van (Dan, 2026-12-16).

