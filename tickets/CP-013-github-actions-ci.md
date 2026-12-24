# CP-013: GitHub Actions CI

## Goal

Automatically run HEARTBEAT's test suite on pull requests and changes to main.

## Scope

- Add a GitHub Actions workflow for PRs, pushes to main, and optional manual runs.
- Check out the repository and select Python explicitly on an Ubuntu runner.
- Run `python -m unittest discover -s tests -v` with Python 3.10 and 3.14.
- Give the workflow read-only repository access. No credentials or deployment.
- Show the outcome for each Python version in the PR Checks tab.

## Acceptance Criteria

- The PR triggers both Python jobs and their test results are visible in GitHub.
- A failing test makes its job fail; passing tests make its job pass.
- A push to main triggers the workflow again after merge.
- Existing local commands and runtime behavior are unchanged.
