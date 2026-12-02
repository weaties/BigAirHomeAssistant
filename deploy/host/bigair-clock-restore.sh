#!/bin/sh
# Restore the clock from fake-hwclock's saved time, forward only (#22, Decision #53).
#
# Debian's `fake-hwclock load` (0.14) sets the saved time unconditionally with its
# default FORCE=false. On a warm reboot, with the RTC still holding good time, that
# would drag the clock back up to an hour (seen on the Pi 2026-12-02). This only ever
# moves the clock forward.
#
# Usage: bigair-clock-restore.sh [saved-file]   DRY_RUN=1 prints instead of setting.
set -u
file="${1:-/etc/fake-hwclock.data}"
[ -r "$file" ] || { echo "no saved time in $file"; exit 0; }
saved="$(date -u -d "$(cat "$file")" +%s 2>/dev/null)" || {
  echo "unreadable saved time in $file"
  exit 0
}
now="$(date -u +%s)"
if [ "$saved" -le "$now" ]; then
  echo "clock $(date -u +'%F %T') UTC is not behind the saved time; leaving it"
  exit 0
fi
if [ "${DRY_RUN:-0}" = 1 ]; then
  echo "would set the clock forward $((saved - now)) s to $(date -u -d "@$saved" +'%F %T') UTC"
else
  date -u -s "@$saved" >/dev/null && echo "clock set forward $((saved - now)) s to the saved time"
fi
