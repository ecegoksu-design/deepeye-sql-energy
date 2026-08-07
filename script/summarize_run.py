#!/usr/bin/env python3

import argparse
import csv
import json
from pathlib import Path
from statistics import mean
from typing import Any, Dict, Iterable, List, Optional


PHASES = [
    ("value_retrieval", "Online Retrieval"),
    ("few_shot_preparation", "Few-shot preparation"),
    ("schema_linking", "Schema Linking"),
    ("sql_generation", "SQL Generation"),
    ("sql_revision", "SQL Revision"),
    ("sql_selection", "SQL Selection"),
]


def _load_snapshot_items(snapshot_path: Path) -> List[Dict[str, Any]]:
    items_path = snapshot_path.with_name(f"{snapshot_path.name}.data") / "items.jsonl"
    if not items_path.exists():
        raise FileNotFoundError(f"Snapshot items file not found: {items_path}")

    items: List[Dict[str, Any]] = []
    with items_path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            record = json.loads(line)
            items.append(record)
    if not items:
        raise ValueError(f"No items found in snapshot: {items_path}")
    return items


def _load_run_config(run_dir: Path) -> Dict[str, Any]:
    config_path = run_dir / "config.toml"
    if not config_path.exists():
        raise FileNotFoundError(f"Run config not found: {config_path}")
    return {"config_path": config_path}


def _load_stage_energy_wh(run_dir: Path, stage_name: str) -> float:
    return _load_stage_metric_sum(run_dir, [stage_name], "energy_consumed") * 1000.0


def _load_stage_duration_s(run_dir: Path, stage_name: str) -> float:
    return _load_stage_metric_sum(run_dir, [stage_name], "duration")


def _load_stage_metric_sum(run_dir: Path, stage_names: List[str], field_name: str) -> float:
    total = 0.0
    for stage_name in stage_names:
        emissions_path = run_dir / "codecarbon" / stage_name / "emissions.csv"
        if not emissions_path.exists():
            continue

        last_row: Optional[Dict[str, str]] = None
        with emissions_path.open("r", encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            for row in reader:
                last_row = row

        if not last_row:
            continue

        total += float(last_row.get(field_name, "0") or 0.0)
    return total


def _get_item_time(item: Dict[str, Any], phase: str) -> float:
    artifacts = item.get("pipeline_artifacts", {})
    if phase == "value_retrieval":
        return float(artifacts.get("value_retrieval", {}).get("value_retrieval_time") or 0.0)
    if phase == "few_shot_preparation":
        meta = item.get("input", {}).get("few_shot_preparation_metadata") or {}
        prep_time = meta.get("preparation_time")
        return float(prep_time or 0.0)
    if phase == "schema_linking":
        return float(artifacts.get("schema_linking", {}).get("schema_linking_time") or 0.0)
    if phase == "sql_generation":
        return float(artifacts.get("sql_generation", {}).get("sql_generation_time") or 0.0)
    if phase == "sql_revision":
        return float(artifacts.get("sql_revision", {}).get("sql_revision_time") or 0.0)
    if phase == "sql_selection":
        return float(artifacts.get("sql_selection", {}).get("sql_selection_time") or 0.0)
    raise KeyError(phase)


def _get_question(item: Dict[str, Any]) -> str:
    return str(item.get("input", {}).get("question", ""))


def _get_stage_value(item: Dict[str, Any], phase: str, key: str) -> Any:
    artifacts = item.get("pipeline_artifacts", {})
    if phase == "value_retrieval":
        return artifacts.get("value_retrieval", {}).get(key)
    if phase == "few_shot_preparation":
        return item.get("input", {}).get("few_shot_preparation_metadata", {}).get(key)
    if phase == "schema_linking":
        return artifacts.get("schema_linking", {}).get(key)
    if phase == "sql_generation":
        return artifacts.get("sql_generation", {}).get(key)
    if phase == "sql_revision":
        return artifacts.get("sql_revision", {}).get(key)
    if phase == "sql_selection":
        return artifacts.get("sql_selection", {}).get(key)
    return None


def summarize_run(run_dir: Path) -> None:
    snapshot_candidates = [
        "sql_selection.snapshot",
        "sql_revision.snapshot",
        "sql_generation.snapshot",
        "schema_linking.snapshot",
        "few_shot_preparation.snapshot",
        "value_retrieval.snapshot",
        "dataset.snapshot",
    ]
    items = None
    for snapshot_name in snapshot_candidates:
        candidate = run_dir / snapshot_name
        if candidate.exists():
            items = _load_snapshot_items(candidate)
            break
    if items is None:
        raise FileNotFoundError(f"No structured snapshot found in {run_dir}")
    num_queries = len(items)

    phase_available = {
        "value_retrieval": (run_dir / "value_retrieval.snapshot").exists() or (run_dir / "codecarbon" / "run_value_retrieval" / "emissions.csv").exists(),
        "few_shot_preparation": (run_dir / "few_shot_preparation.snapshot").exists() or (run_dir / "codecarbon" / "run_few_shot_preparation" / "emissions.csv").exists() or (run_dir / "codecarbon" / "build_few_shot_index" / "emissions.csv").exists(),
        "schema_linking": (run_dir / "schema_linking.snapshot").exists() or (run_dir / "codecarbon" / "run_schema_linking" / "emissions.csv").exists(),
        "sql_generation": (run_dir / "sql_generation.snapshot").exists() or (run_dir / "codecarbon" / "run_sql_generation" / "emissions.csv").exists(),
        "sql_revision": (run_dir / "sql_revision.snapshot").exists() or (run_dir / "codecarbon" / "run_sql_revision" / "emissions.csv").exists(),
        "sql_selection": (run_dir / "sql_selection.snapshot").exists() or (run_dir / "codecarbon" / "run_sql_selection" / "emissions.csv").exists(),
    }

    summary_rows = []
    per_query_rows = []

    for phase_key, phase_label in PHASES:
        times = [_get_item_time(item, phase_key) for item in items] if phase_available[phase_key] else []
        total_time = sum(times)
        min_time = min(times) if times else 0.0
        max_time = max(times) if times else 0.0
        avg_time = mean(times) if times else 0.0
        if phase_key == "few_shot_preparation":
            energy_wh = _load_stage_metric_sum(
                run_dir,
                ["build_few_shot_index", "run_few_shot_preparation"],
                "energy_consumed",
            ) * 1000.0
            duration_s = _load_stage_metric_sum(
                run_dir,
                ["build_few_shot_index", "run_few_shot_preparation"],
                "duration",
            )
        else:
            energy_wh = _load_stage_energy_wh(run_dir, _energy_stage_name(phase_key)) if phase_available[phase_key] else 0.0
            duration_s = _load_stage_duration_s(run_dir, _energy_stage_name(phase_key)) if phase_available[phase_key] else 0.0
        summary_rows.append(
            {
                "Phase": phase_label,
                "Time (s)": f"{total_time:.6f}" if times else "",
                "Min Time (s)": f"{min_time:.6f}" if times else "",
                "Max Time (s)": f"{max_time:.6f}" if times else "",
                "Avg Time (s)": f"{avg_time:.6f}" if times else "",
                "Wall-clock Duration (s)": f"{duration_s:.6f}" if phase_available[phase_key] else "",
                "Energy consumed (Wh)": f"{energy_wh:.6f}" if phase_available[phase_key] else "",
            }
        )

    total_time = sum(float(row["Time (s)"]) for row in summary_rows if row["Time (s)"])
    total_avg_time = sum(float(row["Avg Time (s)"]) for row in summary_rows if row["Avg Time (s)"])
    total_duration = sum(float(row["Wall-clock Duration (s)"]) for row in summary_rows if row["Wall-clock Duration (s)"])
    total_energy = sum(float(row["Energy consumed (Wh)"]) for row in summary_rows if row["Energy consumed (Wh)"])
    summary_rows.append(
        {
            "Phase": "Total",
            "Time (s)": f"{total_time:.6f}",
            "Min Time (s)": "",
            "Max Time (s)": "",
            "Avg Time (s)": f"{total_avg_time:.6f}",
            "Wall-clock Duration (s)": f"{total_duration:.6f}",
            "Energy consumed (Wh)": f"{total_energy:.6f}",
        }
    )

    output_summary = run_dir / "run_summary.csv"
    with output_summary.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "Phase",
                "Time (s)",
                "Min Time (s)",
                "Max Time (s)",
                "Avg Time (s)",
                "Wall-clock Duration (s)",
                "Energy consumed (Wh)",
            ],
        )
        writer.writeheader()
        writer.writerows(summary_rows)

    per_query_fieldnames = [
        "Query No.",
        "Natural lanague Query",
        "Online Retrival Time (s)",
        "Few-shot preparation Time (s)",
        "Schema Linking Time (s)",
        "SQL Generation Time (s)",
        "SQL Revision Time (s)",
        "SQL Selection Time (s)",
    ]
    for idx, item in enumerate(items, start=1):
        row = {
            "Query No.": idx,
            "Natural lanague Query": _get_question(item),
            "Online Retrival Time (s)": f"{_get_item_time(item, 'value_retrieval'):.6f}",
            "Few-shot preparation Time (s)": f"{_get_item_time(item, 'few_shot_preparation'):.6f}" if phase_available["few_shot_preparation"] else "",
            "Schema Linking Time (s)": f"{_get_item_time(item, 'schema_linking'):.6f}" if phase_available["schema_linking"] else "",
            "SQL Generation Time (s)": f"{_get_item_time(item, 'sql_generation'):.6f}" if phase_available["sql_generation"] else "",
            "SQL Revision Time (s)": f"{_get_item_time(item, 'sql_revision'):.6f}" if phase_available["sql_revision"] else "",
            "SQL Selection Time (s)": f"{_get_item_time(item, 'sql_selection'):.6f}" if phase_available["sql_selection"] else "",
        }
        per_query_rows.append(row)

    output_per_query = run_dir / "run_summary_per_query.csv"
    with output_per_query.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=per_query_fieldnames)
        writer.writeheader()
        writer.writerows(per_query_rows)

    print(output_summary)
    print(output_per_query)


def _energy_stage_name(phase_key: str) -> str:
    return {
        "value_retrieval": "run_value_retrieval",
        "few_shot_preparation": "run_few_shot_preparation",
        "schema_linking": "run_schema_linking",
        "sql_generation": "run_sql_generation",
        "sql_revision": "run_sql_revision",
        "sql_selection": "run_sql_selection",
    }[phase_key]


def main() -> None:
    parser = argparse.ArgumentParser(description="Summarize a DeepEye-SQL run into phase and per-query CSVs.")
    parser.add_argument(
        "run_dir",
        nargs="?",
        default="workspace/run_without_fine_tuning/spider-test",
        help="Run directory containing the .snapshot files and codecarbon outputs.",
    )
    args = parser.parse_args()
    summarize_run(Path(args.run_dir))


if __name__ == "__main__":
    main()
