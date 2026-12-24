import io
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from src.scheduler import schedule


class TestScheduler(unittest.TestCase):
    @patch("src.scheduler.time.sleep", side_effect=KeyboardInterrupt)
    @patch("src.scheduler.run", return_value=1)
    def test_checks_immediately_and_stops_on_ctrl_c(self, mock_run, mock_sleep):
        config = Path("services.json")
        with redirect_stdout(io.StringIO()) as output:
            schedule(config)
        mock_run.assert_called_once_with(config, Path("heartbeat.db"))
        mock_sleep.assert_called_once_with(900)
        self.assertIn("exit code 1", output.getvalue())
        self.assertIn("Scheduler stopped", output.getvalue())

    @patch("src.scheduler.time.sleep")
    @patch("src.scheduler.run", return_value=0)
    def test_next_run_waits_until_previous_one_is_finished(self, mock_run, mock_sleep):
        events = []
        results = iter((2, 0))
        def run_once(*args):
            events.append("run")
            return next(results)
        mock_run.side_effect = run_once

        def pause(seconds):
            events.append(f"sleep {seconds}")
            if len(events) == 4:
                raise KeyboardInterrupt

        mock_sleep.side_effect = pause
        with redirect_stdout(io.StringIO()) as output:
            schedule(Path("services.json"), 30)
        self.assertEqual(events, ["run", "sleep 1800", "run", "sleep 1800"])
        self.assertEqual(mock_run.call_count, 2)
        self.assertIn("exit code 2", output.getvalue())

    def test_too_short_or_non_integer_interval_is_rejected(self):
        for value in (0, 1, 14, 15.5, True):
            with self.subTest(value=value), self.assertRaises(ValueError):
                schedule(Path("services.json"), value)


if __name__ == "__main__":
    unittest.main()
