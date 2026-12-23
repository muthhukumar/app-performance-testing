# Performance Test Report

Filled after the run. Keep it short; numbers and the decision matter more than prose.

## Verdict

- One-line verdict with numbers:
  e.g. "Candidate is 120 ms (11%) faster on cold start (95% CI [-180, -60], p < 0.001). Adopt."
  or "No proven end-to-end difference; segment X is 95 ms faster but the gain does not reach
  `totalMs`. Inconclusive."

## Setup

| | Baseline | Candidate |
|---|---|---|
| Git commit / buildId | | |
| appVersion / versionCode | | |
| Flow | | |
| n (collected / used) | | |
| Excluded runs and why | | |

- Date/time window:
- Device / OS build:
- Battery temp / level at start and end:
- Network:
- Install state and warm-up handling:
- Launch mode (cold/warm), cooldown, order:
- Instrumentation / span changes:

## Primary metric (`totalMs`)

| Metric | Baseline | Candidate | Diff (B − A) | 95% CI | p (perm) |
|---|---|---|---|---|---|
| n | | | | | |
| Mean (ms) | | | | | |
| Median (ms) | | | | | |
| p90 (ms) | | | | | |
| Min–max (ms) | | | | | |
| Cliff's delta | | | | | |
| Cohen's d | | | | | |

- Practical size vs MME:
- Decision:

## Segments (complete spans only)

| Span | n A / null A | Median A | n B / null B | Median B | Diff (B − A) | 95% CI | p | Flag |
|---|---|---|---|---|---|---|---|---|
| | | | | | | | | |
| | | | | | | | | |

## Milestones (relative to `t0`)

| Span | Start A → B (median) | End A → B (median) | Did the saving reach this point? |
|---|---|---|---|
| | | | |

- Time to splash start / first frame:
- Time to fully drawn / usable screen:
- Uncovered tail (`totalMs` − last span end):

## Where the time moved

- Segments that got faster:
- Segments / gaps that absorbed the saving:
- Instrumentation or completeness differences (null spans):

## Caveats

- Sample size / noise:
- Time-of-day, thermal, network, OS state:
- Multiple comparisons (secondary spans are exploratory):
- Anything we could not verify:

## Decision and next step

- Decision: adopt / reject / inconclusive (extend N, reduce noise, stop)
- Next experiment (if any):
- Regression guard updated? (baseline saved, benchmark/nightly added):
- Raw data location (not committed if it contains real app data):