"""Local read-only browser view of saved HEARTBEAT observations."""

import argparse
import html
import json
import logging
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlsplit

from src.observability import log_event


STYLE = """
body { font: 16px/1.5 system-ui, sans-serif; max-width: 1100px; margin: 2rem auto;
       padding: 0 1rem; color: #172334; background: #f5f7fa; }
h1, h2 { line-height: 1.2; } a { color: #174c85; }
.panel { background: white; padding: 1.2rem; border-radius: .65rem;
         margin: 1rem 0; box-shadow: 0 1px 5px #d9e0e8; }
.scroll { overflow-x: auto; } table { border-collapse: collapse; width: 100%; }
th, td { padding: .75rem; border-bottom: 1px solid #dce3eb; text-align: left; }
.tag { padding: .2rem .55rem; border-radius: .3rem; background: #e5f4e9; }
.inactive { background: #e8ebef; } .review { background: #fff1ca; }
small, .muted { color: #536174; } .nowrap { white-space: nowrap; }
"""


def esc(value):
    return html.escape(str(value), quote=True)


def observation(row):
    if row["checked_at"] is None:
        return "Not checked yet", ""
    if row["success"]:
        return "CHECK PASSED", ""
    if row["status_code"] == 403:
        return "NEEDS REVIEW", "Request forbidden; availability for users is unknown."
    if row["failure_reason"]:
        return "NEEDS REVIEW", f"Reason: {row['failure_reason']}"
    return "NEEDS REVIEW", ""


def diagnosis(row):
    """Describe evidence without claiming a root cause or public outage."""
    status = row["status_code"]
    if status == 403:
        return "HTTP 403: request refused; access or request policy may need review."
    if status == 429:
        return "HTTP 429: rate limiting reported; review check frequency."
    if status == 401:
        return "HTTP 401: authentication is required or was refused."
    if status is not None and 500 <= status <= 599:
        return f"HTTP {status}: server or intermediary reported an error."
    if status is not None:
        return f"HTTP {status}: request did not receive a 2xx response."
    if row["failure_reason"]:
        return f"No HTTP response: {row['failure_reason']}."
    return "No HTTP response; cause not recorded."


def attention_signal(db, service_id):
    """Return an attention label and evidence after three consecutive failed checks."""
    checks = db.execute("""
        SELECT checked_at, success, status_code, failure_reason
        FROM health_checks WHERE service_id = ? ORDER BY id DESC LIMIT 3
    """, (service_id,)).fetchall()
    if len(checks) < 3 or any(check["success"] for check in checks):
        return None
    statuses = [check["status_code"] for check in checks]
    if all(status == 403 for status in statuses):
        label = "Repeated request refusal"
    elif all(status == 429 for status in statuses):
        label = "Repeated rate limiting"
    else:
        label = "Investigate recent checks"
    return label, [(check["checked_at"], diagnosis(check)) for check in checks]


def page(title, content):
    return ("<!doctype html><html lang='en'><head><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<title>{esc(title)} | HEARTBEAT</title><style>{STYLE}</style></head>"
            f"<body><header><h1>HEARTBEAT</h1><p><a href='/'>All services</a></p></header>"
            f"<main>{content}</main></body></html>")


def overview(db):
    rows = db.execute("""
        SELECT s.*, h.checked_at, h.success, h.status_code, h.failure_reason
        FROM services AS s
        LEFT JOIN health_checks AS h ON h.id = (
            SELECT id FROM health_checks WHERE service_id = s.id ORDER BY id DESC LIMIT 1
        )
        ORDER BY s.active DESC, s.name COLLATE NOCASE, s.service_key
    """).fetchall()
    if not rows:
        return page("Services", "<section class='panel'><h2>No saved services yet</h2>"
                    "<p>Add services to services.json and run "
                    "<code>python3 -m src.cli services.json</code> first.</p></section>")

    parts = ["<p>These are observations made by HEARTBEAT. NEEDS REVIEW does not "
             "necessarily mean a service is unavailable to users.</p>"]
    for active, heading in ((1, "Active services"), (0, "Inactive services")):
        selected = [row for row in rows if row["active"] == active]
        parts.append(f"<section class='panel'><h2>{heading}</h2>")
        if not selected:
            parts.append("<p class='muted'>None</p></section>")
            continue
        parts.append("<div class='scroll'><table><thead><tr><th>Service</th><th>State</th>"
                     "<th>Latest check</th><th>Attention</th><th>HTTP / reason</th><th>Checked at (UTC)</th>"
                     "</tr></thead><tbody>")
        for row in selected:
            result, note = observation(row)
            signal = attention_signal(db, row["id"])
            state = "Active" if active else "Inactive"
            status = f"HTTP {row['status_code']}" if row["status_code"] is not None else "HTTP —"
            parts.append(
                "<tr><td><a href='/service/" + quote(row["id"], safe="") + "'>" +
                esc(row["name"]) + "</a><br><small>" + esc(row["service_key"]) + "</small></td>" +
                f"<td><span class='tag {'inactive' if not active else ''}'>{state}</span></td>" +
                f"<td><span class='tag {'review' if result == 'NEEDS REVIEW' else ''}'>" + esc(result) +
                "</span></td><td>" +
                ("<span class='tag review'>" + esc(signal[0]) + "</span>" if signal else "—") +
                "</td><td>" + esc(status if row["checked_at"] else "—") +
                ("<br><small>" + esc(note) + "</small>" if note else "") + "</td><td>" +
                esc(row["checked_at"] or "—") + "</td></tr>"
            )
        parts.append("</tbody></table></div></section>")
    parts.append("<p class='muted'>Inactive means the key is absent from the most recent "
                 "fully valid configuration. Refresh after running the CLI to see new checks.</p>")
    return page("Services", "".join(parts))


def seven_day_summary(db, service_id, now):
    """Count recorded outcomes in the preceding 168 hours, using UTC instants."""
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must include a timezone")
    end = now.astimezone(timezone.utc)
    start = end - timedelta(days=7)
    bounds = (service_id, start.isoformat(), end.isoformat())
    window = "service_id = ? AND julianday(checked_at) >= julianday(?) AND julianday(checked_at) <= julianday(?)"
    totals = db.execute(f"""
        SELECT COUNT(*) AS total,
               COALESCE(SUM(CASE WHEN success = 1 THEN 1 ELSE 0 END), 0) AS passed,
               COALESCE(SUM(CASE WHEN success = 0 THEN 1 ELSE 0 END), 0) AS review,
               COALESCE(SUM(CASE WHEN status_code = 403 THEN 1 ELSE 0 END), 0) AS forbidden
        FROM health_checks WHERE {window}
    """, bounds).fetchone()
    daily = db.execute(f"""
        SELECT date(checked_at) AS day,
               COUNT(*) AS total,
               SUM(CASE WHEN success = 1 THEN 1 ELSE 0 END) AS passed,
               SUM(CASE WHEN success = 0 THEN 1 ELSE 0 END) AS review,
               SUM(CASE WHEN status_code = 403 THEN 1 ELSE 0 END) AS forbidden
        FROM health_checks WHERE {window}
        GROUP BY date(checked_at) ORDER BY day DESC
    """, bounds).fetchall()
    latest = db.execute(f"""
        SELECT checked_at FROM health_checks WHERE {window}
        ORDER BY julianday(checked_at) DESC, id DESC LIMIT 1
    """, bounds).fetchone()
    return totals, daily, latest["checked_at"] if latest else None


def detail(db, service_id, now=None):
    service = db.execute("SELECT * FROM services WHERE id = ?", (service_id,)).fetchone()
    if service is None:
        return None
    now = now or datetime.now(timezone.utc)
    totals, daily, latest_in_window = seven_day_summary(db, service_id, now)
    checks = db.execute("""
        SELECT checked_at, success, status_code, failure_reason
        FROM health_checks WHERE service_id = ? ORDER BY id DESC LIMIT 20
    """, (service_id,)).fetchall()
    state = "Active" if service["active"] else "Inactive"
    parts = ["<section class='panel'><h2>" + esc(service["name"]) + "</h2>" +
             "<p><strong>State:</strong> " + state + " · <strong>Key:</strong> " +
             esc(service["service_key"]) + "</p><p><strong>URL:</strong> " +
             esc(service["url"]) + " · <strong>Check type:</strong> " +
             esc(service["check_type"]) + "</p></section>"]
    signal = attention_signal(db, service_id)
    if signal:
        label, evidence = signal
        parts.append("<section class='panel'><h2>" + esc(label) + "</h2>" +
                     "<p>Three consecutive checks need review. This is not a confirmed outage. "
                     "A passing check clears this signal; history remains.</p><ul>")
        for checked_at, reason in evidence:
            parts.append("<li>" + esc(checked_at) + ": " + esc(reason) + "</li>")
        parts.append("</ul></section>")
    parts.append("<section class='panel'><h2>Last 7 days of observations</h2>" +
             "<p class='muted'>Rolling 168 hours ending now (UTC). Counts describe HEARTBEAT checks, "
             "not service uptime.</p>")
    if totals["total"] == 0:
        parts.append("<p>No checks in the past 7 days.</p>")
    else:
        parts.append("<p><strong>Total checks:</strong> " + str(totals["total"]) +
                     " · <strong>CHECK PASSED:</strong> " + str(totals["passed"]) +
                     " · <span class='tag review'><strong>NEEDS REVIEW:</strong> " +
                     str(totals["review"]) + "</span>" +
                     " · <span class='tag review'><strong>HTTP 403:</strong> " +
                     str(totals["forbidden"]) + "</span>" +
                     "</p><p><strong>Latest check in this window:</strong> " +
                     esc(latest_in_window) + "</p>")
        parts.append("<div class='scroll'><table><thead><tr><th>UTC date</th>"
                     "<th>Total checks</th><th>CHECK PASSED</th><th>NEEDS REVIEW</th>"
                     "<th>HTTP 403</th></tr></thead><tbody>")
        by_day = {row["day"]: row for row in daily}
        first_date = (now.astimezone(timezone.utc) - timedelta(days=7)).date()
        last_date = now.astimezone(timezone.utc).date()
        for offset in range((last_date - first_date).days, -1, -1):
            day = (first_date + timedelta(days=offset)).isoformat()
            counts = by_day.get(day)
            parts.append("<tr><td>" + day + "</td>" + "".join(
                "<td>" + str(counts[field] if counts else 0) + "</td>"
                for field in ("total", "passed", "review", "forbidden")
            ) + "</tr>")
        parts.append("</tbody></table></div><p class='muted'>The first and last UTC dates "
                     "may contain partial days.</p>")
    parts.append("</section><section class='panel'><h2>Last 20 checks</h2>")
    if not checks:
        parts.append("<p>No checks recorded yet.</p>")
    else:
        parts.append("<div class='scroll'><table><thead><tr><th>Checked at (UTC)</th>"
                     "<th>Observation</th><th>HTTP / reason</th></tr></thead><tbody>")
        for check in checks:
            result, note = observation(check)
            status = f"HTTP {check['status_code']}" if check["status_code"] is not None else "HTTP —"
            parts.append("<tr><td>" + esc(check["checked_at"]) + "</td><td>" + esc(result) +
                         "</td><td>" + esc(status) +
                         ("<br><small>" + esc(note) + "</small>" if note else "") + "</td></tr>")
        parts.append("</tbody></table></div>")
    parts.append("</section><p class='muted'>A check needing review does not by itself "
                 "establish public availability.</p>")
    return page(service["name"], "".join(parts))


def make_handler(db_path):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            # The built-in access log includes the raw URL and query string.
            pass

        def send_response(self, code, message=None):
            route = "api" if urlsplit(self.path).path.startswith("/api/") else "dashboard"
            log_event("http_request", level=logging.ERROR if code >= 500 else logging.INFO,
                      route=route, status_code=code)
            super().send_response(code, message)

        def do_GET(self):
            parsed = urlsplit(self.path)
            path = parsed.path
            is_api = path.startswith("/api/")
            if is_api:
                from src.api import route

                try:
                    if not db_path.exists():
                        log_event("api_error", level=logging.ERROR, category="database_missing")
                        status, body = 503, {"error": "No database yet. Run the CLI first."}
                    else:
                        with closing(sqlite3.connect(
                            db_path.resolve().as_uri() + "?mode=ro", uri=True
                        )) as db:
                            db.row_factory = sqlite3.Row
                            status, body = route(db, path, parse_qs(
                                parsed.query, keep_blank_values=True))
                except sqlite3.Error:
                    log_event("api_error", level=logging.ERROR, category="database_read")
                    status, body = 500, {"error": "Cannot read HEARTBEAT database."}
                data = json.dumps(body).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                self.wfile.write(data)
                return
            try:
                if db_path.exists():
                    # mode=ro prevents this page from changing check history.
                    with closing(sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
                        db.row_factory = sqlite3.Row
                        if path == "/":
                            body = overview(db)
                        elif path.startswith("/service/"):
                            body = detail(db, unquote(path[len("/service/"):]))
                        else:
                            body = None
                elif path == "/":
                    body = page("Services", "<section class='panel'><h2>No database yet</h2>"
                                "<p>Run <code>python3 -m src.cli services.json</code> "
                                "to create heartbeat.db, then refresh.</p></section>")
                else:
                    body = None
            except sqlite3.Error:
                log_event("dashboard_error", level=logging.ERROR, category="database_read")
                body = page("Database error", "<section class='panel'><h2>Cannot read database</h2>"
                            "<p>Check that heartbeat.db is a HEARTBEAT database.</p></section>")
                status = 500
            else:
                status = 200 if body is not None else 404
            if body is None:
                body = page("Not found", "<section class='panel'><h2>Not found</h2></section>")
            data = body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'")
            self.end_headers()
            self.wfile.write(data)

    return Handler


def main():
    parser = argparse.ArgumentParser(description="View local HEARTBEAT history in a browser.")
    parser.add_argument("--db", type=Path, default=Path("heartbeat.db"))
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(args.db)) as server:
        print(f"Open http://127.0.0.1:{server.server_port}/ (Ctrl+C to stop)", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
