# ADR-0030: A Consumer Runs the Code Check from Its Pinned Files

Status: Accepted. The Owner chose this variant on 2026-12-26 in the project thread (not verifiable from the repository). The change to one point of ADR-0022 under Decision answers a code review finding of 2026-12-27.

## Context & Constraints

- ToolTempest installs the check into the Git directory and judges a push with the previous checker, because the checker is developed there (ADR-0025, ADR-0027).
- A consumer receives pinned files, and its pin check verifies them before any shared check runs.
- The design of an installed launcher in each consumer needed two ToolTempest commits, three activation steps, and a copy that nothing verified; two design reviews found bypasses in it.
- The goal of the code check: the protection costs almost nothing, and the switch is not a lock.

## Decision

In a consumer the code check is one row of the shared pre-push file. It checks every Python file of each pushed commit with the pinned, verified files, without an installed launcher.

It changes one point of ADR-0022: when no pushed tip holds a lock and the work tree does, the pin check judges the installed files against the lock of the work tree instead of skipping. Without this, a push of a branch from before the lock ran unverified checks.

## Alternatives & Rationale

| Option | Why rejected |
|---|---|
| Installed launcher in each consumer (ADR-0028) | A second delivery mechanism beside the pin, with its own activation order and its own unverified copy. |
| The existing `codecheck.py tree` as the row | It checks the checked-out commit, so a push of another branch passes unchecked. |
| No code check in consumers | A broken script leaves the Mac. |

## Consequences

- One repin and one Ruff environment for each clone connect a consumer.
- A consumer has no run log, no attempt counter, and no check of intermediate commits.
- The pinned checker judges the push that changes the pin.
- ADR-0028 stays in force for a repository that installs the launcher.

## Confirmation & Revisit

`python3 -B -m unittest discover -s tests/codecheck -t tests/codecheck` holds the tests (class `PushRowTests`). Revisit when a consumer needs a check on GitHub or of intermediate commits.

## Source

`tracks/code-check-consumers/SPEC.md`, OD-5.
