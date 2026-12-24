import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from http.server import ThreadingHTTPServer
from threading import Thread
from urllib.request import urlopen
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from src.dashboard import attention_signal, detail, make_handler, overview, seven_day_summary
from src.storage import open_database


class TestDashboard(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "heartbeat.db"
        with open_database(self.path):
            pass

    def view(self, render, *args):
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            return render(db, *args)

    def test_empty_state_and_missing_service(self):
        self.assertIn("No saved services yet", self.view(overview))
        self.assertIsNone(self.view(detail, "missing"))

    def test_inactive_service_and_failure_context_are_visible(self):
        with closing(sqlite3.connect(self.path)) as db, db:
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
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT INTO services VALUES (?, ?, ?, ?, ?, ?)",
                       ("abc", "key", "<script>alert(1)</script>",
                        "https://example.org", "http", 1))
        self.assertIn("&lt;script&gt;", self.view(overview))
        self.assertNotIn("<script>", self.view(detail, "abc"))

    def test_only_latest_twenty_checks_on_detail(self):
        with closing(sqlite3.connect(self.path)) as db, db:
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

    def test_seven_day_summary_counts_observations_across_utc_dates(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT INTO services VALUES (?, ?, ?, ?, ?, ?)",
                       ("abc", "example", "Example", "https://example.org", "http", 1))
            db.executemany("INSERT INTO health_checks "
                           "(service_id, checked_at, success, status_code, failure_reason) "
                           "VALUES ('abc', ?, ?, ?, ?)", [
                               ("2026-12-17T11:59:59+00:00", 1, 200, None),
                               ("2026-12-17T12:00:00+00:00", 1, 200, None),
                               ("2026-12-22T22:30:00-05:00", 0, 403, None),
                               ("2026-12-24T11:00:00+00:00", 0, None, "timeout"),
                               ("2026-12-24T12:00:01+00:00", 1, 200, None),
                           ])
        now = datetime(2026, 12, 24, 12, tzinfo=timezone.utc)
        totals, daily, latest = self.view(seven_day_summary, "abc", now)
        self.assertEqual(tuple(totals), (3, 1, 2, 1))
        self.assertEqual([row["day"] for row in daily],
                         ["2026-12-24", "2026-12-23", "2026-12-17"])
        self.assertEqual(latest, "2026-12-24T11:00:00+00:00")
        page = self.view(detail, "abc", now)
        self.assertIn("Last 7 days of observations", page)
        self.assertIn("Total checks:</strong> 3", page)
        self.assertIn("2026-12-18</td><td>0</td>", page)
        self.assertIn("not service uptime", page)
        self.assertIn("Last 20 checks", page)

    def test_old_history_stays_visible_when_window_is_empty(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT INTO services VALUES (?, ?, ?, ?, ?, ?)",
                       ("abc", "example", "Example", "https://example.org", "http", 1))
            db.execute("INSERT INTO health_checks "
                       "(service_id, checked_at, success, status_code) "
                       "VALUES ('abc', '2026-12-01T12:00:00+00:00', 1, 200)")
        page = self.view(detail, "abc", datetime(2026, 12, 24, tzinfo=timezone.utc))
        self.assertIn("No checks in the past 7 days", page)
        self.assertIn("2026-12-01T12:00:00+00:00", page)

    def test_three_refusals_show_specific_attention_not_outage(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT INTO services VALUES (?, ?, ?, ?, ?, ?)",
                       ("abc", "example", "Example", "https://example.org", "http", 1))
            db.executemany("INSERT INTO health_checks "
                           "(service_id, checked_at, success, status_code) VALUES ('abc', ?, 0, 403)",
                           ((f"2026-12-24T12:0{i}:00+00:00",) for i in range(3)))
        label, evidence = self.view(attention_signal, "abc")
        self.assertEqual(label, "Repeated request refusal")
        self.assertEqual(len(evidence), 3)
        self.assertIn("access or request policy may need review", evidence[0][1])
        self.assertIn("Repeated request refusal", self.view(overview))
        page = self.view(detail, "abc")
        self.assertIn("not a confirmed outage", page)

    def test_rate_limit_and_mixed_failures_are_distinguished(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT INTO services VALUES (?, ?, ?, ?, ?, ?)",
                       ("abc", "example", "Example", "https://example.org", "http", 1))
            db.executemany("INSERT INTO health_checks "
                           "(service_id, checked_at, success, status_code) VALUES ('abc', ?, 0, 429)",
                           ((f"2026-12-24T12:0{i}:00+00:00",) for i in range(3)))
        self.assertEqual(self.view(attention_signal, "abc")[0], "Repeated rate limiting")
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT INTO health_checks "
                       "(service_id, checked_at, success, status_code) "
                       "VALUES ('abc', '2026-12-24T12:03:00+00:00', 0, 503)")
        self.assertEqual(self.view(attention_signal, "abc")[0], "Investigate recent checks")
        self.assertIn("server or intermediary reported an error", self.view(detail, "abc"))

    def test_signal_clears_on_pass_but_history_remains(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT INTO services VALUES (?, ?, ?, ?, ?, ?)",
                       ("abc", "example", "Example", "https://example.org", "http", 1))
            db.executemany("INSERT INTO health_checks "
                           "(service_id, checked_at, success, status_code, failure_reason) "
                           "VALUES ('abc', ?, 0, NULL, 'timeout')",
                           ((f"2026-12-24T12:0{i}:00+00:00",) for i in range(3)))
        self.assertEqual(self.view(attention_signal, "abc")[0], "Investigate recent checks")
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT INTO health_checks "
                       "(service_id, checked_at, success, status_code) "
                       "VALUES ('abc', '2026-12-24T12:03:00+00:00', 1, 200)")
        self.assertIsNone(self.view(attention_signal, "abc"))
        self.assertIn("Reason: timeout", self.view(detail, "abc"))

    def test_two_failed_checks_are_not_enough(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT INTO services VALUES (?, ?, ?, ?, ?, ?)",
                       ("abc", "example", "Example", "https://example.org", "http", 1))
            db.executemany("INSERT INTO health_checks "
                           "(service_id, checked_at, success, status_code) VALUES ('abc', ?, 0, 403)",
                           ((f"2026-12-24T12:0{i}:00+00:00",) for i in range(2)))
        self.assertIsNone(self.view(attention_signal, "abc"))


if __name__ == "__main__":
    unittest.main()
