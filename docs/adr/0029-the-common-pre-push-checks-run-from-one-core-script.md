# ADR-0029: The Common Pre-Push Checks Run From One Core Script

Status: Proposed on 2026-12-25 under the task goal version 0.2.0, whose requirements the Owner approved the same day. It becomes Accepted at the Owner's decision on the result of the first experiment. This record changes no consumer and supersedes no ADR.

## Context & Constraints

- Each consumer's `pre-push` hook repeats the same steps: save the push input, run the pin check, run the ADR-citation check (ADR-0026), run the DocOps checker with `--push-stdin`, and fail closed. A fix to the order, the input handling or the failure handling is a fix in every hook.
- ADR-0022 fixes the pin check as the first step, run from the project hook before any installed script.
- ADR-0015, ADR-0017 and ADR-0026 deliver core scripts through `tooling.py materialize` with `MANIFEST.txt` as the list, without a network call in hooks. `materialize` removes only what its own run created, so it never removes an installed file.
- Goal 0.2.0 (G-7) allows no new hook manager, settings format, plugin system or dependency.

## Decision

ToolTempest holds `scripts/shared_checks.py pre-push --root REPO`, a core script listed in `MANIFEST.txt`. It reads the pre-push input once and gives each check of a fixed table, in order, the complete input on the check's own standard input. The table holds the ADR-citation check and the DocOps check. Every check runs, also after one failed, and its output is printed unchanged. A check that cannot start fails and is named. Only when every check exits 0 does the script exit 0. A zero-byte input is N/A for each check and exits 0, as the hooks did. That is a second line only: a project hook does not call the script for a zero-byte input, because the pin check does not run then and no installed file may run before it.

A project hook keeps: saving the input, the pin check as the first step, the project's own checks, and one call of this script with the saved input, made only when the pin check ran (a non-empty input). For a zero-byte input the hook prints one N/A line. Adding or changing a shared check is a change to the table in ToolTempest and reaches a project by repin.

Behavior that the projects agreed on and that this script keeps (order, fail-closed, the zero-byte rule) is not re-decided in a project ADR when the implementation changes. A change of that behavior is agreed with the Owner as before. This is goal requirement G-9.

Rollback of a consumer is: revert the whole change that moved it (hook, lock, ignore line), note before reinstalling which files the new install receipt lists and the previous one does not, run `materialize --apply` at the previous pin, remove those files, run `tooling.py verify`, and confirm the previous behavior with the same set of pushes. The removal is a manual step by design.

## Alternatives & Rationale

| Option | Why rejected |
|---|---|
| A hook manager or a settings file that lists checks | G-7 forbids it; a table in one file does the same job. |
| Put the checks into `docops.py` | It changes the checker and its schema for every consumer, as ADR-0026 states. |
| Move the pin check into the shared script | The pin check proves that installed scripts are the pinned ones, so it cannot be one of them (ADR-0022, G-12). |

## Consequences

- One place to fix and test the common checks (`tests/shared_checks`).
- The pin check covers the shared file like any installed file; it does not catch a hook that no longer calls it, a hook that does not run, or a modified pin check (unchanged limit).
- The pin check names the failed property (`local integrity FAILED`) but not the file; this is unchanged from the previous hooks.
- A second line of defense: the shared script names a check whose file is missing.
- The CI job for the new suite is not added by this record.
