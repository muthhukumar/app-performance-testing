# 2. What to measure, and what to look for

Measure the smallest set that can answer your question, then use spans/traces for attribution.
Every metric below should be read the same way: look at typical (median), tail (p90/p95),
spread, and which runs are the outliers.

## Startup

| Metric | What it is | How to capture |
|--------|------------|----------------|
| Cold start | Process not in memory → first frame / usable screen | Force-stop before each run; `am start -W`; Macrobenchmark `StartupTimingMetric` |
| Warm start | Process alive, activity recreated | Back out / finish activity without force-stop |
| Hot start | Process + activity still in memory, brought to front | `am start` without force-stop |
| TTID (Time To Initial Display) | Process start → first frame rendered | `am start -W` `TotalTime` stops here; `reportFullyDrawn()` marks "fully drawn" |
| TTFD (Time To Full Display) | Process start → app says it is usable | `Activity.reportFullyDrawn()` + logcat/`am start -W` (on newer APIs) |
| Phase spans | Where the startup time went | In-app spans or Perfetto trace slices |

**`am start -W` output fields** (the loop script parses these):

- `ThisTime` — time for the last activity in the launch sequence to draw its first frame.
- `TotalTime` — process start (or app launch) to the first frame of the activity.
- `WaitTime` — `TotalTime` plus system-side overhead (task switch etc.).
- `Status` — `ok` means the launch completed; anything else should be excluded and explained.

What `am start -W` does **not** tell you: whether the first screen is actually usable (data loaded,
splash dismissed). That is why the end-to-end primary metric should come from the app's own
`t0` → "usable screen" span (or `reportFullyDrawn`).

**Typical cold-start phases** (name your spans after these):

1. Process fork / zygote → `Application.onCreate` (DI graph, SDK init, ContentProviders)
2. First `Activity.onCreate/onStart/onResume`
3. First layout / Compose composition / image decode
4. Splash screen (Android 12+ keeps it until the first frame; keeping it longer via
   `setKeepOnScreenCondition` should be short and explicit)
5. `reportFullyDrawn` — data fetched, list rendered, screen usable

**What to look for**

- Which phase dominates the median? Optimizing a 30 ms phase while a 400 ms phase exists is wasted work.
- Are there two clusters (e.g. process warm vs cold, cache hit vs miss)? Separate them.
- Did saving time in one phase actually advance the next milestone (splash end, fully drawn)? If
  not, the time leaked into a gap or another phase.
- Are SDK spans or network calls finishing before or after the screen is usable? Work finishing
  after `reportFullyDrawn` is not on the critical path — good — unless it blocks the main thread.

## Rendering and UI responsiveness

| Metric | What it is | Capture |
|--------|------------|---------|
| Frame time | Time each frame takes to render | Macrobenchmark `FrameTimingMetric`, `dumpsys gfxinfo`, Perfetto |
| Jank | Frames over the budget (16.7 ms @60 Hz, 8.3 ms @120 Hz) | `FrameTimingMetric`, gfxinfo |
| Slow / frozen frames | Frames >2× / >30× the budget | gfxinfo, Android vitals |
| Recomposition count | How often Compose re-renders a scope | Compose compiler metrics, Layout Inspector |
| Input latency | Tap → visible response | Macrobenchmark `FrameTimingMetric` around input, Perfetto |

**What to look for**

- Jank concentrated on first scroll, on screen entry, or periodic spikes (GC, I/O, network on main thread).
- Work on the main thread: disk reads, JSON parsing, image decoding, `sleep`, synchronous IPC.
- Compose: unstable parameter classes, lambdas allocated in composition, reading state inside a
  frequently recomposing scope, missing `key` in lists, backwards writes.

## Network

- Requests on the critical path at startup: how many, serial or parallel, TTFB, payload size.
- Cache behaviour: what is cached, for how long, what happens on a cache miss.
- Failure paths: timeouts, retries, fallbacks, offline rendering. A fast happy path with a 30 s
  timeout on failure is not fast.
- SDKs that fire requests during `Application.onCreate` or before the first screen.

What to look for: serial waterfalls that could be parallel; blocking the first screen on a
non-essential request; large JSON parsed on the main thread; chatty SDK traffic.

## Memory

| Metric | What it is | Capture |
|--------|------------|---------|
| PSS / RSS | Actual memory footprint | `adb shell dumpsys meminfo <pkg>` |
| Java heap / native | Allocation split | `dumpsys meminfo`, Studio Profiler |
| Peak on startup | Worst moment during launch | `dumpsys meminfo` timing samples, profiler |
| GC pauses | Pauses on the main thread | Perfetto/atrace, logcat GC logs |
| Leaks | Memory not released after leaving a screen | Heap dump, repeated open/close and compare PSS |

What to look for: bitmap memory, full-size images loaded into lists, static references to
Activities/Contexts, listeners not removed, large collections kept alive, allocations in scroll/
draw paths causing GC jank.

## Storage and I/O

- Reads/writes on the main thread during startup and first frame.
- Database: migration time, query plans/indexes, number of queries per screen, writes on UI thread.
- Serialization: JSON/XML parsing size and where it happens.
- SharedPreferences/DataStore initial load and write frequency; file reads for config/feature flags.

What to look for: synchronous reads in `Application.onCreate` or `onCreate` of the first activity;
hundreds of small file reads; DB opened lazily but migrated on first screen.

## Battery, background and size

- Wakeups, wakelocks, exact alarms, polling frequency, jobs/WorkManager constraints.
- Network radio wake time; sync storms after launch.
- `dumpsys batterystats`, Battery Historian, `dumpsys power`.
- APK/AAB size, unused libraries and resources, dex method count (affects install and startup I/O).

## Stability (the other half of performance)

- Crashes and ANRs, especially on startup; `adb logcat` and Play vitals.
- StrictMode violations while testing debug/profile builds (never in the benchmarked release build).
- Frame drops or ANRs during long sessions, rotation, low-memory conditions (`adb shell am send-trim-memory`).

## Starting budgets (adapt to your app)

These are reasonable starting points, not universal laws. Write your own targets in the test plan.

| Area | Starting target |
|------|-----------------|
| Cold start TTID | p50 under ~1 s, p90 under ~2 s (tighter for simple apps) |
| Time to usable screen | Agreed per flow; measure it before you need it |
| Frame rendering | p95 frame under 2× budget; jank well under 1% of frames |
| Main-thread I/O | None during startup and scrolling |
| Memory peaks | Stable across repeated navigation; no growth per open/close cycle |
| Background | No polling faster than needed; wakeups justified by a feature |

## What to look for in a raw report (first pass)

1. **Completeness** — any span with `end: null` / missing `durationMs`?
2. **Shape** — sorted values; one cluster or two? Any run far from the rest?
3. **Dominant phase** — where is most of `totalMs` spent?
4. **Sequence** — do spans overlap as expected? Does anything start late or finish after the total?
5. **Drift** — do later launches trend up (heat) or down (warm cache)?
6. **Counts** — number of runs per variant, and metadata (device, OS, app version, flow).