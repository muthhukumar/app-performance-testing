#!/usr/bin/env python3
"""Compare two folders of per-launch span reports.

Each *.json file is one launch:
    {
      "flow": "cold_start",
      "appVersion": "1.2.3",
      "deviceModel": "SM-S911B",
      "osVersion": "16",
      "t0": 1797958830967,
      "totalMs": 1187,
      "spans": [
        {"name": "app_oncreate", "start": 1797958830970, "end": 1797958831250, "durationMs": 280},
        {"name": "sdk_init", "start": 1797958830980, "end": null, "durationMs": null}
      ]
    }

Usage:
    python3 analyze_spans.py DIR_A DIR_B --labels baseline,candidate --out report.md

Only the Python standard library is used. The primary metric is totalMs; spans and
milestones are treated as explanatory. Read docs/05-analyze.md before acting on output.
"""
from __future__ import annotations

import argparse
import glob
import json
import math
import os
import random
import statistics as st

PRIMARY = "totalMs"
META_FIELDS = ["flow", "appVersion", "deviceModel", "osVersion", "buildId"]
STRICT_META_FIELDS = ["flow", "deviceModel", "osVersion"]
MIN_MOVE_MS = 20.0
ALPHA = 0.05


# ---------------------------------------------------------------- loading


def load_dir(path: str) -> list[dict]:
    files = sorted(glob.glob(os.path.join(path, "*.json")))
    if not files:
        raise SystemExit(f"No .json files found in {path}")
    rows = []
    for f in files:
        try:
            with open(f, encoding="utf-8") as fh:
                rec = json.load(fh)
        except json.JSONDecodeError as exc:
            raise SystemExit(f"Invalid JSON in {f}: {exc}")
        if not isinstance(rec, dict):
            raise SystemExit(f"{f}: expected a JSON object")
        if not isinstance(rec.get("totalMs"), (int, float)):
            raise SystemExit(f"{f}: missing numeric totalMs")
        if not isinstance(rec.get("t0"), (int, float)):
            raise SystemExit(f"{f}: missing numeric t0")
        if not isinstance(rec.get("spans", []), list):
            raise SystemExit(f"{f}: spans must be a list")
        for span in rec.get("spans", []):
            if not isinstance(span, dict) or not span.get("name"):
                raise SystemExit(f"{f}: every span needs a name")
        rec["_file"] = os.path.basename(f)
        rows.append(rec)
    return rows


def span_duration(span: dict):
    d = span.get("durationMs")
    if d is not None:
        return float(d)
    start, end = span.get("start"), span.get("end")
    if start is not None and end is not None:
        return float(end - start)
    return None


# ---------------------------------------------------------------- sampling helpers


def span_values(rows: list[dict], name: str):
    """Complete durations for a span, plus the count of incomplete (null) spans."""
    vals, nulls = [], 0
    for r in rows:
        for s in r.get("spans", []):
            if s.get("name") != name:
                continue
            d = span_duration(s)
            if d is None:
                nulls += 1
            else:
                vals.append(d)
    return vals, nulls


def milestone_values(rows: list[dict], name: str):
    """Start offset from t0 and end offset from t0 for a span (None entries skipped)."""
    starts, ends = [], []
    for r in rows:
        t0 = r["t0"]
        for s in r.get("spans", []):
            if s.get("name") != name:
                continue
            start, end, dur = s.get("start"), s.get("end"), span_duration(s)
            if start is None and end is not None and dur is not None:
                start = end - dur
            if start is not None:
                starts.append(float(start - t0))
            if end is not None:
                ends.append(float(end - t0))
    return starts, ends


def last_end_offsets(rows: list[dict]) -> list[float]:
    out = []
    for r in rows:
        ends = [s["end"] for s in r.get("spans", []) if s.get("end") is not None]
        if ends:
            out.append(float(max(ends) - r["t0"]))
    return out


def uncovered_tail(rows: list[dict]) -> list[float]:
    out = []
    for r in rows:
        ends = [s["end"] for s in r.get("spans", []) if s.get("end") is not None]
        if ends:
            out.append(float(r["totalMs"] - (max(ends) - r["t0"])))
    return out


# ---------------------------------------------------------------- stats


def percentile(vals, p):
    xs = sorted(vals)
    if len(xs) == 1:
        return xs[0]
    k = (len(xs) - 1) * p / 100.0
    lo, hi = math.floor(k), math.ceil(k)
    if lo == hi:
        return xs[int(k)]
    return xs[lo] * (hi - k) + xs[hi] * (k - lo)


def describe(vals):
    if not vals:
        return None
    return {
        "n": len(vals),
        "mean": st.mean(vals),
        "median": st.median(vals),
        "sd": st.stdev(vals) if len(vals) > 1 else 0.0,
        "min": min(vals),
        "max": max(vals),
        "p90": percentile(vals, 90),
        "p95": percentile(vals, 95),
    }


def permutation_p(x, y, stat, n_perm, rng):
    """Two-sided permutation test for a difference between two independent samples."""
    obs = stat(y) - stat(x)
    pool = list(x) + list(y)
    n = len(x)
    hits = 0
    for _ in range(n_perm):
        rng.shuffle(pool)
        if abs(stat(pool[n:]) - stat(pool[:n])) >= abs(obs) - 1e-12:
            hits += 1
    return (hits + 1) / (n_perm + 1)


def bootstrap_ci(x, y, stat, n_boot, rng):
    diffs = []
    for _ in range(n_boot):
        xa = [rng.choice(x) for _ in x]
        ya = [rng.choice(y) for _ in y]
        diffs.append(stat(ya) - stat(xa))
    diffs.sort()
    lo = diffs[int(0.025 * len(diffs))]
    hi = diffs[min(len(diffs) - 1, int(0.975 * len(diffs)))]
    return [lo, hi]


def cliffs_delta(x, y):
    if not x or not y:
        return None
    gt = sum(1 for b in y for a in x if b > a)
    lt = sum(1 for b in y for a in x if b < a)
    return (gt - lt) / (len(x) * len(y))


def cohens_d(x, y):
    if len(x) < 2 or len(y) < 2:
        return None
    sd = math.sqrt((st.stdev(x) ** 2 + st.stdev(y) ** 2) / 2)
    if sd == 0:
        return None
    return (st.mean(y) - st.mean(x)) / sd


def compare(x, y, n_perm, n_boot, rng):
    if not x or not y:
        return None
    da, db = describe(x), describe(y)
    res = {
        "n_a": da["n"],
        "n_b": db["n"],
        "mean_a": da["mean"],
        "mean_b": db["mean"],
        "median_a": da["median"],
        "median_b": db["median"],
        "sd_a": da["sd"],
        "sd_b": db["sd"],
        "min_a": da["min"],
        "max_a": da["max"],
        "min_b": db["min"],
        "max_b": db["max"],
        "p90_a": da["p90"],
        "p90_b": db["p90"],
        "p95_a": da["p95"],
        "p95_b": db["p95"],
        "diff_mean": db["mean"] - da["mean"],
        "diff_median": db["median"] - da["median"],
        "p_mean": permutation_p(x, y, st.mean, n_perm, rng),
        "p_median": permutation_p(x, y, st.median, n_perm, rng),
        "ci_mean": bootstrap_ci(x, y, st.mean, n_boot, rng) if n_boot else None,
        "ci_median": bootstrap_ci(x, y, st.median, n_boot, rng) if n_boot else None,
        "cliffs_delta": cliffs_delta(x, y),
        "cohens_d": cohens_d(x, y),
    }
    return res


# ---------------------------------------------------------------- analysis


def meta_values(rows, field):
    return sorted({str(r[field]) for r in rows if r.get(field) is not None})


def analyze_dirs(dir_a, dir_b, labels=("A", "B"), n_perm=10000, n_boot=10000, seed=42):
    rows_a = load_dir(dir_a)
    rows_b = load_dir(dir_b)
    rng = random.Random(seed)
    label_a, label_b = labels

    hints = []

    # -- metadata
    metadata = {}
    for field in META_FIELDS:
        metadata[field] = {
            "a": meta_values(rows_a, field),
            "b": meta_values(rows_b, field),
        }
    strict_bad = [
        f for f in STRICT_META_FIELDS
        if metadata[f]["a"] and metadata[f]["b"] and metadata[f]["a"] != metadata[f]["b"]
    ]
    for field in strict_bad:
        hints.append(
            f"Metadata differs for `{field}`: {label_a}={metadata[field]['a']} "
            f"vs {label_b}={metadata[field]['b']}. The comparison is confounded unless this was intended."
        )
    if len(rows_a) != len(rows_b):
        hints.append(f"Run counts differ: {label_a} n={len(rows_a)} vs {label_b} n={len(rows_b)}.")

    # -- primary metric
    total_a = [float(r["totalMs"]) for r in rows_a]
    total_b = [float(r["totalMs"]) for r in rows_b]
    primary = compare(total_a, total_b, n_perm, n_boot, rng)

    # -- spans
    names = sorted({
        s.get("name")
        for r in rows_a + rows_b
        for s in r.get("spans", [])
        if s.get("name")
    })
    segments = {}
    for name in names:
        va, null_a = span_values(rows_a, name)
        vb, null_b = span_values(rows_b, name)
        comp = compare(va, vb, n_perm, n_boot, rng)
        segments[name] = {
            "null_a": null_a,
            "null_b": null_b,
            "complete_a": len(va),
            "complete_b": len(vb),
            "comparison": comp,
        }
        if null_a != null_b:
            hints.append(
                f"Completeness differs for `{name}`: incomplete spans {label_a}={null_a}, "
                f"{label_b}={null_b}. Means use complete spans only — placement is not comparable."
            )
        elif null_a > 0 and null_b > 0:
            hints.append(f"`{name}` is incomplete in both variants ({label_a}={null_a}, {label_b}={null_b} nulls).")
        if comp is None and (null_a or null_b):
            hints.append(f"`{name}` has no complete spans in one variant; it cannot be compared.")

    # -- milestones
    milestones = {}
    for name in names:
        sa, ea = milestone_values(rows_a, name)
        sb, eb = milestone_values(rows_b, name)
        end_comp = compare(ea, eb, n_perm, 0, rng)
        start_comp = compare(sa, sb, 0, 0, rng)
        milestones[name] = {
            "start": start_comp,
            "end": end_comp,
        }

    # -- reconciliation
    last_a, last_b = last_end_offsets(rows_a), last_end_offsets(rows_b)
    tail_a, tail_b = uncovered_tail(rows_a), uncovered_tail(rows_b)
    reconciliation = {
        "last_span_end": compare(last_a, last_b, n_perm, n_boot, rng),
        "uncovered_tail": compare(tail_a, tail_b, n_perm, n_boot, rng),
    }

    # -- hints derived from results
    ci = primary["ci_mean"]
    primary_ci_includes_zero = bool(ci) and ci[0] <= 0 <= ci[1]
    primary_better = bool(ci) and ci[1] < 0
    primary_worse = bool(ci) and ci[0] > 0

    movers = []
    for name, seg in segments.items():
        comp = seg["comparison"]
        if comp and comp["p_mean"] < ALPHA and abs(comp["diff_mean"]) >= MIN_MOVE_MS:
            movers.append((name, comp))

    if primary_ci_includes_zero and movers:
        parts = ", ".join(f"`{n}` ({c['diff_mean']:+.1f} ms, p={c['p_mean']:.3f})" for n, c in movers)
        hints.append(
            "End-to-end result is inconclusive while segments moved: "
            f"{parts}. Check milestones and gaps: the saving may have been absorbed before the end of the flow."
        )
    if primary_better and not movers:
        hints.append(
            "End-to-end total improved but no individual span moved by >= "
            f"{MIN_MOVE_MS:.0f} ms (p < {ALPHA}). Check milestones, sample noise, and spans outside this report."
        )
    if primary_worse and not any(c["diff_mean"] > 0 for _, c in movers):
        hints.append(
            "End-to-end total got slower but no individual span shows a matching slowdown. Check gaps, "
            "sample noise, and spans outside this report."
        )
    last_comp = reconciliation["last_span_end"]
    if primary_better and last_comp and last_comp["ci_mean"] and last_comp["ci_mean"][1] >= 0:
        hints.append(
            "totalMs improved, but the last completed span's end offset did not clearly improve: "
            "check the uncovered tail (time between last span end and totalMs)."
        )
    for n, c in movers:
        seg = segments[n]
        if seg["null_a"] or seg["null_b"]:
            hints.append(f"`{n}` moved but has incomplete spans; verify completeness before trusting it.")

    md = render_markdown(
        label_a, label_b, dir_a, dir_b, rows_a, rows_b, metadata,
        primary, segments, milestones, reconciliation, hints, names
    )
    summary = {
        "dirs": {"a": dir_a, "b": dir_b},
        "labels": {"a": label_a, "b": label_b},
        "n": {"a": len(rows_a), "b": len(rows_b)},
        "metadata": metadata,
        "primary": primary,
        "segments": segments,
        "milestones": milestones,
        "reconciliation": reconciliation,
        "hints": hints,
    }
    return md, summary


# ---------------------------------------------------------------- rendering


def fmt(v, signed=False, digits=1):
    if v is None:
        return "—"
    return f"{v:+.{digits}f}" if signed else f"{v:.{digits}f}"


def fmt_p(p):
    if p is None:
        return "—"
    return "<0.001" if p < 0.001 else f"{p:.3f}"


def fmt_ci(ci):
    if not ci:
        return "—"
    return f"[{ci[0]:+.1f}, {ci[1]:+.1f}]"


def fmt_range(lo, hi):
    if lo is None or hi is None:
        return "—"
    return f"{lo:.0f}–{hi:.0f}"


def render_markdown(label_a, label_b, dir_a, dir_b, rows_a, rows_b, metadata,
                    primary, segments, milestones, reconciliation, hints, names):
    L = []
    L.append("# Performance comparison")
    L.append("")
    L.append(f"- {label_a}: `{dir_a}` (n={len(rows_a)})")
    L.append(f"- {label_b}: `{dir_b}` (n={len(rows_b)})")
    L.append("- Difference is candidate minus baseline: negative = faster.")
    L.append("")

    L.append("## Metadata")
    L.append("")
    L.append(f"| Field | {label_a} | {label_b} |")
    L.append("|---|---|---|")
    for field, vals in metadata.items():
        a = ", ".join(vals["a"]) if vals["a"] else "—"
        b = ", ".join(vals["b"]) if vals["b"] else "—"
        L.append(f"| {field} | {a} | {b} |")
    L.append("")

    L.append("## Primary metric: `totalMs`")
    L.append("")
    L.append(f"| Metric | {label_a} | {label_b} | Diff (B − A) | 95% CI (mean) | p (mean) | p (median) |")
    L.append("|---|---|---|---|---|---|---|")
    p = primary
    L.append(f"| n | {p['n_a']} | {p['n_b']} | | | | |")
    L.append(f"| Mean (ms) | {fmt(p['mean_a'])} | {fmt(p['mean_b'])} | {fmt(p['diff_mean'], True)} | {fmt_ci(p['ci_mean'])} | {fmt_p(p['p_mean'])} | |")
    L.append(f"| Median (ms) | {fmt(p['median_a'])} | {fmt(p['median_b'])} | {fmt(p['diff_median'], True)} | {fmt_ci(p['ci_median'])} | | {fmt_p(p['p_median'])} |")
    L.append(f"| p90 (ms) | {fmt(p['p90_a'])} | {fmt(p['p90_b'])} | | | | |")
    L.append(f"| SD (ms) | {fmt(p['sd_a'])} | {fmt(p['sd_b'])} | | | | |")
    L.append(f"| Min–max (ms) | {fmt_range(p['min_a'], p['max_a'])} | {fmt_range(p['min_b'], p['max_b'])} | | | | |")
    L.append(f"| Cliff's delta | | | {fmt(p['cliffs_delta'], True, 2)} | | | |")
    L.append(f"| Cohen's d | | | {fmt(p['cohens_d'], True, 2)} | | | |")
    L.append("")

    L.append("## Segments (complete spans only)")
    L.append("")
    L.append(f"| Span | n {label_a} | null {label_a} | mean {label_a} | median {label_a} | p90 {label_a} | n {label_b} | null {label_b} | mean {label_b} | median {label_b} | p90 {label_b} | Δ mean | 95% CI | p | Δ median | flag |")
    L.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    ordered = sorted(
        names,
        key=lambda n: (
            segments[n]["comparison"]["mean_a"] if segments[n]["comparison"] else -1
        ),
        reverse=True,
    )
    for n in ordered:
        seg = segments[n]
        c = seg["comparison"]
        if c is None:
            L.append(
                f"| {n} | {seg['complete_a']} | {seg['null_a']} | — | — | — | {seg['complete_b']} | {seg['null_b']} | — | — | — | — | — | — | — | incomplete |"
            )
            continue
        flag = ""
        if c["p_mean"] < ALPHA:
            flag = "**moved**" if abs(c["diff_mean"]) >= MIN_MOVE_MS else "sig"
        L.append(
            f"| {n} | {seg['complete_a']} | {seg['null_a']} | {fmt(c['mean_a'])} | {fmt(c['median_a'])} | {fmt(c['p90_a'])} "
            f"| {seg['complete_b']} | {seg['null_b']} | {fmt(c['mean_b'])} | {fmt(c['median_b'])} | {fmt(c['p90_b'])} "
            f"| {fmt(c['diff_mean'], True)} | {fmt_ci(c['ci_mean'])} | {fmt_p(c['p_mean'])} | {fmt(c['diff_median'], True)} | {flag} |"
        )
    L.append("")

    L.append("## Milestones (median offset from `t0`, ms)")
    L.append("")
    L.append(f"| Span | start {label_a} | start {label_b} | Δ start | end {label_a} | end {label_b} | Δ end | p (Δ end median) |")
    L.append("|---|---|---|---|---|---|---|---|")
    def start_key(n):
        m = milestones[n]["start"]
        return m["median_a"] if m else float("inf")
    for n in sorted(names, key=start_key):
        m = milestones[n]
        s, e = m["start"], m["end"]
        if s is None and e is None:
            continue
        sa = fmt(s["median_a"]) if s else "—"
        sb = fmt(s["median_b"]) if s else "—"
        ds = fmt(s["diff_median"], True) if s else "—"
        ea = fmt(e["median_a"]) if e else "—"
        eb = fmt(e["median_b"]) if e else "—"
        de = fmt(e["diff_median"], True) if e else "—"
        pe = fmt_p(e["p_median"]) if e else "—"
        L.append(f"| {n} | {sa} | {sb} | {ds} | {ea} | {eb} | {de} | {pe} |")
    L.append("")

    L.append("## Reconciliation")
    L.append("")
    L.append(f"| Metric | {label_a} median | {label_b} median | Δ median | Δ mean | 95% CI (mean) | p (mean) |")
    L.append("|---|---|---|---|---|---|---|")
    labels = {
        "last_span_end": "Last completed span end offset from `t0`",
        "uncovered_tail": "Uncovered tail (`totalMs` − last span end)",
    }
    for key in ("last_span_end", "uncovered_tail"):
        c = reconciliation[key]
        if c is None:
            L.append(f"| {labels[key]} | — | — | — | — | — | — |")
            continue
        L.append(
            f"| {labels[key]} | {fmt(c['median_a'])} | {fmt(c['median_b'])} | {fmt(c['diff_median'], True)} "
            f"| {fmt(c['diff_mean'], True)} | {fmt_ci(c['ci_mean'])} | {fmt_p(c['p_mean'])} |"
        )
    L.append("")

    L.append("## Hints")
    L.append("")
    if hints:
        for h in hints:
            L.append(f"- {h}")
    else:
        L.append("- No automatic warnings.")
    L.append("")
    L.append("Secondary spans are exploratory: with this many comparisons one p < 0.05 span can be")
    L.append("chance. The primary metric (`totalMs`) decides; read docs/05-analyze.md before deciding.")
    L.append("")
    return "\n".join(L)


# ---------------------------------------------------------------- CLI


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description="Compare two folders of per-launch span reports.")
    ap.add_argument("dir_a", help="folder of baseline span JSON files")
    ap.add_argument("dir_b", help="folder of candidate span JSON files")
    ap.add_argument("--labels", default="", help="comma-separated labels, e.g. baseline,candidate")
    ap.add_argument("--permutations", type=int, default=10000, help="permutation shuffles (default 10000)")
    ap.add_argument("--bootstrap", type=int, default=10000, help="bootstrap resamples (default 10000)")
    ap.add_argument("--seed", type=int, default=42, help="random seed (default 42)")
    ap.add_argument("--out", default="", help="write markdown report to this file")
    ap.add_argument("--json", default="", help="write machine-readable summary JSON to this file")
    return ap.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    if args.labels:
        labels = [x.strip() for x in args.labels.split(",")]
        if len(labels) != 2 or not all(labels):
            raise SystemExit("--labels expects exactly two comma-separated names")
    else:
        labels = (os.path.basename(os.path.normpath(args.dir_a)) or "A",
                  os.path.basename(os.path.normpath(args.dir_b)) or "B")
    if args.permutations < 100 or args.bootstrap < 100:
        raise SystemExit("--permutations and --bootstrap must be >= 100")
    md, summary = analyze_dirs(
        args.dir_a, args.dir_b, labels=labels,
        n_perm=args.permutations, n_boot=args.bootstrap, seed=args.seed,
    )
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(md)
    else:
        print(md)
    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(summary, fh, indent=2, sort_keys=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())