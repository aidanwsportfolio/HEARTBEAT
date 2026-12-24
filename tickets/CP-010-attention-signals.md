# CP-010: Investigate Repeated Check Failures

## Goal

Help operators see when multiple recent HEARTBEAT requests need investigation.

## Scope

- Derive a dashboard signal when the three most recently recorded checks of
  one Service all need review, regardless of elapsed time.
- Label three HTTP 403 responses as repeated request refusal and three HTTP
  429 responses as repeated rate limiting. Other consecutive failures use a
  general investigation label with the individual observations shown.
- Clear the current signal after a passing check while preserving history.
- Show the signal on the overview and its timestamped evidence on the detail page.
- Explain 401, 403, 429, 5xx, and no-response observations cautiously.
- Do not assert public unavailability or an exact root cause.
- Leave notifications, automatic schedule changes, and check history edits out of scope.

## Acceptance Criteria

- One or two failed checks do not produce a signal; three consecutive failed
  checks do.
- Three 403s and three 429s receive distinct labels.
- Mixed failures retain their individual reasons under a general label.
- A passing check clears the signal without removing any earlier results.
- Dashboard output never labels these observations as a confirmed outage.
- Automated tests cover the threshold, labels, evidence, and clearing behavior.
