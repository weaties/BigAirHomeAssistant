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

// The Dial's one feed. Defined here, not as an ESPHome `globals:` entry, because
// ESPHome declares globals before it includes this header.
inline FuelFeed feed;

}  // namespace bigair
