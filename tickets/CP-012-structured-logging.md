# CP-012: Structured Logging and Observability

## Goal

Make local monitoring activity easier to diagnose without changing the saved
Service and HealthCheck records.

## Scope

- Emit one JSON object per event to stderr with UTC timestamp, level, event
  name, and selected fields.
- Record check results after they are saved, configuration and storage errors,
  scheduler run starts and finishes, and local HTTP request status and database
  errors.
- Keep the existing human-readable CLI messages on stdout.
- Avoid service URLs, raw request paths/query strings, and raw exception text
  in structured event fields.
- Do not add a remote logging service, metrics backend, log rotation, or
  retention policy yet. Operators can redirect stderr when they need a file.

## Acceptance Criteria

- Events can be parsed as JSON lines and contain a timezone-aware UTC timestamp.
- Check events include Service ID, success, HTTP status if received, and a
  short recorded failure reason if applicable.
- Configuration errors identify category and invalid entry position where
  applicable, without logging the entry contents.
- Scheduler events show starts, exit codes, and clean stops.
- HTTP logs contain route type and response code without logging raw URLs.
- Automated tests cover event fields and the absence of URL or query contents.
- Existing CLI, scheduler, dashboard, and API behavior continues to work.
