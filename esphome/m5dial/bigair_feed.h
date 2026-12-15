// What the M5 Dial shows, decided from bigair's MQTT feed (#144).
//
// Kept out of the YAML lambdas so it is tested (tests/dial/test_feed.cpp) and
// so "a wrong fuel number is worse than no number" lives in one place.
//
// Freshness: bigair publishes bigair/fuel/state every 5 s, retained. A retained
// copy outlives bigair, so one message proves nothing: a number is shown only
// while the message before the latest arrived within kFreshMs. On (re)connect the
// retained copy alone never shows; the next live one (≤ 5 s later) does.
#pragma once

#include <cmath>
#include <cstdint>
#include <cstdio>
#include <string>

namespace bigair {

constexpr uint32_t kFreshMs = 15000;  // two 5 s publishes, plus slack

enum class Status { OK, OFFLINE, STALE, NO_DATA, FILL_PENDING };

struct FuelFeed {
  float tank_gal = NAN;
  float range_mi = NAN;
  float range_low_mi = NAN;
  float range_high_mi = NAN;
  float mpg_rolling = NAN;
  float mpg_instant_30s = NAN;
  float mpg_since_full = NAN;
  bool stale = true;  // bigair's own judgement (e.g. no OBD while moving)
  bool fill_pending = false;
  bool bigair_online = false;  // bigair/status: "online" / LWT "offline"
  bool mqtt_connected = false;
  uint32_t last_ms = 0;  // arrival times, millis(); 0 = none
  uint32_t prev_ms = 0;

  void on_message(uint32_t now) {
    prev_ms = last_ms;
    last_ms = now == 0 ? 1 : now;
  }

  void on_disconnect() {
    mqtt_connected = false;
    last_ms = prev_ms = 0;
  }

  // Arrival-based only: nothing here trusts the payload's own timestamp, which is
  // the last OBD sample's time and stays old while parked.
  bool arriving(uint32_t now) const {
    return mqtt_connected && bigair_online && prev_ms != 0 && now - prev_ms < kFreshMs;
  }

  // Numbers are shown only when bigair is live and says they are current.
  bool fresh(uint32_t now) const { return arriving(now) && !stale; }

  Status status(uint32_t now) const {
    if (!mqtt_connected || !bigair_online) return Status::OFFLINE;
    if (!fresh(now)) return Status::STALE;
    if (std::isnan(tank_gal)) return Status::NO_DATA;
    if (fill_pending) return Status::FILL_PENDING;
    return Status::OK;
  }
};

inline const char *status_text(Status s) {
  switch (s) {
    case Status::OFFLINE: return "OFFLINE";
    case Status::STALE: return "STALE";
    case Status::NO_DATA: return "NO FUEL DATA";
    case Status::FILL_PENDING: return "FILL PENDING";
    default: return "";
  }
}

// "--" whenever the value is unknown or not fresh: never a frozen number.
inline std::string fmt(float v, int decimals, bool show) {
  if (!show || std::isnan(v)) return "--";
  char buf[16];
  std::snprintf(buf, sizeof buf, "%.*f", decimals, static_cast<double>(v));
  return buf;
}

// Gallons to fill (#139): capacity − tank, never negative (the model can sit a
// little above capacity after a full fill).
inline float to_fill_gal(float capacity_gal, float tank_gal) {
  if (std::isnan(tank_gal)) return NAN;
  float v = capacity_gal - tank_gal;
  return v < 0 ? 0 : v;
}

// "380-455 mi", or "--" until bigair has enough history for a band (#142).
inline std::string fmt_band(float low, float high, bool show) {
  if (!show || std::isnan(low) || std::isnan(high)) return "-- mi";
  return fmt(low, 0, true) + "-" + fmt(high, 0, true) + " mi";
}

// --- the other topics (#146) ----------------------------------------------------
//
// Every bigair topic is published by the same 5 s loop and retained, so each gets
// the fuel feed's rule: shown only while the message before the latest arrived
// within kFreshMs, with MQTT up and bigair online.

struct Arrivals {
  uint32_t last_ms = 0;
  uint32_t prev_ms = 0;
  void on_message(uint32_t now) {
    prev_ms = last_ms;
    last_ms = now == 0 ? 1 : now;
  }
  void reset() { last_ms = prev_ms = 0; }
  bool recent(uint32_t now) const { return prev_ms != 0 && now - prev_ms < kFreshMs; }
};

inline bool live(const FuelFeed &link, const Arrivals &a, uint32_t now) {
  return link.mqtt_connected && link.bigair_online && a.recent(now);
}

struct TripFeed {  // bigair/van/state
  float trip_mi = NAN, trip_gal = NAN, trip_mpg = NAN;
  Arrivals arr;
};

struct PowerFeed {  // bigair/electrical/state; bigair nulls a device silent for 2 min
  float soc_pct = NAN, power_w = NAN, time_to_go_min = NAN;
  float solar_today_wh = NAN, loads_today_wh = NAN, alternator_today_wh = NAN;
  float engine_charge_min = NAN;  // #152: engine alone to 100 %, after expected loads
  std::string engine_charge_status;  // ok, full, learning, no_loads, loads_exceed, unknown
  Arrivals arr;
};

enum class KennelAlarm { kNone, kHot, kCold, kNoSensor };  // NONE, HOT are macros in ESP-IDF

inline KennelAlarm parse_alarm(const char *s) {
  if (s == nullptr) return KennelAlarm::kNone;
  std::string v(s);
  if (v == "hot") return KennelAlarm::kHot;
  if (v == "cold") return KennelAlarm::kCold;
  if (v == "no_sensor") return KennelAlarm::kNoSensor;
  return KennelAlarm::kNone;
}

struct KennelFeed {
  float temp_c = NAN, humidity_pct = NAN;  // bigair/climate/state
  Arrivals climate_arr;
  bool armed = false;  // bigair/kennel/state: bigair decides the alarm
  KennelAlarm alarm = KennelAlarm::kNone;
  float alarm_temp_c = NAN;
  Arrivals kennel_arr;
  KennelAlarm acked = KennelAlarm::kNone;  // silenced by a press until it clears or changes

  // The alarm as the Dial may show it: unknown (NONE) unless the kennel topic is live.
  KennelAlarm active(const FuelFeed &link, uint32_t now) const {
    return live(link, kennel_arr, now) ? alarm : KennelAlarm::kNone;
  }
  void on_alarm(KennelAlarm a) {
    if (a != alarm) acked = KennelAlarm::kNone;  // a new or changed alarm sounds again
    alarm = a;
  }
  bool should_beep(const FuelFeed &link, uint32_t now) const {
    KennelAlarm a = active(link, now);
    return a != KennelAlarm::kNone && a != acked;
  }
  void ack() { acked = alarm; }
};

inline float c_to_f(float c) { return std::isnan(c) ? NAN : c * 9.0f / 5.0f + 32.0f; }

inline std::string banner_text(const KennelFeed &k, const FuelFeed &link, uint32_t now) {
  switch (k.active(link, now)) {
    case KennelAlarm::kHot: return "KENNEL HOT\n" + fmt(c_to_f(k.alarm_temp_c), 0, true) + "°F";
    case KennelAlarm::kCold: return "KENNEL COLD\n" + fmt(c_to_f(k.alarm_temp_c), 0, true) + "°F";
    case KennelAlarm::kNoSensor: return "KENNEL\nSENSOR SILENT";
    default: return "";
  }
}

// "+120 W" charging, "-35 W" discharging (Victron's sign).
inline std::string fmt_watts(float w, bool show) {
  if (!show || std::isnan(w)) return "-- W";
  int v = static_cast<int>(std::lround(w));
  return (v > 0 ? "+" : "") + std::to_string(v) + " W";
}

// Time to go: "45 min", "5h 12m", "3d 0h".
inline std::string fmt_duration_min(float minutes, bool show) {
  if (!show || std::isnan(minutes) || minutes < 0) return "--";
  long m = std::lround(minutes);
  if (m < 60) return std::to_string(m) + " min";
  if (m < 48 * 60) return std::to_string(m / 60) + "h " + std::to_string(m % 60) + "m";
  return std::to_string(m / 1440) + "d " + std::to_string((m % 1440) / 60) + "h";
}

// Engine to 100 % (#152): "engine 2h 23m", "engine: full", "engine: loads > charge".
inline std::string fmt_engine_charge(float minutes, const std::string &status, bool show) {
  if (show && status == "full") return "engine: full";
  if (show && status == "loads_exceed") return "engine: loads > charge";
  if (show && status == "learning") return "engine: learning";
  return "engine " + fmt_duration_min(minutes, show);
}

// "292 Wh", "1.23 kWh".
inline std::string fmt_energy(float wh, bool show) {
  if (!show || std::isnan(wh)) return "-- Wh";
  if (std::fabs(wh) < 1000) return fmt(wh, 0, true) + " Wh";
  return fmt(wh / 1000.0f, 2, true) + " kWh";
}

// --- Dog aboard at a glance (#150) ---------------------------------------------

// The ring round the screen edge: green armed, grey unknown, none off. Unknown
// whenever the kennel topic isn't live, so a stale copy never reads as either.
enum class DogRing { kOff, kArmed, kUnknown };

inline DogRing dog_ring(const KennelFeed &k, const FuelFeed &link, uint32_t now) {
  if (!live(link, k.kennel_arr, now)) return DogRing::kUnknown;
  return k.armed ? DogRing::kArmed : DogRing::kOff;
}

// "Dog aboard? hold to arm" for a minute after the engine stops with Dog aboard
// known to be off: the moment a dog could be left in the van unwatched.
constexpr uint32_t kPromptMs = 60000;

struct DogPrompt {
  int last_ignition = -1;  // bigair/van/state ignition: 1 on, 0 off, -1 unknown
  bool active = false;
  uint32_t start_ms = 0;

  // Every van/state message. True when the prompt starts (the caller chirps once).
  // Only an on → off change starts it: a restart while parked never does.
  bool on_ignition(int ignition, DogRing ring, uint32_t now) {
    bool start = last_ignition == 1 && ignition == 0 && ring == DogRing::kOff;
    if (ignition != -1) last_ignition = ignition;
    if (start) {
      active = true;
      start_ms = now;
    }
    return start;
  }
  bool showing(DogRing ring, uint32_t now) const {
    return active && now - start_ms < kPromptMs && ring == DogRing::kOff;
  }
  void dismiss() { active = false; }
};

// The Dial's one feed. Defined here, not as an ESPHome `globals:` entry, because
// ESPHome declares globals before it includes this header.
inline FuelFeed feed;
inline TripFeed trip;
inline PowerFeed power;
inline KennelFeed kennel;
inline DogPrompt dog_prompt;

}  // namespace bigair
