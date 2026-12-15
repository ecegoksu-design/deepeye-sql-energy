#!/bin/bash

set -e

cd "$(dirname "$0")"

CONFIG_PATH="${1:?usage: bash run_ece.sh <config.toml>}"
export CONFIG_PATH

read -r RUN_SAVE_DIR FEW_SHOT_MAX_SAMPLES DATASET_TYPE DATASET_SPLIT <<<"$(python - <<'PY'
import os, tomllib
from pathlib import Path

cfg = tomllib.load(open(os.environ["CONFIG_PATH"], "rb"))
run, ds = cfg["run"], cfg.get("dataset", {})
ms = ds.get("max_samples")
exp = run.get("exp_name") or (
    f"{ds.get('type', 'spider')}_{ms}" if ms is not None
    else f"{ds.get('type', 'spider')}-{ds.get('split', 'test')}"
)
print(Path(run["save_root"]) / exp,
      ms if ms is not None else 100,
      ds.get("type", "spider"),
      ds.get("split", "test"))
PY
)"

LOG_DIR="$RUN_SAVE_DIR/logs"
mkdir -p "$LOG_DIR"

# Save all output to a run-specific log file
exec > "$LOG_DIR/run.log" 2>&1

RESOURCE_PROFILE_DIR="$RUN_SAVE_DIR/resource_profile"
mkdir -p "$RESOURCE_PROFILE_DIR"
PHASE_MARKER="$RESOURCE_PROFILE_DIR/current_phase"
printf '%s\n' "pipeline_starting" > "$PHASE_MARKER"
python script/monitor_resource_profile.py "$RUN_SAVE_DIR" 5 "$PHASE_MARKER" "$$" &
RESOURCE_MONITOR_PID=$!
cleanup_resource_monitor() {
    kill "$RESOURCE_MONITOR_PID" 2>/dev/null || true
    wait "$RESOURCE_MONITOR_PID" 2>/dev/null || true
}
trap cleanup_resource_monitor EXIT

run_phase() {
    phase_name="$1"
    shift
    printf '%s\n' "$phase_name" > "$PHASE_MARKER"
    "$@"
}

START_TIME=$(date +%s)

echo "===== DeepEye-SQL pipeline started at $(date) ====="
echo "Run directory: $RUN_SAVE_DIR"
echo "Config:        $CONFIG_PATH"
echo "Dataset:       $DATASET_TYPE / $DATASET_SPLIT, $FEW_SHOT_MAX_SAMPLES samples"

run_phase preprocess_dataset env CONFIG_PATH="$CONFIG_PATH" python runner/preprocess_dataset.py

run_phase create_vector_db_parallel env CONFIG_PATH="$CONFIG_PATH" python runner/create_vector_db_parallel.py

run_phase run_value_retrieval env CONFIG_PATH="$CONFIG_PATH" python runner/run_value_retrieval.py

run_phase build_few_shot_index env CONFIG_PATH="$CONFIG_PATH" python runner/build_few_shot_index.py --max_samples "$FEW_SHOT_MAX_SAMPLES"

run_phase run_few_shot_preparation env CONFIG_PATH="$CONFIG_PATH" python runner/run_few_shot_preparation.py

run_phase run_schema_linking env CONFIG_PATH="$CONFIG_PATH" python runner/run_schema_linking.py

run_phase run_sql_generation env CONFIG_PATH="$CONFIG_PATH" python runner/run_sql_generation.py

run_phase run_sql_revision env CONFIG_PATH="$CONFIG_PATH" python runner/run_sql_revision.py

run_phase run_sql_selection env CONFIG_PATH="$CONFIG_PATH" python runner/run_sql_selection.py

run_phase evaluation env CONFIG_PATH="$CONFIG_PATH" python runner/evaluation.py \
    --dataset_type "$DATASET_TYPE" \
    --dataset_split "$DATASET_SPLIT"

cleanup_resource_monitor
trap - EXIT

python script/plot_resource_profile.py "$RUN_SAVE_DIR"
python script/plot_resource_profile_end_to_end.py "$RUN_SAVE_DIR"

END_TIME=$(date +%s)
ELAPSED=$((END_TIME - START_TIME))

echo "===== DeepEye-SQL pipeline finished at $(date) ====="
echo "===== Total runtime: ${ELAPSED} seconds ====="
