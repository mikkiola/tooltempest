# Shared pre-push checks Specification

## Overview

One ToolTempest file runs the pre-push checks that the consumer projects have in common (ADR citations and DocOps), so a defect in a shared check is fixed in one place and each consumer takes the fix with a repin. The first slice covers one consumer, Archi-KG, in isolated copies, and no push to any real repository.

The requirements source is the task goal, version 0.2.0 (G-1 to G-12). The Owner approved its Russian text on 2026-12-25. This SPEC restates the requirement IDs it uses; the English translation of the goal is held outside this public repository. Where the goal and this SPEC differ, the goal wins and the session stops (SP-12).

## Goals

- [ ] The shared file and its tests: G-1, G-3, G-4, G-5, G-7, G-8, G-12.
- [ ] The acceptance experiment on an isolated Archi-KG copy: G-2, G-6, G-10 (eight scenarios) and the rollback.
- [ ] The contract: G-9, G-11.

## Owner Decisions

- OD-1: The goal, version 0.2.0. Source: the Owner, 2026-12-25 (approval with one amendment: a rollback is successful after the previous hook, the previous pin and the installed files are restored and the previous behavior of the checks is confirmed).
- OD-2: The Owner authorizes, in sequence and without a stop between them: the English translation, an external review, this SPEC, the minimal shared mechanism in ToolTempest, a reversible experiment on isolated Archi-KG copies, the eight scenarios and the actual rollback, a final external review. Excluded: the code check, Brain, Article Pipeline and Radar, running work environments, any push (trial pushes only inside the isolated local experiment). Source: the Owner, 2026-12-25.
- OD-3: This SPEC is a registered track (SP-4, `.docops-policy.json`), because the root `SPEC.md` holds the unfinished code-check SPEC, which this task must not overwrite (SP-1). Source: derived from SP-1 and SP-4; no Owner decision needed.

## Tech Stack

- Python 3, standard library only (G-7: no new dependency). Bash for the existing ADR check, called as today.
- Existing mechanisms only: `.tooltempest.lock`, `bootstrap.sh`, `scripts/tooling.py materialize` and `verify`, `scripts/tt_pin_check.py`. No hook manager, settings format or plugin system.

## Design

### Shared file

`scripts/shared_checks.py pre-push --root REPO` reads Git's pre-push input once, from standard input, and runs the shared checks in a fixed table, in this order: `adr-citation` (`bash scripts/check-adr-citation.sh`), `docops` (`python3 -B scripts/docops.py check --push-stdin`). Each check receives the complete input, byte for byte, on its own standard input (G-3). The file runs every check even after one fails, as the current hook does, and prints the output of each unchanged. A check that cannot start (missing file, missing interpreter) is a failure named by check and reason (G-4). Exit 0 only when every check exits 0; otherwise 1. A zero-byte input is reported N/A for each check and exits 0, as the current hook does.

Adding a shared check is adding a row to the table in ToolTempest (G-1, G-8). The file has no configuration format.

### Hook of a project after the transition

The project hook keeps: copying Git's input to a private file, the pin check as the first step (G-12), the project's own checks (here the gitleaks call), and one call of the shared file with the saved input. The order of the observable steps stays pin check, own checks, ADR citation, DocOps (G-2).

### Rollback

Return the hook and `.tooltempest.lock` of the project to the previous commit, run `materialize --apply` at the previous pin, then remove the installed files that the new pin added and the previous manifest does not list (`materialize` never removes a file, by design), then `verify` and the eight scenarios again. This procedure is part of the experiment, not a new tool.

## Detailed Requirements

- R-A: The shared file is listed in `MANIFEST.txt` and passes `scripts/check_manifest.py`.
- R-B: A project hook that calls the shared file does not contain the ADR check command or the DocOps command (G-8). Measured by a line count and a grep on the Archi-KG copy, before and after.
- R-C: The acceptance harness records, for each scenario and for both hooks, the ordered list of checks started, the SHA-256 of the input each received, each exit status, the findings printed, and the push verdict. It records them through shims on `PATH` that exist only in the experiment directory; the working systems get no new log (G-10).
- R-D: The G-10 test is added to the repin evidence of `docs/tooltempest/consumer-contract.md` (G-11).

## Security Considerations

The shared file adds no network call and no write. It is an installed file, covered by the receipt check of the pin check like every other installed file; a modified or missing copy blocks the push (G-4). The pin check stays in the project hook and runs first (G-12). It does not catch a hook that no longer calls it, a hook that does not run, or a modified pin check; the transition does not change this.

## Acceptance

Each check runs in a disposable directory with a disposable bare remote and a throwaway `HOME`; the "network" is a local path. Consumer fixture: a clone of Archi-KG origin/main, pin 0e96660.

| Requirement | Check command | Expected result |
|---|---|---|
| G-1 | `python3 -B -m unittest discover -s tests/shared_checks -t tests/shared_checks` (case `add_check`) | A third check added to the table in the ToolTempest copy runs on the next push, with the project hook unchanged |
| G-2 | `python3 -B tests/shared_checks/acceptance.py G-2` | Old and new hook give the same ordered list of checks and the same push verdict in all eight scenarios |
| G-3 | `python3 -B tests/shared_checks/acceptance.py G-3` | Each check received the input with the same SHA-256 under the old and the new hook; a push of a non-tip commit is judged on that commit |
| G-4 | `python3 -B tests/shared_checks/acceptance.py G-4` | A missing or modified shared file, and a missing interpreter for a check, block the push with the check and the reason named |
| G-5 | `grep -c gitleaks tests/shared_checks/consumer-after.sh` and the harness | The gitleaks step stays in the project hook and runs between the pin check and the shared file |
| G-6 | `python3 -B tests/shared_checks/acceptance.py G-6` | The rollback restores the previous hook, pin and installed files; the eight scenarios give the old results; `tooling.py verify` exits 0 |
| G-7 | `git diff --stat origin/main -- scripts schemas` | Only new file `scripts/shared_checks.py` (plus the manifest and tests); no change to `tooling.py`, `tooling_core`, bootstrap |
| G-8 | `python3 -B tests/shared_checks/acceptance.py G-8` | The project hook after the transition has no ADR or DocOps command; its line count and the removed line count are printed |
| G-9 | `grep -n "G-9" docs/adr/0029-*.md` | The ADR states which changes need a project ADR and which do not |
| G-10 | `python3 -B tests/shared_checks/acceptance.py G-10` | For each of the eight scenarios the record of R-C is equal between the old and the new hook, except for lines of the wrapper itself, which are listed |
| G-11 | `grep -n "G-10\|shared_checks" docs/tooltempest/consumer-contract.md` | The repin evidence lists the G-10 test for a repin that changes the shared file or a check it calls |
| G-12 | `python3 -B tests/shared_checks/acceptance.py G-12` | In every scenario the pin check runs first and receives the input; a wrong pin blocks before any shared check starts |

## Activation

No activation. A change of ToolTempest source repins nothing. The experiment changes no real repository. The next steps (repin of Archi-KG, the code check, other projects) are separate decisions of the Owner.

## Sprint Start

Before each sprint: `git status` is clean in the working copy, the baseline is ToolTempest `ab4c9ce` and Archi-KG `83043a3`, and `python3 scripts/check_manifest.py` exits 0.

## Milestones

### Sprint 1

- [ ] Shared file `scripts/shared_checks.py` with its test suite, the manifest entry and the CLAUDE.md line for the suite: G-1, G-3, G-4, G-7, G-8 (risk: high)
  verify: python3 -B -m unittest discover -s tests/shared_checks -t tests/shared_checks
  done-when: the suite exits 0 and `python3 scripts/check_manifest.py` exits 0
  status: not started
  drift: goal 0.0, constraint 0.0, scope 0.0, combined 0.0
- [ ] Acceptance harness and the experiment on isolated copies, with the eight scenarios and the rollback: G-2, G-3, G-5, G-6, G-10, G-12 (risk: high)
  verify: python3 -B tests/shared_checks/acceptance.py all
  done-when: `acceptance.py all` exits 0 and prints the record of R-C for both hooks
  status: not started
  drift: goal 0.0, constraint 0.0, scope 0.0, combined 0.0
- [ ] ADR and contract text: G-9, G-11 (risk: low)
  verify: python3 scripts/check_manifest.py
  done-when: the two grep rows of the Acceptance table print their lines and DocOps `check --tree HEAD` exits 0
  status: not started
  drift: goal 0.0, constraint 0.0, scope 0.0, combined 0.0

## Open Questions / Decisions Needed

- Whether the English goal may be published in the public repository without the Brain-specific items (the Owner's decision; nothing here depends on it).
- The CI job for the new suite is not added in this task (it would extend `checks.yml`, a separate decision).
