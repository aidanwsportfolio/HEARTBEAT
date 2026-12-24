import json
import sqlite3
import unittest
from contextlib import closing
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.error import HTTPError
from urllib.request import urlopen

from src.dashboard import make_handler
from src.storage import open_database


class TestApi(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "heartbeat.db"
        with open_database(self.path):
            pass
        server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.path))
        server.RequestHandlerClass.log_message = lambda *args: None
        thread = Thread(target=server.serve_forever)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.base = f"http://127.0.0.1:{server.server_port}"

    def get(self, path):
        try:
            response = urlopen(self.base + path)
        except HTTPError as exc:
            response = exc
        with response:
            return response.status, response.headers["Content-Type"], json.load(response)

    def seed(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT INTO services VALUES (?, ?, ?, ?, ?, ?)",
                       ("abc", "example", "Example", "https://example.org", "http", 0))
            db.executemany("INSERT INTO health_checks "
                           "(service_id, checked_at, success, status_code, failure_reason) "
                           "VALUES ('abc', ?, 0, 403, NULL)",
                           ((f"2026-12-24T12:0{i}:00+00:00",) for i in range(3)))

    def test_empty_list_and_missing_database(self):
        status, mime, body = self.get("/api/v1/services")
        self.assertEqual(status, 200)
        self.assertEqual(body["services"], [])
        self.assertIn("does not establish public unavailability", body["interpretation"])
        self.assertIn("application/json", mime)
        self.path.unlink()
        self.assertEqual(self.get("/api/v1/services")[0], 503)

    def test_service_list_detail_and_attention(self):
        self.seed()
        status, _, body = self.get("/api/v1/services")
        self.assertEqual(status, 200)
        service = body["services"][0]
        self.assertEqual(service["key"], "example")
        self.assertFalse(service["active"])
        self.assertFalse(service["latest_check"]["success"])
        self.assertEqual(service["attention"]["label"], "Repeated request refusal")
        self.assertIn("does not establish public unavailability", body["interpretation"])
        self.assertEqual(len(service["attention"]["evidence"]), 3)
        self.assertEqual(self.get("/api/v1/services/abc")[2]["service"], service)
        self.assertIn("does not establish public unavailability",
                      self.get("/api/v1/services/abc")[2]["interpretation"])

        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT INTO health_checks "
                       "(service_id, checked_at, success, status_code) "
                       "VALUES ('abc', '2026-12-24T12:03:00+00:00', 1, 200)")
        self.assertIsNone(self.get("/api/v1/services/abc")[2]["service"]["attention"])

    def test_checks_limit_order_and_errors(self):
        self.seed()
        status, _, body = self.get("/api/v1/services/abc/checks?limit=2")
        self.assertEqual(status, 200)
        self.assertEqual(body["service_id"], "abc")
        self.assertIn("does not establish public unavailability", body["interpretation"])
        self.assertEqual([row["id"] for row in body["checks"]], [3, 2])
        self.assertEqual(body["checks"][0]["status_code"], 403)
        self.assertEqual(len(self.get("/api/v1/services/abc/checks")[2]["checks"]), 3)
        for path in ("/api/v1/services/abc/checks?limit=0",
                     "/api/v1/services/abc/checks?limit=101",
                     "/api/v1/services/abc/checks?limit=two",
                     "/api/v1/services/abc/checks?limit=1&limit=2",
                     "/api/v1/services?unexpected=1"):
            with self.subTest(path=path):
                self.assertEqual(self.get(path)[0], 400)
        self.assertEqual(self.get("/api/v1/services/missing")[0], 404)
        self.assertEqual(self.get("/api/v1/services/missing/checks")[0], 404)
        self.assertEqual(self.get("/api/v1/unknown")[0], 404)


if __name__ == "__main__":
    unittest.main()
