from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator, Optional

from app.logger import logger


@dataclass
class EmissionsRunResult:
    output_dir: Path
    tracker_available: bool


@contextmanager
def track_emissions(
    run_name: str,
    output_dir: Optional[str] = None,
    *,
    log_to_file: bool = True,
) -> Iterator[EmissionsRunResult]:
    """
    Wrap a pipeline stage with CodeCarbon when available.

    When CodeCarbon is not installed, this becomes a no-op so the pipeline still runs.
    """
    base_dir = Path(output_dir or Path("workspace") / "emissions")
    output_path = base_dir / "codecarbon" / run_name
    output_path.mkdir(parents=True, exist_ok=True)

    try:
        from codecarbon import EmissionsTracker
    except ModuleNotFoundError:
        logger.warning(
            "CodeCarbon is not installed; emissions will not be tracked for "
            f"{run_name}. Install `codecarbon` to enable tracking."
        )
        yield EmissionsRunResult(output_dir=output_path, tracker_available=False)
        return

    tracker = EmissionsTracker(
        project_name=run_name,
        output_dir=str(output_path),
        output_file="emissions.csv",
        save_to_file=log_to_file,
        save_to_api=False,
        save_to_logger=False,
        measure_power_secs=1,
        log_level="error",
    )
    tracker.start()
    try:
        yield EmissionsRunResult(output_dir=output_path, tracker_available=True)
    finally:
        emissions_kg = tracker.stop()
        logger.info(
            f"CodeCarbon completed for {run_name}: "
            f"output_dir={output_path} emissions_kg={emissions_kg}"
        )
