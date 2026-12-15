from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
import csv
import os
import shutil
import subprocess
import threading
import time
from typing import Any, Dict, Iterator, List, Optional

import psutil

try:
    from app.logger import logger
except Exception:  # pragma: no cover - fallback for minimal environments
    logger = None


@dataclass
class ResourceProfileResult:
    output_dir: Path
    samples_path: Path
    summary_path: Path


def _safe_float(value: object) -> float:
    try:
        return float(value)
    except Exception:
        return 0.0


def _query_gpu_metrics() -> List[Dict[str, float]]:
    if shutil.which("nvidia-smi") is None:
        return []

    cmd = [
        "nvidia-smi",
        "--query-gpu=utilization.gpu,memory.used,memory.total,power.draw",
        "--format=csv,noheader,nounits",
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=10)
    except Exception:
        return []

    rows: List[Dict[str, float]] = []
    for line in result.stdout.strip().splitlines():
        parts = [part.strip() for part in line.split(",")]
        if len(parts) < 4:
            continue
        rows.append(
            {
                "gpu_util_percent": _safe_float(parts[0]),
                "gpu_mem_used_mb": _safe_float(parts[1]),
                "gpu_mem_total_mb": _safe_float(parts[2]),
                "gpu_power_w": _safe_float(parts[3]),
            }
        )
    return rows


def _resolve_gpu_indices() -> Optional[List[int]]:
    raw_value = os.environ.get("RESOURCE_PROFILE_GPU_INDICES")
    if raw_value is None or not raw_value.strip():
        # Aggregate all eight GPUs by default; the filter below naturally
        # ignores indices that are not visible on a smaller deployment.
        return list(range(8))

    indices: List[int] = []
    for part in raw_value.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            indices.append(int(part))
        except ValueError:
            continue
    return indices or list(range(8))


class ResourceSampler:
    def __init__(self, phase_name, output_dir, sample_interval_secs=5.0):
        self.phase_name = phase_name
        self.output_dir = Path(output_dir)
        self.sample_interval_secs = max(0.1, float(sample_interval_secs))
        self.gpu_indices = _resolve_gpu_indices()
        self.samples_path = self.output_dir / "samples.csv"
        self.summary_path = self.output_dir / "summary.csv"
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._samples: List[Dict[str, Any]] = []
        self._start_ts = 0.0
        self._end_ts = 0.0

    def start(self) -> None:
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self._start_ts = time.time()
        self._thread = threading.Thread(target=self._run, name=f"resource-sampler-{self.phase_name}", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._end_ts = time.time()
        self._stop.set()
        if self._thread is not None:
            self._thread.join()
        self._write_outputs()

    def _run(self) -> None:
        process = psutil.Process(os.getpid())
        process.cpu_percent(interval=None)
        psutil.cpu_percent(interval=None)
        while not self._stop.is_set():
            timestamp = time.time()
            process_mem_gb = process.memory_info().rss / (1024 ** 3)
            system_cpu_percent = psutil.cpu_percent(interval=None)
            process_cpu_percent = process.cpu_percent(interval=None)
            system_mem = psutil.virtual_memory()
            gpus = _query_gpu_metrics()
            if self.gpu_indices is not None:
                gpus = [gpu for idx, gpu in enumerate(gpus) if idx in self.gpu_indices]
            if gpus:
                gpu_util_percent = sum(g["gpu_util_percent"] for g in gpus) / len(gpus)
                gpu_mem_used_gb = sum(g["gpu_mem_used_mb"] for g in gpus) / 1024.0
                gpu_mem_total_gb = sum(g["gpu_mem_total_mb"] for g in gpus) / 1024.0
                gpu_power_w = sum(g["gpu_power_w"] for g in gpus)
            else:
                gpu_util_percent = 0.0
                gpu_mem_used_gb = 0.0
                gpu_mem_total_gb = 0.0
                gpu_power_w = 0.0

            self._samples.append(
                {
                    "timestamp": timestamp,
                    "phase": self.phase_name,
                    "process_memory_gb": process_mem_gb,
                    "system_memory_gb": system_mem.used / (1024 ** 3),
                    "system_memory_percent": system_mem.percent,
                    "process_cpu_percent": process_cpu_percent,
                    "system_cpu_percent": system_cpu_percent,
                    "gpu_util_percent": gpu_util_percent,
                    "gpu_mem_used_gb": gpu_mem_used_gb,
                    "gpu_mem_total_gb": gpu_mem_total_gb,
                    "gpu_power_w": gpu_power_w,
                }
            )
            self._stop.wait(self.sample_interval_secs)

    def _write_outputs(self) -> None:
        fieldnames = [
            "timestamp",
            "phase",
            "process_memory_gb",
            "system_memory_gb",
            "system_memory_percent",
            "process_cpu_percent",
            "system_cpu_percent",
            "gpu_util_percent",
            "gpu_mem_used_gb",
            "gpu_mem_total_gb",
            "gpu_power_w",
        ]
        with open(self.samples_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(self._samples)

        if self._samples:
            def avg(key: str) -> float:
                return sum(float(row[key]) for row in self._samples) / len(self._samples)

            def mx(key: str) -> float:
                return max(float(row[key]) for row in self._samples)

            summary = {
                "phase": self.phase_name,
                "samples": len(self._samples),
                "duration_s": self._end_ts - self._start_ts,
                "process_memory_gb_avg": avg("process_memory_gb"),
                "process_memory_gb_max": mx("process_memory_gb"),
                "system_memory_gb_avg": avg("system_memory_gb"),
                "system_memory_gb_max": mx("system_memory_gb"),
                "system_cpu_percent_avg": avg("system_cpu_percent"),
                "system_cpu_percent_max": mx("system_cpu_percent"),
                "process_cpu_percent_avg": avg("process_cpu_percent"),
                "process_cpu_percent_max": mx("process_cpu_percent"),
                "gpu_util_percent_avg": avg("gpu_util_percent"),
                "gpu_util_percent_max": mx("gpu_util_percent"),
                "gpu_mem_used_gb_avg": avg("gpu_mem_used_gb"),
                "gpu_mem_used_gb_max": mx("gpu_mem_used_gb"),
                "gpu_power_w_avg": avg("gpu_power_w"),
                "gpu_power_w_max": mx("gpu_power_w"),
            }
        else:
            summary = {
                "phase": self.phase_name,
                "samples": 0,
                "duration_s": self._end_ts - self._start_ts,
                "process_memory_gb_avg": 0.0,
                "process_memory_gb_max": 0.0,
                "system_memory_gb_avg": 0.0,
                "system_memory_gb_max": 0.0,
                "system_cpu_percent_avg": 0.0,
                "system_cpu_percent_max": 0.0,
                "process_cpu_percent_avg": 0.0,
                "process_cpu_percent_max": 0.0,
                "gpu_util_percent_avg": 0.0,
                "gpu_util_percent_max": 0.0,
                "gpu_mem_used_gb_avg": 0.0,
                "gpu_mem_used_gb_max": 0.0,
                "gpu_power_w_avg": 0.0,
                "gpu_power_w_max": 0.0,
            }

        with open(self.summary_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(summary.keys()))
            writer.writeheader()
            writer.writerow(summary)


@contextmanager
def track_resource_usage(
    phase_name: str,
    output_dir: Optional[str] = None,
    *,
    sample_interval_secs: float = 5.0,
) -> Iterator[ResourceProfileResult]:
    base_dir = Path(output_dir or Path("workspace") / "resource_profile")
    phase_dir = base_dir / "resource_profile" / phase_name
    phase_dir.mkdir(parents=True, exist_ok=True)
    sampler = ResourceSampler(phase_name=phase_name, output_dir=phase_dir, sample_interval_secs=sample_interval_secs)
    sampler.start()
    try:
        yield ResourceProfileResult(output_dir=phase_dir, samples_path=sampler.samples_path, summary_path=sampler.summary_path)
    finally:
        sampler.stop()
        message = (
            f"Resource profiling completed for {phase_name}: "
            f"samples={sampler.samples_path} summary={sampler.summary_path}"
        )
        if logger is not None:
            logger.info(message)
        else:
            print(message)
