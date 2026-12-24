# CP-011: Local Read-only API

## Goal

Expose saved HEARTBEAT observations as JSON for local tools without changing
the monitoring workflow.

## Scope

- Extend the existing dashboard server at `127.0.0.1:8765` with versioned
  `GET /api/v1` endpoints.
- List active and inactive services with their latest check and current
  attention signal.
- Show one service by stable ID and return its recent checks, newest first.
- Limit check history to 20 by default and accept a limit from 1 to 100.
- Return JSON errors for unknown services, invalid parameters, and an
  unavailable database.
- Keep the API read-only. It neither runs checks nor edits history.
- Keep the server local; authentication and remote access are later decisions.

## Endpoints

- `GET /api/v1/services`
- `GET /api/v1/services/{id}`
- `GET /api/v1/services/{id}/checks?limit=20`

## Acceptance Criteria

- JSON includes stable IDs, configuration, active state, latest observation,
  and current attention evidence where applicable.
- API results explain that a failed check or attention signal does not establish
  public unavailability; CLI failure output communicates the same distinction.
- Check history is returned newest first, with a bounded result count.
- Unknown service IDs return 404; invalid limits return 400.
- A missing database returns a JSON error without creating a database.
- Existing dashboard pages and CLI checks continue to work.
- Automated HTTP tests cover these behaviors and signal clearing.
