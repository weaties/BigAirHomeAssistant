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

  // --- other topics (#146) ---
  FuelFeed link = live();
  Arrivals a;
  a.on_message(1000);
  CHECK(!bigair::live(link, a, 1000));  // retained copy alone
  a.on_message(6000);
  CHECK(bigair::live(link, a, 6000));
  CHECK(!bigair::live(link, a, 21000));  // stopped arriving
  link.bigair_online = false;
  CHECK(!bigair::live(link, a, 6000));  // LWT
  link.bigair_online = true;
  a.reset();
  CHECK(!bigair::live(link, a, 6000));

  // Kennel alarm: shown only while the kennel topic is live; a press silences it
  // until it clears or changes kind.
  KennelFeed k;
  k.kennel_arr.on_message(1000);
  k.kennel_arr.on_message(6000);
  k.on_alarm(parse_alarm("hot"));
  k.alarm_temp_c = 28.0f;  // 82.4 °F
  CHECK(k.active(link, 6000) == KennelAlarm::kHot);
  CHECK(k.should_beep(link, 6000));
  CHECK(banner_text(k, link, 6000) == "KENNEL HOT\n82°F");
  k.ack();
  CHECK(!k.should_beep(link, 6000));
  CHECK(banner_text(k, link, 6000) == "KENNEL HOT\n82°F");  // still shown, just quiet
  k.on_alarm(parse_alarm("no_sensor"));  // changed kind: sounds again
  CHECK(k.should_beep(link, 6000));
  CHECK(banner_text(k, link, 6000) == "KENNEL\nSENSOR SILENT");
  k.on_alarm(parse_alarm(nullptr));  // cleared
  CHECK(!k.should_beep(link, 6000));
  CHECK(banner_text(k, link, 6000).empty());
  k.on_alarm(parse_alarm("cold"));  // a new alarm after clearing sounds even if acked before
  k.ack();
  k.on_alarm(parse_alarm(nullptr));
  k.on_alarm(parse_alarm("cold"));
  CHECK(k.should_beep(link, 6000));
  CHECK(!k.should_beep(link, 30000));  // kennel topic gone stale: unknown, not "alarm"
  CHECK(parse_alarm("bogus") == KennelAlarm::kNone);

  // Formatting.
  CHECK(fmt(c_to_f(8.5f), 0, true) == "47");
  CHECK(std::isnan(c_to_f(NAN)));
  CHECK(fmt_watts(-34.5f, true) == "-35 W");  // lround: half away from zero
  CHECK(fmt_watts(120.2f, true) == "+120 W");
  CHECK(fmt_watts(0.2f, true) == "0 W");
  CHECK(fmt_watts(12.0f, false) == "-- W");
  CHECK(fmt_duration_min(45, true) == "45 min");
  CHECK(fmt_duration_min(312, true) == "5h 12m");
  CHECK(fmt_duration_min(4322, true) == "3d 0h");
  CHECK(fmt_duration_min(NAN, true) == "--");
  CHECK(fmt_duration_min(100, false) == "--");
  CHECK(fmt_engine_charge(143, "ok", true) == "engine 2h 23m");
  CHECK(fmt_engine_charge(0, "full", true) == "engine: full");
  CHECK(fmt_engine_charge(NAN, "loads_exceed", true) == "engine: loads > charge");
  CHECK(fmt_engine_charge(NAN, "learning", true) == "engine: learning");
  CHECK(fmt_engine_charge(NAN, "unknown", true) == "engine --");
  CHECK(fmt_engine_charge(143, "ok", false) == "engine --");
  CHECK(fmt_engine_charge(0, "full", false) == "engine --");
  CHECK(fmt_energy(292.2f, true) == "292 Wh");
  CHECK(fmt_energy(1234.0f, true) == "1.23 kWh");
  CHECK(fmt_energy(NAN, true) == "-- Wh");

  // --- Dog aboard at a glance (#150) ---
  {
    FuelFeed l = live();
    KennelFeed kf;
    CHECK(dog_ring(kf, l, 1000) == DogRing::kUnknown);  // nothing heard yet
    kf.kennel_arr.on_message(1000);
    kf.kennel_arr.on_message(6000);
    CHECK(dog_ring(kf, l, 6000) == DogRing::kOff);
    kf.armed = true;
    CHECK(dog_ring(kf, l, 6000) == DogRing::kArmed);
    CHECK(dog_ring(kf, l, 30000) == DogRing::kUnknown);  // topic gone stale
    l.bigair_online = false;
    CHECK(dog_ring(kf, l, 6000) == DogRing::kUnknown);  // LWT

    DogPrompt p;
    CHECK(!p.on_ignition(0, DogRing::kOff, 1000));  // first message: engine already off
    CHECK(!p.showing(DogRing::kOff, 1000));
    CHECK(!p.on_ignition(1, DogRing::kOff, 2000));
    CHECK(p.on_ignition(0, DogRing::kOff, 3000));  // on → off, dog off: prompt + chirp
    CHECK(p.showing(DogRing::kOff, 3000));
    CHECK(p.showing(DogRing::kOff, 62999));
    CHECK(!p.showing(DogRing::kOff, 63000));  // a minute later it goes
    CHECK(!p.on_ignition(0, DogRing::kOff, 64000));  // staying off doesn't restart it

    p = DogPrompt();
    p.on_ignition(1, DogRing::kOff, 1000);
    p.on_ignition(0, DogRing::kOff, 2000);
    CHECK(!p.showing(DogRing::kArmed, 3000));  // armed meanwhile: gone
    p.dismiss();
    CHECK(!p.showing(DogRing::kOff, 3000));

    p = DogPrompt();
    p.on_ignition(1, DogRing::kArmed, 1000);
    CHECK(!p.on_ignition(0, DogRing::kArmed, 2000));  // already armed: no prompt
    p = DogPrompt();
    p.on_ignition(1, DogRing::kUnknown, 1000);
    CHECK(!p.on_ignition(0, DogRing::kUnknown, 2000));  // unknown: don't nag on a guess
    p = DogPrompt();
    p.on_ignition(1, DogRing::kOff, 1000);
    p.on_ignition(-1, DogRing::kOff, 2000);  // bigair restarted: ignition unknown
    CHECK(p.on_ignition(0, DogRing::kOff, 3000));  // the real engine-off still counts
  }

  if (failures == 0) std::printf("ok\n");
  return failures == 0 ? 0 : 1;
}
