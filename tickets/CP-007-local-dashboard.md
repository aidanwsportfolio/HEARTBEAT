# CP-007: Local History Dashboard

## Goal

Show saved Service status and check history in a local browser page.

## Scope

- Show active and inactive saved services, including those removed from JSON.
- Show each service's latest observation, HTTP status or failure reason, and time.
- Show the newest 20 checks on a read-only service detail page.
- Explain that inactive means not in a valid current configuration and that
  NEEDS REVIEW does not establish public unavailability.
- Listen on localhost and read the existing SQLite database without modifying it.
- Keep service configuration in JSON and check collection in the existing CLI.
- Track active state in SQLite and migrate existing CP-006 databases.

## Active State Rule

On a fully valid JSON list, keys in the list become active and other saved keys
become inactive. An empty valid list makes all saved services inactive. If any
entry is invalid, check the valid entries, but keep existing state labels. An
unreadable or malformed file also leaves states unchanged. Reintroducing a key
resumes its original identity and history.

## Acceptance Criteria

- Overview groups active and inactive services with latest check information.
- A service detail page lists at most the newest 20 checks.
- Stored text is escaped before display and pages cannot change records.
- Existing databases gain an active column without losing Service IDs or checks.
- Tests cover state changes, invalid configurations, migration, and page views.
