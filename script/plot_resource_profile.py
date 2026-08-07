#!/usr/bin/env python3

import argparse
import csv
import math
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


def plot_resource_profile(run_dir: Path, output_path: Path) -> None:
    metric_rows = [
        ("Memory (GB)", "process_memory_gb"),
        ("CPU (%)", "system_cpu_percent"),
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
    phase_offset = 0.0
    for phase_dir_name, phase_label in PHASES:
        samples_path = run_dir / "resource_profile" / phase_dir_name / "samples.csv"
        rows = _normalize_time(_read_samples(samples_path))
        if rows:
            phase_memory_max = max(row["process_memory_gb"] for row in rows)
            if phase_memory_max > memory_max_gb:
                memory_max_gb = phase_memory_max
        duration = rows[-1]["time_s"] if rows else 0.0
        phase_data.append((phase_dir_name, phase_label, rows, phase_offset))
        phase_offset += duration

    for col_idx, (phase_dir_name, phase_label, rows, phase_offset) in enumerate(phase_data):
        for row_idx, (metric_label, metric_key) in enumerate(metric_rows):
            ax = axes[row_idx][col_idx]

            if not rows:
                ax.text(0.5, 0.5, f"No data", ha="center", va="center", transform=ax.transAxes)
                if row_idx == 0:
                    ax.set_title(phase_label)
                if col_idx == 0:
                    ax.set_ylabel(metric_label)
                continue

            times = [phase_offset + row["time_s"] for row in rows]
            values = [row[metric_key] for row in rows]
            ax.plot(times, values, linewidth=3.5, color ='#722F37')
            ax.grid(linestyle='--', color='grey', linewidth=0.2)
            if metric_label in {"CPU (%)", "GPU (%)"}:
                ax.set_ylim(0, 100)
                ax.set_yticks([0, 25, 50, 75, 100])
            elif metric_label == "Memory (GB)" and memory_max_gb > 0:
                memory_ylim_top = max(1, int(math.ceil(memory_max_gb)))
                ax.set_ylim(0, memory_ylim_top)
            if row_idx == 0:
                ax.set_title(phase_label)
            if col_idx == 0:
                ax.set_ylabel(metric_label)
    fig.suptitle(f"Resource Profile Timeline (DeepEye-SQL)", fontsize=16)
    fig.supxlabel("Time (s)")
    fig.tight_layout(rect=[0, 0.03, 1, 0.97])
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
