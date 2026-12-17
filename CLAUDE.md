# CLAUDE.md — BigAir

Van telemetry for a 2017 Mercedes Sprinter (W906, 170" wheelbase, 4x4, OM642
3.0 V6 diesel) fitted with a 47-gallon aftermarket tank. Goal: an accurate
fuel level, range and fuel economy the stock gauge can't give, plus a
long-term history of the van — on a dash display, in CarPlay via the Home
Assistant Companion app, and in Grafana. Everything runs **locally in the
van, offline**.

This file is the single project guide for humans and agents. `/name` refers
to a skill in `.claude/skills/`; each skill's behaviour is summarised where
it is referenced, so the rule stands without the skill.

## Top rules — read first

- **Always work in a git worktree.** Before any edit, check
  `git worktree list`; reuse one whose branch matches the task, otherwise
  `git worktree add .claude/worktrees/<issue>-<slug> -b <issue>-<slug>`
  (Claude Code: `EnterWorktree`). A `PreToolUse` hook
  (`.claude/hooks/require_worktree.py`) blocks Edit/Write on tracked files
  in the primary checkout — enter a worktree, don't route around it with a
  shell edit. Read-only work needs no worktree.
- **Never push to `main`.** Feature branch → PR → merge. PR body carries
  `Closes #N` (`Fixes #N` for bugs).
- **Label work in progress:** `gh issue edit <N> --add-label in-progress`
  plus a comment naming the branch.
- **Never invent a PID, DID, CAN ID, scaling or burn rate.** Every
  vehicle- or device-specific signal is **UNVERIFIED** until a scan or
  datasheet on *this* van/device confirms it and the evidence is recorded in
  `docs/pid-register.md` (`/pid-discovery`, `/can-sniffing`). Values from
  other vehicles — including other W906 engines — are leads, not facts.
- **This repo is public.** Never commit real GPS tracks, fill-up records,
  photos, receipts, VIN, Wi-Fi credentials or `secrets.yaml`. Real data lives
  on the Pi or in gitignored `data/`. Test data is synthetic.

### Judgment rules

- **Surface assumptions before building.** Underspecified → state the
  assumption you're proceeding on.
- **Genuinely ambiguous → ask. Trivially ambiguous → decide and add a line to
  `docs/decisions.md`.**
- **Push back when warranted.** A worse plan you were handed is still worse.
- **Prefer boring solutions.** The fuel number must be right after a power
  cut at a remote trailhead; reliability beats cleverness.
- **Touch only what you're asked to touch.** No drive-by refactors.
- **A wrong fuel number is worse than no number.** When inputs are stale or
  unverified, show "unknown/stale", never a confident guess.

## Architecture

```
 OBD-II port          Bluetooth          Bluetooth (BLE)             ESP32 nodes (ESPHome, future)
 ┌──────────┐        ┌──────────┐       ┌──────────────────┐        ┌───────────────────────┐
 │ WiCAN    │        │ XGPS160  │       │ Victron BMV-712, │        │ W-Bus heater (Webasto)│
 │ (OBD/PRO)│        │ → gpsd*  │       │ SmartSolar MPPT, │        │ INA228 load sensors   │
 └────┬─────┘        └────┬─────┘       │ Orion DC-DC      │        └──────────┬────────────┘
      │ MQTT              │ TCP 2947    └───┬──────────────┘                   │ MQTT
      ▼                   ▼                 │ Instant Readout → bigair         ▼
 ┌──────────────────────────────────────────┴──────────────────────────────────────────────────┐
 │ Raspberry Pi (Pi OS, Docker Compose, van Wi-Fi, no internet required)                       │
 │                                                                                             │
 │   Mosquitto ◄── all signals flow through MQTT ──► Home Assistant ── Companion app / CarPlay  │
 │      ▲  │                                         (display, notifications, user input)      │
 │      │  ▼                                                                                   │
 │   bigair services (Python): ingest → decode → fuel model, fill detection, GPS track, heater │
 │      │   publishes derived sensors (tank_gal, range_mi, mpg) to MQTT w/ HA discovery        │
 │      │   display server: renders the dash gauge frame ──── HTTP :8090 ───────┐              │
 │      ▼                                                                       │              │
 │   InfluxDB 2.10 ◄─ bigair is the only writer ──► Grafana (dashboards, Geomap)│              │
 └──────────────────────────────────────────────────────────────────────────────┼──────────────┘
                                                                                ▼
                                   Dash display: LilyGo T5 ePaper S3 PRO (eink-screen firmware)
```

\* gpsd and chrony run on the Pi host, not in Docker (Decision #28). The dash
display fetches a pre-rendered frame from bigair over the van Wi-Fi (Decision #29).
A second dash display, an M5Stack Dial on ESPHome, subscribes to bigair's MQTT
topics directly (Decision #56).

Principles:

- **MQTT is the backbone.** Every source publishes to Mosquitto; every
  consumer subscribes. ESPHome telemetry nodes publish to MQTT directly
  (Decision #23). bigair decodes the Victron devices' BLE broadcasts itself
  (Decision #45). The dash display fetches a frame from
  bigair's display server (Decision #29).
- **bigair is the single InfluxDB writer.** HA's InfluxDB integration is not
  used — its entity-shaped schema would fight ours. One writer, one schema.
- **Hardware isolation.** Only edge modules (`mqtt_io.py`, `influx_io.py`,
  `gps_logger.py`'s gpsd client, `google_io.py`, `eia_io.py`, `weather_io.py`, `victron_io.py` (all BLE),
  `planner_server.py`) touch the network or devices, and only
  `main.py` imports them. Logic modules (`fuel_model.py`, `fill_detect.py`,
  `heater.py`) take and return frozen dataclasses from `signals.py`, so they
  test without hardware.
- **Decode early, store clean.** Raw WiCAN JSON / NMEA / W-Bus → dataclass
  with units converted at the edge; unit is in every field name.
- **Timestamps are UTC** everywhere; convert to local only for display.
- **Derived state survives power loss.** The fuel model's state (gallons
  at last fill, gallons used since) is written to a local state file with an
  atomic write (temp file, `fsync`, rename) at least every 10 s while driving
  and immediately on every fill. That file is what bigair restores from. The
  retained MQTT copy is only for display: Mosquitto saves retained messages to
  disk on an interval, so it can't be the source of truth.
- **No business logic in `main.py`** or in HA YAML templates — HA displays
  and collects input; Python decides.

## Stack & tooling

| Concern | Tool |
|---|---|
| Dependencies | `uv` (`uv add` / `uv sync`; never `uv pip install`) |
| Language | Python 3.12+ (modern syntax) |
| MQTT | Mosquitto; `aiomqtt` client (added in M1) |
| Storage | InfluxDB 2.10, queried with **InfluxQL** via DBRP mapping (no Flux) |
| Dashboards | Grafana, provisioned from `grafana/provisioning/` |
| Home automation | Home Assistant Container, YAML packages in `homeassistant/packages/` |
| Embedded | ESPHome for the M5 Dial (`esphome/m5dial.yaml`, #144) and future sensor nodes (heater, loads); the dash display runs the eink-screen firmware (`~/src/eink-screen`, PlatformIO + epdiy) |
| GPS | `gpsd` on the Pi host (Debian package), reading the Bluetooth GPS via `/dev/rfcomm0` (Decision #28) |
| Lint / format / types | `ruff` (line length 100), `mypy --strict`, `yamllint` |
| Testing | `pytest`, `pytest-asyncio`, `pytest-cov` |
| Logging | `loguru` (never `print()` for operational output) |
| Deploy | Docker Compose on Raspberry Pi OS (`deploy/`) |

## Project structure

```
src/bigair/          # all Python; one small module per concern
  signals.py         #   frozen dataclasses shared by every module
  obd_decode.py      #   ELM327 responses → ObdSample (register signals only)
  wican_elm.py       #   edge: WiCAN ELM327 TCP poller (Decision #33)
  fuel_model.py      #   tank level, gallons used, range, mpg (Critical)
  state_file.py      #   atomic, fsync'd state file (fuel model's durable state)
  fill_detect.py     #   fill-up detection state machine (Critical)
  heater.py          #   Webasto fuel accounting (Critical)
  fuel_plan.py       #   fuel-stop planner: where/how much to fill on a route
  fuel_sources.py    #   route/station/price-trend decoders for the planner
  google_io.py / eia_io.py   # edges: Google Routes + Places, EIA prices (#71)
  route_weather.py   #   weather along the route: sampling, conditions at ETA (#75)
  trip_service.py    #   whole trip plan (fuel + weather) for CLI and planner page
  planner_server.py  #   edge: trip planner page + API, port 8092 (#75)
  weather_io.py      #   edge: Open-Meteo forecasts, NWS alerts
  gps_logger.py      #   gpsd TPV → GpsFix, track-point cadence
  gpsd_io.py         #   edge: gpsd JSON client
  poi.py / poi_near.py  # vault POI notes → Poi; POIs in reach of a planned route (#88)
  travel_rules.py / day_plan.py  # slow mode: rules, day budget, POI score, proposal (#90)
  destinations.py / dest_sources.py  # where next: candidates, ranking; iOverlander + public land (#91)
  chain.py           #   slow mode's days to a far destination: scored stops, layovers (#117)
  byways.py          #   scenic byway miles on a route; most scenic alternative (#100)
  claude_agent.py    #   Claude tool loop, spend ledger, proposals (#89)
  claude_tools.py / claude_service.py / claude_io.py  # planner tools + state; SDK edge
  telemetry.py / influxql_io.py  # ask the van: read-only InfluxQL checks; briefing schedule (#94)
  victron_ble.py     #   Victron Instant Readout decoder: AES-CTR + bit layouts (#109)
  victron_io.py      #   edge: BLE advertisements (Victron + BTHome) via bleak / BlueZ D-Bus (#109)
  electrical.py      #   latest Victron reading per device → MQTT state, Influx points (#109)
  energy.py          #   daily Wh by source and load, integrated on monotonic time (#113)
  bthome.py / climate.py  # BTHome decoder; kennel + bed temperature/humidity → MQTT state, Influx (#126)
  kennel.py          #   kennel temperature alarm, armed by Dog aboard (#146)
  mqtt_io.py / influx_io.py   # edges (M1)
  main.py            #   wiring only
tests/               # pytest, runs anywhere, no hardware
tests/fixtures/      # synthetic data with known-good answers (never real drives)
homeassistant/       # HA config: configuration.yaml + packages/*.yaml
grafana/provisioning/  # datasources/ and dashboards/*.json
deploy/              # docker-compose.yml, bootstrap.sh (Pi setup), host/ (systemd + gpsd config), mosquitto.conf, .env.example
                     #   mac/: planner copy + HA/Grafana relays on a Mac over Tailscale (#105)
                     #   backup.sh: nightly restic snapshot; the Mac pulls it (#111, docs/backup.md)
esphome/             # m5dial.yaml (second dash display, #144) + m5dial/bigair_feed.h (tested logic)
docs/                # pid-register.md, carplay.md, hardware notes; docs/archive/ dated
.claude/skills/      # domain skills (see Claude Code specifics)
```

## Common commands

```bash
uv sync                                         # install deps (run first)
uv run pytest                                   # all tests + coverage
uv run ruff check . && uv run ruff format --check . && uv run mypy src/
uv run yamllint homeassistant grafana deploy .github esphome   # config lint
uvx esphome config esphome/m5dial.yaml          # validate the M5 Dial (copy secrets.example.yaml first)
uv run bigair display --port 8090               # dash gauge server (preview: /api/display.png)
uv run bigair fuel-plan trip.json --tank-gal 40 --mpg 15   # fuel stops per reserve depth (docs/fuel-plan.md)
uv run bigair planner --port 8092                # trip planner page: fuel stops + weather on a map
docker compose -f deploy/docker-compose.yml config   # validate the stack
uvx --from shellcheck-py shellcheck -x deploy/*.sh   # lint shell scripts

# On the Pi (docs/hardware/pi-setup.md):
./deploy/bootstrap.sh       # idempotent install, secrets, start + provision the stack
sudo ./deploy/backup.sh     # run tonight's backup now (docs/backup.md)
```

All checks (tests, ruff check, ruff format, mypy, yamllint) must pass
before a PR.

## Data model (InfluxDB)

**Buckets.** `van_raw` — native-rate signals, 400-day retention.
`van_history` — infinite retention: 1-minute aggregates (Influx task, M1),
`track`, `fill_up`, `trip` and all event measurements.

**Units.** Fuel, distance and speed in US customary (`_gal`, `_mi`, `_mph`,
`_mpg`) because every human input (pump receipt, odometer) is US. Everything
else SI (`_c`, `_kpa`, `_v`, `_a`, `_w`, `_g_s`, `_ratio` for dimensionless, `_lph` only
where the raw source is litres). **Every field name ends in its unit.**

**Tags are low-cardinality only** (source, method, circuit, device). Never
tag with trip IDs, prices, coordinates or free text.

| Measurement | Bucket | Tags | Key fields |
|---|---|---|---|
| `engine` | raw | `source` (wican) | `rpm`, `coolant_temp_c`, `oil_temp_c`, `intake_air_temp_c`, `maf_g_s`, `faer_ratio`, `engine_load_pct`, `boost_kpa`, `fuel_rate_lph` |
| `vehicle` | raw | `source` | `speed_mph`, `odometer_mi`, `battery_v`, `ambient_temp_c` |
| `driver` | raw | `source` (wican, can) | `throttle_pct`, `cruise_active`, `cruise_set_mph`, `brake_active` |
| `fuel` | raw | `method` (fuel_rate, maf_faer, maf_fixed) | `tank_gal`, `engine_used_gal`, `heater_used_gal`, `range_mi`, `range_low_mi`, `range_high_mi` (band, #142), `mpg_rolling`, `mpg_instant_30s`, `fuel_rate_gph`, `stale`, `calibrating` |
| `heater` | raw | `method` (wbus_pulses, runtime_datasheet, current, bmv_estimate) | `running`, `power_level`, `pump_hz`, `fuel_gph`, `used_gal`; `bmv_estimate` (#137, interim): `running`, `fuel_gph` with each battery-monitor point |
| `electrical` | raw | `device` (bmv, mppt, dcdc, house) | `voltage_v`, `current_a`, `power_w`, `soc_pct`, `consumed_ah`, `time_to_go_s`, `alarm`, `aux_voltage_v`, `midpoint_voltage_v`, `temperature_c` (bmv); `pv_power_w`, `yield_today_wh`, `load_current_a` (mppt); `input_voltage_v`, `off_reason` (dcdc); `state`, `charger_error` (mppt, dcdc); `loads_w`, `alternator_w`, `estimated` (house: bigair's derived flows, #113); `engine_charge_s`, `orion_output_a`, `expected_loads_w` (house: engine time to 100 %, #152) |
| `climate` | raw | `location` (kennel, bed; cabin before 2026-12-12) | `temperature_c`, `humidity_pct`, `battery_pct`: one point per new BTHome reading, about once a minute at most per sensor (#126, #133) |
| `load` | raw | `circuit` (fan, webasto, lights, internet, inverter, pi) | `current_a`, `voltage_v`, `power_w` |
| `track` | history | `source` (gps_bt) | `lat`, `lon`, `alt_m`, `speed_mph`, `heading_deg`, `mpg_30s`, `grade_pct`, `hdop`, `trip_id` |
| `fill_up` | history | `source` (live, manual, historical), `fill_type` (full, partial), `status` (confirmed, pending, skipped) | `gallons`, `price_per_gal`, `total_cost`, `odometer_mi`, `lat`, `lon`, `tank_before_gal`, `tank_after_gal`, `mpg_since_full`, `fill_id` |
| `energy` | history | — | `solar_wh`, `alternator_wh`, `battery_in_wh`, `battery_out_wh`, `loads_wh`, `estimated_wh`: one point per local day, stamped at local midnight, rewritten as the day's running total (#113) |
| `trip` | history | — | `distance_mi`, `fuel_gal`, `mpg`, `duration_s`, `idle_s`, `cruise_share`, `brake_events`, `trip_id` |

Adding a signal: `/influx-schema` (update this table in the same PR).

## Testing

- **TDD for anything with logic:** failing test → implement → green → lint.
  Mandatory and Critical-tier for `fuel_model.py`, `fill_detect.py`,
  `heater.py`, the historical importer and any decoder/scaling function.
- **Tests run without hardware, network or a broker.** Logic modules take
  dataclasses; edges are mocked at the import site.
- **Fixtures are synthetic with known-good answers.**
  `tests/fixtures/drive_synthetic/` is a 1 Hz drive (idle, city, highway, a
  full fill-up, post-fill driving) generated by `generate.py` from a segment
  table; `expected.json` holds hand-derived tank, mpg and range values. A
  test regenerates the CSV and fails if it was hand-edited — change the
  generator, not the CSV.
- **Acceptance tests for unbuilt features are `xfail(strict=True)`** with
  the issue number in `reason`. When the feature lands they XPASS → fail →
  you remove the marker. Never delete one to get green.
- Config is tested too: Grafana JSON schema checks and yamllint run in CI.

## Risk tiers

A PR's tier is the highest tier of any file it touches.

| Tier | Files | Extra requirements |
|---|---|---|
| **Critical** | `fuel_model.py`, `fill_detect.py`, `heater.py`, Influx schema (Data model table, retention tasks) | TDD, fixture-based acceptance test, worked example in the PR body |
| **High** | decoders/scalings, `historical/`, `homeassistant/packages/fuel*.yaml`, `display_render.py` | Tests where logic exists; on-van verification noted before VERIFIED |
| **Standard** | other Python | Tests |
| **Low** | docs, dashboards, CI, skills | Lint |

## Agent workflow

- **One issue → one worktree → one branch → one PR.** Branch and worktree
  name: `<issue>-<slug>` (e.g. `12-fuel-integrator`).
- **Conventional commits**, small and frequent: `type(scope): summary`,
  types `feat fix docs test refactor ci chore deps`; scopes match modules or
  areas (`fuel`, `fill`, `gps`, `ha`, `grafana`, `esphome`, `heater`,
  `electrical`, `skills`). Reference the issue: `feat(fuel): integrate
  fuel rate (#12)`.
- **PRs use the template**; state the risk tier; Critical PRs include a
  worked numeric example.
- **Hardware-gated issues** (anything needing the real van) get the
  `needs-van` label and can't close until the on-van check is recorded.
- **Milestones live in `ROADMAP.md`**; M1+ tasks are GitHub issues labelled
  with their milestone (`M1`, …).

## Claude Code specifics

- **Skills** live in `.claude/skills/<name>/SKILL.md`; the harness lists
  them each session. Domain skills: `/pid-discovery`, `/can-sniffing`,
  `/fuel-model`, `/fill-up-events`, `/heater-accounting`, `/influx-schema`,
  `/grafana-dashboards`, `/home-assistant-config`, `/dash-display`,
  `/electrical`, `/historical-import`. Process skills: `/tdd`,
  `/pr-checklist`. Skills hold tribal knowledge and procedures that the code
  can't show — when code and skill disagree, the code wins and the skill
  gets fixed.
- **Memory is private; the repo is shared.** A gotcha another agent would
  need belongs in a skill or this file, not only in memory.

## Decisions

Dated and numbered, in `docs/decisions.md` — **read it before changing anything an entry covers**, and append new ones there (newest last; supersede an entry by adding one that names it). "Decision #N" in this file refers to that list.
