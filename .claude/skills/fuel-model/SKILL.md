---
name: fuel-model
description: The tank, gallons-used, range and mpg maths for the 47-gallon tank — integration rules, fuel-rate source fallback order for a diesel, rolling and instant mpg definitions, and calibration against pump receipts. TRIGGER when working on src/bigair/fuel_model.py, tests/test_fuel_model*.py, the drive_synthetic fixture, range/mpg sensors in Home Assistant, or anything that changes how gallons are counted. DO NOT trigger for fill-up detection or prompting (use /fill-up-events) or heater burn rates (use /heater-accounting), except where they feed the tank equation.
---

# Fuel model

Critical tier. TDD only, against `tests/fixtures/drive_synthetic/`. If you
change a definition here, change `expected.json` (hand-derived) and the
generator in the same PR, and include a worked example in the PR body.

## The equation

```
tank_gal = gal_after_last_fill − engine_used_gal − heater_used_gal
           (both "used" terms counted since the last fill event)

gal_after_last_fill = capacity_gal                    if the last fill was "full"
                    = tank_before_gal + fill_gallons  if "partial"
range_mi = max(tank_gal, 0) × mpg_rolling
```

- `capacity_gal` = **47.0 nominal**. Usable capacity is UNVERIFIED. Tanks
  rarely match the label, and pump shutoff varies about ±0.5 gal.
  Calibration (below) estimates it over time, so keep it a config value.
- Partial fills chain error forward until the next full fill. Show the
  "since last full" age in HA.
- `tank_gal` is never displayed confidently when its inputs are stale. If
  the fuel-rate source has been missing for more than 60 s with the ignition
  on, publish `stale=true`.

## Fuel-rate sources (diesel), in order

Use the first one that is **VERIFIED** in `docs/pid-register.md`. Tag the
`fuel` measurement with `method`.

| # | `method` | Formula | Notes |
|---|---|---|---|
| 1 | `fuel_rate` | PID `5E` L/h → gph = L/h ÷ 3.785411784 | Best if present. Absent on EU W906 scans. |
| 2 | `injection_qty` | mg/stroke × rpm/2 × cylinders × 60 ÷ ρ | Needs a Mercedes DID. None known for OM642. |
| 3 | `maf_faer` | fuel_g_s = MAF_g_s × φ ÷ AFR_st; gph = fuel_g_s × 3600 ÷ (ρ_g_L × 3.785411784) | φ = FAER (PID `24`). Diesel AFR_st ≈ 14.5. |
| 4 | `maf_fixed` | as #3 with a fixed φ | **Poor.** Diesels run lean at a load-dependent AFR. Last resort, and only with calibration. |

Assumed constants, documented and corrected by calibration: ULSD density
ρ = 840 g/L (seasonal range is about 820–850), and AFR_st = 14.5. They
belong in one constants block, never as magic numbers.

## Integration rules

- **Δt comes from the monotonic clock** the edge stamps on each sample
  (`ObdSample.mono_s`, #107), never the wall clock. The Pi has no RTC battery:
  after a power-off it boots behind and chrony steps the clock forward at the GPS
  fix. On 2026-11-26 a 6.55-day step at 18 mph was booked as a "gap" of about
  169 gal. Duplicates and ordering are judged on monotonic time too. Wall time is
  only for timestamps.
- **No gap estimate over 1 h** (`MAX_GAP_ESTIMATE_S`): log it and count nothing.
- **Trapezoidal** between consecutive samples when Δt ≤ 5 s.
- Gap > 5 s with the ignition on: don't bridge with the last rate. Estimate
  `gap_gal = gap_distance_mi ÷ mpg_rolling` (GPS distance), add it to
  `engine_used_gal`, and count it in a separate `gap_gal` field so its share
  is visible.
- Ignition off → engine rate 0. Heater fuel continues (`/heater-accounting`).
- Negative or absurd rates (> 40 gph) → drop the sample and log a warning.
- A sample with the ignition on but **no** rate (ECU didn't answer) doesn't
  move the integration baseline, so the next valid sample is integrated
  normally if it's within 5 s, or treated as a gap if not. Stale after 60 s
  without a valid rate.
- Gap estimates stay out of the mpg windows (rolling and instant), so an
  estimate never feeds back into the mpg it was made with. They still count
  in `engine_used_gal`.
- State (`gal_after_last_fill`, `engine_used_gal`, `heater_used_gal`, last
  fill metadata) goes to a local state file with an atomic write (temp file,
  `fsync`, rename): at least every 10 s while driving and immediately on every
  fill. At most 10 s of fuel is lost on a power cut. Never rely on retained
  MQTT for this. Mosquitto saves retained messages to disk on an interval, so
  a power cut can roll the tank back by the whole interval.

## Fills (`apply_fill`)

- Only `confirmed` fills touch the tank. A `fill_id` that was already
  applied is a no-op, so a re-delivered MQTT message is harmless. A partial
  fill with no gallons is ignored, with a warning.
- A fill is applied **as of `fill.ts`**: the model keeps a 24 h counter
  history (every 10 s and at every park), so fuel burned between the pump
  and Dan's late answer still counts against the new fill. The history is
  not persisted. A fill older than the history is applied "now", with a
  warning.
- Partial fill: tank = max(tank_before, 0) + gallons, capped at capacity
  with a warning. The overfill means the model drifted, and the next full
  fill corrects it.
- `miles_since_full` counts all miles, including gap miles, since the last
  full fill. `None` means no known full fill to start from (installed after
  a partial), so the next full fill gives no `mpg_since_full`.
- `FuelModel.last_fill` holds `tank_before_gal`, `tank_after_gal` and
  `mpg_since_full` for the `fill_up` record.
- Provisional application while a fill is `pending` (`tank_estimated`,
  `/fill-up-events`) is not built yet. It lands with the prompt flow (#11).

## Durable state

`FuelModel.snapshot()` / `from_snapshot()` round-trip the state and the
rolling window as JSON. `bigair.state_file` writes them atomically (temp
file, fsync, rename, fsync the directory); `StateSaver` writes on change, at
most every 10 s, or immediately with `force=True` (fills). A missing file
means a fresh install: the tank is unknown until a full fill is logged. A
corrupt file raises `StateFileError`, so the caller shows unknown, never a
guess. After a restore, the first sample is a new baseline: there's no
integration across the downtime.

## mpg definitions

- **`mpg_instant_30s`**: Σdistance ÷ Σengine fuel over the trailing 30 s.
  It is `None` when distance < 0.05 mi in the window (idle or parked).
  Capped at 50.0, because overrun fuel cut gives near-zero fuel. Used for
  the Geomap and the throttle-vs-mpg views.
- **`mpg_rolling`**: distance ÷ engine fuel over the most recent **150 mi of
  driving**, a distance window that does **not** reset at fills. Below 50 mi
  of history (fresh install), use the latest full-to-full mpg, else a
  configured prior. Heater fuel is excluded because it doesn't move the van.
  Idle fuel is included (it's engine fuel spent on the trip). The window is
  kept as 1 mi chunks with the oldest one pro-rated. Distance is integrated
  from `speed_mph` until #23 picks the distance source.
- **`mpg_since_full`** (true mpg, on a full fill only): miles since the
  previous full fill ÷ Σ pump gallons of every fill in that interval,
  partials included. It's written on the `fill_up` point.

## Range band (#142, Decision #55)

`range_band_mi` = (tank × p10, tank × p90) of measured driving mpg over windows
as long as `range_mi`, clamped to 25–300 mi. The history is a separate 3,000 mi
deque of 10 mi chunks, fed by the same measured steps as `mpg_rolling` (gap
estimates excluded) and kept in the state file under `history`; an old snapshot
without it restores empty. Rules:

- **Unknown (`None`) until the closed chunks cover 3 windows.** Never a guess.
- **The band always contains `range_mi`**: each end is widened to the centre
  if the spread doesn't reach it (centre comes from the 150 mi rolling mpg).
- Capping the window at 300 mi errs wide near full, because longer windows
  vary less.
- Like `range_mi`, it ignores heater fuel until #137.
- `bigair seed-range-history` fills an **empty** history once from `van_raw`
  (minutes with ≥ 40 OBD samples only). Stop the bigair service first: it owns
  the state file. Worked examples: `tests/test_range_band.py`.

## Calibration against pump receipts

**Status (2026-12-03, #130):** `5E` is VERIFIED from three full-to-full intervals
(pooled pump/model 1.016; per-interval numbers in `docs/pid-register.md`), so
`ServiceConfig.fuel_rate_verified` defaults to True and nothing is flagged
`calibrating`. The k-factor learning below isn't built yet: k = 1.0. A single
interval swings ±10 % with how full each "full" was, so judge k on pooled intervals.
A new method (MAF × FAER, #18) starts unverified, flagged `calibrating` again.

For each full-to-full interval of at least 100 mi:

```
r = pump_gal_total ÷ (engine_used_gal_raw + heater_used_gal_raw)
```

- Keep `k_method` = the median of the last 5 `r` values for the active
  method. Apply it as `engine_used_gal = raw × k_method`.
- Alarm if `r` is outside 0.85–1.15 for the `fuel_rate` method, which
  suggests the PID is wrong or the method changed. MAF methods can need a
  larger k at first.
- When the heater ran for a meaningful share of an interval, solve
  `pump = k_e·E + k_h·H` jointly over recent intervals (`/heater-accounting`).
- Historical fills (`source=historical`) give a pre-install baseline mpg. Use
  it as the initial prior, not as calibration of the live sensors.

## Worked example (matches the fixture)

Last full fill puts the tank at 47.0 gal. Drive 105 mi using 7.05 gal:
idle 0.05, city 1.2, highway 4.2, idle 0.1, rural 1.5.

- `tank_gal` = 39.95, `mpg_rolling` = 105 ÷ 7.05 = 14.894, `range_mi` ≈ 595.0
- Full fill of 7.05 gal → `mpg_since_full` = 14.894, tank back to 47.0
- Drive 10 mi on 0.7 gal → `tank_gal` = 46.3, `mpg_rolling` (150 mi window
  holds all 115 mi) = 115 ÷ 7.75 = 14.839, `range_mi` ≈ 687.0
