#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WORKSPACE_DIR="${ROOT_DIR}/workspace"
OUTPUT_CSV="${WORKSPACE_DIR}/energy.csv"
DATASET_SNAPSHOT="${WORKSPACE_DIR}/runs/spider-test/dataset.snapshot"

STAGES=(
  "preprocess_dataset"
  "create_vector_db_parallel"
  "run_value_retrieval"
  "build_few_shot_index"
  "run_few_shot_preparation"
  "run_schema_linking"
  "run_sql_generation"
  "run_sql_revision"
  "run_sql_selection"
    "evaluation"
)

python - "$ROOT_DIR" "$OUTPUT_CSV" "$DATASET_SNAPSHOT" "${STAGES[@]}" <<'PY'
import csv
import json
import sys
from pathlib import Path

root_dir = Path(sys.argv[1])
output_csv = Path(sys.argv[2])
dataset_snapshot = Path(sys.argv[3])
stages = sys.argv[4:]

workspace = root_dir / "workspace"
rows = []
total_energy_kwh = 0.0
total_co2_kg = 0.0

num_queries = None
if dataset_snapshot.exists():
    try:
        manifest = json.loads(dataset_snapshot.read_text(encoding="utf-8"))
        num_queries = manifest.get("num_items")
    except Exception:
        num_queries = None

if not isinstance(num_queries, int) or num_queries <= 0:
    raise SystemExit(
        f"Could not determine number of queries from {dataset_snapshot}. "
        "Make sure the dataset snapshot exists and contains num_items."
    )

for stage in stages:
    emissions_file = workspace / "runs" / "spider-test" / "codecarbon" / stage / "emissions.csv"
    energy_wh = ""
    co2_g = ""
    if emissions_file.exists():
        with emissions_file.open("r", newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            last_row = None
            for row in reader:
                last_row = row
            if last_row:
                energy_raw = last_row.get("energy_consumed", "").strip()
                co2_raw = last_row.get("emissions", "").strip()
                if energy_raw:
                    energy_kwh = float(energy_raw)
                    energy_wh = f"{energy_kwh * 1000.0}"
                    try:
                        total_energy_kwh += energy_kwh
                    except ValueError:
                        pass
                if co2_raw:
                    co2_kg = float(co2_raw)
                    co2_g = f"{co2_kg * 1000.0}"
                    try:
                        total_co2_kg += co2_kg
                    except ValueError:
                        pass
    energy_per_query_wh = ""
    co2_per_query_g = ""
    if energy_wh:
        energy_per_query_wh = f"{(float(energy_wh) / num_queries)}"
    if co2_g:
        co2_per_query_g = f"{(float(co2_g) / num_queries)}"
    rows.append({
        "stage": stage,
        "energy_consumed_wh": energy_wh,
        "energy_per_query_wh": energy_per_query_wh,
        "co2_emission_g": co2_g,
        "co2_per_query_g": co2_per_query_g,
    })

rows.append({
    "stage": "total",
    "energy_consumed_wh": f"{total_energy_kwh * 1000.0}",
    "energy_per_query_wh": f"{(total_energy_kwh * 1000.0) / num_queries}",
    "co2_emission_g": f"{total_co2_kg * 1000.0}",
    "co2_per_query_g": f"{(total_co2_kg * 1000.0) / num_queries}",
})

output_csv.parent.mkdir(parents=True, exist_ok=True)
with output_csv.open("w", newline="", encoding="utf-8") as f:
    writer = csv.DictWriter(
        f,
        fieldnames=[
            "stage",
            "energy_consumed_wh",
            "energy_per_query_wh",
            "co2_emission_g",
            "co2_per_query_g",
        ],
    )
    writer.writeheader()
    writer.writerows(rows)

print(output_csv)
PY
