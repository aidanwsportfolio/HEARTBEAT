"""Small structured event logger for local HEARTBEAT processes."""

import json
import logging
import sys
from datetime import datetime, timezone


class JsonFormatter(logging.Formatter):
    def format(self, record):
        return json.dumps({
            "timestamp": datetime.fromtimestamp(record.created, timezone.utc).isoformat(),
            "level": record.levelname,
            "event": record.getMessage(),
            **record.heartbeat_fields,
        })


class StderrHandler(logging.StreamHandler):
    """Follow the active stderr stream, including redirected test streams."""

    def emit(self, record):
        self.stream = sys.stderr
        super().emit(record)


logger = logging.getLogger("heartbeat")
logger.setLevel(logging.INFO)
logger.propagate = False
handler = StderrHandler()
handler.setFormatter(JsonFormatter())
logger.addHandler(handler)


def log_event(event, *, level=logging.INFO, **fields):
    """Call with fixed event names and selected fields, never raw request data."""
    logger.log(level, event, extra={"heartbeat_fields": fields})
