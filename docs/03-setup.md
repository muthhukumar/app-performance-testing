# 3. Setup

Everything here is in service of one thing: making the only difference between baseline and
candidate the change you are testing.

## 3.1 The device lab

Use a **physical device** you can keep consistent across sessions. Record its exact identity in
the report: model, OS build, security patch, battery level/temperature, network.

| Setting | Why | How |
|---------|-----|-----|
| Stay awake while plugged in | No doze/screen-off delay | `adb shell settings put global stay_on_while_plugged_in 7` (script restores it) |
| Long screen timeout | Same | `adb shell settings put system screen_off_timeout 2147483647` |
| Wake + dismiss keyguard | Launches not delayed by lock screen | `adb shell input keyevent KEYCODE_WAKEUP; adb shell wm dismiss-keyguard` |
| Do Not Disturb | No heads-up/animations during a run | Device quick settings (restore afterwards) |
| Fixed brightness, auto-rotate off | Less frame variance | Device settings |
| Stable network | No changing TTFB between variants | Same Wi-Fi; record network or use airplane + local stub |
| Battery/temperature | Heat throttles CPU/GPU | Charge to comfortable level, cool down 30 s+ between launches; check `adb shell dumpsys battery \| grep temperature` (tenths of °C) |
| Background apps | Fewer CPU/memory competitors | Close them; keep the same set for both variants |
| No OS/app updates | Build changes mid-test ruin comparability | Turn off auto-updates during the session |

Run an occasional control: repeat the **baseline** measurement at the end of a session. If the
baseline itself drifted, your session conditions changed.

## 3.2 The build

- **Benchmark a release build** (minified with R8, resource shrinking on) signed like production.
  Debug builds are 2–10× slower and distort startup and frame timings.
- Keep **every other build flag identical** between baseline and candidate.
- Record a build identity: `appVersion`, `versionCode`, git commit, `buildId` in every report.
- Keep **install state identical**:
  - Fresh install + one discarded warm-up launch before collecting, or
  - Both variants installed the same way and warmed the same number of launches.
- Baseline profiles and ART compilation state change over the first launches. Decide how you
  handle it (e.g. always one warm-up launch) and do the same for both variants.
- Don't attach a debugger or profiler during a timing run; profiling adds overhead and changes
  timing. Use a separate profiling run for traces.

## 3.3 Pick a measurement tool

| Tool | Gives you | Use it for | Limits |
|------|-----------|------------|--------|
| `scripts/launch_bench.sh` (`adb shell am start -W`) | `ThisTime`, `TotalTime`, `WaitTime`, `Status` per launch | Fast A/B launch check on any app, no code changes | Stops at first frame; misses splash-to-usable time; no attribution |
| In-app span reports (JSON per launch) | Phase timings from `t0` to usable screen | Phase attribution and end-to-end comparisons | Needs instrumentation; span boundaries must stay identical across versions |
| Jetpack Macrobenchmark | `StartupTimingMetric` (cold/warm/hot), `FrameTimingMetric`, `TraceSectionMetric`, traces | Repeatable loops, UI jank, CI/nightly regression runs | Needs a `macrobenchmark` module and a profileable release build |
| Perfetto / `atrace` / Studio Profiler | Full timeline: CPU, threads, binder, disk, GC | Finding *where* inside a slow phase the time goes | Trace analysis, not an acceptance number |

Use **at least two**: `am start -W` or Macrobenchmark for the acceptance number, and spans/traces
to explain it. Add `reportFullyDrawn()` to the app if the first screen is not usable at first
frame so TTFD can be measured.

## 3.4 Span report format (recommended)

Write one JSON file per launch (`launch_<t0>.json`) with flat spans sharing one `t0`:

```json
{
  "flow": "cold_start",
  "appVersion": "1.2.3",
  "deviceModel": "SM-S911B",
  "osVersion": "16",
  "buildId": "git-abc1234",
  "t0": 1797958830967,
  "totalMs": 1187,
  "spans": [
    {"name": "app_oncreate", "start": 1797958830970, "end": 1797958831250, "durationMs": 280},
    {"name": "sdk_init", "start": 1797958830980, "end": null, "durationMs": null},
    {"name": "first_frame", "start": 1797958831400, "end": 1797958831620, "durationMs": 220},
    {"name": "fully_drawn", "start": 1797958831620, "end": 1797958832154, "durationMs": 534}
  ]
}
```

Rules for writing spans:

- `t0` is the monotonic timestamp at the start of the flow (process start / launch trigger).
- `totalMs` is the **user-visible end to end** (time until the screen is usable, i.e. fully drawn),
  not just the last span you happened to log.
- `durationMs = end - start` (same clock). Include `durationMs: null` and `end: null` when the
  span had not finished at capture time — never write `0` for an unfinished span.
- Keep span **names and boundaries stable** between the two versions. Mark instrumentation moves
  in the test plan.
- Spans may overlap (parallel work); the analyzer reports durations and start/end milestones, not
  an assumed serial sum.
- Record `flow`, `appVersion`, `deviceModel`, `osVersion`, and ideally `buildId` on every file.
- Emit via logcat under one tag (e.g. `Log.i("PerfSpan", json)`), then capture with
  `SPAN_TAG=PerfSpan scripts/launch_bench.sh`; or write files directly on-device.

## 3.5 How many launches, and in what order

- **Minimum 20 launches per variant.** If the standard deviation is comparable to the effect you
  care about, you need more. A rough 80%-power sample-size guide (two-sided, α = 0.05) is:

  `N per variant ≈ 16 × (SD / effect)²`

  | SD of a run | Detectable effect | N per variant (approx.) |
  |-------------|-------------------|-------------------------|
  | 40 ms | 45 ms | 13 |
  | 80 ms | 50 ms | 41 |
  | 100 ms | 50 ms | 64 |
  | 100 ms | 100 ms | 16 |

  With N=20 you can reliably detect large effects; subtle ones need more runs and/or lower noise.
- **Cooldown:** idle at least 30 s between launches so the device cools (the launch script does).
- **Order:** if you can, interleave variants in blocks (A×10, B×10, A×10, B×10) or randomize the
  order, so thermal/time drift affects both equally. Never run all of A in the morning and all of
  B at night without noting it as a caveat.
- **Warm-up:** discard one launch at the start of a collection session (fresh process, first-run
  effects).
- Finish both variants in the same session where possible.

## 3.6 Before you measure: freeze the protocol

1. Copy `templates/test-plan.md` and fill it in (question, variants, primary metric, N, cooldown,
   exclusions, decision rule).
2. Note device state and build IDs.
3. Check the harness once with 2–3 launches (confirm `Status: ok`, JSON lines parse, spans present).
4. Only then start the real collection.

## 3.7 Handy commands

```bash
# Current app version / build
adb shell dumpsys package com.example.app | grep -E 'versionName|versionCode'

# Battery temperature (tenths of °C) and level
adb shell dumpsys battery | grep -E 'temperature|level'

# Memory snapshot
adb shell dumpsys meminfo com.example.app | head -30

# Frame statistics (reset counters first)
adb shell dumpsys gfxinfo com.example.app reset
adb shell dumpsys gfxinfo com.example.app | head -40

# Record a trace with Perfetto (then open the file in ui.perfetto.dev)
adb shell perfetto -o /data/misc/perfetto-traces/startup.perftrace -t 10s \
  sched am wm gfx view dalvik
adb pull /data/misc/perfetto-traces/startup.perftrace

# Measure fully drawn via logcat convention
# App calls Activity.reportFullyDrawn(); logcat prints "Fully drawn" with a timestamp.
adb logcat -d | grep 'Fully drawn'
```

## 3.8 The launch harness

`scripts/launch_bench.sh` keeps the screen on, force-stops the app, launches it with
`am start -W`, waits, cools down, and repeats. It writes:

- `<OUT_DIR>/summary.tsv` — one row per launch: `run`, `epoch_ms`, `this_time_ms`,
  `total_time_ms`, `wait_time_ms`, `status`, `span_file`.
- `<OUT_DIR>/spans/launch_<run>_<epoch_ms>.json` — when `SPAN_TAG` is set, the last JSON line
  the app logged under that tag during the launch.

Configuration is by environment variable:

| Variable | Meaning | Default |
|----------|---------|---------|
| `PKG` | Android package name (required) | — |
| `ACT` | Activity class; auto-resolved if omitted | auto |
| `N` | Launches to collect | 20 |
| `COOLDOWN` | Seconds idle after each launch | 30 |
| `SETTLE` | Seconds after force-stop before launching | 15 |
| `WAIT_AFTER` | Seconds after launch before reading spans | 10 |
| `OUT_DIR` | Output folder | `./perf-data/<timestamp>` |
| `SPAN_TAG` | logcat tag carrying one JSON span report per launch | empty (off) |
| `COLD` | `1` = force-stop before every launch (cold), `0` = warm launches | 1 |
| `ADB` | adb binary (useful for stubs/tests) | `adb` |

Warm launches (`COLD=0`) still bring the app to front and parse timings; keep the same mode for
baseline and candidate.

First launch note: the script does not discard a warm-up launch automatically. Run the loop once
with `N=1` or delete the first row when both sides were collected the same way, and document it.