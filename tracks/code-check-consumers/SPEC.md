# Code check in consumer projects Specification

## Overview

The code check of the root `SPEC.md` runs on each push of a consumer project, called by the shared pre-push file, with the checker of the commit that the project's `.tooltempest.lock` names. The first slice covers one consumer, Archi-KG.

The requirements sources are two task goals: the shared checks, version 0.2.0 (the code check joins as the second step), and `docs/goals/tooltempest-goal-code-check-v1.0.2.md`. The Owner approved the analysis of this stage on 2026-12-25; it states the requirements K-1 to K-9, which this SPEC restates. Where a goal and this SPEC differ, the goal wins and the session stops (SP-12).

## Goals

- [ ] The launcher, the shared file, and the GitHub entry point in ToolTempest: K-1 to K-7.
- [ ] The experiment on an isolated Archi-KG copy: K-1 to K-9.
- [ ] The real transition of Archi-KG: K-1, K-4, K-6.

## Owner Decisions

- OD-1: The analysis of this stage with the requirements K-1 to K-9 and option A (the shared file calls the installed launcher). Source: the Owner, 2026-12-25, in the project thread.
- OD-2: The attempt counter and the case records stay part of the code check in a consumer. Source: the shared-checks goal 0.2.0, "What becomes shared".
- OD-3: The code check is the second step, after the move of Archi-KG to the shared file. Source: the shared-checks goal 0.2.0, "Order of the transition".
- OD-4: Each push needs the Owner's separate permission. Source: WR-14.

## Tech Stack

- Python, standard library only. Git. Ruff, at the version that the checker names.
- Existing mechanisms only: `scripts/codecheck_launch.py`, `scripts/codecheck.py`, `scripts/shared_checks.py`, `.tooltempest.lock`, the ToolTempest clone that `scripts/tooling.py` uses. No hook manager, settings format, or plugin system.

## Design

### Two ToolTempest commits

A consumer takes the checker from the lock at its local default branch (`docs/adr/0028-a-consumer-takes-the-code-checker-from-the-commit-its-lock-names.md`), and the install step requires that the running launcher equals the launcher of that commit. A consumer therefore cannot install from a commit that its default branch does not name yet. The stage is two ToolTempest commits, published together and taken by the consumer one after the other:

| Commit | Holds | The consumer push that takes it |
|---|---|---|
| NEW1 | The launcher changes and the GitHub entry point | Repin, and the hook moved to the shared file (the transition of the first step) |
| NEW2 | The code check row of the shared file | Repin, and the GitHub workflow |

NEW2 MUST NOT change `scripts/codecheck_launch.py` or `scripts/tooling_core/objects.py`, so the installation made at NEW1 stays valid. Between the two consumer pushes, the Owner runs the install step once in each clone that pushes.

### Install step when `core.hooksPath` is set

Today `install` stops before any write. After NEW1 it reads the `pre-push` that `core.hooksPath` names:

- It is executable and an uncommented line of it names `scripts/shared_checks.py`: `install` writes the launcher, the reader copy, and the Ruff environment, and writes no hook.
- Otherwise: `install` stops as today and writes nothing.

`changed` treats the check as wired when the same hook condition holds and the `scripts/shared_checks.py` of the work tree holds the code check row. Otherwise it reports NOT CHECKED with the reason. In a repository without `core.hooksPath`, the behavior does not change.

The hook condition is a text test. It does not prove that the line runs.

### Row of the shared file

NEW2 adds one row, after the DocOps row: the installed launcher `codecheck/run` of the Git common directory, with the argument `pre-push`. It receives the push input byte for byte, as each row does. A missing launcher is a failure that names the check and the command `python3 scripts/codecheck_launch.py install`. The switch, the run log, and the verdicts stay in the launcher. The shared file holds no rule of the code check.

### GitHub

NEW1 adds `scripts/codecheck_ci.py`, listed in `MANIFEST.txt`. A consumer workflow checks out the pushed commit with full history, clones ToolTempest, reads the lock of the default branch (for a push to the default branch: of its previous head), checks out that commit in the clone, and runs that commit's `scripts/codecheck_ci.py` with the event fields. The script installs the Ruff version that the checker names and calls `codecheck_launch.py ci` with the clone as the source of the checker. The workflow holds no rule, no file selection, and no version, so a repin does not edit it.

`codecheck_launch.py ci` gets the option `--source DIR` for that clone. Without it, `ci` behaves as today.

## Detailed Requirements

| ID | Requirement |
|---|---|
| K-1 | The check runs after the pin check. Connecting it changes no line of the project hook after the move to the shared file. |
| K-2 | Each pushed commit is checked. BLOCKED and NOT CHECKED stop the push. |
| K-3 | A clone without the installation does not push, and the output names the reason and the command. |
| K-4 | One install command for each clone. It works with `core.hooksPath` and does not edit the project hook. |
| K-5 | The switch and the run log work as in ToolTempest. |
| K-6 | The project has a check on GitHub. |
| K-7 | Old code is not cleaned: only changed files are checked. |
| K-8 | No earlier check is lost. |
| K-9 | A rollback restores the earlier behavior. |

The rollback reverts the two consumer changes, runs `materialize --apply` and `verify` at the previous pin, removes the files that only the new receipt lists, and the Owner removes the `codecheck/` directory of the Git common directory.

## Security Considerations

The push hook gets no new network call. The GitHub job reads the public ToolTempest repository over the network. The launcher that judges a push is installed state in the Git directory, outside the receipt check of the pin check; the checker compares its hash with the launcher of the pinned commit at each run. An agent does not run the install step or change the switch (WR-25).

## Acceptance

Each check runs in a disposable directory with a disposable bare remote and a throwaway `HOME`. `ACC` is `python3 -B tests/shared_checks/acceptance.py` with the option `--code-check`, against a clone of Archi-KG; the implementation adds that option.

| Requirement | Check command | Expected result |
|---|---|---|
| K-1 | `ACC`, section K-1 | The code check starts after the pin check; the hook of the clone is byte for byte the hook of the first step |
| K-2 | `ACC`, section K-2 | Breakage in an intermediate commit stops the push; a fix on disk only does not let it pass; a checker that cannot run stops it |
| K-3 | `ACC`, section K-3 | Without the installation the push is rejected and the output names `codecheck_launch.py install` |
| K-4 | `ACC`, section K-4 | `install` with `core.hooksPath` set exits 0, writes no hook, and leaves the project hook unchanged; with a hook that does not call the shared file it stops and writes nothing |
| K-5 | `ACC`, section K-5 | With the switch off a broken push goes out with `CODE CHECK IS OFF`; with it on the push is rejected; `trial` counts the runs |
| K-6 | `python3 -B -m unittest discover -s tests/codecheck -t tests/codecheck`, then a green and a red run on a test branch of the consumer, which the Owner permits | The script gives the same verdict as the hook on the same commits; GitHub shows the green and the red run |
| K-7 | `ACC`, section K-7 | A push goes out while an untouched file holds breakage |
| K-8 | `ACC`, without `--code-check` and with it | Every earlier scenario keeps its verdict and its checks |
| K-9 | `ACC`, section K-9 | After the rollback the hook, the lock, and the tracked tree equal the old state, and every scenario equals the old record |

## Activation

1. Publication of NEW1 and NEW2 to ToolTempest, with the Owner's permission.
2. The first consumer push: repin to NEW1 and the hook moved to the shared file, with the Owner's permission.
3. The Owner runs the install step in each clone that pushes.
4. The second consumer push: repin to NEW2 and the workflow, with the Owner's permission.
5. The live green and red runs on a test branch, with the Owner's permission.

## Sprint Start

Before each sprint, `git status` is clean in the working copy and `python3 scripts/check_manifest.py` exits 0.

## Milestones

### Sprint 1

- [ ] NEW1: install and `changed` with `core.hooksPath`, `ci --source`, `scripts/codecheck_ci.py`, their tests, the manifest, README, the root `SPEC.md` text of R-03, and the decision record: K-4, K-6 (risk: high)
  verify: python3 -B -m unittest discover -s tests/codecheck -t tests/codecheck
  done-when: the suite exits 0 and `python3 scripts/check_manifest.py` exits 0
  status: not started
  drift: goal 0.0, constraint 0.0, scope 0.0, combined 0.0
- [ ] NEW2: the code check row of the shared file with its tests, the consumer contract text, and the experiment on isolated Archi-KG copies with the rollback: K-1, K-2, K-3, K-5, K-7, K-8, K-9 (risk: high)
  verify: python3 -B -m unittest discover -s tests/shared_checks -t tests/shared_checks
  done-when: the suite exits 0 and `ACC` prints `RESULT: PASS`
  status: not started
  drift: goal 0.0, constraint 0.0, scope 0.0, combined 0.0

## Open Questions / Decisions Needed

- Limit, for the Owner: the check targets the Python version of the checker. A consumer that allows an older Python can pass syntax that the older version rejects.
- Limit, for the Owner: a new clone does not push until the install step ran, and that step downloads Ruff.
- Not verified: whether the code check is installed in any clone on the Owner's Mac.
- Not verified: the experiment on macOS; it runs on the Owner's Mac before activation.
