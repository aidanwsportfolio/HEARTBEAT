import io
import json
import sqlite3
import unittest
from contextlib import closing, redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from src.cli import run
from src.health_check import HealthCheck


class TestPersistence(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.config = Path(directory.name) / "services.json"
        self.database = Path(directory.name) / "heartbeat.db"
        self.entry = {"key": "lsu-moodle", "name": "Moodle",
                      "url": "https://example.org", "check_type": "http"}

    def write(self, entries):
        self.config.write_text(json.dumps(entries), encoding="utf-8")

    def rows(self, query):
        with closing(sqlite3.connect(self.database)) as connection:
            return connection.execute(query).fetchall()

    def test_existing_cp006_database_gets_active_column(self):
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute("CREATE TABLE services (id TEXT PRIMARY KEY, service_key TEXT UNIQUE, "
                       "name TEXT, url TEXT, check_type TEXT)")
            db.execute("INSERT INTO services VALUES ('abc', 'example', 'Example', "
                       "'https://example.org', 'http')")
        from src.storage import open_database
        with open_database(self.database):
            pass
        self.assertEqual(self.rows("SELECT active FROM services"), [(1,)])

    @patch("src.cli.check_http")
    def test_reuses_identity_updates_configuration_and_appends_history(self, mock_check):
        mock_check.side_effect = lambda service: HealthCheck(service.id, True, 200)
        self.write([self.entry])
        with redirect_stdout(io.StringIO()):
            self.assertEqual(run(self.config, self.database), 0)
        first_id = self.rows("SELECT id FROM services")[0][0]
        self.entry["name"] = "LSU Moodle"
        self.entry["url"] = "https://example.com"
        self.write([self.entry])
        with redirect_stdout(io.StringIO()):
            self.assertEqual(run(self.config, self.database), 0)
        self.assertEqual(self.rows("SELECT id, name, url FROM services"),
                         [(first_id, "LSU Moodle", "https://example.com")])
        self.assertEqual(self.rows("SELECT service_id FROM health_checks"),
                         [(first_id,), (first_id,)])

    @patch("src.cli.check_http")
    def test_removed_key_retains_history_and_restores_identity(self, mock_check):
        mock_check.side_effect = lambda service: HealthCheck(service.id, False, 403)
        self.write([self.entry])
        with redirect_stdout(io.StringIO()):
            self.assertEqual(run(self.config, self.database), 1)
        original_id = self.rows("SELECT id FROM services")[0][0]
        self.write([])
        with redirect_stdout(io.StringIO()):
            self.assertEqual(run(self.config, self.database), 0)
        self.assertEqual(self.rows("SELECT COUNT(*) FROM health_checks"), [(1,)])
        self.write([self.entry])
        with redirect_stdout(io.StringIO()):
            self.assertEqual(run(self.config, self.database), 1)
        self.assertEqual(self.rows("SELECT id FROM services"), [(original_id,)])
        self.assertEqual(self.rows("SELECT COUNT(*) FROM health_checks"), [(2,)])

    @patch("src.cli.check_http")
    def test_duplicate_key_skips_later_entry(self, mock_check):
        mock_check.side_effect = lambda service: HealthCheck(service.id, True, 200)
        self.write([self.entry, dict(self.entry, name="Other")])
        errors = io.StringIO()
        with redirect_stderr(errors), redirect_stdout(io.StringIO()):
            self.assertEqual(run(self.config, self.database), 1)
        self.assertIn("Entry 2 is invalid: Duplicate key", errors.getvalue())
        mock_check.assert_called_once()
        self.assertEqual(self.rows("SELECT name FROM services"), [("Moodle",)])

    @patch("src.cli.check_http")
    def test_invalid_key_does_not_prevent_other_checks(self, mock_check):
        mock_check.side_effect = lambda service: HealthCheck(service.id, True, 200)
        self.write([dict(self.entry, key="  "), self.entry])
        with redirect_stderr(io.StringIO()), redirect_stdout(io.StringIO()):
            self.assertEqual(run(self.config, self.database), 1)
        mock_check.assert_called_once()

    @patch("src.cli.check_http")
    def test_active_state_changes_only_with_valid_configuration(self, mock_check):
        mock_check.side_effect = lambda service: HealthCheck(service.id, True, 200)
        other = dict(self.entry, key="library", name="Library")
        self.write([self.entry, other])
        with redirect_stdout(io.StringIO()):
            self.assertEqual(run(self.config, self.database), 0)

        self.write([self.entry, dict(other, name="")])
        with redirect_stderr(io.StringIO()), redirect_stdout(io.StringIO()):
            self.assertEqual(run(self.config, self.database), 1)
        self.assertEqual(self.rows("SELECT service_key, active FROM services ORDER BY service_key"),
                         [("library", 1), ("lsu-moodle", 1)])

        self.write([self.entry])
        with redirect_stdout(io.StringIO()):
            self.assertEqual(run(self.config, self.database), 0)
        self.assertEqual(self.rows("SELECT service_key, active FROM services ORDER BY service_key"),
                         [("library", 0), ("lsu-moodle", 1)])

        self.write([])
        with redirect_stdout(io.StringIO()):
            self.assertEqual(run(self.config, self.database), 0)
        self.assertEqual(self.rows("SELECT DISTINCT active FROM services"), [(0,)])

        self.write([other])
        with redirect_stdout(io.StringIO()):
            self.assertEqual(run(self.config, self.database), 0)
        self.assertEqual(self.rows("SELECT service_key, active FROM services ORDER BY service_key"),
                         [("library", 1), ("lsu-moodle", 0)])

    @patch("src.cli.check_http")
    def test_unreadable_configuration_preserves_active_state(self, mock_check):
        mock_check.side_effect = lambda service: HealthCheck(service.id, True, 200)
        self.write([self.entry])
        with redirect_stdout(io.StringIO()):
            run(self.config, self.database)
        self.config.write_text("{broken", encoding="utf-8")
        with redirect_stderr(io.StringIO()):
            self.assertEqual(run(self.config, self.database), 2)
        self.assertEqual(self.rows("SELECT active FROM services"), [(1,)])


if __name__ == "__main__":
    unittest.main()
