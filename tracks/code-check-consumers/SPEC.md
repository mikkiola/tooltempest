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

A consumer takes the checker from the lock at its local default branch (`docs/adr/0028-a-consumer-takes-the-code-checker-from-the-commit-its-lock-names.md`), and the install step requires that the content of the running launcher and reader equals the content of those files at that commit. While the default branch names a commit whose launcher differs, the new launcher cannot be installed. The stage is therefore two ToolTempest commits, published together and taken by the consumer one after the other:

| Commit | Holds | The consumer push that takes it |
|---|---|---|
| NEW1 | The launcher changes and the GitHub entry point | Repin, and the hook moved to the shared file (the transition of the first step) |
| NEW2 | The code check row of the shared file | Repin, and the GitHub workflow |

NEW2 MUST NOT change `scripts/codecheck_launch.py`, `scripts/tooling_core/objects.py`, or the Ruff version that `scripts/codecheck.py` names, so the installation made at NEW1 stays valid. Between the two consumer pushes, the Owner runs the install step once in each clone that pushes ("Activation").

### Install step when `core.hooksPath` is set

Today `install` stops before any write. After NEW1 it reads the `pre-push` that `core.hooksPath` names:

- It is executable and one of its lines starts, after leading blanks and an optional `if !`, with `python3 -B scripts/shared_checks.py pre-push`, which is the form of the hook of the first step: `install` writes the launcher, the reader copy, and the Ruff environment, and writes no hook.
- Otherwise: `install` stops as today and writes nothing.

`changed` treats the check as wired when the same hook condition holds and the `scripts/shared_checks.py` of the work tree holds the code check row. Otherwise it reports NOT CHECKED with the reason. In a repository without `core.hooksPath`, the behavior does not change.

The hook condition is a text test. It does not prove that the line runs: a hook that exits before the line, or a line in a branch that is not taken, passes it. The acceptance rows K-1 and K-3 show that the line runs in the consumer's hook.

### Row of the shared file

NEW2 adds one row, after the DocOps row: the installed launcher `codecheck/run` of the Git common directory, with the argument `pre-push`. It receives the push input byte for byte, as each row does.

For this row the shared file first reads the switch, with the same command as the managed hook (`codecheck.enabled` of the configuration file of the Git common directory, only the exact value `false`). With the check off it prints `CODE CHECK IS OFF`, starts no file of the installation, and counts the row as passed, so a missing or damaged installation does not keep the check on (R-08 of the root `SPEC.md`). The switch therefore wins over K-3. With the check on, a missing launcher is a failure that names the check and the command `python3 scripts/codecheck_launch.py install`. The other rows run in both cases. The run log and the verdicts stay in the launcher. The shared file holds no rule of the code check.

### GitHub

NEW1 adds `scripts/codecheck_ci.py`, listed in `MANIFEST.txt`. A consumer workflow runs on each push to any branch and on each pull request, with read-only permissions. It checks out the pushed commit, or for a pull request the head SHA of the event, with full history, clones ToolTempest, reads the lock of the default branch (for a push to the default branch: of its previous head), checks out that commit in the clone, and runs that commit's `scripts/codecheck_ci.py` with the event fields. The selection of commits is the one of the root `SPEC.md` ("Selection"), with `base` and `head` for a pull request. The script installs the Ruff version that the checker names and calls `codecheck_launch.py ci` with the clone as the source of the checker. The workflow holds no rule, no file selection, and no version, so a repin does not edit it.

`codecheck_launch.py ci` gets two options. `--source DIR` names that clone, the source of the checker. `--default-head SHA` names the head of the default branch of the consumer, which limits the commit range of a push to another branch. Today `ci` passes the checker commit as that head (`default_head=args.checker`), and the consumer's history does not hold a ToolTempest commit. Without the two options, `ci` behaves as today. The tests of these options use a consumer history and a checker history that share no commit.

## Detailed Requirements

| ID | Requirement |
|---|---|
| K-1 | The check runs after the pin check. Connecting it changes no line of the project hook after the move to the shared file. |
| K-2 | Each pushed commit is checked. BLOCKED and NOT CHECKED stop the push. |
| K-3 | A clone without the installation does not push, and the output names the reason and the command. |
| K-4 | One install command for each clone. It works with `core.hooksPath` and does not edit the project hook. |
| K-5 | The switch and the run log work as in ToolTempest. |
| K-6 | The project has a check on GitHub for each push and each pull request. |
| K-7 | Old code is not cleaned: only changed files are checked. |
| K-8 | No earlier check is lost. |
| K-9 | A rollback restores the earlier behavior. |

Before the change, the experiment records whether the Git common directory holds `codecheck/` and the path and hash of each file in it. The rollback reverts the two consumer changes, runs `materialize --apply` at the previous pin, removes the files that only the new receipt lists, then runs `verify` and every scenario, and restores `codecheck/` to the recorded state (removed when it did not exist). The comparison covers the untracked files, as in G-6 of the first step (`tracks/shared-checks/SPEC.md`). On a real clone the Owner does the `codecheck/` part.

The attempt counter of a consumer works only for `changed --session`, which the wrapper outside this repository passes (OD-10 of the root `SPEC.md`). Adding a consumer to that wrapper is a separate task with its own permission; until then the counter is in the delivered code and limits nothing in a consumer. A missed breakage and a false block of a consumer go to its own `docs/code-check-cases.md` (WR-25), which `trial` reads.

## Security Considerations

The push hook gets no new network call. The GitHub job reads the public ToolTempest repository over the network. The launcher that judges a push is installed state in the Git directory, outside the receipt check of the pin check; the checker compares its hash with the launcher of the pinned commit at each run. An agent does not run the install step or change the switch (WR-25).

## Acceptance

Each check runs in a disposable directory with a disposable bare remote and a throwaway `HOME`. `ACC` is `python3 -B tests/shared_checks/acceptance.py` with the option `--code-check`, against a clone of Archi-KG; the implementation adds that option.

| Requirement | Check command | Expected result |
|---|---|---|
| K-1 | `ACC`, section K-1 | The code check starts after the pin check; the hook of the clone is byte for byte the hook of the first step |
| K-2 | `ACC`, section K-2 | Breakage in an intermediate commit stops the push; a fix on disk only does not let it pass; a checker that cannot run stops it |
| K-3 | `ACC`, section K-3 | With the check on and without the installation, or with a damaged one, the push is rejected and the output names `codecheck_launch.py install` |
| K-4 | `ACC`, section K-4 | `install` with `core.hooksPath` set exits 0, writes no hook, and leaves the project hook unchanged; with a hook that holds no line of the required form, a hook that only prints that text included, it stops and writes nothing |
| K-5 | `ACC`, section K-5 | With the switch off a broken push goes out with `CODE CHECK IS OFF`, also with a missing and with a damaged launcher; with it on the push is rejected; `trial` counts the runs and a false block row of the consumer's case file; `changed --session` with breakage prints the attempt number |
| K-6 | `python3 -B -m unittest discover -s tests/codecheck -t tests/codecheck`, then a green and a red run on a test branch of the consumer and a pull request from the red one, which the Owner permits | With two unrelated histories the script gives the same verdict as the hook for a push to the default branch, to another branch, and for a pull request range; GitHub shows the green run, the red run, and the red pull request |
| K-7 | `ACC`, section K-7 | A push goes out while an untouched file holds breakage |
| K-8 | `ACC`, without `--code-check` and with it | Every earlier scenario keeps its verdict and its checks |
| K-9 | `ACC`, section K-9 | After the rollback the hook, the lock, the tracked tree, the untracked files (receipt and bytecode caches aside), and `codecheck/` equal the old state, and every scenario equals the old record |

## Activation

1. Publication of NEW1 and NEW2 to ToolTempest, with the Owner's permission.
2. The first consumer push: repin to NEW1 and the hook moved to the shared file, with the Owner's permission. It MUST reach the default branch of the consumer; a push of another branch does not count.
3. In each clone that pushes: `git fetch origin`, so that the local default branch names NEW1; the files of NEW1 materialized and the NEW1 commit in the ToolTempest clone (`bootstrap.sh`); then the Owner runs the install step.
4. The second consumer push: repin to NEW2 and the workflow, with the Owner's permission. A clone that skipped step 3 is rejected with the reason of K-3.
5. The live runs of K-6 on a test branch and a pull request, with the Owner's permission.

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
