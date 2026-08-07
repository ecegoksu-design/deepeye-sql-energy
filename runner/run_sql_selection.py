import sys
sys.path.append(".")

from app.config import get_config
from app.logger import configure_logger
from app.pipeline.sql_selection import SQLSelectionRunner
from app.services.emissions import track_emissions
from app.services.resource_profile import track_resource_usage


if __name__ == "__main__":
    app_config = get_config()
    configure_logger(app_config.logger_config.print_level)
    with track_emissions("run_sql_selection", app_config.run_config.save_dir), track_resource_usage(
        "run_sql_selection",
        app_config.run_config.save_dir,
        sample_interval_secs=app_config.run_config.resource_profile_sample_interval_secs,
    ):
        sql_selection_runner = SQLSelectionRunner.from_config(app_config)
        sql_selection_runner.run()
