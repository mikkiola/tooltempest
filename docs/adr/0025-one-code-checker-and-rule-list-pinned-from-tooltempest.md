# ADR-0025: One Code Checker and One Rule List in ToolTempest, Taken from the Published Default Branch

Status: Accepted by the Owner on 2026-12-11. The Owner replaced the decision on which version of the checker judges a push on 2026-12-15, before this record reached the default branch (DR-4; the evidence is in Confirmation & Revisit). The text replaces the explicit SHA of 2026-12-11. For the code check it supersedes two points of ADR-0022 (DR-6): the statement in Context & Constraints that this repository uses its own `HEAD` as the pin, and decision point 5, that a pinned executable runs only after the installed file set matches its install receipt (the launcher and the reader copy have no receipt; see Consequences). The rest of ADR-0022 stands. This record installs and enables nothing.

## Context & Constraints

- The task goal `docs/goals/tooltempest-goal-code-check-v1.0.2.md` asks that obviously broken Python code does not leave the Owner's Mac for GitHub, whoever wrote it. The goal names Ruff as the program that runs the check. This record does not decide the program or its rules.
- The first slice covers ToolTempest only. The Owner can connect other repositories later, so the place of the checker and of its rules affects each of them.
- A repository already receives ToolTempest files at the commit that its `.tooltempest.lock` names (header of `docs/tooltempest/universal-rules.md`).
- Reuse check (WR-8): `git grep -il -E 'ruff|flake8|pylint|pyflakes' e7ec34b` prints only `skills/verify/SKILL.md`, an instruction that names a lint command. That search does not show that no other script checks Python code: not verified.
- Git reads the configuration of a repository after the global one, and the last value takes precedence (`git help config`, section on configuration files).
- ADR-0016 states a standard-library constraint for the code that its CI tests. The task goal (R-13) has Ruff installed from a package. This record changes no decision of ADR-0016.
- With the `HEAD` of this repository as the version, a commit of a task changes the check that judges that task. The Owner requires that it does not.
- The second external review found that an explicit SHA needs a version line, a rule for its publication, and an installed copy of each version, and that a checker copy ran before anything verified it.

## Decision

The Owner keeps one code checker and one list of rules in ToolTempest.

In ToolTempest, the checker that judges a push is the one that the remote default branch already holds: for a push to the default branch, its previous head; for any other push and for a pull request, the current head of the default branch. There is no separate version line, and no run uses a checker that is not yet published, so a task cannot weaken its own check. Each run names the commit that the checker came from.

The Mac judges a push by the same commit that GitHub uses, the current tip of the remote default branch. Before the check, the hook reads the name and the object ID of the remote HEAD with one read-only call, with no fetch and no change to a local ref. The name is read as well as the ID, because a server can change its default branch and keep the old one; the ID of the old branch alone would then equal the local copy while GitHub reads the new branch. When the name and the ID equal those of the Mac's local `refs/remotes/origin/HEAD` and its target, the check runs; when either differs, the verdict is "not checked" and asks for a fetch (for a different name, also for `git remote set-head origin -a`, because a fetch does not move that ref); when the remote cannot be reached in a short time, the verdict is "not checked". The call only compares a branch name and a commit ID and never reads pinned content from the network, so, in the author's reading of points 2 and 4 of ADR-0022, the rule that pinned content is read from local verified objects, with no fetch, stands.

The Mac keeps no installed copy of the checker. A small launcher reads the checker from the Git objects of that commit through the verified object reader of ADR-0022 and runs those bytes. Only the launcher, a copy of the reader, the hook, and a Ruff environment of the one required version are installed.

Another repository keeps taking a pinned version through its `.tooltempest.lock`, as ADR-0022 states. This record does not design how it gets the checker; the Owner connects each repository by a separate task.

## Alternatives & Rationale

| Option | Why rejected |
|---|---|
| One hook for the whole machine | A repository that sets its own `core.hooksPath` does not run it (see Context & Constraints). One fault of the hook affects every repository on the machine. GitHub still needs a setup in each repository. |
| A copy of the checker and the rules in each repository | The copies and their versions drift, so one input can get different verdicts in two repositories. |
| The `HEAD` of this repository as the version | A commit of the current task changes the check that judges that task. |
| The Mac reads the default branch as last fetched | A Mac that has not fetched judges a push by an older checker than GitHub does, so one input gets different verdicts, which the goal (R-04) does not accept. |
| An explicit SHA of a published commit as the version, with an installed copy of each version | Needs a version line, a rule for its publication, and a copy for each version; the review found divergent verdicts on the Mac and on GitHub, and a copy that ran before its bytes were verified. |

## Consequences

- The first publication has no previous checker, so the push that publishes it is not checked.
- The tip can change between the call and the push, and then the Mac and GitHub judge one push with different checkers. No retry or lock closes this window.
- A published checker takes effect on the Mac after the fetch that the tip check requires. Its self-test ran in the GitHub run that published it; nothing tests it on the Mac at that moment.
- A push from the Mac needs one answer from the remote within a short time. A remote that cannot be reached gives "not checked".
- The launcher and the reader copy run with no install receipt (the departure from ADR-0022 point 5 named in the Status). The install step compares them with the published text, and the checker compares them with the blobs of its own commit at each run.
- A rule list weakened together with its own tests passes those tests. Only the Owner's review of the diff stops it.
- Another repository keeps its update, install, and enable steps as separate steps of its connection.
- The Mac and the GitHub runner need Ruff in addition to the files of the repository.

## Confirmation & Revisit

Not verified: nothing is implemented. On 2026-12-15 a toy checker that held a dataclass and string annotations ran from bytes that the real object reader had read from a Git commit, and its self-test passed with the real Ruff on two Python versions; the real checker, the real launcher, and a Ruff environment on a GitHub runner are not written or run. The same day the read-only call, run with the environment of the real reader and the transports `https`, `ssh` and `file`, returned the remote tip in under one second and changed no local ref (`git for-each-ref` was compared before and after; that `FETCH_HEAD` kept its date rests on a report of that run, with no recorded command output); ssh with credentials and a credential helper that opens a window were not tried. A second probe the same day, on throwaway repositories, showed that the first form of the call, which read only `refs/heads/main`, found a tip equal to the local copy after the server made another branch its default and kept `main`, that a call for the name and the ID of HEAD found the difference, and that a fetch does not move the local `refs/remotes/origin/HEAD`. The evidence is files of the Owner's machine outside the repository. `git --version` read afterwards on the same machine printed 2.44.0; the probe did not record its Git version, so the version of that run is not verified.

Evidence for DR-4, read on 2026-12-15 with no fetch at the commit e7ec34b8a79a3a542c6e58f5b6cad2300cfc50bf. DR-4 asks for the `git log` check after a fetch; this record replaces the fetch with an equal commit ID. `git ls-remote origin refs/heads/main` printed that commit, equal to `git rev-parse origin/HEAD`, and `git log origin/HEAD -- docs/adr/0025-one-code-checker-and-rule-list-pinned-from-tooltempest.md` exited 0 and printed nothing. The remote tip equals the local `origin/HEAD`, so this record was not in the default branch at that moment. Interpretation: with an equal tip a fetch adds no commit, so the log prints what it would print after the fetch; DR-4 itself names the fetch, not the comparison.

Revisit when a repository cannot use this checker, when one input gives different verdicts on the Mac and on GitHub because the tip changed between the call and the push, or when the Owner drops the check after the trial.

## Source

The Owner's answers of 2026-12-11 in the project thread (messages that the repository does not hold: not verified here), the Owner's message of 2026-12-15 that amended the SPEC after the second external review of the design (choices a and b), and the Owner's answer of the same day on the same verdict on the Mac and on GitHub (the tip check). Three passes of an external AI cross-check reviewed the design: the first compared this decision with the rejected options, the second found the faults of the explicit SHA, and the third, with the Owner's instruction after it, added the comparison of the branch name to the tip check. The reports are files of the Owner outside the repository.
