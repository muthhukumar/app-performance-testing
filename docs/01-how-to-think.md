# 1. How to think about performance testing

Performance testing is an experiment. The goal is not a dashboard; it is a decision:
*should this change ship, and did it make the user's experience better?*

## Start from the user's sentence

Write the problem as a user would say it, not as a graph:

- "The app takes two seconds to open after I tap the icon."
- "Scrolling the feed stutters when I first land on it."
- "The screen freezes for half a second after I tap Save."
- "My phone gets hot and the battery drains overnight."

That sentence tells you the flow to measure, the end-to-end metric and the environment that matters.
If you cannot write the sentence, you are not ready to measure.

## Every test is an experiment

Before running anything, write down four things (use `templates/test-plan.md`):

| Part | Question to answer |
|------|--------------------|
| Question | What user-visible behaviour are we comparing? |
| Hypothesis | Which change should move which metric, and roughly how much? |
| Primary metric | The one number the decision depends on (usually end-to-end time to usable screen). |
| Decision rule | What result means adopt, reject, or run more? |

Decide the **minimum meaningful effect** (MME) up front. A 10 ms launch difference on a 1 s launch
is probably below what anyone can feel, even if a test calls it significant. Typical reference points:

| Time / budget | Why it matters |
|---------------|----------------|
| 8.3 ms per frame | 120 Hz display |
| 16.7 ms per frame | 60 Hz display |
| ~100 ms | Feels like an instant response to a tap |
| ~1 s | Keeps the user's flow of thought (page/launch transition) |
| ~10 s | User loses attention |

Pick the MME yourself (for example "at least 100 ms off cold start") and treat smaller effects as
noise unless they are free and consistent.

## Measure the path the user waits for

- **Primary metric:** end-to-end time to the screen being usable (launch: process start → first
  meaningful frame; not just "first frame painted"). This is the only metric that proves a user win.
- **Secondary metrics:** phase timings, frames, memory, network, battery. They explain *why* the
  primary metric moved (or failed to).
- Internal spans that look fast while the end-to-end number is flat are an explanation, not a win.

## Distributions, not averages

Every performance number is a distribution. One average hides the shape:

- **Median (p50)** — the typical run.
- **Tail (p90, p95, p99, max)** — the runs users complain about. Often the average is fine and the
  tail is terrible.
- **Mean** — only useful when comparing symmetric distributions, and reports usually quote it
  because it is easy. If mean and median disagree, the distribution is skewed: report both.
- **Spread (SD, min–max)** — tells you how many runs you need and whether two clusters exist.

Bimodal data (two clusters) usually means two different code paths or two environment states, not
noise. Find the two causes before averaging them together.

## Noise is the default; control it or lose

A device is a chaotic lab. The biggest sources of variation, roughly in order:

| Source | Control |
|--------|---------|
| Thermal state / battery temperature | Fixed cooldown (30 s+), let the device cool, don't benchmark while it is charging hot |
| Background apps and notifications | DND on, close apps, keep the same accounts and state |
| Network | Same Wi-Fi/network, or airplane mode plus local stub; no OS/app updates mid-test |
| Screen state | Stay awake, fixed brightness, keyguard dismissed, auto-rotate off |
| Install state / caches | Same install state in both variants (fresh install + one discarded warm-up, or both warmed the same way) |
| Debug vs release | Measure a minified, production-like release build; never a debug build |
| Time drift | Collect baseline and candidate in the same session, or interleave them (blocks A/B/A/B) |
| Sample size | 20 launches per variant minimum; more when SD is large |

If you cannot hold a variable constant, record it and mention it as a caveat.

## One variable at a time

Change one thing (one code change, one build flag, one SDK setting) between baseline and candidate.
If you change five things and the app gets faster, you cannot say which one worked, and you may
have hidden a regression behind a bigger win.

## Attribute before you guess

1. Split the flow into phases (spans) with a single `t0`.
2. See which phase dominates the total, and which phase actually changed between variants.
3. Reconcile: sum of phases + gaps between them ≈ end-to-end total. If a phase got 100 ms faster
   but total did not move, the gap or a later phase grew — something absorbed the gain.
4. Only then form a hypothesis about the cause.

## Instrumentation is part of the experiment

- Use a single start point (`t0`) and a monotonic clock (`SystemClock.elapsedRealtimeNanos` or
  `uptimeNanos`), not wall-clock time.
- Keep span names and span boundaries identical across the two versions you compare. If the
  candidate measures a smaller region, it will look faster for free.
- An unfinished span is `end: null` / `durationMs: null`. It means "did not finish before capture",
  not zero. Count these per variant before comparing means.
- Don't log inside hot loops. The observer must not change what it observes.

## Causality vs correlation

- Two runs 10 hours apart differ in ways you did not control (temperature, OS state, network,
  notification sync). A single before/after pair is weak evidence.
- Collect variants close together, interleave when possible, and compare distributions.
- Treat any result where the 95% confidence interval includes 0 as "not proven". That is not the
  same as "no difference" — it may just mean the test was too small or too noisy.

## The loop

```
Question → Measure → Locate (phases, gaps) → Hypothesis
        → Smallest fix → Re-measure under the same protocol → Keep or revert
        → Update the report and the regression guard
```

Stop when the end-to-end metric and its tail moved by a meaningful amount, or when the data says
the change is not worth keeping.

## Traps checklist

| Trap | How it shows up | Defense |
|------|-----------------|---------|
| Averages hide a bad tail | Mean improved, p90/median flat or worse | Always show median, p90, min–max |
| Comparing debug builds | Everything looks slow and jittery | Release + R8 build |
| First run after install | One launch much slower than the rest | Discard a warm-up launch; keep install state equal |
| Work moved outside the span | Phase looks 30% faster, total flat | Check milestones and gaps, reconcile to total |
| Dropped incomplete spans | Missing `end` values silently change n | Count nulls per variant, report them |
| 10 metrics, 1 "significant" | One of 15 spans has p=0.04 | Pre-register the primary metric; label the rest exploratory |
| Changing many things at once | Big win, no attribution | One change between variants |
| Time-of-day drift | Candidate run at night is faster | Same session or interleaved blocks |
| Small N | CI is huge or result flips next day | 20+ per variant; extend if inconclusive |