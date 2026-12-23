# 6. Improving performance

## 6.1 The loop

```
Profile → find the dominant cost → hypothesis → smallest change → verify with the same protocol
        → keep or revert → update report + regression guard
```

- **Profile before optimizing.** Don't guess; a trace or span report shows the real dominant cost.
- **Amdahl's law is your friend.** Optimizing a phase that is 10% of a 1 s flow can save at most
  100 ms. Sort phases by size and attack the top one.
- **One change per experiment**, then re-measure with the same harness, N, and conditions.
- **Keep or revert.** If the CI crosses 0 and the effect is below your MME, revert the complexity
  unless it clearly improves code health.
- **Verify the whole path**, not just the phase you touched (watch adjacent gaps and later
  milestones).
- **A "faster" span with no end-to-end change is not a win.** It usually means work moved into a
  gap, the next phase still waits on the same dependency, or the span boundary moved.

## 6.2 Startup: where the time goes

| Area | Typical symptom | Things to do |
|------|-----------------|--------------|
| `Application.onCreate` | Long `app_oncreate` span before any activity | Defer SDKs, lazy DI, remove unused init, use App Startup / startup profiles |
| ContentProviders | Many small providers initialized before `Application.onCreate` | Merge or remove; use AndroidX App Startup for shared init |
| Third-party SDKs | Several SDK spans starting in parallel and blocking main thread, some never finishing before first frame | Initialize lazily after first frame, on a background thread, or not at all until the feature is used; measure each SDK |
| Disk / prefs / DB on main thread | First frame delayed by reads/writes/migrations | Move to background (`Dispatchers.IO`), DataStore async, open DB lazily, avoid migration on first screen |
| Network on critical path | Splash stays until a request returns | Render from cache first, parallelize independent calls, shorter timeouts, fail gracefully offline |
| First screen complexity | Heavy layout/Compose tree, many images | Simplify first frame, async image loading + downsampling, lazy lists, skeleton UI |
| Class loading / APK | Slow even before `onCreate` | R8, resource shrinking, remove unused libs, baseline profile |
| Splash screen | Splash shown longer than needed, or a fixed delay | Use SplashScreen API; keep-on-screen only until data is ready with a measured condition; no `Thread.sleep` |

Startup-specific practices:

- **Baseline Profiles**: generate for startup and key user journeys; check them in; they reduce
  JIT/interpretation cost on cold start. Measure with and without if you add one.
- **`reportFullyDrawn()`**: call it when content is actually usable so TTFD is measurable.
- **Don't pre-warm everything**: moving work earlier can make startup slower. Only pre-load what
  the first screen needs; everything else waits.
- **Compose startup**: keep the first composition small; avoid heavy work in `LaunchedEffect`
  before the first frame; use `derivedStateOf` and stable models.
- **Measure each SDK you add at startup.** An SDK that costs 50–100 ms on cold start should pay
  for itself or move off the startup path.

## 6.3 UI and rendering

- **Main thread rule**: nothing blocking (disk, network, JSON of large payloads, image decode,
  locks, sleeps) on the main thread during startup, scrolling, or animation.
- **Frame budget**: 16.7 ms @60 Hz, 8.3 ms @120 Hz. Measure with Macrobenchmark `FrameTimingMetric`
  or `dumpsys gfxinfo`; find which screen/scroll has the jank before optimizing.
- **Compose**:
  - Make parameter types stable (`@Immutable`/`@Stable` where true); avoid passing new lambdas
    into frequently recomposing scopes.
  - Read state as late as possible (inside `drawBehind`, `layout`, item scope) instead of in a
    parent composable.
  - Use `key` in `LazyColumn` items; avoid heavy work in item composition.
  - Defer reading of expensive derived values with `derivedStateOf`/`remember`.
  - Check Compose compiler metrics/reports for unskippable composables if jank persists.
- **Views**: flatten hierarchies, avoid `requestLayout` storms, use `RecyclerView` view types
  correctly, async image loading, avoid alpha/overdraw layers where possible.
- **Animations**: run on the main thread unless using a mechanism that doesn't block it; keep them
  short; don't animate layout properties frame by frame.
- **Input latency**: keep touch handlers light; defer work until after the frame; avoid
  synchronous IPC in touch paths.

## 6.4 React Native and cross-platform specifics

If the app runs JavaScript:

- **JS thread stalls** show up as frozen UI after taps and slow screen mounts. Profile with the
  React Native dev tools / Hermes sampling profiler on a release build.
- **Bridge traffic**: avoid large serialized payloads over the bridge during interactions; batch
  or move heavy work to native or a worker runtime.
- **Lists**: use `FlashList`/`FlatList` with stable keys, `getItemLayout` where possible, memoized
  row components, `removeClippedSubviews` where appropriate.
- **Animations**: use `useNativeDriver` / Reanimated worklets so frames don't wait on JS.
- **Startup**: defer non-critical providers and SDK init until after first render (e.g.
  `InteractionManager.runAfterInteractions` or idle callbacks), enable Hermes, avoid synchronous
  storage calls on the JS thread at startup.

## 6.5 Network

- Cache aggressively for first paint; refresh in background; show staleness UI if needed.
- Parallelize independent startup requests; remove serial waterfalls.
- Keep timeouts short and have an offline path; a missing timeout can look like a 30 s "hang".
- Reduce payload size and parse off the main thread; stream or paginate large lists.
- Batch/coalesce requests; avoid chatty sync loops from SDKs.
- Measure cold-start network both with warm cache and cleared cache.

## 6.6 Memory and battery

- Downsample images to display size; don't keep full-resolution bitmaps in lists.
- Release listeners, observers, and coroutine scopes when screens leave; avoid static references
  to Activity/Context.
- Page large data sets; avoid building huge lists in memory.
- Reduce polling; use push/WorkManager with constraints; batch syncs; release wakelocks promptly.
- Treat ANRs/crashes as performance bugs too: a crash is the worst possible latency.

## 6.7 Anti-patterns that waste time

- Optimizing without a measurement or trace.
- Benchmarking debug builds, emulators, or a hot charging phone.
- Changing many things at once.
- Reporting average only; ignoring p90/tail; ignoring two clusters in the data.
- Chasing a segment win that doesn't change the end-to-end metric or milestones.
- Moving work outside the measured span and calling it an improvement.
- Micro-optimizing a phase that is not on the critical path (runs after the screen is usable and
  doesn't block the main thread).
- Adding an "optimization" that changes correctness (stale cache, skipped validation, hidden
  loading state) without measuring the trade-off.

## 6.8 Definition of done for a performance change

- [ ] Hypothesis and change are single and documented (test plan filled).
- [ ] Baseline and candidate measured with the same protocol, N, and conditions; raw data kept.
- [ ] Primary end-to-end metric improved with 95% CI excluding 0 and at least your MME.
- [ ] Tail (p90/p95) did not get worse.
- [ ] N and completeness are equal and reported; no hidden null spans.
- [ ] Milestones confirm the saving reached the user-visible end of the flow.
- [ ] Regression guard updated (baseline recorded, benchmark/nightly added if warranted).
- [ ] Results report filled with caveats and decision.