#!/usr/bin/env python3
"""Tests for scripts/tsv_to_spans.py."""
import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("tsv_to_spans", ROOT / "scripts" / "tsv_to_spans.py")
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)
ANALYZER_SPEC = importlib.util.spec_from_file_location("analyze_spans", ROOT / "scripts" / "analyze_spans.py")
analyzer = importlib.util.module_from_spec(ANALYZER_SPEC)
ANALYZER_SPEC.loader.exec_module(analyzer)

HEADER = "run\tepoch_ms\tthis_time_ms\ttotal_time_ms\twait_time_ms\tstatus\tspan_file\n"


class TsvToSpansTests(unittest.TestCase):
    def test_converts_rows_and_skips_missing_totals(self):
        with tempfile.TemporaryDirectory() as tmp:
            tsv = os.path.join(tmp, "summary.tsv")
            with open(tsv, "w", encoding="utf-8") as fh:
                fh.write(HEADER)
                fh.write("1\t1000000\t400\t450\t480\tok\t\n")
                fh.write("2\t1001000\t\t\t\tunknown\t\n")
                fh.write("3\t1002000\t390\t440\t470\tok\t\n")
            out_dir = os.path.join(tmp, "spans")
            written, skipped = mod.convert(tsv, out_dir, app_version="1.0", device="Pixel 8", os_version="15")
            self.assertEqual((written, skipped), (2, 1))
            files = sorted(os.listdir(out_dir))
            self.assertEqual(len(files), 2)
            with open(os.path.join(out_dir, files[0]), encoding="utf-8") as fh:
                rec = json.load(fh)
            self.assertEqual(rec["totalMs"], 450)
            self.assertEqual(rec["spans"][0]["name"], "am_start_total")
            self.assertEqual(rec["deviceModel"], "Pixel 8")

            # The analyzer can consume the converted folder.
            other = os.path.join(tmp, "other")
            os.makedirs(other)
            with open(os.path.join(other, "launch_1.json"), "w", encoding="utf-8") as fh:
                json.dump({"flow": "am_start_W", "appVersion": "1.1", "deviceModel": "Pixel 8",
                           "osVersion": "15", "t0": 5, "totalMs": 430,
                           "spans": [{"name": "am_start_total", "start": 5, "end": 435, "durationMs": 430}]}, fh)
            md, summary = analyzer.analyze_dirs(out_dir, other, labels=("a", "b"), n_perm=100, n_boot=100)
            self.assertIn("Primary metric", md)
            self.assertEqual(summary["segments"]["am_start_total"]["complete_a"], 2)

    def test_empty_tsv_fails_loudly(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = os.path.join(tmp, "spans")
            tsv = os.path.join(tmp, "summary.tsv")
            with open(tsv, "w", encoding="utf-8") as fh:
                fh.write(HEADER)
            with self.assertRaises(SystemExit):
                mod.main([tsv, out_dir])


if __name__ == "__main__":
    unittest.main()