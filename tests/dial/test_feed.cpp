// Unit test for esphome/m5dial/bigair_feed.h (#144); built and run by tests/test_dial_firmware.py.
#include "bigair_feed.h"

#include <cstdio>
#include <cstring>

static int failures = 0;
#define CHECK(cond)                                              \
  do {                                                           \
    if (!(cond)) {                                               \
      std::printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond); \
      ++failures;                                                \
    }                                                            \
  } while (0)

using namespace bigair;

static FuelFeed live() {
  FuelFeed f;
  f.mqtt_connected = true;
  f.bigair_online = true;
  f.stale = false;
  f.tank_gal = 31.24f;
  return f;
}

int main() {
  // The retained copy alone, as delivered on subscribe, never shows a number.
  FuelFeed f = live();
  f.on_message(100000);
  CHECK(!f.fresh(100000));
  CHECK(f.status(100000) == Status::STALE);
  // The next live publish, 5 s later, does.
  f.on_message(105000);
  CHECK(f.fresh(105000));
  CHECK(f.status(105000) == Status::OK);
  CHECK(fmt(f.tank_gal, 1, f.fresh(105000)) == "31.2");
  // Publishes stop (bigair hung, Wi-Fi gone): dashes within 15 s of the earlier one.
  CHECK(f.fresh(114000));
  CHECK(!f.fresh(115000));
  CHECK(fmt(f.tank_gal, 1, f.fresh(115000)) == "--");

  // bigair's LWT: offline at once, whatever arrived before.
  f.on_message(116000);
  f.on_message(121000);
  f.bigair_online = false;
  CHECK(f.status(121000) == Status::OFFLINE);
  CHECK(!f.fresh(121000));

  // bigair says stale (no OBD while moving): dashes, STALE.
  f = live();
  f.on_message(1000);
  f.on_message(6000);
  f.stale = true;
  CHECK(f.status(6000) == Status::STALE);
  CHECK(fmt(f.tank_gal, 1, f.fresh(6000)) == "--");

  // MQTT drops: forget arrivals, so a reconnect waits for two messages again.
  f = live();
  f.on_message(1000);
  f.on_message(6000);
  f.on_disconnect();
  CHECK(f.status(7000) == Status::OFFLINE);
  f.mqtt_connected = true;
  f.on_message(8000);  // retained copy on resubscribe
  CHECK(!f.fresh(8000));

  // millis() wraps after ~49.7 days: unsigned subtraction keeps working.
  f = live();
  f.on_message(0xFFFFF000u);
  f.on_message(0x00000800u);
  CHECK(f.fresh(0x00001000u));

  // Unknown tank (no fuel state yet): NO FUEL DATA, dashes.
  f = live();
  f.tank_gal = NAN;
  f.on_message(1000);
  f.on_message(6000);
  CHECK(f.status(6000) == Status::NO_DATA);
  CHECK(fmt(f.tank_gal, 1, f.fresh(6000)) == "--");

  // Fill pending shows over live numbers.
  f = live();
  f.fill_pending = true;
  f.on_message(1000);
  f.on_message(6000);
  CHECK(f.status(6000) == Status::FILL_PENDING);
  CHECK(std::strcmp(status_text(Status::FILL_PENDING), "FILL PENDING") == 0);
  CHECK(std::strcmp(status_text(Status::OK), "") == 0);

  // To fill: capacity − tank, floored at 0, unknown stays unknown.
  CHECK(fmt(to_fill_gal(47.0f, 31.24f), 1, true) == "15.8");
  CHECK(to_fill_gal(47.0f, 47.3f) == 0.0f);
  CHECK(std::isnan(to_fill_gal(47.0f, NAN)));

  // Range band: both ends or nothing.
  CHECK(fmt_band(380.4f, 455.6f, true) == "380-456 mi");
  CHECK(fmt_band(NAN, 455.6f, true) == "-- mi");
  CHECK(fmt_band(380.4f, 455.6f, false) == "-- mi");

  if (failures == 0) std::printf("ok\n");
  return failures == 0 ? 0 : 1;
}
