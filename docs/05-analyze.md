# 5. Analyze: comparing two versions honestly

The analyzer (`scripts/analyze_spans.py`) automates the arithmetic. You still have to read the
output in the right order and resist the tempting wrong conclusions.

## 5.1 Order of operations

1. **Sanity & metadata.** Same flow, device, OS, and n > 0 for both. App version/build should be
   the only intended difference. If device or OS differs, the comparison is confounded — stop.
2. **Completeness.** Count null/incomplete spans per variant. If a span has 20/20 nulls in one
   variant and 20/20 values in the other, that is an instrumentation difference and the means are
   not comparable. Report it; don't silently drop it.
3. **Shape before tests.** Look at sorted values, mean, median, SD, min–max, p90/p95. Is the data
   one cluster or two? Are there outliers? Does the mean disagree with the median?
4. **Primary metric first.** `totalMs` (end-to-end) gets the decision. Compute:
   - difference in means and medians (candidate − baseline),
   - 95% bootstrap CI for the mean difference,
   - permutation p-value (two-sided) for mean and median,
   - effect sizes: Cohen's d, Cliff's delta.
5. **Milestones.** For every span, compare its start offset from `t0` and its end offset from
   `t0`. This catches savings that never reach later milestones (the next phase starts just as
   late, or the last span ends at the same time).
6. **Segments and gaps.** Compare each span's duration. Then reconcile: segments + gaps ≈ total.
   If one segment shrinks but the total and later milestones don't move, the time went into a gap
   or another phase.
7. **Interpret with multiple comparisons in mind.** You are testing many spans. At α = 0.05,
   about 1 in 20 "significant" spans is a false positive. Only the pre-registered primary metric
   decides; secondary spans are leads for follow-up.

## 5.2 How to read the numbers

| Number | What it means | How to use it |
|--------|---------------|---------------|
| Mean (average) | Arithmetic average; sensitive to outliers | Report with SD; don't decide on it alone |
| Median (p50) | Middle value; typical run | Default "center" for skewed latency data |
| p90 / p95 | 90% / 95% of runs are at or below this | Tail experience; a win that worsens the tail is suspect |
| SD | Spread of the data | Big SD relative to effect → need more N or less noise |
| Difference (B − A) | Candidate minus baseline | Negative = candidate is faster (for durations) |
| 95% CI | Plausible range for the true difference | If it includes 0 → inconclusive, not "same" |
| p-value | Probability of a difference this large if there were truly no difference | Small p = evidence of a difference, not a measure of usefulness |
| Cohen's d | Difference in SD units | ~0.2 small, ~0.5 medium, ~0.8 large |
| Cliff's delta | Chance a random B run beats a random A run | ±0.15 small, ±0.33 medium, ±0.47 large; robust to outliers |

Decision rules of thumb:

- **CI entirely below 0** (and |difference| ≥ your minimum meaningful effect): candidate wins.
- **CI entirely above 0**: candidate loses.
- **CI includes 0**: inconclusive. Either run more launches / reduce noise, or treat the effect as
  too small to care about — but don't write "no difference".
- **Mean and median tell different stories**: trust the median for "typical" and p90 for "tail";
  investigate outliers instead of averaging over them.
- **Segment win, total flat**: the win did not reach the user. Check milestones/gaps for where
  it went (or whether the span boundary moved).

## 5.3 Reading the analyzer report

The markdown output has these sections:

- **Metadata** — distinct values per variant. Warnings appear when flow/device/OS differ between
  variants.
- **Primary metric** — `totalMs` table: n, mean, median, p90, min–max for both variants, mean
  and median difference, bootstrap CI, permutation p-values, Cliff's delta, Cohen's d.
- **Segments** — one row per span: complete counts and null counts per variant, mean/median/p90,
  differences, CI and p-values. Rows that moved by ≥ 20 ms with p < 0.05 are marked.
- **Milestones** — median start and end offsets from `t0` per span and the difference, so you can
  see whether a later phase started earlier. Also reports `totalMs − last span end` (uncovered
  tail).
- **Hints** — automatic notes: metadata mismatch, completeness mismatch, significant segment
  moves while the end-to-end result is inconclusive, or no span improvements at all while total
  moved (suggesting measurement gaps).

## 5.4 A worked example (fictional numbers)

Baseline vs candidate, 20 cold launches each, same device and OS:

- Primary: `totalMs` baseline mean 1180 ms, median 1150 ms; candidate mean 1175 ms, median 1160 ms.
  Difference −5 ms, 95% CI [−80, +55], p = 0.6. Cliff's delta −0.08 → **inconclusive**.
- Segments: `network_init` dropped from 300 ms to 200 ms (CI [−130, −70], p < 0.001), and
  `splash_screen` went from 200 ms to 270 ms (CI [+30, +105], p = 0.002).
- Milestones: the `first_frame` end offset moved only ~0 ms, and `totalMs` didn't move.

Interpretation: the network change genuinely saved ~100 ms inside its span, but the splash phase
absorbed it (either the splash now stays up longer waiting on something else, or the threshold
for hiding it is time-based). The user-visible result is unchanged. Next step: investigate the
splash dismissal condition and whether the saved time actually advances the data-ready moment.
Decision: don't claim a launch win yet; keep the network improvement if it is otherwise good, and
test the splash behavior separately.

The lesson: **always read the primary metric and milestones before celebrating a segment win.**

## 5.5 Common analysis mistakes

| Mistake | Fix |
|---------|-----|
| Reporting only means | Add median, p90, min–max |
| Dropping null spans without counting them | Report null count per variant in the table |
| Comparing spans whose definition changed | Freeze span names/boundaries; flag any move |
| Declaring "same" because p > 0.05 | Say "inconclusive"; quote the CI |
| Claiming a win from one of 15 secondary spans | Pre-register primary metric; treat others as leads |
| Ignoring the tail | A median win with a much worse p90 is not a clean win |
| Comparing runs from different sessions without noting it | Interleave, or repeat baseline at the end |
| Treating a segment win as an app win | Check milestones and end-to-end total |