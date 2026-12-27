# Code check in consumer projects Specification

## Overview

A consumer project runs the code check as one row of the shared pre-push file. The row checks every tracked Python file of each pushed commit, with the checker that the project's `.tooltempest.lock` pins and that the pin check verified before it (`docs/adr/0030-a-consumer-runs-the-code-check-from-its-pinned-files.md`). The first slice covers one consumer, Archi-KG.

The requirements sources are two task goals: the shared checks, version 0.2.0 (the code check joins as the second step), and `docs/goals/tooltempest-goal-code-check-v1.0.2.md`. The code check goal sets the boundary: the protection costs almost nothing, a broken script is reversible, and the switch is a prohibition and visibility, not a lock. Where a goal and this SPEC differ, and no Owner decision below records the difference, the goal wins and the session stops (SP-12).

## Goals

- [ ] The push command and the row of the shared file in ToolTempest: K-1 to K-5.
- [ ] The experiment on an isolated Archi-KG copy: K-1, K-8, K-9.
- [ ] The real transition of Archi-KG: K-1, K-4.

## Owner Decisions

- OD-1: The analysis of this stage with the requirements K-1 to K-9. Source: the Owner, 2026-12-25, in the project thread.
- OD-2: The code check is the second step, after the move of Archi-KG to the shared file. Source: the shared-checks goal 0.2.0, "Order of the transition".
- OD-3: Each push needs the Owner's separate permission. Source: WR-14.
- OD-4: A consumer gets no check on GitHub in this stage. Source: the Owner's choice on the decision card, 2026-12-25.
- OD-5: Variant B replaces option A of the analysis (an installed launcher in each clone): the shared file checks the pushed version with the pinned files. A consumer gets no run log, no attempt counter, no judging by the previous checker, and no check of intermediate commits. All tracked Python files are checked, not only changed ones. Source: the Owner's message "B" in the project thread, 2026-12-26, after the description of variant B and its losses.

## Tech Stack

- Python, standard library only. Git. Ruff, at the version that the checker names.
- Existing mechanisms only: `scripts/codecheck.py` (the rules and the Git-object check), the helpers of `scripts/codecheck_launch.py` (switch, push lines, Ruff environment), `scripts/shared_checks.py`, `.tooltempest.lock`. No hook manager, settings format, or plugin system.

## Design

One new script, `scripts/codecheck_push.py`, and one new row of the shared file. `scripts/codecheck.py`, `scripts/codecheck_launch.py`, and `scripts/tooling_core/objects.py` do not change, so an installed check of ToolTempest stays valid.

`codecheck_push.py pre-push` reads Git's pre-push lines from standard input and runs in the root of the repository:

1. With `codecheck.enabled` equal to `false` in the configuration file of the Git common directory, it prints `CODE CHECK IS OFF` and exits 0.
2. For each line whose local object is not the null name, it takes the commit of that object (an annotated tag is followed to its commit) and checks every Python file of its tree, read from the Git objects.
3. A push that only deletes refs has no commit to check and passes.
4. The exit status is 0 for PASS, 1 for BLOCKED, and 2 for NOT CHECKED: no push lines, a line it cannot read, an object it cannot read, no usable Ruff, or any failure of its own.

`codecheck_push.py ruff` builds the Ruff environment of the clone in `codecheck/ruff/` of the Git common directory, runs the self-test on it, and writes nothing else. A missing environment gives NOT CHECKED with this command in the message. The Owner runs it (WR-25).

The row of the shared file is `python3 -B scripts/codecheck_push.py pre-push`, after the DocOps row. The shared file holds no rule of the code check.

The pin check of the consumer hook runs before the shared file and verifies the installed files, `codecheck_push.py`, the checker, and the reader included. That is the protection against a changed or cut-off checker; the script has none of its own. It holds also for a push whose tips hold no lock: the pin check then judges the installed files by the lock of the work tree.

## Detailed Requirements

| ID | Requirement |
|---|---|
| K-1 | The check runs after the pin check, as a row of the shared file. Connecting it changes no line of the project hook after the move to the shared file. |
| K-2 | Each pushed ref's final version is checked, read from Git objects. BLOCKED and NOT CHECKED stop the push. |
| K-3 | A push with Python files to check does not go out without a usable Ruff, and the output names the command. |
| K-4 | One command for each clone, run once for each Ruff version. It does not read or write a hook or `core.hooksPath`. |
| K-5 | The switch works as in ToolTempest. |
| K-8 | No earlier check is lost. |
| K-9 | A rollback restores the earlier behavior. |

Limits, by decision OD-5 or by the boundary of the goal:

- K-3 is not met for some malformed results of a Ruff that prints the right version (for example `[null]`): the push stops, but the output does not name the command.
- A push from a checkout of a commit from before the hook change runs that commit's hook, which does not call the check.
- A clone whose hooks are not installed runs no check, the pin check and the secret scan included. The check protects a set-up clone against mistakes, not against a deliberate bypass: a substituted Ruff that reports no findings passes.
- One accidental breakage stops the push; two at once can pass, for example an emptied pin check and an emptied check script, or a tip and a work tree without a lock together with an emptied check script. An emptied pin check verifies nothing and prints nothing.
- The check selects files whose name ends in `.py` or `.pyi`, in lower case only.
- With `PYTHONOPTIMIZE=2` in the environment the pin check fails and the push stops.
- A breakage in an intermediate commit that the pushed tip no longer holds goes out.
- The checker judges a push that changes its own pin; the pin check accepts only the pinned files.
- A consumer that already holds a finding cannot push until the finding is fixed. Archi-KG holds none at `83043a3` (44 files).

The rollback reverts the consumer change, runs `materialize --apply` at the previous pin, removes the files that only the new receipt lists, then runs `verify` and every scenario. The Ruff environment in the Git directory can stay: nothing reads it after the rollback.

A missed breakage and a false block of a consumer go to its own `docs/code-check-cases.md` (WR-25).

## Security Considerations

The push command makes no network call. It runs only files that the pin check verified, and Ruff at the version that the checker names. The `ruff` command downloads Ruff with `pip`; an agent does not run it and does not change the switch (WR-25).

## Acceptance

Unit rows run on throwaway repositories. `ACC` is `python3 -B tests/shared_checks/acceptance.py --tt . --old 0e96660 --new HEAD --wrong ab4c9ce --consumer CLONE`, in a disposable directory with a disposable bare remote and a throwaway `HOME`, against a clone of Archi-KG, with `CODECHECK_RUFF_ENVS` set. `UNIT` is `python3 -B -m unittest discover -s tests/codecheck -t tests/codecheck -k`.

| Requirement | Check command | Expected result |
|---|---|---|
| K-1 | `ACC` | The code check row starts after the pin check, last in the shared file; the hook of the clone is byte for byte the hook of the first step |
| K-2 | `UNIT K_2` | A breakage in the pushed tip stops the push, also when the disk is fixed or the pushed branch is not the checked-out one; a breakage on disk only does not; an annotated tag is followed |
| K-3 | `UNIT K_3` | Without Ruff a push with Python files ends NOT CHECKED with the `ruff` command; a push without Python files goes out |
| K-4 | `UNIT K_4` | `ruff` builds the environment and a second run changes nothing; no hook and no setting is written |
| K-5 | `UNIT K_5` | With the switch off a broken push prints `CODE CHECK IS OFF` and passes; any other value leaves the check on |
| K-8 | `ACC` | Every earlier scenario keeps its verdict and its checks |
| K-9 | `ACC` | After the rollback the hook, the lock, the tracked tree, and the installed files equal the old state, and every scenario equals the old record |

## Activation

1. Publication to ToolTempest, with the Owner's permission.
2. In Archi-KG, one commit: the repin, the hook moved to the shared file, and the ignore lines of the two new files.
3. In the clone that pushes it: `bootstrap.sh`, then the Owner runs `python3 scripts/codecheck_push.py ruff`.
4. The push of that commit, with the Owner's permission.

A later clone runs steps 3 once. A clone that skipped it is rejected with the reason of K-3.

## Sprint Start

Before the sprint, `git status` is clean in the working copy and `python3 scripts/check_manifest.py` exits 0.

## Milestones

### Sprint 1

- [x] The push command, the Ruff command, the row of the shared file, their tests, README, the consumer contract, and the experiment on isolated Archi-KG copies with the rollback: K-1, K-2, K-3, K-4, K-5, K-8, K-9 (risk: high)
  verify: python3 -B -m unittest discover -s tests/codecheck -t tests/codecheck
  done-when: the suite and `tests/shared_checks` exit 0, `python3 scripts/check_manifest.py` exits 0, and `ACC` prints `RESULT: PASS`
  status: implemented; suites and `ACC` passed on Linux; external reviews 2026-12-27: the first found three defects, the second one defect in the pin check; all four fixed; a third pass over the last fix, allowed by the Owner: no BLOCKER or HIGH, one MEDIUM (the wording of a limit), fixed
  drift: goal 0.0, constraint 0.0, scope 0.0, combined 0.0

## Open Questions / Decisions Needed

- Limit, for the Owner: the check targets the Python version of the checker. A consumer that allows an older Python can pass syntax that the older version rejects.
- Not verified: the suites and the experiment of this sprint on macOS; they run on the Owner's Mac before activation.
