"""Run the existing HEARTBEAT CLI at a user-selected interval."""

import argparse
import time
from datetime import datetime, timezone
from pathlib import Path

from src.cli import run
from src.observability import log_event


def schedule(config_path: Path, interval_minutes: int = 15,
             db_path: Path = Path("heartbeat.db")) -> None:
    """Check immediately, then wait after each completed run; Ctrl+C stops it."""
    if type(interval_minutes) is not int or interval_minutes < 15:
        raise ValueError("interval_minutes must be an integer of at least 15.")

    print(f"Checking {config_path} now and every {interval_minutes} minutes after each run. "
          "Press Ctrl+C to stop.", flush=True)
    try:
        while True:
            log_event("scheduler_run_started", interval_minutes=interval_minutes)
            print(f"Starting checks at {datetime.now(timezone.utc).isoformat()}", flush=True)
            result = run(config_path, db_path)
            log_event("scheduler_run_finished", exit_code=result,
                      interval_minutes=interval_minutes)
            print(f"Run finished with exit code {result}. "
                  f"Next run starts {interval_minutes} minutes from now.", flush=True)
            time.sleep(interval_minutes * 60)
    except KeyboardInterrupt:
        log_event("scheduler_stopped")
        print("Scheduler stopped.", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Check services repeatedly while this command runs.")
    parser.add_argument("config", type=Path, help="Path to the services JSON file")
    parser.add_argument("--interval-minutes", type=int, default=15,
                        help="Minutes to wait after each run (minimum: 15, default: 15)")
    args = parser.parse_args()
    if args.interval_minutes < 15:
        parser.error("--interval-minutes must be at least 15")
    schedule(args.config, args.interval_minutes)


if __name__ == "__main__":
    main()
