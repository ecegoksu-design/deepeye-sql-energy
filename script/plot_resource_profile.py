#!/usr/bin/env python3

import argparse
import csv
import json
import math
import tomllib
from pathlib import Path
from typing import Dict, List

import matplotlib.pyplot as plt
import psutil


PHASES = [
    ("run_value_retrieval", "Value Retrieval"),
    ("run_schema_linking", "Schema Linking"),
    ("run_sql_generation", "SQL Generation"),
    ("run_sql_revision", "SQL Revision"),
    ("run_sql_selection", "SQL Selection"),
]

FIGSIZE = (14, 8)


def _memory_ticks(max_value: float) -> tuple[float, List[float]]:
    if max_value <= 0:
        return 1.0, [0.0]
    top = max(1.0, float(math.ceil(max_value)))
    step = top / 4.0
    ticks = [round(step * i, 2) for i in range(5)]
    ticks[-1] = top
    return top, ticks


def _read_samples(path: Path) -> List[Dict[str, float]]:
    rows: List[Dict[str, float]] = []
    if not path.exists():
        return rows

    with path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            try:
                rows.append(
                    {
                        "timestamp": float(row.get("timestamp") or 0.0),
                        "process_memory_gb": float(row.get("process_memory_gb") or 0.0),
                        "system_memory_gb": float(row.get("system_memory_gb") or 0.0),
                        "process_cpu_percent": float(row.get("process_cpu_percent") or 0.0),
                        "system_cpu_percent": float(row.get("system_cpu_percent") or 0.0),
                        "gpu_util_percent": float(row.get("gpu_util_percent") or 0.0),
                        "gpu_mem_used_gb": float(row.get("gpu_mem_used_gb") or 0.0),
                        "gpu_mem_total_gb": float(row.get("gpu_mem_total_gb") or 0.0),
                    }
                )
            except ValueError:
                continue
    return rows


def _normalize_time(rows: List[Dict[str, float]]) -> List[Dict[str, float]]:
    if not rows:
        return rows
    start = rows[0]["timestamp"]
    for row in rows:
        row["time_s"] = row["timestamp"] - start
    return rows


def _load_run_config(run_dir: Path) -> Dict[str, object]:
    config_path = run_dir / "config.toml"
    if not config_path.exists():
        return {}
    with config_path.open("rb") as f:
        return tomllib.load(f)


def _load_num_queries(run_dir: Path) -> int:
    snapshot_candidates = [
        "sql_selection.snapshot",
        "sql_revision.snapshot",
        "sql_generation.snapshot",
        "schema_linking.snapshot",
        "value_retrieval.snapshot",
        "dataset.snapshot",
    ]
    for snapshot_name in snapshot_candidates:
        items_path = run_dir / f"{snapshot_name}.data" / "items.jsonl"
        if not items_path.exists():
            continue
        count = 0
        with items_path.open("r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    count += 1
        if count > 0:
            return count
    return 0


def _load_generation_branch_count(run_dir: Path, sample_budget: int) -> int:
    snapshot_candidates = [
        "sql_generation.snapshot",
        "sql_selection.snapshot",
        "sql_revision.snapshot",
    ]
    for snapshot_name in snapshot_candidates:
        items_path = run_dir / f"{snapshot_name}.data" / "items.jsonl"
        if not items_path.exists():
            continue
        with items_path.open("r", encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                try:
                    record = json.loads(line)
                except Exception:
                    continue
                candidates = (((record.get("pipeline_artifacts") or {}).get("sql_generation") or {}).get("sql_candidates")) or []
                if not candidates:
                    continue
                count = len(candidates)
                if sample_budget > 0 and count % sample_budget == 0:
                    return max(1, count // sample_budget)
                return max(1, int(math.ceil(count / float(sample_budget or 1))))
    return 0


def _format_multiplier(parts: List[int]) -> str:
    return "*".join(str(part) for part in parts if part > 0)


def _phase_display_label(run_config: Dict[str, object], phase_dir_name: str, phase_label: str, generation_branch_count: int) -> str:
    if phase_dir_name == "run_sql_generation":
        sql_generation = (run_config.get("sql_generation") or {}) if isinstance(run_config.get("sql_generation"), dict) else {}
        budget = int(sql_generation.get("dc_sampling_budget", 0) or 0)
        multiplier = _format_multiplier([generation_branch_count, budget])
        return f"{phase_label}({multiplier})" if multiplier else phase_label
    if phase_dir_name == "run_sql_revision":
        sql_revision = (run_config.get("sql_revision") or {}) if isinstance(run_config.get("sql_revision"), dict) else {}
        budget = int(sql_revision.get("checker_sampling_budget", 0) or 0)
        sql_generation = (run_config.get("sql_generation") or {}) if isinstance(run_config.get("sql_generation"), dict) else {}
        generation_budget = int(sql_generation.get("dc_sampling_budget", 0) or 0)
        multiplier = _format_multiplier([generation_branch_count, generation_budget, 8, budget])
        return f"{phase_label}({multiplier})" if multiplier else phase_label
    return phase_label


def plot_resource_profile(run_dir: Path, output_path: Path) -> None:
    run_config = _load_run_config(run_dir)
    num_queries = _load_num_queries(run_dir)
    generation_branch_count = _load_generation_branch_count(run_dir, int((((run_config.get("sql_generation") or {}) if isinstance(run_config.get("sql_generation"), dict) else {}).get("dc_sampling_budget", 3)) or 3))
    metric_rows = [
        ("Memory (GB)", "process_memory_gb"),
        ("CPU (%)", "system_cpu_percent"),
        ("GPU Memory (GB)", "gpu_mem_used_gb"),
        ("GPU (%)", "gpu_util_percent"),
    ]
    fig, axes = plt.subplots(
        len(metric_rows),
        len(PHASES),
        figsize=FIGSIZE,
        sharex="col",
    )

    phase_data = []
    memory_max_gb = 0.0
    gpu_memory_max_gb = 0.0
    gpu_memory_total_gb = 0.0
    phase_offset = 0.0
    memory_specific_phases = {
        "run_schema_linking",
        "run_sql_generation",
        "run_sql_revision",
        "run_sql_selection",
    }
    for phase_dir_name, phase_label in PHASES:
        display_label = _phase_display_label(run_config, phase_dir_name, phase_label, generation_branch_count)
        samples_path = run_dir / "resource_profile" / phase_dir_name / "samples.csv"
        rows = _normalize_time(_read_samples(samples_path))
        if rows:
            phase_memory_max = max(row["process_memory_gb"] for row in rows)
            if phase_memory_max > memory_max_gb:
                memory_max_gb = phase_memory_max
            phase_gpu_memory_max = max(row["gpu_mem_used_gb"] for row in rows)
            if phase_gpu_memory_max > gpu_memory_max_gb:
                gpu_memory_max_gb = phase_gpu_memory_max
            phase_gpu_memory_total = max(row["gpu_mem_total_gb"] for row in rows)
            if phase_gpu_memory_total > gpu_memory_total_gb:
                gpu_memory_total_gb = phase_gpu_memory_total
        duration = rows[-1]["time_s"] if rows else 0.0
        phase_data.append((phase_dir_name, phase_label, display_label, rows, phase_offset))
        phase_offset += duration

    for col_idx, (phase_dir_name, phase_label, display_label, rows, phase_offset) in enumerate(phase_data):
        for row_idx, (metric_label, metric_key) in enumerate(metric_rows):
            ax = axes[row_idx][col_idx]

            if not rows:
                ax.text(0.5, 0.5, f"No data", ha="center", va="center", transform=ax.transAxes)
                if row_idx == 0:
                    ax.set_title(display_label)
                if col_idx == 0:
                    ax.set_ylabel(metric_label)
                continue

            times = [phase_offset + row["time_s"] for row in rows]
            values = [row[metric_key] for row in rows]
            ax.plot(times, values, linewidth=3, color ='#722F37')
            ax.grid(linestyle='--', color='grey', linewidth=0.2)
            if metric_label in {"CPU (%)", "GPU (%)"}:
                ax.set_ylim(0, 100)
                ax.set_yticks([0, 25, 50, 75, 100])
            elif metric_label == "Memory (GB)" and memory_max_gb > 0:
                if phase_dir_name in memory_specific_phases and rows:
                    phase_memory_max = max(row["process_memory_gb"] for row in rows)
                    memory_ylim_top, memory_ticks = _memory_ticks(phase_memory_max)
                else:
                    memory_ylim_top, memory_ticks = _memory_ticks(memory_max_gb)
                ax.set_ylim(0, memory_ylim_top)
                ax.set_yticks(memory_ticks)
            elif metric_label == "GPU Memory (GB)" and gpu_memory_max_gb > 0:
                memory_top = gpu_memory_total_gb if gpu_memory_total_gb > 0 else gpu_memory_max_gb
                memory_top = max(1.0, float(math.ceil(memory_top)))
                ax.set_ylim(0, memory_top)
                ax.set_yticks(_memory_ticks(memory_top)[1])
            if row_idx == 0:
                ax.set_title(display_label)
            if col_idx == 0:
                ax.set_ylabel(metric_label)
    dataset_label = run_dir.name.split("_")[0].capitalize()
    if num_queries > 0:
        fig.suptitle(f"DeepEye-SQL's Resource Profile Timeline ({num_queries} {dataset_label} Queries)", fontsize=16)
    else:
        fig.suptitle("DeepEye-SQL's Resource Profile Timeline", fontsize=16)
    fig.supxlabel("Time (s)")
    fig.tight_layout()
    for col_idx, (_, phase_label, display_label, rows, phase_offset) in enumerate(phase_data):
        duration = rows[-1]["time_s"] if rows else 0.0
        bottom = 0.045
        left = (col_idx + 0.6) / len(PHASES)
        fig.text(left, bottom, f"{phase_label}: {duration:.1f} s", ha="center", va="center", fontsize=11)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, dpi=300)
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description="Plot memory, CPU, and GPU timelines for DeepEye-SQL phases.")
    parser.add_argument(
        "run_dir",
        type=str,
        help="Run directory containing resource_profile/<stage>/samples.csv",
    )
    parser.add_argument(
        "--output",
        type=str,
        default=None,
        help="Output PNG path. Defaults to <run_dir>/resource_profile/resource_profile_timeline.png",
    )
    args = parser.parse_args()

    run_dir = Path(args.run_dir).resolve()
    output_path = Path(args.output).resolve() if args.output else run_dir / "resource_profile" / "resource_profile_timeline.png"
    plot_resource_profile(run_dir, output_path)
    print(str(output_path))


if __name__ == "__main__":
    main()
