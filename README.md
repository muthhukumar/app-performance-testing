# App Performance Testing Playbook

A practical template for thinking about, setting up, running and acting on app performance tests.
Android-flavoured (adb, Macrobenchmark, Perfetto) — the thinking applies to any client app.

## Read in this order

| # | Doc | What it gives you |
|---|-----|-------------------|
| 1 | [docs/01-how-to-think.md](docs/01-how-to-think.md) | Mental model, first principles, traps |
| 2 | [docs/02-what-to-measure.md](docs/02-what-to-measure.md) | Metric catalogue and how to read each one |
| 3 | [docs/03-setup.md](docs/03-setup.md) | Lab, builds, tooling, sample size, data format |
| 4 | [docs/04-run-a-test.md](docs/04-run-a-test.md) | Step-by-step A/B protocol |
| 5 | [docs/05-analyze.md](docs/05-analyze.md) | Comparing two versions honestly |
| 6 | [docs/06-improve.md](docs/06-improve.md) | Optimization loop and where wins usually hide |

## Templates

- [templates/test-plan.md](templates/test-plan.md) — fill before measuring
- [templates/results-report.md](templates/results-report.md) — fill after measuring
- [templates/checklist.md](templates/checklist.md) — one-page checklist for before / during / after

## Scripts

- [scripts/launch_bench.sh](scripts/launch_bench.sh) — Android launch loop: `am start -W` timings plus optional span JSON capture from logcat
- [scripts/analyze_spans.py](scripts/analyze_spans.py) — compares two folders of span JSON: summary stats, bootstrap CI, permutation tests, milestone timing, markdown report
- [scripts/tsv_to_spans.py](scripts/tsv_to_spans.py) — turns `launch_bench.sh` `summary.tsv` files into minimal span JSON so the analyzer can compare plain `am start -W` timings

Both scripts need only `bash` + `adb` (launch loop) and `python3` standard library (analyzer). No pip installs.

## Quick start

```bash
# 1. Fill templates/test-plan.md before touching the device.

# 2. Collect 20 launches for the baseline build and 20 for the candidate build.
PKG=com.example.app ACT=com.example.app.MainActivity OUT_DIR=data/baseline \
  N=20 COOLDOWN=30 scripts/launch_bench.sh
PKG=com.example.app ACT=com.example.app.MainActivity OUT_DIR=data/candidate \
  N=20 COOLDOWN=30 scripts/launch_bench.sh

# 3. If the app writes span JSON to logcat, collect it by setting SPAN_TAG=PerfSpan.
#    Then compare the two folders:
python3 scripts/analyze_spans.py data/baseline data/candidate \
  --labels baseline,candidate --out report.md

# 4. Fill templates/results-report.md from report.md and decide: adopt, reject, or extend N.

# 5. Run the analyzer's own tests after changing it:
python3 -m unittest discover -s tests
```

## Six rules that prevent most bad conclusions

1. One question, one change.
2. Physical device, release build, identical conditions for both variants.
3. 20+ launches per variant with a fixed cooldown between launches.
4. Report median, p90 and the raw range — never only the average.
5. If the 95% CI for the difference includes 0, the result is "not proven", not "the same".
6. A faster segment is not a faster app until the end-to-end number moves too.

## Data policy

This repo contains no measurement data from real apps. Keep raw reports out of git unless they are
synthetic fixtures; point to their storage location in your filled-in report instead.