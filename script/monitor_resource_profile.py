#!/usr/bin/env python3

"""Continuously sample system/GPU resources for the complete pipeline."""

import csv
import shutil
import subprocess
import sys
import time
from pathlib import Path

import psutil


def gpu_metrics():
    if shutil.which("nvidia-smi") is None:
        return 0.0, 0.0, 0.0, 0.0
    command = [
        "nvidia-smi",
        "--query-gpu=utilization.gpu,memory.used,memory.total,power.draw",
        "--format=csv,noheader,nounits",
    ]
    try:
        result = subprocess.run(command, capture_output=True, text=True, check=True, timeout=10)
    except Exception:
        return 0.0, 0.0, 0.0, 0.0
    rows = []
    for line in result.stdout.splitlines():
        parts = [part.strip() for part in line.split(",")]
        if len(parts) >= 4:
            try:
                rows.append((float(parts[0]), float(parts[1]), float(parts[2]), float(parts[3])))
            except ValueError:
                continue
    if not rows:
        return 0.0, 0.0, 0.0, 0.0
    return (
        sum(row[0] for row in rows) / len(rows),
        sum(row[1] for row in rows) / 1024.0,
        sum(row[2] for row in rows) / 1024.0,
        sum(row[3] for row in rows),
    )


def _safe_rss(proc):
    """RSS for a process, tolerating one that exits mid-sample."""
    try:
        return proc.memory_info().rss
    except (psutil.Error, OSError):
        return 0


def _safe_cpu(proc):
    """CPU percent for a process, tolerating one that exits mid-sample."""
    try:
        return proc.cpu_percent(None)
    except (psutil.Error, OSError):
        return 0.0


def main() -> None:
    if len(sys.argv) != 5:
        raise SystemExit("usage: monitor_resource_profile.py RUN_DIR INTERVAL MARKER_PATH ROOT_PID")
    run_dir = Path(sys.argv[1])
    interval = max(0.1, float(sys.argv[2]))
    marker_path = Path(sys.argv[3])
    root_pid = int(sys.argv[4])
    output_dir = run_dir / "resource_profile"
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / "end_to_end_samples.csv"

    process = psutil.Process(root_pid)
    process.cpu_percent(None)
    psutil.cpu_percent(None)
    fields = [
        "timestamp", "phase", "process_memory_gb", "system_memory_gb",
        "system_memory_percent", "process_cpu_percent", "system_cpu_percent",
        "gpu_util_percent", "gpu_mem_used_gb", "gpu_mem_total_gb", "gpu_power_w",
    ]
    errors = 0
    with output_path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        stream.flush()
        while True:
            if not psutil.pid_exists(root_pid):
                break
            try:
                timestamp = time.time()
                system_memory = psutil.virtual_memory()
                gpu_util, gpu_used, gpu_total, gpu_power = gpu_metrics()
                try:
                    phase = marker_path.read_text(encoding="utf-8").strip() or "pipeline"
                except OSError:
                    phase = "pipeline"
                try:
                    processes = [process] + process.children(recursive=True)
                except psutil.Error:
                    processes = []
                process_memory_gb = sum(_safe_rss(p) for p in processes) / (1024 ** 3)
                process_cpu_percent = sum(_safe_cpu(p) for p in processes)
                writer.writerow({
                    "timestamp": timestamp,
                    "phase": phase,
                    "process_memory_gb": process_memory_gb,
                    "system_memory_gb": system_memory.used / (1024 ** 3),
                    "system_memory_percent": system_memory.percent,
                    "process_cpu_percent": process_cpu_percent,
                    "system_cpu_percent": psutil.cpu_percent(None),
                    "gpu_util_percent": gpu_util,
                    "gpu_mem_used_gb": gpu_used,
                    "gpu_mem_total_gb": gpu_total,
                    "gpu_power_w": gpu_power,
                })
                stream.flush()
            except KeyboardInterrupt:
                break
            except Exception as exc:
                errors += 1
                if errors == 1:
                    print(
                        f"[monitor] sample failed ({type(exc).__name__}: {exc}); "
                        "continuing, further errors suppressed",
                        file=sys.stderr, flush=True,
                    )
            time.sleep(interval)


if __name__ == "__main__":
    main()