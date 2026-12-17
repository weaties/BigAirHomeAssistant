# Decisions — BigAir

Moved out of `CLAUDE.md` on 2026-12-16 so it stops loading into every session; `CLAUDE.md` keeps a pointer. "Decision #N" anywhere in the repo refers to the numbered entries here.

Dated, newest last. Supersede an entry by adding a new one that names it.

Numbers are ids, not positions. On 2026-12-16 five duplicated numbers were fixed by
giving the later copy a new number: the second 40, 41 and 42 became 61, 62 and 63, the
second 54 became 64, and the engine-charge 58 became 60 and moved to its date. Every
reference that already resolved still does. A new entry takes the next number after the
highest in use. Entries start `N\.` so Markdown shows the written number instead of
renumbering the list.

1\. **2026-11-16 — CLAUDE.md is canonical; no AGENTS.md.** HelmLog keeps
   AGENTS.md + an `@AGENTS.md` import because it is multi-tool and its two
   files had drifted. BigAir is Claude-Code-only and the brief specifies
   CLAUDE.md; one file can't drift. Revisit if another agent tool is used.
2\. **2026-11-16 — Docker Compose on Pi OS, not HA OS** (Dan's choice).
   Custom Python services, Grafana provisioning from git and a reproducible
   stack matter more than the add-on store.
3\. **2026-11-16 — InfluxDB 2.x with InfluxQL** (2.10 since #66). HelmLog's choice is 2.x; HA
   and Grafana support it. Queries use InfluxQL through a DBRP mapping
   because Flux is in maintenance mode — keeps a later move to InfluxDB 3
   cheap.
4\. **2026-11-16 — MQTT backbone, bigair sole Influx writer** (see
   Architecture). HA-only devices reach MQTT via `mqtt_statestream`.
5\. **2026-11-16 — Mixed units with mandatory suffixes.** US for
   fuel/distance/speed (human inputs are US), SI otherwise.
6\. **2026-11-16 — Two buckets** (`van_raw` 400 d, `van_history` ∞). Raw
   1 Hz is ~0.5 GB/yr — affordable on an SSD, but keeping it bounded
   protects the Pi; aggregates and events are tiny and kept forever. Pi
   should boot from SSD, not SD card.
7\. **2026-11-16 — Community W906 work does not transfer.** The WiCAN W906
   fork (wican-fw #947, `mcgyver78/WiCAN_W906`) targets the EU OM651
   (Delphi CRD3) and states OM642 is not covered; its DIDs (e.g. tank level
   `6038` in litres from the stock sender) are leads only. #520's auto-scan
   on a 2006 W906 found mode 01 PIDs incl. MAF (`10`) and FAER (`24`) but not
   fuel level (`2F`) or fuel rate (`5E`). Our van is a US OM642 — scan it.
8\. **2026-11-16 — Diesel fuel-rate fallback order.** PID `5E` → Mercedes
   injection-quantity DID × rpm (if found) → MAF × equivalence ratio (FAER)
   → MAF at fixed AFR. Diesels run lean at variable AFR, so plain MAF is a
   last resort; every method has a pump-receipt correction factor
   (`/fuel-model`).
9\. **2026-11-16 — M0 builds no feature logic.** Acceptance tests for the
   fuel model and fill detection ship as `xfail(strict=True)` against the
   synthetic fixture; M1 turns them green. Matches "design in M0, build
   in M1+".
10\. **2026-11-16 — HelmLog's data-licensing policy and CI check dropped;
    privacy rule added.** Single owner, no co-op sharing — but the repo is
    public, so no personal data in git.
11\. **2026-11-16 — No stage/live promotion or RELEASES.md gate.** One
    device, one owner. Deploy flow is an M1 issue.
12\. **2026-11-16 — Risk tiers re-mapped** to what can strand the van (fuel
    and fill logic, schema) rather than HelmLog's auth/federation.
13\. **2026-11-16 — Skill evals (`evals/cases.yaml`) deferred to M1.** The
    skills are new; evals need real failure cases to be worth writing.
14\. **2026-11-16 — mypy strict with zero baseline.** HelmLog carries an
    inherited error count; a new repo starts clean.
15\. **2026-11-16 — AGPL-3.0-or-later**, matching HelmLog.
16\. **2026-11-16 — CarPlay can't show sensor values.** Companion CarPlay
    lists actions/toggles for supported domains (no `sensor`), plus
    climate/vacuum screens (`docs/carplay.md`). Fuel/range readout in the cab
    comes from the dash display; CarPlay gets actions (log fill-up, heater).
17\. **2026-11-16 — Dash display v0: LilyGo T5 e-paper + LoRa board on
    hand** (Dan's choice; a better device later). Battery, ESPHome deep
    sleep, Wi-Fi to HA's native API; LoRa unused. Exact board/panel revision
    UNVERIFIED until read off the board. Sparkline comes from a precomputed
    compact HA sensor so one wake = one small fetch. **Superseded by #29.**
18\. **2026-11-16 — Per-circuit current: INA228 + shunts on I²C**
    (Dan's choice). Accurate at fan/LED currents; up to 16 addresses per bus.
19\. **2026-11-16 — USB GPS via gpsd** container; gps_logger is a gpsd
    client, not a serial parser.
20\. **2026-11-16 — M0 bootstrap as stacked PRs** (foundations → skills →
    scaffold → roadmap), merged in order by Dan. Lesson: squash-merging a
    stack makes each later PR conflict. Avoid stacking, or merge main into
    the next branch and check the tree is unchanged.
21\. **2026-11-17 — The Pi is always on, powered from the house battery**
    (Dan's choice). That means fewer hard power cuts than switched power, but
    the Pi becomes a constant load (roughly 4–6 W, so 8–12 Ah/day at 12.8 V;
    measure it). It's metered as circuit `pi`, and it needs a clean shutdown
    before the battery's low-voltage cutoff. Hard cuts still happen (battery
    disconnect, LVD), so durable state is still required (Decision #22).
    Supply, draw and shutdown: issue #24.
22\. **2026-11-17 — Fuel state lives in an fsync'd local state file, not
    retained MQTT** (see Architecture). Mosquitto's default retained-message
    save interval is 30 min, so a power cut could silently roll the tank
    back. `autosave_interval` is cut to 60 s, but only for display copies.
23\. **2026-11-17 — ESPHome telemetry nodes publish straight to MQTT**
    (amends #4). The W-Bus heater and INA228 load nodes use ESPHome's `mqtt`
    component, so fuel and energy accounting doesn't depend on HA being up.
    `mqtt_statestream` is only for devices HA alone can reach (Victron
    Bluetooth). The dash display keeps the native API, because it consumes HA
    state.
24\. **2026-11-17 — System time comes from GPS.** A Pi has no real-time clock
    (a Pi 5 has one but needs a battery fitted) and the van is often offline,
    so after a cold boot every timestamp would be wrong. Run chrony with a
    gpsd refclock; bigair refuses to write to Influx until the clock is synced
    (tracked in issue #22). Implemented 2026-11-19 with
    `deploy/host/chrony-gps.conf` (SHM 0, `offset 0.095` measured for the XGPS160
    over Bluetooth, loose precision so NTP wins online). Offline failover to GPS
    verified. bigair's write guard (`clock.py`, 2026-11-21) reads the kernel's
    sync status via `adjtimex`, which chrony maintains; it works in the container
    without privileges. InfluxDB writes are buffered until it reports synced.
25\. **2026-11-19 — Bring-up on an SD card; SSD before the van install**
    (Dan's choice). Amends #6 for the bench phase only. Docker log rotation
    (10 MB × 3) limits SD wear in the meantime. Setup is headless (SSH, plus
    the web UIs) via the idempotent `deploy/bootstrap.sh`, which also does the
    InfluxDB bucket, DBRP and token provisioning from issue #6. The bootstrap
    never touches networking while the van Wi-Fi is undecided.
26\. **2026-11-19 — No `mqtt_statestream` until there's an entity to forward.**
    The M0 placeholder had an empty include list, which HA treats as "publish
    every entity" (checked against HA 2026.11 on the Pi). It also failed at
    first boot, because the MQTT integration is added in the UI after HA
    starts. Removed; it returns in M3 with the Victron entity list.
    `tests/test_ha_config.py` blocks an empty include.
27\. **2026-11-19 — Explicit HA integrations, no `default_config`** (Dan:
    "delete things while we know we don't need them"). `default_config`
    loaded network discovery, cloud, energy, voice and backup. On the first
    bring-up that auto-added WeMo, Govee, Thread, Met, Sun, Shopping list and a
    dozen ignored discoveries from the home network. `configuration.yaml` now
    lists only frontend, history, logbook, mobile_app and system_health, and
    every addition names the feature that needs it. Bluetooth comes back in M3
    (Victron); leaving it out meanwhile frees the radio for the XGPS160 trial.
    The 20 auto-added config entries were deleted via HA's REST API, leaving
    only `mqtt` and `mobile_app`. Three always return, because HA core loads
    them unconditionally (`bootstrap.DEFAULT_INTEGRATIONS` in 2026.11):
    `analytics` (never opted in, sends nothing), `backup` (no schedule) and
    `marketplace`. They're inert, and removing them would mean patching HA,
    so leave them.
28\. **2026-11-19 — gpsd runs on the Pi host, reading Dan's XGPS160 over
    Bluetooth** (Dan's choice; supersedes #19's container, and the brief's
    "USB GPS preferred"). The trial passed: Serial Port profile on channel 1,
    3D fix at 10 Hz, about 2.9 m accuracy, and automatic recovery after a
    receiver power cycle. The RFCOMM binding (`rfcomm-gps.service`) and
    chrony's SHM refclock (#22) both live on the host, so gpsd does too: the
    Debian package with `-b -n`. **`-b` (read-only) is required**, because
    gpsd's default probing makes the RFCOMM link return I/O errors. The MAC
    lives only in `deploy/.env`. gpsd listens on localhost; bigair reaches it
    with host networking (Decision #35).
29\. **2026-11-19 — Dash display: eink-screen firmware + server-rendered
    frame** (Dan's choice; supersedes #17). The board is a **LilyGo T5 ePaper
    S3 PRO** (ESP32-S3, 4.7" 960×540 16-grey parallel e-paper, touch, LoRa,
    GPS), not a 2.13" panel, and ESPHome can't drive it. Dan's
    `~/src/eink-screen` firmware (PlatformIO, epdiy V7 driver) already does,
    as a thin client of HelmLog's `/api/display.raw`. BigAir serves the same
    contract (`bigair display`, port 8090: 259,200-byte 4-bit frame, Bearer
    key, refresh headers, `?screen=` ignored), so **one unit works on the boat
    and in the van**: the firmware locks onto whichever server answers on the
    network it joins. Layout lives in `display_render.py`, so restyling never
    needs a reflash. Hard-won board rules (epdiy not LilyGo-EPD47, never
    `Wire.begin()`, always pass `--upload-port`) live in eink-screen's
    `AGENTS.md`. The ESPHome display config is deleted.
30\. **2026-11-19 — Tailscale on bigair-ha for remote access** (Dan's request).
    It joins Dan's tailnet, installed by the bootstrap when `TAILSCALE_ENABLE=true`,
    with Tailscale SSH on and **MagicDNS off** (`--accept-dns=false`), so Docker's
    DNS and offline operation never depend on tailscaled. It's a convenience
    only: nothing in the stack depends on it, and the van works fully offline
    without it. The ESP32 devices (WiCAN, LilyGo) can't join a tailnet, so they
    reach the Pi on the van LAN.
31\. **2026-11-19 — Van network and the fuel sender** (Dan). A router in the van
    provides Wi-Fi **`bigair`**. The Pi, WiCAN, LilyGo and phone all join it,
    and the Pi keeps its home Wi-Fi profile too. There's **no aftermarket level
    sender: the stock sender was moved to the 47-gal tank**. Its reading, if
    the ECU or cluster exposes it (UNVERIFIED, #4), is used only as a fill
    *delta* detector, through a calibration table learned from fill-ups
    (sender reading vs model gallons). It's never the tank level, because the
    tank's shape differs from the one the sender was made for.
32\. **2026-11-20 — Tank and range are shown while `5E` is calibrating** (Dan's
    choice). `5E` responds with plausible values but stays RESPONDS until a
    full-to-full pump comparison over at least 100 mi. Collecting that needs the
    pipeline running, so tank and range are published flagged `calibrating`
    (HA attribute and a dash label) rather than hidden. This is a deliberate,
    bounded exception to "never show an unverified number as fact": the flag
    *is* the disclosure. It clears automatically when `5E` is VERIFIED and the
    calibration factor is applied.
33\. **2026-11-20 — bigair polls the WiCAN's ELM327 interface over TCP**
    (amends #4 for OBD; supersedes the AutoPID→MQTT plan in #5). On the van,
    TCP 35000 polling of the engine ECU was proven in the first scan and drive.
    WiCAN AutoPID's MQTT payload format would have been a guess. Decoders are
    tested from the raw bytes captured on the van (`obd_decode.py`), and the
    poller (`wican_elm.py`) is an edge like the gpsd client. bigair still
    publishes everything derived to MQTT, so the backbone is unchanged for every
    consumer. Only one TCP client at a time: stop the drive logger while bigair
    runs.
34\. **2026-11-21 — No provisional tank update while a detected fill is
    pending** (supersedes the "provisionally applies the level-estimated
    gallons" line in `/fill-up-events`). The estimate comes from the stock
    sender through an uncalibrated table (Decision #31), so adding it could be
    off by many gallons and would look confident. Until Dan answers, the tank
    stays at its pre-fill value, an underestimate (the safe direction). HA and
    the dash show **FILL PENDING**. When he answers, the fill is applied as of
    the detection time, so nothing is lost. Revisit once the level table is
    learned from real fills.
35\. **2026-11-21 — The bigair service uses host networking** (decides #14's open
    question from Decision #28). gpsd listens only on the host's localhost, which
    is the safe default since it's unauthenticated, and Mosquitto and InfluxDB
    already publish their ports on the host. With `network_mode: host`, bigair
    reaches gpsd, MQTT (`localhost:1883`) and InfluxDB (`localhost:8086`) like
    Home Assistant does, so gpsd never listens on the LAN. The display container
    stays on the Compose network; it only reads the shared gauge-feed volume.
36\. **2026-11-21 — Touch-selectable dash screens** (Dan's request, #62). The
    eink-screen firmware's touch menu (from HelmLog) now works in the van:
    bigair serves `/api/display/menu` and `menu.raw` and renders by `?screen=`
    (Fuel, Trip, Economy, Van). Unknown ids still get the fuel screen, so a
    HelmLog id carried over from the boat never blanks the gauge (amends #29's
    "`?screen=` ignored"). The Pi-supply debug strip moved off the fuel screen
    to the Van screen, so the fuel screen always shows its sparkline.
37\. **2026-11-21 — The dash preview is keyless but tailnet-only** (Dan's
    request, #62). A read-only preview server (PNGs and a screen-flipping page,
    never `.raw` frames) runs beside the device server. Compose publishes it on
    `127.0.0.1:8091` only, and bootstrap runs `tailscale serve --http=8091` to
    expose it at `http://bigair-ha.<tailnet>.ts.net:8091/`. Serve routes by
    hostname, so the bare tailnet IP returns 404. Tailnet membership is the access
    control. The van LAN never sees it, and the device keeps its Bearer key.
    Like Decision #30, nothing depends on it.
38\. **2026-11-22 — Grafana allows anonymous Viewer access** (Dan's request, #65).
    The phone opens the `bigair-phone` dashboard in Safari (Add to Home Screen,
    `?kiosk`) with no login, on the van Wi-Fi or over Tailscale (Dan's request).
    Viewer can't edit or add dashboards (an API write returns 403). Grafana is
    reachable only on the van LAN and the tailnet, but anyone on the van Wi-Fi can
    see the dashboards, including the GPS track map. `GRAFANA_ANONYMOUS=false` in
    `deploy/.env` turns it off. The `fuel` measurement gained `stale` and
    `calibrating` booleans so the live tank panel shows "No fresh data" rather than
    an old number.
39\. **2026-11-22 — The phone is the dash; HA's "Van" dashboard is provisioned from
    git** (Dan's request, #64). The iPhone took the LilyGo's dash mount. The
    Companion app works offline on the van Wi-Fi and already has the fill-up flow,
    so the phone dash is a YAML-mode HA dashboard (`homeassistant/dashboards/
    van.yaml`, built-in cards only, no HACS) rather than a new app. bigair publishes
    the Trip and Van screen values on a retained `bigair/van/state` topic (no
    position). **HA ignores discovery `object_id`**: entity ids come from the device
    and entity names (`sensor.bigair_van_fuel_tank`), so renaming a discovered
    entity breaks the dashboard; `tests/test_ha_dashboard.py` catches it.
40\. **2026-11-23 — The fuel-stop planner takes a trip file and compares reserve
    depths** (Dan's request, #70). P1 reads a JSON trip file (route miles plus
    stations with mile markers and prices) rather than GPX. Projecting stations
    onto a GPX route needs the routing and places APIs, so it moves to #71. Every
    run prints one plan per reserve depth (default 150/100/75/50 mi) next to a
    "fill at 1/4" baseline, so Dan chooses how deep into the reserve to go. While
    calibrating, plans use `mpg × 0.93`. Stale fuel data refuses to plan.
41\. **2026-11-23 — Live fuel-plan sources** (#71; Dan approved a billed Google
    key). Google Routes + Places API (New) search-along-route supply the route
    and the posted diesel prices (`fuelOptions`). EIA weekly `EPD2D` supplies the
    trend: `SCA` for California, `R5XCA` for the rest of the West Coast (WA and OR
    have no series), capped at ±2¢/day. Dan is an **Open Roads** member, so
    Love's, TA and Petro are priced at posted −$0.30 by default (the low end of
    the reported 30–50¢). It's a planning estimate, not the pump price. The
    planner is a CLI on the Mac for now; it reads the tank over Tailscale MQTT.
    The van runs it in #72.
42\. **2026-11-24 — The trip planner runs on the Pi as one web page, embedded in HA**
    (Dan's request, #75). `bigair planner` (port 8092, host networking) serves the
    page and its API. The Companion app shows the same page in a Van-dashboard
    "Trip" view, so there's one interface rather than an HA-native copy. Weather
    along the route comes from Open-Meteo (free, no key, 16 days hourly, about every
    25 mi) and NWS alerts (generic User-Agent, no contact details). The browser
    re-times the weather for any departure without a new request; classification
    thresholds come from `route_weather.CLASSIFY`. The page has no login because
    it's reachable only on the van LAN and the tailnet. Paid plans are limited to
    one at a time and `PLANNER_DAILY_LIMIT` a day, with the Google spend cap as the
    backstop. Missing weather or alerts only add a warning; a missing route or fuel
    state, or stale fuel data, means no plan. Tests block outbound connections
    (`tests/conftest.py`).
61\. **2026-11-25 — Vault POIs reach the Pi by Syncthing, read-only** (Dan's choice,
    #88). The trip planner reads Dan's road-trip POI notes (Obsidian frontmatter:
    `location`, `tags`, plus optional `visit_min`, `visit_what`, `best_months`,
    `destination` and `rating`). Syncthing sends only that folder one way, from the
    Mac (Send Only) into gitignored `data/poi` on the Pi (Receive Only), and the
    planner mounts it read-only. The notes are personal, so they never go in git,
    and tests use synthetic POIs. The reach selector (round-trip detour / each way /
    ahead) is Dan's to set on the page. The detour is twice the one-way drive from
    the nearest route point, which errs long. A missing visit time or failed lookup
    shows "unknown" and is never guessed. **300 mi/day is a ceiling, never a
    target** (Dan): the scenic planner (#90–#92) must never score longer days higher.
62\. **2026-11-25 — Claude advises, Python decides** (Dan's interview, #89). bigair calls
    Claude (`claude-opus-5-5`, effort medium, server-side refusal fallback) through
    a hand-written tool loop on the Pi, so its spend cap can stop the loop between
    calls. The tools are local and read-only, apart from `propose_route`, which only
    records a suggestion; Dan accepts or dismisses it on the page. Claude never
    changes a plan or estimates fuel. It may see POI notes, plans, the GPS position,
    the forecast and (C3) telemetry, but never Dan's personal planning notes; the
    travel rules come from bigair's settings. Offline, it shows "offline" and the
    planner works without it. The spend cap is $25/month (`CLAUDE_MONTHLY_CAP_USD`,
    kept durably in `data/bigair/claude-spend.json`), backed by the Console spend
    limit. Showing spend in HA/Grafana is deferred until a bigair service owns it
    (single Influx writer); the planner page shows it for now.
63\. **2026-11-25 — A Mac can stand in for the phone's path to the Pi** (Dan's request,
    #105). While the phone is the van router's hotspot uplink, it can't reach the Pi
    over Tailscale (#104). `deploy/mac/setup.sh` runs a second `bigair planner` on a
    Mac, listening on the Mac's tailnet address only and reading the tank from the
    Pi's Mosquitto. It also runs byte relays to the Pi's HA (8123) and Grafana (3000).
    The Pi stays the only writer and the only HA. The Mac copy has no GPS position,
    sends no briefing, and keeps its own plan and Claude spend counters (cap $5). The
    relays are stdlib Python, not socat, because the macOS firewall already allows
    uv's Python (`docs/hardware/mac-copy.md`). Like Decision #30, nothing depends on it.
43\. **2026-11-25 — Home Assistant is public through the Mac's Funnel; nothing else
    is** (Dan's request, #105). Someone off the tailnet reaches HA at the Mac's
    `ts.net` URL, with HA's login (per-person non-admin users, 2FA) as the gate and a
    5-attempt IP ban. The planner and Grafana have no login, so they stay
    tailnet-only. HA 2026.11 keeps `http:` settings (trusted proxy, ban) in
    `.storage/http`, which git doesn't hold, so the steps live in
    `docs/hardware/mac-copy.md`. If the Pi exposes HA itself later, HelmLog's
    pattern applies (`docs/https-deployment.md` there): Cloudflare Tunnel with Access
    for anything that has no login.
44\. **2026-11-26 — The fuel model measures time on the monotonic clock** (#107). A cold
    boot started the Pi's clock 6.55 days behind (the Pi 5's RTC has no battery, and
    chrony doesn't keep timesyncd's clock file). When chrony stepped it at the GPS fix
    while the van was moving, the gap estimate (speed × wall-clock Δt ÷ mpg) booked
    about 169 gal, and the tank showed −129 gal. Now the edge stamps
    `time.monotonic()` on each `ObdSample` and the integrator uses only that for Δt
    and ordering. No gap over an hour is estimated. The bootstrap installs
    `fake-hwclock`, so a cold boot starts near the last shutdown. An RTC battery
    would close the rest. Amends Decision #24: Influx writes already waited for sync,
    but the fuel model didn't need to wait, it needed a clock that never steps.
45\. **2026-11-26 — bigair decodes the Victron devices' BLE broadcasts** (#109;
    supersedes the Victron parts of Decisions #4 and #23 and of M3's plan). The
    battery monitor is a **BMV-712 Smart** with built-in Bluetooth, not the BMV-700 over
    VE.Direct that was assumed. With the SmartSolar MPPT 100/30 and the Orion-Tr Smart
    12/12-30, it sends Victron's encrypted Instant Readout. `victron_io.py` (bleak, the
    host's BlueZ over the read-only `/run/dbus` mount) passes the broadcasts to
    `victron_ble.py`, which decodes them to Victron's published layout. HA's Bluetooth stays
    off, so the XGPS160 keeps the radio's attention and there's no `mqtt_statestream`.
    Readings go to `bigair/electrical/state` for HA, and to `electrical` in Influx every
    10 s per device. A device silent for 2 min reads as unknown. Keys live only in
    `deploy/.env` (`VICTRON_<NAME>_MAC`/`_KEY`).
46\. **2026-11-26 — Nightly encrypted backups, pulled to the Mac** (Dan's choice, #111).
    `deploy/backup.sh` runs on `bigair-backup.timer` at 03:30, `Persistent` so a night
    with the van off runs at the next boot. It stages InfluxDB (`influx backup`), the HA
    and Grafana SQLite databases (online backup API), HA `.storage` and secrets, bigair's
    state files and `deploy/.env`. It then keeps them in a local restic repo (7 daily, 4
    weekly, 6 monthly; `restic check` every night). The Mac's `com.bigair.backup-pull`
    rsyncs the encrypted repo hourly, and only when the Pi's `status.json` says the last
    run checked OK. `RESTIC_PASSWORD` is in both env files, and it belongs in Dan's
    password manager too. Restore steps: `docs/backup.md`.
47\. **2026-11-26 — Energy is integrated in bigair; loads are derived until the load node
    lands** (#113). `energy.py` turns the Victron flows into Wh per local day on
    monotonic time, never across a gap over 120 s (Grafana's `integral()` would
    bridge an overnight outage). Loads = solar − battery net while the alternator
    charger is off. While the Orion charges, its record has no current, so loads are
    held and alternator = net − solar + loads, both flagged as estimates. Daily totals
    go to `energy` in van_history: one point per local day, stamped at local midnight
    and rewritten as it grows. Grafana `bigair-energy` shows them.
48\. **2026-11-27 — Van LED strip via HA's TP-Link integration, into HomeKit** (Dan's
    request, #68; first drafted 2026-11-22). The strip is a Tapo L930 on the `bigair`
    Wi-Fi (seen at 192.168.8.178). HA's built-in `tplink` integration controls it over
    the LAN, so it keeps working offline. That integration is config-entry only, so it's
    added in the UI like MQTT: `configuration.yaml` carries a note, and the TP-Link
    account login it asks for once (for the strip's local KLAP auth) lives in HA's
    `.storage`, never in git. HA has no `dhcp` discovery, so the strip needs a DHCP
    reservation on the GL.iNet router. **HomeKit:** HA's HomeKit Bridge (`homekit:`,
    bridge "BigAir", filtered to the `light` domain) publishes it to Apple Home, Siri
    and Control Center. That brings in `zeroconf` for mDNS (amends #27: it may suggest
    discovered devices, which are ignored). HomeKit control is local: the phone must be on
    the van Wi-Fi (there's no Apple home hub in the van). So it doesn't work while the
    phone is the router's hotspot uplink (#104). Lighting is HA-only: no bigair or Influx
    involvement.
49\. **2026-11-27 — No HomeKit Bridge; the strip lives in HA only** (Dan: "I don't need the
    Siri integration, just the ha"; supersedes the HomeKit half of #48). `homekit:` and
    the `zeroconf` it pulled in are gone, so #27's no-discovery rule holds again. The
    strip (entity `light.van_bed_lights`, device "bed lights") is a tile on the Van
    dashboard. It's a UI-integration entity, so `tests/test_ha_dashboard.py` keeps it in
    a short list of ids checked against the Pi's entity registry. Tapo firmware 1.4.x
    also needed the Tapo app's Third-Party Compatibility switch on before HA could
    connect.
50\. **2026-11-27 — Slow mode plans a far destination day by day, so each night is
    somewhere cool** (Dan's request, #117; replaces #92's date-driven chain).
    **Get there slow** to a destination more than a day away lays out the driving
    days, then plans day 1 in detail. Each day must stay under the mileage ceiling
    **and** arrive inside the window (15:00 or sunset). A spot is cool if it's a
    vault destination or has vault POIs within 25 mi, and it scores its own points
    plus theirs. The whole trip is chosen at once: fewest open nights, then fewest
    dull nights, then fewest days, then highest score. Dan: "stop short or extend"
    to land on good spots. A Walmart-lot fallback was built and dropped the same day
    (Dan: "Not a Walmart"). Distance never scores (Decision #61). Layover days are Dan's per
    stop (default 0, one night). The arrival date follows from them; an arrive-by
    date only warns.
51\. **2026-11-28 — The Pi boots from NVMe; the SD card is gone** (Dan's choice;
    ends #25's SD bring-up phase). A Micron 2550 256 GB NVMe on a PCIe HAT holds the
    whole system, not only InfluxDB, so no part of the stack writes to flash that wears
    out quickly. It was a live `rsync` copy of the SD card with the stack down
    (`docs/hardware/pi-setup.md`). The default boot order already tries NVMe first.
    PCIe stays at Gen 2, because Gen 3 is out of spec and buys nothing at our write
    rate. The SD card isn't kept as a boot fallback: a copy that silently goes stale
    would boot with an old fuel state, which is worse than not booting. Recovery is a
    re-image plus the Mac's restic backups (#46).
52\. **2026-12-02 — Cabin temperature and humidity: a Shelly BLU H&T, decoded by bigair**
    (Dan's request, #126; follows #45). It broadcasts unencrypted BTHome v2 (service data
    0xFCD2) about every 60 s, repeated for about 1 s. The burst scanner that reads the
    Victrons now also passes BTHome service data from `BTHOME_<LOCATION>_MAC`, so HA's
    Bluetooth stays off. Adding the Pi's radio and the sensor in HA's UI (it auto-added
    `bluetooth` and `bthome` entries) is undone: HA scans continuously and slows the GPS.
    The 5 s windows catch about one reading in five, so the scan pause is jittered
    (±20 %) to keep the windows from locking out of phase with the sensor. The sensor goes
    unknown after 30 min of silence. Readings go to `bigair/climate/state` and to
    `climate` in van_raw, one point per reading. Encryption isn't supported: turning it on
    in the Shelly app makes bigair log a warning instead of decoding.
53\. **2026-12-02 — bigair's own unit restores the clock at boot, forward only** (#22;
    fixes #44's fake-hwclock step). Debian's `fake-hwclock` package ships its systemd
    unit masked (`/usr/lib/systemd/system/fake-hwclock.service → /dev/null`), so on the
    Pi only the hourly cron save ever ran, and a cold boot still started wherever the
    battery-less RTC said. `deploy/host/bigair-clock-restore.service` runs
    `bigair-clock-restore.sh` before chrony and `fake-hwclock save` at shutdown. The
    restore is our own because **`fake-hwclock load` (0.14) sets the saved time even when
    it's in the past**: its default `FORCE=false` takes the "set anyway" branch. Running
    it by hand on the live Pi (2026-12-02) stepped the clock back about 15 min, until
    `chronyc burst` + `makestep` fixed it, and about a minute of readings landed ~15 min
    early in Influx. Never run `fake-hwclock load` on a running Pi. A cold boot now
    starts at most an hour behind, until GPS or NTP.
54\. **2026-12-03 — `5E` is VERIFIED; tank and range drop the `calibrating` flag** (Dan:
    "leave the calibrated mode and go with the real data", #130; closes Decision #32's
    exception). Three full-to-full intervals pooled at pump ÷ model **1.016** over about
    1,130 mi (1.112, 0.968, 1.019 singly: how full each "full" was dominates one
    interval). That's inside the 5 % gate. No correction factor is applied (k = 1.0),
    which amends #32's "and the calibration factor is applied": the residual 1.6 % is
    below the fill-to-fill noise, and it errs about 0.7 gal high at empty, which the
    planner's reserve depths cover. `ServiceConfig.fuel_rate_verified` now defaults to
    True, so HA, the dash and Grafana stop labelling the tank, and the planner stops
    planning at `mpg × 0.93`. Heater fuel still isn't metered, so a winter of Webasto
    use will show up as pump > model. Revisit k when pooled intervals drift past ±3 %.
64\. **2026-12-12 — A second Shelly BLU H&T; locations are `kennel` and `bed`** (Dan,
    #133). The first sensor (SBHT-203C) moves from the cabin to the dog's kennel, and
    a new SBHT-103C sits above the battery monitor at bed level. Both share the one
    burst scanner. Influx history tagged `cabin` keeps its tag, because the sensor
    really was in the cabin then; queries that want the whole history of that sensor
    read `cabin` and `kennel`. The `cabin` HA entities are removed: bigair publishes
    an empty retained payload to their discovery topics (`RETIRED_DISCOVERY_TOPICS`)
    on every connect. The SBHT-103C also sends object 0x1E (a one-byte binary flag),
    which the decoder already skips.
55\. **2026-12-13 — Range has a pessimistic–optimistic band from the spread of past driving
    mpg** (Dan: "a range of range", #142). Band = tank × the 10th and 90th percentile of
    measured driving mpg over windows as long as the current range, clamped to 25–300 mi,
    because mpg over a long stretch varies less than over a short one (on the
    2026-11/12 trip: 14.1–18.0 over 50 mi, 15.1–16.6 over 300 mi). The history is
    3,000 mi of 10 mi chunks in the state file; gap estimates stay out of it. The band
    is unknown until the history covers three windows, and it always contains the
    centre range. Dan chose this over full-tank (pump) mpg history, which is wider
    because it includes idle and heater fuel; like the centre range, the band ignores
    heater fuel until #137. `bigair seed-range-history` fills an empty history once from
    Influx, run with the bigair service stopped.
56\. **2026-12-13 — A second dash display: an M5Stack Dial on ESPHome over MQTT** (Dan's
    request, #144). The stock gauge already follows bigair's tank (#139), so the Dial
    shows no needle. Its knob pages Fuel (tank, to fill), Range (range and band, #142)
    and Economy (rolling, 30 s, since-fill mpg), and it goes back to Fuel after 2 min.
    ESPHome + LVGL subscribe to `bigair/fuel/state` and `bigair/status` with no HA API
    (#23), so it works while HA is down. FILL PENDING is display only (Dan's choice):
    a confirm needs gallons pumped, so the answer stays on the phone. **Freshness is
    judged by arrival, not payload:** the retained copy outlives bigair, so a number
    shows only while the message before the latest arrived within 15 s (plus bigair
    `online` and not `stale`). That logic is `esphome/m5dial/bigair_feed.h`, tested in
    C++ from pytest. Night dimming comes from a `sun_up` flag that bigair computes from
    its last GPS fix, so position stays off MQTT. `mpg_rolling` on the fuel topic is now
    null until measured (≥ 50 mi), matching the gauge feed, so neither HA nor the Dial
    shows the 15 mpg prior as data. Power (6–36 V terminal or USB-C) is undecided. It,
    the button GPIO and the panel colour settings stay UNVERIFIED until bring-up
    (`docs/hardware/m5dial.md`).
57\. **2026-12-13 — Kennel alarm in bigair; the Dial gets trip, battery, energy and kennel
    pages** (Dan's choices, #146). `kennel.py` decides. The alarm is armed only while
    **Dog aboard** is on (a Dial long press or an HA switch), a flag kept in
    `data/bigair/kennel_state.json`. Hot ≥ 80 °F (clears 78), cold ≤ 40 °F (clears 42).
    Armed with no reading for 30 min is `no_sensor`, so a dead sensor never reads as
    safe. It goes out on `bigair/kennel/state`. The Dial shows a red banner and chirps
    until a press silences it. HA sends a critical push, which only arrives while the
    van is online, so the buzzer is the local half. A long press does the page's
    action, and only asks bigair: `bigair/trip/reset` (plus an HA "Reset trip" button)
    and `bigair/kennel/armed`. A reset trip still restarts after a 30-min park. Every
    topic the Dial reads gets #56's two-arrivals freshness rule. No Influx change: the
    alarm isn't recorded as history.
58\. **2026-12-14 — The Dial's home page is Range** (Dan's request, #148; amends #56's
    "goes back to Fuel"). Kennel is one click clockwise and Fuel one click
    counter-clockwise: Range → Kennel → Battery → Energy → Trip → Economy → Fuel,
    wrapping. A short press and the 2-min idle return to Range.
59\. **2026-12-14 — Dog aboard at a glance: a ring, plus an engine-off prompt** (Dan's
    choice, #150). A ring round the Dial's edge on every page: green armed, grey unknown
    (the kennel topic isn't live, so a stale copy never reads as either), none off. The
    risky moment is walking away from a parked van with the dog in it and Dog aboard
    off. So when `ignition` goes on → off with Dog aboard known off, the Dial chirps
    once and asks "Dog aboard? hold to arm" for 60 s. The Dial owns this (in
    `bigair_feed.h`), because it's a prompt, not a decision: arming still goes through
    bigair.
60\. **2026-12-15 — Engine time to 100 % is learned, never from the datasheet** (Dan's
    request, #152). `charge_time.py`: time = the BMV's Ah below full ÷ (Orion output −
    expected loads). Solar is left out (engine alone). The Orion's record has no current,
    so its output is learned on the van during **bulk** only (battery + held loads −
    solar current; 30 min exponential mean, kept in `energy_state.json`), and the
    estimate reads `learning` until 5 min of bulk has been seen, not the 30 A rating.
    Expected loads are the 3 h time-weighted mean of energy.py's loads (≥ 30 min of it,
    no gap bridged). Loads at or above the Orion's output read `loads_exceed`, never a
    huge number. Known bias: the absorption tail near 100 % charges below bulk current,
    so the last few percent take longer than shown. HA (Van → House power), Grafana
    `bigair-energy` and the Dial's Battery page show it; Influx gets `engine_charge_s`,
    `orion_output_a` and `expected_loads_w` on `electrical,device=house`.
65\. **2026-12-17 — Interim heater fuel from the battery monitor, counted at the datasheet
    maximum** (Dan's choice, #137; until the heater node #160 measures it). `heater.py`
    opens a session only on a **glow-plug start** in the house load current: ≥ 4.5 A above
    the load of the previous 200 s, holding ≥ 4.0 A above it for 80–240 s. The fridge
    (Dan: the only other 1–2 A parked load) has a smaller start bump that lasts under a
    minute, so it never opens one. While open, fuel counts at **0.24 L/h (0.0634 gal/h)**,
    the top of the Air Top 2000 STC D's VERIFIED range, so the tank errs toward empty.
    Pauses under 30 min between restarts count. Drives (Orion charging, loads unknown)
    keep the session open but count nothing. A data gap ends it. Replayed over December
    2026 it gives 1.36× and 1.41× the two full-to-full shortfalls (3.39 and 1.40 gal), so
    about 0.045 gal/h was the real average, mid-range. Fridge-only days give 0. It goes
    into `heater_used_gal` (checkpointed like engine fuel, so late-confirmed fills split it
    at the pump time) and to `heater,method=bmv_estimate`. Misses: a heater started while
    driving or running when bigair starts is found at its next glow restart. Revisit the
    rate if more intervals keep landing near 1.4×, and drop it when #160 counts pump strokes.
66\. **2026-12-17 — InfluxDB 2.10, still InfluxQL** (supersedes the version in #3). The
    Compose image moved from 2.7.11 to 2.10.3 (Dependabot #156). The release notes list
    no change to what we use: DBRP mappings, the v1 `/query` endpoint or
    `influx auth create` (unchecked on the Pi until the first deploy). 2.9 hashes API
    tokens on first start, which is one-way: the tokens saved in `.env` keep working, but
    going back below 2.8 erases every token. To roll back, restore the `influx backup`
    from the restic snapshot taken before the upgrade instead of only changing the image
    tag. Take a fresh `sudo ./deploy/backup.sh` before the first start on 2.10.
67\. **2026-12-17 — Mosquitto logins and topic limits, switched on in two steps** (#19).
    Each MQTT client has its own login: `bigair`, `planner` (the Pi and the Mac copy),
    `homeassistant` and `dial`. `deploy/mosquitto/acl` gives each only the topics it
    uses: bigair owns `bigair/#` and writes HA discovery; HA and the Dial may write only
    the commands their buttons send; the planner only the briefing. Mosquitto drops a
    denied publish without telling the client, so `tests/test_mqtt_acl.py` checks the
    ACL against the topics in the code, the HA packages and the Dial firmware.
    Bootstrap generates the passwords into `deploy/.env` and writes the broker's files
    (`allow_anonymous`, the hashed password file, the ACL) to
    `deploy/volumes/mosquitto/auth/`, which `mosquitto.conf` includes. HA's login is
    entered in its UI and the Dial's needs a reflash, so they can't follow the `.env`
    in one step. `MQTT_ALLOW_ANONYMOUS=true` keeps clients without a login working, with
    full access, until the bootstrap's health check sees none for 24 h. Then it goes
    to `false`. Existing installs start at true, fresh ones at false. Kept boring: no
    TLS. The van Wi-Fi is WPA2 and the tailnet is encrypted, so passwords never cross
    an open network. The WiCAN isn't an MQTT client (Decision #33), so it has no login.
