#!/usr/bin/env python3
"""Write breakdown.csv (phase, time_seconds, energy_kwh) from CodeCarbon per-phase output."""

import csv
import sys
from pathlib import Path

PHASES = [
    ("preprocess_dataset",        "Dataset preprocessing"),
    ("create_vector_db_parallel", "Vector database construction (offline value indexing)"),
    ("run_value_retrieval",       "Semantic value retrieval"),
    ("build_few_shot_index",      "Few-shot index construction (offline)"),
    ("run_few_shot_preparation",  "Dynamic few-shot preparation"),
    ("run_schema_linking",        "Robust schema linking"),
    ("run_sql_generation",        "N-version SQL generation (3 generators)"),
    ("run_sql_revision",          "SQL unit testing and revision (tool-chain)"),
    ("run_sql_selection",         "Confidence-aware SQL selection"),
    ("evaluation",                "Evaluation"),
]


def main():
    if len(sys.argv) < 2:
        raise SystemExit("usage: make_breakdown.py RUN_DIR [OUTPUT_CSV]")
    run_dir = Path(sys.argv[1])
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else run_dir / "breakdown.csv"
    cc = run_dir / "codecarbon"

    rows, t_tot, e_tot = [], 0.0, 0.0
    for key, label in PHASES:
        f = cc / key / "emissions.csv"
        if not f.exists():
            print(f"missing: {f}", file=sys.stderr)
            continue
        recs = list(csv.DictReader(open(f)))
        if not recs:
            print(f"empty: {f}", file=sys.stderr)
            continue
        t = sum(float(r["duration"]) for r in recs)
        e = sum(float(r["energy_consumed"]) for r in recs)
        rows.append((label, t, e))
        t_tot += t
        e_tot += e

    known = {k for k, _ in PHASES}
    for f in sorted(cc.glob("*/emissions.csv")):
        if f.parent.name not in known:
            print(f"WARNING unmapped phase, not included: {f.parent.name}", file=sys.stderr)

    with open(out, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["phase", "time_seconds", "energy_kwh"])
        for label, t, e in rows:
            w.writerow([label, f"{t:.6f}", f"{e:.9f}"])
        w.writerow(["TOTAL PIPELINE", f"{t_tot:.6f}", f"{e_tot:.9f}"])

    print(out)
    for label, t, e in rows + [("TOTAL PIPELINE", t_tot, e_tot)]:
        print(f"  {label:56}{t:11.1f}s {e:12.6f} kWh")


if __name__ == "__main__":
    main()
