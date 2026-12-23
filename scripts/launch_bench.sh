#!/usr/bin/env bash
# Launch-timing loop for Android apps (cold or warm).
#
# Records `am start -W` timings to <OUT_DIR>/summary.tsv and, when SPAN_TAG is set,
# captures the last JSON span report logged under that tag for each launch into
# <OUT_DIR>/spans/launch_<run>_<epoch_ms>.json.
#
# Usage:
#   PKG=com.example.app ACT=com.example.app.MainActivity OUT_DIR=data/baseline \
#     N=20 COOLDOWN=30 SPAN_TAG=PerfSpan scripts/launch_bench.sh
#
# Environment:
#   PKG         Android package name (required)
#   ACT         Activity class (optional; resolved from PKG if empty)
#   N           launches to collect (default 20)
#   COOLDOWN    seconds to idle after each launch, device cooling (default 30)
#   SETTLE      seconds after force-stop before launching (default 15)
#   WAIT_AFTER  seconds to wait before reading logcat spans (default 10; only with SPAN_TAG)
#   OUT_DIR     output folder (default ./perf-data/run-<epoch>)
#   SPAN_TAG    logcat tag that emits one JSON span report per launch (optional)
#   COLD        1 = force-stop before each launch (default 1); 0 = warm launches
#   ADB         adb binary (default adb; override for stubs or alternate SDK paths)
#
# Notes:
#   - `am start -W` stops at the first rendered frame. It does not measure "usable screen".
#     Use in-app span reports (nothing extra needed: set SPAN_TAG) for end-to-end timing.
#   - The script restores stay_on_while_plugged_in and screen_off_timeout on exit.
#   - It does not discard a warm-up launch; do that the same way for both variants and say so.
set -euo pipefail

ADB=${ADB:-adb}
PKG=${PKG:?Set PKG to the Android package name}
ACT=${ACT:-}
N=${N:-20}
COOLDOWN=${COOLDOWN:-30}
SETTLE=${SETTLE:-15}
WAIT_AFTER=${WAIT_AFTER:-10}
COLD=${COLD:-1}
SPAN_TAG=${SPAN_TAG:-}
OUT_DIR=${OUT_DIR:-./perf-data/run-$(date +%s)}

for var in N COOLDOWN SETTLE WAIT_AFTER COLD; do
  val=${!var}
  case "$val" in
    ''|*[!0-9]*)
      echo "error: $var must be a non-negative integer (got '$val')" >&2
      exit 2
      ;;
  esac
done
if [ "$N" -lt 1 ]; then
  echo "error: N must be >= 1" >&2
  exit 2
fi

if [ -z "$ACT" ]; then
  resolved=$("$ADB" shell cmd package resolve-activity --brief "$PKG" 2>/dev/null | tail -n 1 | tr -d '\r' || true)
  case "$resolved" in
    */*) ACT=${resolved#*/} ;;
    *)
      echo "error: could not resolve a launcher activity for $PKG; set ACT explicitly" >&2
      exit 2
      ;;
  esac
fi
COMPONENT="$PKG/$ACT"

ORIG_STAY_ON=$("$ADB" shell settings get global stay_on_while_plugged_in | tr -d '\r')
ORIG_SCREEN_TIMEOUT=$("$ADB" shell settings get system screen_off_timeout | tr -d '\r')

restore_setting() {
  # $1 = namespace, $2 = key, $3 = original value
  if [ "$3" = "null" ] || [ -z "$3" ]; then
    "$ADB" shell settings delete "$1" "$2" >/dev/null 2>&1 || true
  else
    "$ADB" shell settings put "$1" "$2" "$3" >/dev/null 2>&1 || true
  fi
}

cleanup() {
  restore_setting global stay_on_while_plugged_in "$ORIG_STAY_ON"
  restore_setting system screen_off_timeout "$ORIG_SCREEN_TIMEOUT"
}
trap cleanup EXIT

# Keep the screen on and unlocked for the whole run.
"$ADB" shell settings put global stay_on_while_plugged_in 7 >/dev/null
"$ADB" shell settings put system screen_off_timeout 2147483647 >/dev/null
"$ADB" shell input keyevent KEYCODE_WAKEUP >/dev/null 2>&1 || true
"$ADB" shell wm dismiss-keyguard >/dev/null 2>&1 || true

mkdir -p "$OUT_DIR"
SUMMARY="$OUT_DIR/summary.tsv"
printf 'run\tepoch_ms\tthis_time_ms\ttotal_time_ms\twait_time_ms\tstatus\tspan_file\n' > "$SUMMARY"
if [ -n "$SPAN_TAG" ]; then
  mkdir -p "$OUT_DIR/spans"
fi

echo "Benchmarking $COMPONENT x$N (cold=$COLD, cooldown=${COOLDOWN}s, span_tag=${SPAN_TAG:-off})"
echo "Output: $OUT_DIR"

for i in $(seq 1 "$N"); do
  if [ "$COLD" = "1" ]; then
    "$ADB" shell am force-stop "$PKG" >/dev/null
    sleep "$SETTLE"
  fi
  "$ADB" shell input keyevent KEYCODE_WAKEUP >/dev/null 2>&1 || true
  "$ADB" shell wm dismiss-keyguard >/dev/null 2>&1 || true
  if [ -n "$SPAN_TAG" ]; then
    "$ADB" logcat -c >/dev/null 2>&1 || true
  fi

  epoch_ms=$(( $(date +%s) * 1000 ))
  out=$("$ADB" shell am start -W -n "$COMPONENT" 2>&1 | tr -d '\r' || true)

  this_t=$(printf '%s\n' "$out" | awk -F': ' '/^ThisTime:/ {print $2; exit}')
  total_t=$(printf '%s\n' "$out" | awk -F': ' '/^TotalTime:/ {print $2; exit}')
  wait_t=$(printf '%s\n' "$out" | awk -F': ' '/^WaitTime:/ {print $2; exit}')
  status=$(printf '%s\n' "$out" | awk -F': ' '/^Status:/ {print $2; exit}')

  span_file=""
  if [ -n "$SPAN_TAG" ]; then
    sleep "$WAIT_AFTER"
    line=$("$ADB" logcat -d -s "$SPAN_TAG:V" 2>/dev/null | tr -d '\r' | sed -n 's/^[^{]*//p' | grep '^{' | tail -n 1 || true)
    if [ -n "$line" ]; then
      span_file="spans/launch_${i}_${epoch_ms}.json"
      printf '%s\n' "$line" > "$OUT_DIR/$span_file"
    fi
  fi

  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\n' \
    "$i" "$epoch_ms" "${this_t:-}" "${total_t:-}" "${wait_t:-}" "${status:-unknown}" "$span_file" >> "$SUMMARY"
  echo "launch $i/$N  TotalTime=${total_t:-?}ms  WaitTime=${wait_t:-?}ms  status=${status:-?}${span_file:+  span=$span_file}"

  if [ "$i" -lt "$N" ]; then
    sleep "$COOLDOWN"
  fi
done

echo "Done: $SUMMARY ($N launches)"