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

The project hook keeps: copying Git's input to a private file, the pin check as the first step (G-12), the project's own checks (here the gitleaks call), and one call of the shared file with the saved input. For a zero-byte input neither the pin check nor the shared file runs, and one line reports both as N/A: no installed file runs before the pin check. The order of the observable steps stays pin check, own checks, ADR citation, DocOps (G-2).

### Rollback

Revert the whole change that moved the project (hook, `.tooltempest.lock`, ignore line), note which files the new install receipt lists and the previous one does not, run `materialize --apply` at the previous pin, then remove those files (`materialize` never removes a file, by design), then `verify` and the eight scenarios again. This procedure is part of the experiment, not a new tool.

## Detailed Requirements

- R-A: The shared file is listed in `MANIFEST.txt` and passes `scripts/check_manifest.py`.
- R-B: A project hook that calls the shared file does not contain the ADR check command or the DocOps command (G-8). Measured by a line count and a grep on the Archi-KG copy, before and after.
- R-C: The acceptance harness records, for each scenario and for both sides, the checks in start order, the kind and the SHA-256 of the raw input each received, each exit status, both output streams, and the push verdict. It records them through shims on `PATH` that exist only in the experiment directory; the working systems get no new log (G-10). The own check of the project (gitleaks) is a stub. A start of an installed file through an absolute interpreter path is not seen. The interleaving of the two streams of one check is not compared.
- R-E: Each record is checked alone against the expected verdict, reason, input bytes and start order; the two sides are then compared, and only the differences that the harness declares are accepted (the derived hook lines, the invocation of the shared file, a pipe instead of the saved file as the input of the ADR and DocOps checks, and, for a repin that changes a declared file, the provenance word of the wrong-pin refusal).
- R-D: The G-10 test is added to the repin evidence of `docs/tooltempest/consumer-contract.md` (G-11).

## Security Considerations

The shared file adds no network call and no write. It is an installed file, covered by the receipt check of the pin check like every other installed file; a modified or missing copy blocks the push (G-4). The pin check stays in the project hook and runs first (G-12). It does not catch a hook that no longer calls it, a hook that does not run, or a modified pin check; the transition does not change this.

## Acceptance

Each check runs in a disposable directory with a disposable bare remote and a throwaway `HOME`; the "network" is a local path. Consumer fixture: a clone of Archi-KG origin/main (`83043a3`, pin `0e96660`). NEW is a ToolTempest commit that differs from `0e96660` by the shared file and its manifest line only; OTHER is `ab4c9ce`. `ACC` stands for `python3 -B tests/shared_checks/acceptance.py --tt . --old 0e96660 --new NEW --wrong ab4c9ce --consumer CLONE`.

| Requirement | Check command | Expected result |
|---|---|---|
| G-1 | `python3 -B -m unittest discover -s tests/shared_checks -t tests/shared_checks` (test `test_add_check_is_one_row_and_needs_no_hook_change`) | A third check added as one row of the table runs on the next push; no hook text is involved |
| G-2 | `ACC`, section G-2/G-10 | Every scenario: same verdict, same checks in the same order, same output; no difference beyond the declared ones |
| G-3 | `ACC`, section G-3/G-4/G-5/G-12 | Every check that reads the push input (pin check, shared file, ADR, DocOps) received exactly the bytes that Git sends for that push; the own check gets no input; a push is judged on the pushed commit when the work tree differs from it |
| G-4 | the unit suite (missing file, missing interpreter) and `ACC`, section G-3/G-4/G-5/G-12 | The shared script names a check whose file or interpreter is missing; with the installed shared file missing or modified the push is blocked by the pin check with `local integrity FAILED`, and nothing else starts |
| G-5 | `ACC`, section G-3/G-4/G-5/G-12 | The own check starts between the pin check and the shared file, and its failure blocks the push while the shared checks still run |
| G-6 | `ACC`, section G-6 | After the rollback the hook, the lock, the tracked tree and every untracked file (the installer's receipt and Python bytecode caches aside) equal the old state, `materialize` and `verify` exit 0 and every scenario equals the old record |
| G-7 | `git diff --stat 0e96660 NEW -- scripts schemas MANIFEST.txt` | Only `scripts/shared_checks.py` and its manifest line differ; no change to `tooling.py`, `tooling_core` or bootstrap |
| G-8 | `ACC`, section G-8 | No uncommented line of the new hook names the ADR script or `docops.py`; the line counts before and after are printed |
| G-9 | `grep -n 'G-9' docs/adr/0029-*.md` | The ADR states which changes need a project ADR and which do not |
| G-10 | `ACC`, sections G-3/G-4/G-5/G-12 and G-2/G-10 | Each run meets its expected verdict, reason, input and order, and the two sides differ only as declared; the result line is PASS |
| G-11 | `grep -n 'shared_checks' docs/tooltempest/consumer-contract.md`, and `ACC` on a transitioned consumer (repin mode) | The repin evidence names the test; on a transitioned consumer it passes for a repin that keeps behaviour and fails for one that drops a check |
| G-12 | `ACC`, section G-3/G-4/G-5/G-12 | The pin check starts first in every non-empty scenario; with a zero-byte input no installed file starts; with a wrong pin no shared check starts |

## Activation

No activation. A change of ToolTempest source repins nothing. The experiment changes no real repository. The next steps (repin of Archi-KG, the code check, other projects) are separate decisions of the Owner.

## Sprint Start

Before each sprint: `git status` is clean in the working copy, the baseline is ToolTempest `ab4c9ce` and Archi-KG `83043a3`, and `python3 scripts/check_manifest.py` exits 0.

## Milestones

### Sprint 1

- [ ] Shared file `scripts/shared_checks.py` with its test suite, the manifest entry and the CLAUDE.md line for the suite: G-1, G-3, G-4, G-7, G-8 (risk: high)
  verify: python3 -B -m unittest discover -s tests/shared_checks -t tests/shared_checks
  done-when: the suite exits 0 and `python3 scripts/check_manifest.py` exits 0
  status: implemented; external review pass 2 done; findings fixed; acceptance run on Linux and macOS
  drift: goal 0.0, constraint 0.0, scope 0.0, combined 0.0
- [ ] Acceptance harness and the experiment on isolated copies, with the eight scenarios and the rollback: G-2, G-3, G-5, G-6, G-10, G-12 (risk: high)
  verify: python3 -B tests/shared_checks/acceptance.py --tt . --old 0e96660 --new NEW --wrong ab4c9ce --consumer CLONE
  done-when: the command of the Acceptance section prints `RESULT: PASS`; `--out DIR` writes the records of R-C
  status: implemented; external review pass 2 done; findings fixed; acceptance run on Linux and macOS
  drift: goal 0.0, constraint 0.0, scope 0.0, combined 0.0
- [ ] ADR and contract text: G-9, G-11 (risk: low)
  verify: python3 scripts/check_manifest.py
  done-when: the two grep rows of the Acceptance table print their lines and DocOps `check --tree HEAD` exits 0
  status: implemented; external review pass 2 done; findings fixed; acceptance run on Linux and macOS
  drift: goal 0.0, constraint 0.0, scope 0.0, combined 0.0

## Open Questions / Decisions Needed

- Whether the English goal may be published in the public repository without the Brain-specific items (the Owner's decision; nothing here depends on it).
- The CI job for the new suite is not added in this task (it would extend `checks.yml`, a separate decision).
