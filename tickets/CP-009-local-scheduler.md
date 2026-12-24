# CP-009: Schedule Local Service Checks

## Goal

Collect check history automatically while HEARTBEAT is running locally.

## Scope

- Start one run immediately, then wait 15 minutes after it finishes.
- Allow an operator to choose a longer wait with a command option.
- Reuse the existing CLI for reading JSON, checking valid entries, and saving history.
- Report each run's exit code; a failed check or config error does not stop the scheduler.
- Run in the foreground and stop cleanly on Ctrl+C.
- Never overlap runs in one scheduler process or invent missed checks when stopped.
- Leave background service setup, alerts, and resource optimization for later work.

## Acceptance Criteria

- A valid configuration is checked before the first wait.
- Each subsequent wait starts after the prior run finishes.
- A run returning code 1 or 2 does not terminate the scheduler.
- The interval is an integer of at least 15 minutes.
- Ctrl+C stops the command with a clear message.
- Tests cover the immediate run, repeat order, interval validation, and stopping.
