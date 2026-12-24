import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import urlopen

from src.cli import run
from src.dashboard import make_handler
from src.health_check import HealthCheck
from src.observability import log_event
from src.scheduler import schedule


class TestObservability(unittest.TestCase):
    def test_json_event_has_utc_timestamp_and_level(self):
        output = io.StringIO()
        with redirect_stderr(output):
            log_event("example", count=2)
        event = json.loads(output.getvalue())
        self.assertEqual((event["event"], event["level"], event["count"]),
                         ("example", "INFO", 2))
        self.assertIsNotNone(datetime.fromisoformat(event["timestamp"]).utcoffset())

    @patch("src.cli.check_http")
    def test_check_and_configuration_events_contain_no_service_url(self, mock_check):
        with TemporaryDirectory() as directory:
            config = Path(directory) / "services.json"
            database = Path(directory) / "heartbeat.db"
            config.write_text(json.dumps([
                {"key": "invalid", "name": "", "url": "https://private.example/secret",
                 "check_type": "http"},
                {"key": "valid", "name": "Example", "url": "https://private.example/secret",
                 "check_type": "http"},
            ]), encoding="utf-8")
            mock_check.side_effect = lambda service: HealthCheck(service.id, False, 403)
            logs = io.StringIO()
            with redirect_stderr(logs), redirect_stdout(io.StringIO()):
                self.assertEqual(run(config, database), 1)
            events = [json.loads(line) for line in logs.getvalue().splitlines()
                      if line.startswith("{")]
            self.assertEqual([item["event"] for item in events],
                             ["configuration_error", "check_recorded"])
            self.assertEqual(events[0]["entry_index"], 1)
            self.assertEqual(events[1]["status_code"], 403)
            self.assertFalse(events[1]["success"])
            self.assertNotIn("private.example", "\n".join(json.dumps(item) for item in events))

    @patch("src.scheduler.time.sleep", side_effect=KeyboardInterrupt)
    @patch("src.scheduler.run", return_value=1)
    def test_scheduler_run_events_include_result(self, mock_run, mock_sleep):
        logs = io.StringIO()
        with redirect_stderr(logs), redirect_stdout(io.StringIO()):
            schedule(Path("services.json"))
        events = [json.loads(line) for line in logs.getvalue().splitlines()]
        self.assertEqual([item["event"] for item in events],
                         ["scheduler_run_started", "scheduler_run_finished",
                          "scheduler_stopped"])
        self.assertEqual(events[1]["exit_code"], 1)

    def test_api_error_log_does_not_include_raw_request(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "missing.db"
            with ThreadingHTTPServer(("127.0.0.1", 0), make_handler(path)) as server:
                thread = Thread(target=server.serve_forever)
                thread.start()
                try:
                    logs = io.StringIO()
                    with redirect_stderr(logs):
                        with self.assertRaises(HTTPError) as caught:
                            urlopen(f"http://127.0.0.1:{server.server_port}/api/v1/services"
                                    "?token=private-value")
                    self.assertEqual(caught.exception.code, 503)
                    caught.exception.close()
                finally:
                    server.shutdown()
                    thread.join()
            self.assertNotIn("private-value", logs.getvalue())
            events = [json.loads(line) for line in logs.getvalue().splitlines()]
            self.assertEqual(events[0]["event"], "api_error")
            self.assertEqual(events[1]["status_code"], 503)
            self.assertEqual(events[1]["route"], "api")


if __name__ == "__main__":
    unittest.main()
