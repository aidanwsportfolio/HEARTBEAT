# CP-006: Persist Services and Check History

## Goal

Retain stable Service identities and individual HealthCheck results across CLI runs.

## Scope

- Require a unique, operator-selected `key` for each JSON service entry.
- Match saved Services by key; changing configuration under that key preserves ID.
- Store Services and append each check to a local SQLite database.
- Keep records for removed keys, and resume the same ID when a key returns.
- Report later duplicate keys as invalid; continue checking other valid entries.
- Keep the database local and out of Git.
- Preserve the meaning of CHECK PASSED and NEEDS REVIEW.

## Acceptance Criteria

- A Service ID stays the same after another run with the same key.
- Name and URL edits under a key update stored configuration without rewriting history.
- Each check adds a separate record linked to the Service ID.
- Removing a key leaves its records intact and does not run a check for it.
- Reintroducing that key resumes its original ID and history.
- Invalid and duplicate keys are reported while other entries are checked.
- Tests verify identity, updates, history, removal, and duplicate handling.
