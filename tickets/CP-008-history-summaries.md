# CP-008: Seven-Day Check History Summaries

## Goal

Help operators recognize patterns in saved checks over the last seven days.

## Scope

- On each Service page, summarize the rolling previous 168 hours in UTC.
- Show total checks, passed checks, checks needing review, HTTP 403 count,
  and the latest check in the window.
- Show a daily breakdown in UTC, including days with zero checks. Boundary
  dates may contain partial days.
- If no checks occurred in the window, explain that without implying uptime.
- Retain the newest-20-check history list independently of the summary.
- Make the view read-only and keep the distinction between a failed request
  and user-facing service availability.

## Acceptance Criteria

- Checks at the inclusive window boundary count; older or future checks do not.
- Timezone offsets are compared as instants, and daily groups use UTC dates.
- HTTP 403 results count as needing review and as 403 observations.
- Empty windows show a clear message while older history stays visible.
- Tests cover aggregation, date boundaries, empty days, and older history.
