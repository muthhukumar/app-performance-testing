# Performance Test Plan

Fill this in **before** touching the device. If a section is not filled, the test is not ready.

## 1. Question

- User sentence (what the user feels / complains about):
- Flow to measure (e.g. cold launch to home screen):
- Why now / what decision depends on this test:

## 2. Variants

| | Baseline | Candidate |
|---|---|---|
| What it is | current `main` | change under test |
| Git commit | | |
| appVersion / versionCode | | |
| buildId | | |
| Build type / flags | release, R8, same flags | release, R8, same flags |

- Only intended difference between the two builds:
- Any instrumentation / span-boundary changes between them (should be none):

## 3. Metrics and decision rule

- Primary metric (must be end-to-end user-visible, e.g. `totalMs`):
- Minimum meaningful effect (MME): e.g. "≥ 100 ms faster" or "≥ 10% faster"
- Secondary metrics (spans / frames / memory / network):
- Decision rule:
  - Adopt if:
  - Reject if:
  - Inconclusive if: (planned follow-up: extend N / reduce noise / stop)

## 4. Environment

- Device model:
- OS version / build:
- Battery level and temperature at start:
- Network:
- Install state (fresh install / upgrade; warm-up launches discarded):
- DND, screen stay-awake, brightness, auto-rotate:
- Background apps / notable state:
- Date and time window (baseline session vs candidate session):

## 5. Protocol

- Launches per variant (N): (minimum 20)
- Launch type: cold (force-stop) / warm
- Cooldown between launches: 30 s
- Order: sequential (baseline then candidate) / interleaved blocks / randomized
- Pre-declared exclusions (e.g. status != ok, notification during launch):
- Harness command(s):

```bash
# baseline
# candidate
```

- Analysis command:

```bash
python3 scripts/analyze_spans.py <baseline_dir> <candidate_dir> --labels baseline,candidate
```

## 6. Hypothesis and risks

- Hypothesis (which phase should move, by roughly how much, and why):
- Confounders / risks known in advance:
- Control check planned (e.g. repeat baseline at end of session):

## 7. Results

- Raw data location:
- Report: `templates/results-report.md` → link/commit: