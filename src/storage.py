"""SQLite persistence for Services and their check history."""

import sqlite3
from contextlib import contextmanager
from pathlib import Path

from src.health_check import HealthCheck
from src.service import Service


@contextmanager
def open_database(path: Path):
    connection = sqlite3.connect(path)
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.executescript("""
            CREATE TABLE IF NOT EXISTS services (
                id TEXT PRIMARY KEY,
                service_key TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                url TEXT NOT NULL,
                check_type TEXT NOT NULL,
                active INTEGER NOT NULL DEFAULT 1
            );
            CREATE TABLE IF NOT EXISTS health_checks (
                id INTEGER PRIMARY KEY,
                service_id TEXT NOT NULL REFERENCES services(id),
                checked_at TEXT NOT NULL,
                success INTEGER NOT NULL,
                status_code INTEGER,
                failure_reason TEXT
            );
            CREATE INDEX IF NOT EXISTS checks_for_service
                ON health_checks(service_id, checked_at);
        """)
        # Databases created by CP-006 already have Services but no active column.
        columns = {row[1] for row in connection.execute("PRAGMA table_info(services)")}
        if "active" not in columns:
            connection.execute(
                "ALTER TABLE services ADD COLUMN active INTEGER NOT NULL DEFAULT 1"
            )
            connection.commit()
        yield connection
    finally:
        connection.close()


def save_service(connection: sqlite3.Connection, key: str, service: Service) -> Service:
    """Insert a new Service or update configuration under an existing key."""
    row = connection.execute(
        "SELECT id FROM services WHERE service_key = ?", (key,)
    ).fetchone()
    if row is None:
        with connection:
            connection.execute(
                "INSERT INTO services (id, service_key, name, url, check_type) "
                "VALUES (?, ?, ?, ?, ?)",
                (service.id, key, service.name, service.url, service.check_type),
            )
        return service

    persisted = Service.from_record(row[0], service.name, service.url, service.check_type)
    with connection:
        connection.execute(
            "UPDATE services SET name = ?, url = ?, check_type = ? WHERE service_key = ?",
            (persisted.name, persisted.url, persisted.check_type, key),
        )
    return persisted


def save_check(connection: sqlite3.Connection, check: HealthCheck) -> None:
    """Append an observation; existing checks are never rewritten."""
    with connection:
        connection.execute(
            "INSERT INTO health_checks "
            "(service_id, checked_at, success, status_code, failure_reason) "
            "VALUES (?, ?, ?, ?, ?)",
            (check.service_id, check.checked_at.isoformat(), int(check.success),
             check.status_code, check.failure_reason),
        )


def reconcile_active(connection: sqlite3.Connection, keys: set[str]) -> None:
    """Update all saved active flags after an entirely valid configuration."""
    with connection:
        connection.execute("UPDATE services SET active = 0")
        connection.executemany(
            "UPDATE services SET active = 1 WHERE service_key = ?",
            ((key,) for key in keys),
        )
