import argparse
import json
import logging
import sys
from pathlib import Path
import sqlite3

from src.http_checker import check_http
from src.observability import log_event
from src.service import Service
from src.storage import open_database, reconcile_active, save_check, save_service


def run(config_path: Path, db_path: Path = Path("heartbeat.db")) -> int:
    try:
        with config_path.open(encoding="utf-8") as config_file:
            entries = json.load(config_file)
    except OSError as exc:
        print(f"Could not read {config_path}: {exc}", file=sys.stderr)
        log_event("configuration_error", level=logging.ERROR, category="read")
        return 2
    except json.JSONDecodeError as exc:
        print(f"Invalid JSON in {config_path}: {exc}", file=sys.stderr)
        log_event("configuration_error", level=logging.ERROR, category="json")
        return 2

    if not isinstance(entries, list):
        print("Configuration must be a JSON list of services.", file=sys.stderr)
        log_event("configuration_error", level=logging.ERROR, category="shape")
        return 2

    has_invalid_entry = False
    has_failed_check = False

    seen_keys = set()
    valid_services = []
    for position, entry in enumerate(entries, start=1):
        try:
            if not isinstance(entry, dict):
                raise ValueError("Expected an object with key, name, url, and check_type.")
            if set(entry) != {"key", "name", "url", "check_type"}:
                raise ValueError("Expected exactly key, name, url, and check_type.")
            key = entry["key"]
            if not isinstance(key, str) or not key.strip() or key != key.strip():
                raise ValueError("key must be a non-empty string without surrounding spaces.")
            if key in seen_keys:
                raise ValueError(f"Duplicate key: {key}.")
            service = Service(entry["name"], entry["url"], entry["check_type"])
        except (TypeError, ValueError) as exc:
            print(f"Entry {position} is invalid: {exc}", file=sys.stderr)
            log_event("configuration_error", level=logging.WARNING,
                      category="entry", entry_index=position)
            has_invalid_entry = True
            continue
        seen_keys.add(key)
        valid_services.append((key, service))

    try:
        with open_database(db_path) as database:
            if not has_invalid_entry:
                reconcile_active(database, seen_keys)
            for key, service in valid_services:
                service = save_service(database, key, service)
                check = check_http(service)
                save_check(database, check)
                log_event("check_recorded", service_id=service.id,
                          success=check.success, status_code=check.status_code,
                          failure_reason=check.failure_reason)
                result = "CHECK PASSED" if check.success else "NEEDS REVIEW"
                if not check.success:
                    has_failed_check = True

                status = check.status_code if check.status_code is not None else "-"
                print(
                    f"{service.name}: {result} | "
                    f"HTTP {status} | "
                    f"checked {check.checked_at.isoformat()}"
                )
                if check.failure_reason is not None:
                    print(f"  Reason: {check.failure_reason}")
                elif check.status_code == 403:
                    print("  Request forbidden; availability for users is unknown.")
                if not check.success and check.status_code != 403:
                    print("  Check needs review; availability for users is unknown.")
    except sqlite3.Error as exc:
        print(f"Could not access database {db_path}: {exc}", file=sys.stderr)
        log_event("storage_error", level=logging.ERROR, category="database")
        return 2

    return 1 if has_invalid_entry or has_failed_check else 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Check services listed in a JSON file.")
    parser.add_argument("config", type=Path, help="Path to the services JSON file")
    args = parser.parse_args()
    return run(args.config)


if __name__ == "__main__":
    raise SystemExit(main())
