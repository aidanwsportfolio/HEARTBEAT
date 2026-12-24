"""Read-only JSON views of saved HEARTBEAT services and observations."""

import re

from src.dashboard import attention_signal

INTERPRETATION = (
    "Results describe HEARTBEAT's requests. A check needing review or an "
    "attention signal does not establish public unavailability."
)


def signal_json(db, service_id):
    signal = attention_signal(db, service_id)
    if signal is None:
        return None
    label, evidence = signal
    return {"label": label, "evidence": [
        {"checked_at": checked_at, "description": description}
        for checked_at, description in evidence
    ]}


def check_json(row):
    return {"id": row["id"], "service_id": row["service_id"],
            "checked_at": row["checked_at"], "success": bool(row["success"]),
            "status_code": row["status_code"], "failure_reason": row["failure_reason"]}


def service_json(db, row):
    latest = db.execute("""
        SELECT * FROM health_checks WHERE service_id = ? ORDER BY id DESC LIMIT 1
    """, (row["id"],)).fetchone()
    return {"id": row["id"], "key": row["service_key"], "name": row["name"],
            "url": row["url"], "check_type": row["check_type"],
            "active": bool(row["active"]),
            "latest_check": check_json(latest) if latest else None,
            "attention": signal_json(db, row["id"])}


def route(db, path, query):
    """Return (HTTP status, JSON-compatible value) for one GET request."""
    if path == "/api/v1/services":
        if query:
            return 400, {"error": "This endpoint takes no query parameters."}
        rows = db.execute("""
            SELECT * FROM services
            ORDER BY active DESC, name COLLATE NOCASE, service_key
        """).fetchall()
        return 200, {"interpretation": INTERPRETATION,
                     "services": [service_json(db, row) for row in rows]}

    match = re.fullmatch(r"/api/v1/services/([^/]+)(/checks)?", path)
    if match is None:
        return 404, {"error": "Endpoint not found."}
    service_id, checks_path = match.groups()
    if checks_path:
        if set(query) - {"limit"} or len(query.get("limit", [])) > 1:
            return 400, {"error": "Only one limit parameter is allowed."}
        value = query.get("limit", ["20"])[0]
        if (not value.isascii() or not value.isdecimal() or len(value) > 3
                or not 1 <= int(value) <= 100):
            return 400, {"error": "limit must be an integer from 1 to 100."}
    elif query:
        return 400, {"error": "This endpoint takes no query parameters."}

    service = db.execute("SELECT * FROM services WHERE id = ?", (service_id,)).fetchone()
    if service is None:
        return 404, {"error": "Service not found."}
    if checks_path:
        limit = int(value)
        rows = db.execute("""
            SELECT * FROM health_checks WHERE service_id = ? ORDER BY id DESC LIMIT ?
        """, (service_id, limit)).fetchall()
        return 200, {"interpretation": INTERPRETATION, "service_id": service_id,
                     "checks": [check_json(row) for row in rows]}
    return 200, {"interpretation": INTERPRETATION,
                 "service": service_json(db, service)}
