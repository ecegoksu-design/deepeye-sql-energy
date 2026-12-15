#!/usr/bin/env python3

import csv
import sys
from pathlib import Path
from typing import Optional


STAGES = [
    "preprocess_dataset",
    "create_vector_db_parallel",
    "run_value_retrieval",
    "build_few_shot_index",
    "run_few_shot_preparation",
    "run_schema_linking",
    "run_sql_generation",
    "run_sql_revision",
    "run_sql_selection",
    "evaluation",
]


def read_emissions(path: Path) -> Optional[float]:
    if not path.exists():
        return None
    with path.open("r", newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    if not rows:
        return None
    value = rows[-1].get("emissions", "").strip()
    try:
        return float(value) if value else None
    except ValueError:
        return None


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("usage: report_carbon_emissions.py RUN_DIR")
    run_dir = Path(sys.argv[1])
    values = []
    for stage in STAGES:
        values.append((stage, read_emissions(run_dir / "codecarbon" / stage / "emissions.csv")))

    total = sum(value for _, value in values if value is not None)
    print()
    print("Carbon emissions by phase")
    print("=" * 54)
    print(f"{'Phase':<34} {'CO2 (kg)':>12} {'CO2 (g)':>12}")
    print("-" * 54)
    for stage, value in values:
        if value is None:
            print(f"{stage:<34} {'N/A':>12} {'N/A':>12}")
        else:
            print(f"{stage:<34} {value:>12.9f} {value * 1000.0:>12.6f}")
    print("-" * 54)
    print(f"{'TOTAL':<34} {total:>12.9f} {total * 1000.0:>12.6f}")
    print("=" * 54)


if __name__ == "__main__":
    main()
