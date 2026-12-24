import sqlite3
from http.server import ThreadingHTTPServer
from threading import Thread
from urllib.request import urlopen
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from src.dashboard import detail, make_handler, overview
from src.storage import open_database


class TestDashboard(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "heartbeat.db"
        with open_database(self.path):
            pass

    def view(self, render, *args):
        with sqlite3.connect(self.path) as db:
            db.row_factory = sqlite3.Row
            return render(db, *args)

    def test_empty_state_and_missing_service(self):
        self.assertIn("No saved services yet", self.view(overview))
        self.assertIsNone(self.view(detail, "missing"))

    def test_inactive_service_and_failure_context_are_visible(self):
        with sqlite3.connect(self.path) as db:
            db.execute("INSERT INTO services VALUES (?, ?, ?, ?, ?, ?)",
                       ("abc", "lsu-moodle", "Moodle", "https://example.org", "http", 0))
            db.execute("INSERT INTO health_checks "
                       "(service_id, checked_at, success, status_code, failure_reason) "
                       "VALUES (?, ?, ?, ?, ?)",
                       ("abc", "2026-12-17T12:00:00+00:00", 0, 403, None))
        self.assertIn("Inactive services", self.view(overview))
        self.assertIn("Request forbidden; availability for users is unknown", self.view(overview))
        self.assertIn("2026-12-17T12:00:00+00:00", self.view(detail, "abc"))

    def test_escapes_saved_content(self):
        with sqlite3.connect(self.path) as db:
            db.execute("INSERT INTO services VALUES (?, ?, ?, ?, ?, ?)",
                       ("abc", "key", "<script>alert(1)</script>",
                        "https://example.org", "http", 1))
        self.assertIn("&lt;script&gt;", self.view(overview))
        self.assertNotIn("<script>", self.view(detail, "abc"))

    def test_only_latest_twenty_checks_on_detail(self):
        with sqlite3.connect(self.path) as db:
            db.execute("INSERT INTO services VALUES (?, ?, ?, ?, ?, ?)",
                       ("abc", "key", "Example", "https://example.org", "http", 1))
            db.executemany("INSERT INTO health_checks "
                           "(service_id, checked_at, success, status_code) VALUES (?, ?, 1, 200)",
                           (("abc", f"time-{i:02}") for i in range(21)))
        page = self.view(detail, "abc")
        self.assertIn("time-20", page)
        self.assertNotIn("time-00", page)

    def test_local_http_server_displays_database_without_modifying_it(self):
        with ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.path)) as server:
            thread = Thread(target=server.serve_forever)
            thread.start()
            try:
                with urlopen(f"http://127.0.0.1:{server.server_port}/") as response:
                    content = response.read().decode("utf-8")
                self.assertIn("No saved services yet", content)
            finally:
                server.shutdown()
                thread.join()
        self.assertEqual(self.view(lambda db: db.execute(
            "SELECT COUNT(*) FROM health_checks").fetchone()[0]), 0)


if __name__ == "__main__":
    unittest.main()
