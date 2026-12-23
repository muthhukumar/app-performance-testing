# Performance testing checklist

Print this or keep it open during a test.

## Before

- [ ] Question written as a user sentence
- [ ] Test plan filled (`templates/test-plan.md`)
- [ ] Primary metric (end-to-end) and MME chosen
- [ ] Decision rule written (adopt / reject / inconclusive)
- [ ] Exactly one change between baseline and candidate
- [ ] Both builds are release, minified, identical flags; build IDs recorded
- [ ] Physical device, same model, same OS build; no updates pending
- [ ] DND on, screen stays awake, keyguard dismissed, fixed brightness, auto-rotate off
- [ ] Stable network; background apps closed; battery level/temp noted
- [ ] Device cooled down; cooldown 30 s+ configured
- [ ] Same install state plan for both variants; discarded warm-up planned
- [ ] N ≥ 20 per variant; order (sequential or interleaved) chosen
- [ ] Harness smoke-tested with 2–3 launches

## During

- [ ] First 2–3 rows checked: `status ok`, timings plausible, span JSON present
- [ ] Device left untouched during collection
- [ ] Cooldown unchanged between variants
- [ ] Anomalies noted (launch number + what happened)
- [ ] Raw files saved untouched; nothing edited by hand

## After

- [ ] Row count and JSON parse checked for both variants
- [ ] Metadata matches (flow, device, OS) and app versions are as intended
- [ ] Null/incomplete span counts compared per variant
- [ ] Distributions inspected (sorted values, clusters, outliers, drift)
- [ ] Primary metric: median + p90 + range + mean; diff with 95% CI and p-value
- [ ] CI includes 0? → "inconclusive", not "same"
- [ ] Effect size vs MME checked (practical significance, not just p-value)
- [ ] Tail (p90/p95/max) checked for regression
- [ ] Milestones checked: did the saving reach the end of the flow?
- [ ] Segments + gaps reconciled to `totalMs`
- [ ] Secondary spans treated as exploratory (multiple comparisons)
- [ ] Report filled (`templates/results-report.md`) with caveats and decision
- [ ] Baseline summary / regression guard saved
- [ ] Raw real-app data kept out of git; only synthetic fixtures committed