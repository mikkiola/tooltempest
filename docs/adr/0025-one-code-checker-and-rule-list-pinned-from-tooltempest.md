# ADR-0025: One Code Checker and One Rule List, Taken from ToolTempest at a Pinned Version

Status: Accepted by the Owner on 2026-12-11. It supersedes one point of ADR-0022 (DR-6): the statement in its section Context & Constraints that this repository, the source of the pin, uses its own `HEAD` as the pin, as far as the code check is concerned. The rest of ADR-0022 stands. This record installs and enables nothing.

## Context & Constraints

- The task goal `docs/goals/tooltempest-goal-code-check-v1.0.1.md` asks that obviously broken Python code does not leave the Owner's Mac for GitHub, whoever wrote it. The goal names Ruff as the program that runs the check. This record does not decide the program or its rules.
- The first slice covers ToolTempest only. The Owner can connect other repositories later, so the place of the checker and of its rules affects each of them.
- A repository already receives ToolTempest files at the commit that its `.tooltempest.lock` names (header of `docs/tooltempest/universal-rules.md`).
- Reuse check (WR-8): `git grep -il -E 'ruff|flake8|pylint|pyflakes' e7ec34b` prints only `skills/verify/SKILL.md`, an instruction that names a lint command. That search does not show that no other script checks Python code: not verified.
- Git reads the configuration of a repository after the global one, and the last value takes precedence (`git help config`, section on configuration files).
- ADR-0016 states a standard-library constraint for the code that its CI tests. The task goal (R-13) has Ruff installed from a package. This record changes no decision of ADR-0016.
- ADR-0022 states that this repository, the source of the pin, uses its own `HEAD` as the pin. With `HEAD` as the pin of the code check, a commit of a task changes the check that judges that task. The Owner requires on 2026-12-11 that it does not (Source).

## Decision

The Owner keeps one code checker and one list of rules in ToolTempest. Each repository takes a pinned version. Each repository calls this checker on the Mac and on GitHub. The Owner connects each repository by a separate task.

For the code check, the pinned version is an explicit SHA of a published commit, in this repository too. The `HEAD` of ToolTempest does not set that version. The other requirements of ADR-0022 apply.

## Alternatives & Rationale

| Option | Why rejected |
|---|---|
| One hook for the whole machine | A repository that sets its own `core.hooksPath` does not run it (see Context & Constraints). One fault of the hook affects every repository on the machine. GitHub still needs a setup in each repository. |
| A copy of the checker and the rules in each repository | The copies and their versions drift, so one input can get different verdicts in two repositories. |
| The `HEAD` of this repository as the pin of the code check, as ADR-0022 has it for this repository | A commit of the current task changes the check that judges that task. |

## Consequences

- A change of the checker or of the rule list reaches a repository only when that repository takes the new pinned version. Two repositories can therefore run different lists at the same time.
- The task goal makes the update of the pinned version, the installation, and the enabling separate steps of a connection.
- The Mac and the GitHub runner need Ruff in addition to the pinned files.
- In this repository, a changed checker takes effect only after it is published and a later published commit pins it.

## Confirmation & Revisit

Not verified: nothing is implemented. The task goal states the experiments that check the first slice in ToolTempest. No connection of a second repository has been observed.

Revisit when a repository cannot use the pinned checker, when one input and one pinned version give different verdicts on the Mac and on GitHub, or when the Owner drops the check after the trial.

## Source

The Owner's answer of 2026-12-11 in the project thread to this decision, stated in Russian (a message that the repository does not hold: not verified here). The analysis of the task and its two passes of an external AI cross-check by Codex: the first pass compared this decision with the two rejected options. The reports are files of the Owner outside the repository. The point on the pin of this repository: the Owner's answer of 2026-12-11 in the Claude Code session that amended the SPEC after the first external review of the design.
