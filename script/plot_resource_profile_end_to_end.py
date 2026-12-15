#!/usr/bin/env python3

import argparse
import csv
import math
from pathlib import Path
from typing import Dict, List, Tuple

import matplotlib.pyplot as plt


METRICS = [
    ("Memory (GB)", "process_memory_gb"),
    ("CPU (%)", "system_cpu_percent"),
    ("GPU Memory (GB)", "gpu_mem_used_gb"),
    ("GPU (%)", "gpu_util_percent"),
]

PHASE_COLORS = ["grey", "grey", "purple", "grey", "black", "blue", "red", "palegreen", "yellow"]


def _read_samples(path: Path) -> List[Dict[str, object]]:
    rows: List[Dict[str, object]] = []
    if not path.exists():
        return rows

    with path.open("r", encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            try:
                rows.append(
                    {
                        "timestamp": float(row.get("timestamp") or 0.0),
                        "phase": row.get("phase") or "pipeline",
                        "process_memory_gb": float(row.get("process_memory_gb") or 0.0),
                        "system_cpu_percent": float(row.get("system_cpu_percent") or 0.0),
                        "gpu_util_percent": float(row.get("gpu_util_percent") or 0.0),
                        "gpu_mem_used_gb": float(row.get("gpu_mem_used_gb") or 0.0),
                        "gpu_mem_total_gb": float(row.get("gpu_mem_total_gb") or 0.0),
                    }
                )
            except ValueError:
                continue
    return rows


def _memory_ticks(max_value: float) -> Tuple[float, List[float]]:
    if max_value <= 0:
        return 1.0, [0.0]
    top = max(1.0, float(math.ceil(max_value)))
    step = top / 4.0
    ticks = [round(step * index, 2) for index in range(5)]
    ticks[-1] = top
    return top, ticks


def plot_resource_profile_end_to_end(run_dir: Path, output_path: Path) -> None:
    samples_path = run_dir / "resource_profile" / "end_to_end_samples.csv"
    rows = _read_samples(samples_path)
    if not rows:
        raise FileNotFoundError(f"No end-to-end samples found at {samples_path}")

    start = float(rows[0]["timestamp"])
    times = [float(row["timestamp"]) - start for row in rows]
    max_memory = max(float(row["process_memory_gb"]) for row in rows)
    max_gpu_memory = max(float(row["gpu_mem_used_gb"]) for row in rows)
    gpu_total = max(float(row["gpu_mem_total_gb"]) for row in rows)

    phase_spans: List[Tuple[str, float, float]] = []
    phase_start = times[0]
    current_phase = str(rows[0]["phase"])
    for time_s, row in zip(times[1:], rows[1:]):
        phase = str(row["phase"])
        if phase != current_phase:
            phase_spans.append((current_phase, phase_start, time_s))
            current_phase = phase
            phase_start = time_s
    phase_spans.append((current_phase, phase_start, times[-1]))

    fig, axes = plt.subplots(len(METRICS), 1, figsize=(16, 10), sharex=True)
    phase_names = list(dict.fromkeys(phase for phase, _, _ in phase_spans))
    phase_color = {
        phase: PHASE_COLORS[index % len(PHASE_COLORS)] for index, phase in enumerate(phase_names)
    }
    for row_idx, (metric_label, metric_key) in enumerate(METRICS):
        ax = axes[row_idx]
        values = [float(row[metric_key]) for row in rows]
        ax.plot(times, values, linewidth=2.5, color="#1F2933", zorder=3)
        ax.set_ylabel(metric_label)
        # ax.grid(linestyle="--", color="black", linewidth=0.2, axis='y')
        if metric_label in {"CPU (%)", "GPU (%)"}:
            ax.set_ylim(0, 100)
            ax.set_yticks([0, 25, 50, 75, 100])
        elif metric_label == "Memory (GB)":
            top, ticks = _memory_ticks(max_memory)
            ax.set_ylim(0, top)
            ax.set_yticks(ticks)
        elif metric_label == "GPU Memory (GB)":
            top, ticks = _memory_ticks(max(gpu_total, max_gpu_memory))
            ax.set_ylim(0, top)
            ax.set_yticks(ticks)
        for phase, left, right in phase_spans:
            ax.axvspan(left, right, color=phase_color[phase], alpha=0.09, zorder=0)
            if row_idx == 0 and phase_color[phase] != "grey":
                midpoint = left + (right - left) / 2.0
                ax.text(
                    midpoint,
                    1.02,
                    phase,
                    ha="center",
                    va="bottom",
                    fontsize=8,
                    rotation=20,
                    transform=ax.get_xaxis_transform(),
                )

    axes[-1].set_xlabel("Time since pipeline start (s)")
    fig.suptitle("DeepEye-SQL End-to-End Resource Profile", fontsize=16)
    fig.tight_layout()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, dpi=300)
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description="Plot the continuous end-to-end resource timeline.")
    parser.add_argument("run_dir", type=str, help="Run directory containing resource_profile/end_to_end_samples.csv")
    parser.add_argument(
        "--output",
        type=str,
        default=None,
        help="Output JPG path. Defaults to <run_dir>/resource_profile/resource_profile_timeline_end_to_end.jpg",
    )
    args = parser.parse_args()

    run_dir = Path(args.run_dir).resolve()
    output_path = (
        Path(args.output).resolve()
        if args.output
        else run_dir / "resource_profile" / "resource_profile_timeline_end_to_end.jpg"
    )
    plot_resource_profile_end_to_end(run_dir, output_path)
    print(str(output_path))


if __name__ == "__main__":
    main()
