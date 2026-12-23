#!/usr/bin/env python3
"""Convert launch_bench.sh summary.tsv output into span JSON reports.

This lets scripts/analyze_spans.py compare plain `am start -W` timings (TotalTime)
when the app does not emit span reports. Each row becomes one launch JSON with a
single span `am_start_total` equal to TotalTime.

Usage:
    python3 tsv_to_spans.py data/baseline/summary.tsv data/baseline/am_spans \\
        --app-version 1.2.3 --device SM-S911B --os 16

Rows with an empty or non-numeric total_time_ms (e.g. warm launches where
`am start -W` printed no timing) are skipped and counted.
"""
from __future__ import annotations

import argparse
import csv
import json
import os


def convert(tsv_path, out_dir, *, flow="am_start_W", app_version="", device="", os_version="", build_id=""):
    os.makedirs(out_dir, exist_ok=True)
    written = skipped = 0
    with open(tsv_path, newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh, delimiter="\t")
        required = {"run", "epoch_ms", "total_time_ms"}
        if not reader.fieldnames or not required.issubset(set(reader.fieldnames)):
            raise SystemExit(f"{tsv_path}: expected TSV columns {sorted(required)}")
        for row in reader:
            raw_total = (row.get("total_time_ms") or "").strip()
            raw_epoch = (row.get("epoch_ms") or "").strip()
            if not raw_total.isdigit() or not raw_epoch.isdigit():
                skipped += 1
                continue
            total = int(raw_total)
            t0 = int(raw_epoch)
            rec = {
                "flow": flow,
                "t0": t0,
                "totalMs": total,
                "spans": [
                    {"name": "am_start_total", "start": t0, "end": t0 + total, "durationMs": total},
                ],
            }
            if app_version:
                rec["appVersion"] = app_version
            if device:
                rec["deviceModel"] = device
            if os_version:
                rec["osVersion"] = os_version
            if build_id:
                rec["buildId"] = build_id
            run = (row.get("run") or "x").strip() or "x"
            out_path = os.path.join(out_dir, f"launch_{run}_{t0}.json")
            with open(out_path, "w", encoding="utf-8") as out:
                json.dump(rec, out)
            written += 1
    return written, skipped


def main(argv=None):
    ap = argparse.ArgumentParser(description="Convert launch_bench.sh summary.tsv into span JSON reports.")
    ap.add_argument("tsv", help="summary.tsv produced by launch_bench.sh")
    ap.add_argument("out_dir", help="folder to write launch_*.json into")
    ap.add_argument("--flow", default="am_start_W")
    ap.add_argument("--app-version", default="")
    ap.add_argument("--device", default="")
    ap.add_argument("--os", dest="os_version", default="")
    ap.add_argument("--build-id", default="")
    args = ap.parse_args(argv)
    written, skipped = convert(
        args.tsv, args.out_dir, flow=args.flow, app_version=args.app_version,
        device=args.device, os_version=args.os_version, build_id=args.build_id,
    )
    print(f"wrote {written} span reports to {args.out_dir} (skipped {skipped} rows without TotalTime)")
    if written == 0:
        raise SystemExit("no comparable rows found")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())