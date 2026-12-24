# HEARTBEAT

HEARTBEAT is a Python project for checking configured web services. It reads a
JSON list of services, makes one HTTP check per valid entry, and reports what
each request observed.

## Run HEARTBEAT

Use Python 3.10 or newer. From the project root, create your local configuration
from the starter example:

```bash
cp services.example.json services.json
```

Edit `services.json` to set the keys, names, and URLs you want to check,
then run:

```bash
python3 -m src.cli services.json
```

You can also inspect `services.lsu.example.json` for an LSU-focused example.
Your local `services.json` is ignored by Git.

Each entry needs a unique, stable `key`, for example `"lsu-moodle"`. If you
already have a `services.json` from CP-005, add a `key` to every entry before
running this version. Changing a name, URL, or check type under the same key
preserves the Service ID. Changing the key creates a different Service.

`CHECK PASSED` means HEARTBEAT received a 2xx HTTP response. `NEEDS REVIEW`
means the request did not; it does not prove the service is unavailable to
users. A 403 means the request was refused. If no HTTP response arrived,
HEARTBEAT prints a short failure reason.

The command exits with:

- `0` when all configuration entries are valid and all checks pass.
- `1` when an entry is invalid or a check needs review.
- `2` when the configuration file cannot be read or parsed.

## Run tests

From the project root:

```bash
python3 -m unittest discover -s tests -v
```

GitHub Actions also runs this suite on pull requests and pushes to `main`,
using Python 3.10 and 3.14 on Ubuntu. Open a PR's **Checks** tab to inspect
the two jobs and any failing test traceback. CI verifies code changes in a
fresh environment; it does not monitor live services or deploy HEARTBEAT.

## Saved history

Each run saves services and checks in `heartbeat.db` in the current working
directory. The SQLite database is local and ignored by Git. Removing a key
from the configuration stops future checks for that service while keeping its
history. Restoring the same key resumes the same Service ID. Duplicate keys
in one file are reported as invalid after the first valid entry; other entries
continue. Existing check records are never edited.

To inspect history, open `heartbeat.db` with a SQLite browser or the
`sqlite3` command if installed. A useful query is:

```sql
SELECT s.service_key, s.name, h.checked_at, h.status_code, h.success
FROM services AS s
JOIN health_checks AS h ON h.service_id = s.id
ORDER BY h.checked_at DESC;
```

`success` is stored as `1` for a passed check and `0` for a check needing
review. A failed check does not by itself prove that the site is unavailable
to users.

## View history in your browser

From the project root, start the local, read-only dashboard:

```bash
python3 -m src.dashboard
```

Open `http://127.0.0.1:8765/` in your browser. If you run Python in WSL,
open that address in your Windows browser. Press Ctrl+C in the terminal to stop
the dashboard. Refresh the page after running the CLI to see new observations.
The dashboard reads `heartbeat.db` in the current working directory. It lists
active and inactive saved services and shows the latest 20 checks for each
service. It does not run checks or edit the database.

An active service has a key in the most recent fully valid configuration.
Removing a key from a valid configuration makes the service inactive while
keeping its history. If the configuration contains any invalid entry, the CLI
still checks valid entries but does not change existing active/inactive states.
An unreadable or malformed file changes no active states. An empty valid list
makes all saved services inactive. Existing CP-006 databases gain the active
column automatically on the next CLI run; until then, the dashboard may show
a database error for that older schema.

Each service detail page also summarizes the preceding seven 24-hour periods:
total checks, CHECK PASSED, NEEDS REVIEW, HTTP 403, and the latest check in
that window. A UTC day-by-day table includes dates with zero checks. The first
and last calendar dates may be partial because the window is exactly 168
hours. Older checks remain in the history list but do not count toward the
summary. These counts describe observed requests, not uptime or confirmed
public availability.

## Run checks on a schedule

From the project root, start a local scheduler:

```bash
python3 -m src.scheduler services.json
```

It runs one check per valid configured service immediately, then waits 15
minutes after the run finishes before checking again. To use a longer wait:

```bash
python3 -m src.scheduler services.json --interval-minutes 60
```

The minimum interval is 15 minutes. The scheduler uses the existing CLI, so
it reloads `services.json` each run, saves observations in `heartbeat.db`, and
continues after a run that exits with code `1` or `2`. A bad configuration
is still reported by the CLI. Checks run sequentially and cannot overlap
within one scheduler process. Keep the terminal open and press Ctrl+C to stop.
When the terminal process stops or the laptop sleeps, checks pause; missed
checks are not invented or replayed. Avoid running the scheduler and manual
CLI checks simultaneously if you want a predictable check count. The
dashboard stays read-only; refresh it to see newer observations.

## Investigate repeated check failures

The dashboard highlights a Service when its three most recent recorded checks
all need review. Three HTTP 403 responses are labeled "Repeated request
refusal"; three HTTP 429 responses are labeled "Repeated rate limiting";
other combinations are labeled "Investigate recent checks." A passing check
clears the current signal without deleting the earlier results. The detail
page lists the timestamps and observed reasons for those three checks. HTTP
401, 403, 429, and 5xx responses receive cautious explanations; DNS errors,
timeouts, and connection errors retain their recorded reason.

The signal does not confirm an outage or identify an exact root cause. For
example, HTTP 403 means HEARTBEAT's request was refused, which may reflect
access rules; it does not prove that public users cannot reach the Service.
Check timestamps before acting on old observations, and refresh the browser
after the scheduler records new checks.

## Read saved data as JSON

The local dashboard server also exposes a read-only API. Start it with
`python3 -m src.dashboard`, then open:

- `http://127.0.0.1:8765/api/v1/services` for all saved services, including
  inactive ones, their latest check, and any attention signal.
- `http://127.0.0.1:8765/api/v1/services/{id}` for one Service. Replace `{id}`
  with the stable ID returned by the list endpoint.
- `http://127.0.0.1:8765/api/v1/services/{id}/checks?limit=20` for its most
  recent checks. The default limit is 20; allowed values are 1 through 100.

Responses use JSON. An unknown Service returns HTTP 404, an invalid query
returns HTTP 400, and a missing database returns HTTP 503. Check `success`
describes whether HEARTBEAT received a 2xx response; it does not establish
public availability. Each successful API response includes an `interpretation`
note to make this distinction clear to clients. The server listens only on `127.0.0.1` and the API
cannot create checks or modify saved records.

## Read local event logs

HEARTBEAT writes structured event logs to stderr as one JSON object per line.
These logs describe what the program did; `heartbeat.db` remains the saved
source of Service configuration and immutable check history. For example:

```json
{"timestamp":"2026-12-24T12:00:00+00:00","level":"INFO","event":"check_recorded","service_id":"example-id","success":false,"status_code":403,"failure_reason":null}
```

CLI output for people still appears on stdout. The logs cover saved checks,
configuration errors, scheduler starts and finishes, and local HTTP responses
and database errors. They use Service IDs and selected outcome fields. Routine
event logs omit service URLs, raw request paths and query strings, and raw
exception details. Existing human-readable error messages may appear on stderr
alongside the JSON lines; select lines beginning with `{` if parsing that
stream. Run the CLI, scheduler, or dashboard from a terminal or PyCharm to see
the events. A log entry reporting a failed check still does not confirm public
unavailability.
