# ADR-0024: A Verified Status Rests on Records Written by a Tool, Not by an Agent

Status: Accepted by the Owner (decision O1 of the task prompt of 2026-11-26). It supersedes no ADR. It adds the rule RV-12 to `docs/tooltempest/universal-rules.md` and one script to the distributed file set.

## Context & Constraints

A report that says "tests pass" or "verified" is text that an agent wrote. RV-1 asks for the literal output of the commands and RV-9 makes a criterion without evidence NOT VERIFIED, but both ask for text, and neither says how a reader tells output that a command produced from output that an agent typed. The evidence entries of the DocOps impact report are also text: `git grep -n "EVIDENCE_KINDS" f33b814 -- scripts/docops_core/impact.py` prints the entry kinds `test`, `review` and `inspection` of that report, and ADR-0014 (Decision 1) says that whoever reviewed the change writes the report and (Context & Constraints) that the checker has no `record` subcommand. The Owner's goal G104 asks that a false "done" be marked not verified; this slice is its first step.

- Reuse check (WR-8, f33b814): `git grep -l -i "evidence" f33b814 -- scripts` lists `scripts/docops_core/checks.py`, `cli.py` and `impact.py`, the impact-report code above. That search does not show that no other script runs a command and stores its result: not verified. Git is read through `scripts/docops_core/gitstate.py`, which this decision reuses.
- The terms of the tool (fit and unfit record, green and red) are defined by the docstring of `scripts/evidence.py`; `python3 scripts/evidence.py --help` prints its exit codes.
- The threat model is that of ADR-0022: accidental error and forgetfulness are in scope. A same-user actor who deliberately edits files in the Git directory is not.
- The Owner removed from this slice: claim files, a status classifier, a control tree, CI artifact code, and the reading of remote check runs. Standard library only (ADR-0016).

## Decision

A verified status rests on records written by a tool, not by an agent.

1. A repository lists the commands that it requires in a tracked file, `.evidence-checks`. The repository chooses them, so a change of the list shows in a diff.
2. `scripts/evidence.py run` executes the listed commands and writes one record for each into the Git directory. It is the only way that a record is created. A record binds the exit code and a hash of the output to the Git tree on which the command ran. A record made while the work tree or the tree changed is unfit, and the gate ignores it.
3. `scripts/evidence.py gate` reports, for the tree of a commit or of the tip of each pushed ref (a tag destination is skipped and reported), whether every listed command has a fit green record, and whether an earlier tree had a fit red record of the same command.
4. The reviewer assigns the status from these records and from the existing CI run on the same commit (RV-12). The reviewer reads the records by running the gate itself in a work tree that shares the Git directory; gate output pasted into a report is not a record. The tool assigns no status.
5. The tool starts no check by itself. A consumer runs `run` and `gate` by hand once it adds a list, and a hook line makes the gate run at commit or push. This decision installs nothing in a consumer.

## Alternatives & Rationale

| Option | Why rejected |
|---|---|
| Keep the agent's report with literal output (RV-1 alone) | Nothing can tell output that a command produced from output that an agent typed. This is the defect. |
| Extend the DocOps impact report (ADR-0014) | The checker is read-only by design, and the report is the reviewer's assessment. Command execution would change DocOps. |
| The full evidence layer: claim files, a status classifier, a control tree, CI artifacts, remote check runs | Removed by the Owner for this slice. It adds mechanism before the records are shown to be used. |
| CI as the only evidence | A CI result exists after the push, so it cannot gate the push. It stays as the second kind of evidence in RV-12. |

## Consequences

- A record shows that a command from the list ran on this tree and what it returned. It does not show that the command tests the requirement or that the list is complete: the reviewer judges both (RV-12). It does not show that nobody wrote the files by hand, which the threat model leaves out.
- The list is a tracked file, so a commit can weaken or remove it. On a push, the gate compares the list with the list at the remote tip, refuses a removal and reports any other change without refusing. The refusal is shown by `python3 -B -m unittest discover -s tests/evidence -t tests/evidence -k list_removed`, so an activation is rolled back by removing the hook line first and the list afterwards.
- Until a repository adds its own `.evidence-checks` list, the reviewer assigns the statuses in that repository under RV-9 and RV-10, as before (RV-12; the Owner's decision of 2026-11-26).
- Records live in the Git directory of one clone. A record made on one machine is not seen on another.
- The ignored files of a work tree can change a result and are not seen by the tool.

## Confirmation & Revisit

Shown by `python3 -B -m unittest discover -s tests/evidence -t tests/evidence` at commit `8eeaa23`: 84 tests, OK, on Python 3.14.5 and on Python 3.9.6, with git 2.44.0. No run of this suite on a CI runner has been observed: not verified. The gate is not wired into any hook of any consumer: not verified in use.

Revisit when a consumer has activated the list and a status has been assigned from its records, when a record is found to prove less than this ADR says, or when the Owner asks for one of the removed mechanisms.

## Source

The Owner's decision O1 in the task prompt of 2026-11-26 (goal G104, first slice) and the accepted plan of the slice (a file of the Owner, outside the repository). The consequence for a repository that has no list: the Owner's sentence in a later task prompt of the same day. The Owner agreed on 2026-11-27, in the project thread, that pasted gate output is not a record, that the terms of RV-12 are defined in the rule, and that WR-14 names the RV-12 exception (a message that the repository does not hold: not verified here). This session ran no external AI cross-check.
