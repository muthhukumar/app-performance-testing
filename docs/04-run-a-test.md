# 4. Run a test: step by step

A test compares **baseline** (current code) against **candidate** (one change). Follow the steps in
order; don't skip step 0.

## Step 0 — Write the plan

Copy `templates/test-plan.md` and fill every section before touching the device:

- The user sentence / question.
- Baseline and candidate identities (git commit, version name/code, build ID).
- Primary metric and the minimum meaningful effect (MME).
- Secondary metrics (which spans, frames, memory).
- Device, OS, network and install state.
- Protocol: N, cooldown, cold/warm, order (interleaved or sequential), pre-declared exclusions.
- Decision rule: e.g. "adopt if 95% CI of totalMs difference is entirely below 0 and median
  improves; reject if CI is above 0; otherwise extend N once or improve the harness."

## Step 1 — Build both variants

- Build baseline and candidate as **benchmarkable release builds** with identical flags.
- Record build IDs. If the two builds differ in anything besides your change, stop and make them
  identical first.
- Keep the APKs/split APKs in separate files or notes so you don't accidentally install the same
  one twice.

## Step 2 — Prepare the device

1. Apply the lab settings (`docs/03-setup.md`): DND, stay awake, fixed brightness, auto-rotate off,
   close background apps, stable network.
2. Check battery temperature and level; let the device cool if hot.
3. Install **baseline**, sign in / seed data / reach the same state the flow needs.
4. Launch the app once manually and discard it (warm-up / first-run effects).
5. Check `adb shell dumpsys package <pkg> | grep versionName` matches the intended variant.

## Step 3 — Collect baseline

```bash
PKG=com.example.app ACT=com.example.app.MainActivity \
  OUT_DIR=data/<date>/baseline N=20 COOLDOWN=30 SPAN_TAG=PerfSpan \
  scripts/launch_bench.sh
```

- Don't use the phone during collection. Any interaction adds variance.
- Watch the first two or three rows: `status` should be `ok`, timings should be plausible, span
  files should exist when `SPAN_TAG` is set.
- Note any anomalies (notification, thermal warning, OS update prompt, Wi-Fi drop) with the launch
  number in the report.
- (Optional) If using interleaving, pause after 10 launches and switch to candidate (Step 5).

## Step 4 — Re-check raw data

- `wc -l <OUT_DIR>/summary.tsv` should be `N + 1` (header + rows).
- All rows `ok` unless pre-declared exclusions apply.
- Span folder has one JSON per launch; every JSON parses (`python3 -m json.tool < file`).
- Check `totalMs` exists in every span report and metadata fields match the build you installed.

## Step 5 — Collect candidate

- Install the candidate build **the same way** (fresh install or upgrade — pick one and use it for
  both; fresh install is cleaner but changes state, so seed state identically).
- Re-seed the same app state, do one discarded warm-up launch, then run the same command into
  `OUT_DIR=data/<date>/candidate`.
- If interleaving: continue alternating blocks (baseline 10, candidate 10, baseline 10,
  candidate 10) and put files in the same two folders.

## Step 6 — Analyze

```bash
python3 scripts/analyze_spans.py data/<date>/baseline data/<date>/candidate \
  --labels baseline,candidate \
  --out data/<date>/report.md \
  --json data/<date>/summary.json
```

Read the report in this order (details in `docs/05-analyze.md`):

1. **Metadata** — same flow, device, OS? App versions/builds as intended?
2. **Completeness** — null counts per span, per variant. Any difference is a finding, not noise.
3. **Primary metric (`totalMs`)** — mean/median difference, 95% CI, p-value, effect sizes.
4. **Milestones** — did the end-of-flow milestone move by a similar amount as the segments?
5. **Segments** — which phases changed; which adjacent gaps grew to absorb a saving?
6. **Checks** — analyzer hints (missing spans, metadata mismatch, segment win without end-to-end).

For a plain `am start -W` comparison without span JSON, convert each `summary.tsv` into
minimal span reports (`totalMs` = `TotalTime`) and run the same analyzer:

```bash
python3 scripts/tsv_to_spans.py data/<date>/baseline/summary.tsv data/<date>/baseline_am \
  --app-version <baseline-version> --device <model> --os <os-version>
python3 scripts/tsv_to_spans.py data/<date>/candidate/summary.tsv data/<date>/candidate_am \
  --app-version <candidate-version> --device <model> --os <os-version>
python3 scripts/analyze_spans.py data/<date>/baseline_am data/<date>/candidate_am \
  --labels baseline,candidate
```

Remember this only measures time to first frame, not "usable screen".

## Step 7 — Decide and write it down

Fill `templates/results-report.md`:

- **Adopt** — primary metric CI excludes 0 in the right direction, effect is at least your MME,
  no tail regression, completeness and metadata clean.
- **Reject** — CI excludes 0 in the wrong direction, or the change adds no user-visible benefit
  while costing complexity.
- **Inconclusive** — CI includes 0. Don't call it "no difference". Options: run another block
  (raise N), reduce noise (more cooldown, fewer background apps, interleaving), or accept that the
  effect is too small to measure and decide on other grounds (simplicity, code health).

## Step 8 — Guard against regressions

- Keep `summary.json` (or a small baseline CSV) and compare future builds against it.
- Add a Macrobenchmark startup/frame test to nightly/CI runs on a fixed device when the flow is
  important enough.
- Alert on: median regression > 10% (or your MME), p90 regression > 20%, or a new incomplete/null
  span that wasn't there before.
- Re-run the baseline in the same session whenever the device, OS, or major app state changes.