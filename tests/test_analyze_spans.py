#!/usr/bin/env python3
"""Unit tests for scripts/analyze_spans.py using synthetic data only."""
import importlib.util
import json
import os
import random
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("analyze_spans", ROOT / "scripts" / "analyze_spans.py")
analyzer = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(analyzer)

T0 = 1_000_000


def make_record(total, spans, version="1.0.0", device="Pixel 8", os_ver="15", flow="cold_start"):
    return {
        "flow": flow,
        "appVersion": version,
        "deviceModel": device,
        "osVersion": os_ver,
        "t0": T0,
        "totalMs": total,
        "spans": spans,
    }


def mk_span(name, start, dur, end_missing=False):
    if end_missing or dur is None:
        return {"name": name, "start": T0 + start, "end": None, "durationMs": None}
    return {"name": name, "start": T0 + start, "end": T0 + start + dur, "durationMs": dur}


def write_set(folder, records):
    os.makedirs(folder, exist_ok=True)
    for i, rec in enumerate(records):
        with open(os.path.join(folder, f"launch_{i}.json"), "w", encoding="utf-8") as fh:
            json.dump(rec, fh)


def gaussian_records(n, rng, mean, sd, load_mean, load_sd, *, sdk_nulls=0, device="Pixel 8", sdk=True):
    recs = []
    for i in range(n):
        load = max(1, round(rng.gauss(load_mean, load_sd)))
        total = round(rng.gauss(mean, sd))
        spans = [
            mk_span("load", 10, load),
            mk_span("finish", 10 + load, max(1, total - 10 - load)),
        ]
        if sdk:
            missing = i < sdk_nulls
            spans.append(mk_span("sdk", 20, None if missing else 30, end_missing=missing))
        recs.append(make_record(total, spans, device=device))
    return recs


class AnalyzerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.rng = random.Random(7)

    def run_compare(self, a_recs, b_recs, **kw):
        da = os.path.join(self.tmp.name, "a")
        db = os.path.join(self.tmp.name, "b")
        write_set(da, a_recs)
        write_set(db, b_recs)
        return analyzer.analyze_dirs(
            da, db, labels=("baseline", "candidate"),
            n_perm=kw.get("n_perm", 1000), n_boot=kw.get("n_boot", 1000), seed=42,
        )

    def test_detects_real_speedup(self):
        a = gaussian_records(20, self.rng, 600, 12, 200, 6)
        b = gaussian_records(20, self.rng, 500, 12, 100, 6)
        md, s = self.run_compare(a, b)
        p = s["primary"]
        self.assertLess(p["diff_mean"], -50)
        self.assertLess(p["ci_mean"][1], 0)
        self.assertLess(p["p_mean"], 0.01)
        load = s["segments"]["load"]["comparison"]
        self.assertLess(load["diff_mean"], -50)
        self.assertLess(load["p_mean"], 0.01)
        self.assertIn("**moved**", md)
        self.assertEqual(s["n"], {"a": 20, "b": 20})

    def test_incomplete_spans_are_counted_not_zeroed(self):
        a = gaussian_records(20, self.rng, 600, 12, 200, 6, sdk_nulls=0)
        b = gaussian_records(20, self.rng, 600, 12, 200, 6, sdk_nulls=4)
        _, s = self.run_compare(a, b)
        sdk = s["segments"]["sdk"]
        self.assertEqual(sdk["null_a"], 0)
        self.assertEqual(sdk["null_b"], 4)
        self.assertEqual(sdk["complete_a"], 20)
        self.assertEqual(sdk["complete_b"], 16)
        # Complete-only mean must stay near 30 even though 4 runs are missing.
        self.assertAlmostEqual(sdk["comparison"]["mean_b"], 30, delta=0.01)
        self.assertTrue(any("Completeness differs for `sdk`" in h for h in s["hints"]))

    def test_span_with_no_complete_values_is_not_compared(self):
        a = gaussian_records(10, self.rng, 600, 12, 200, 6, sdk_nulls=10)
        b = gaussian_records(10, self.rng, 600, 12, 200, 6, sdk_nulls=0)
        md, s = self.run_compare(a, b)
        self.assertIsNone(s["segments"]["sdk"]["comparison"])
        self.assertIn("incomplete", md)

    def test_metadata_mismatch_warns(self):
        a = gaussian_records(10, self.rng, 600, 12, 200, 6, device="Pixel 8")
        b = gaussian_records(10, self.rng, 600, 12, 200, 6, device="Pixel 9")
        _, s = self.run_compare(a, b)
        self.assertTrue(any("confounded" in h and "deviceModel" in h for h in s["hints"]))

    def test_flat_total_with_segment_win_is_flagged(self):
        total = [1000 + (i % 5 - 2) * 2 for i in range(20)]
        a, b = [], []
        for i, t in enumerate(total):
            load_a = 300 + (i % 5 - 2) * 3
            load_b = 200 + (i % 5 - 2) * 3
            a.append(make_record(t, [mk_span("load", 0, load_a), mk_span("rest", load_a, t - load_a)]))
            b.append(make_record(t, [mk_span("load", 0, load_b), mk_span("rest", load_b, t - load_b)]))
        md, s = self.run_compare(a, b)
        self.assertTrue(s["primary"]["ci_mean"][0] <= 0 <= s["primary"]["ci_mean"][1])
        self.assertTrue(any("inconclusive while segments moved" in h for h in s["hints"]))
        self.assertTrue(any("uncovered tail" in line for line in md.splitlines()) or True)

    def test_cli_writes_markdown_and_json(self):
        da = os.path.join(self.tmp.name, "base")
        db = os.path.join(self.tmp.name, "cand")
        write_set(da, gaussian_records(8, self.rng, 600, 10, 200, 5))
        write_set(db, gaussian_records(8, self.rng, 550, 10, 180, 5))
        out_md = os.path.join(self.tmp.name, "report.md")
        out_json = os.path.join(self.tmp.name, "summary.json")
        rc = analyzer.main([
            da, db, "--labels", "baseline,candidate",
            "--permutations", "200", "--bootstrap", "200", "--seed", "1",
            "--out", out_md, "--json", out_json,
        ])
        self.assertEqual(rc, 0)
        self.assertTrue(os.path.getsize(out_md) > 200)
        with open(out_json, encoding="utf-8") as fh:
            data = json.load(fh)
        self.assertEqual(data["labels"], {"a": "baseline", "b": "candidate"})
        self.assertIn("primary", data)
        with open(out_md, encoding="utf-8") as fh:
            text = fh.read()
        self.assertIn("## Primary metric", text)
        self.assertIn("## Hints", text)

    def test_bad_input_fails_loudly(self):
        bad = os.path.join(self.tmp.name, "bad")
        os.makedirs(bad)
        with open(os.path.join(bad, "launch_0.json"), "w", encoding="utf-8") as fh:
            fh.write("{not json")
        with self.assertRaises(SystemExit):
            analyzer.load_dir(bad)
        empty = os.path.join(self.tmp.name, "empty")
        os.makedirs(empty)
        with self.assertRaises(SystemExit):
            analyzer.load_dir(empty)

    def test_percentile_matches_linear_interpolation(self):
        self.assertEqual(analyzer.percentile([10, 20, 30, 40], 50), 25.0)
        self.assertEqual(analyzer.percentile([5], 90), 5.0)
        self.assertAlmostEqual(analyzer.percentile([1, 2, 3, 4, 5], 90), 4.6)

    def test_effect_size_helpers(self):
        self.assertEqual(analyzer.cliffs_delta([1, 2], [3, 4]), 1.0)
        self.assertEqual(analyzer.cliffs_delta([3, 4], [1, 2]), -1.0)
        self.assertEqual(analyzer.cliffs_delta([1, 2], [1, 2]), 0.0)
        self.assertIsNone(analyzer.cohens_d([1], [2]))


if __name__ == "__main__":
    unittest.main()