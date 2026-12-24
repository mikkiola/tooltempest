# ADR-0027: The Mac Code Check Reads Its Checker from Local Objects, with No Network Call

Status: Accepted by the Owner on 2026-12-18; recorded on 2026-12-25. It supersedes one point of ADR-0025 (DR-6): the point that the Mac judges a push by the current tip of the remote default branch, read with a call to the remote before each check. The rest of ADR-0025 stands, and ADR-0025 stays Accepted.

## Context & Constraints

- ADR-0025 has the Mac hook read the name and the object ID of the remote HEAD before each check, so that the Mac and GitHub judge one push by one checker.
- External reviews of the implementation found that each way of reading or comparing the push address was another case of one defect (commit message: `git show -s 543c663`).
- The task goal asks that the protection cost almost nothing and that everything that needs noticeable effort be removed (`docs/goals/tooltempest-goal-code-check-v1.0.2.md`, Goal).

## Decision

1. The Mac hook makes no network call and reads no remote address. It reads the default branch as last fetched. The Mac and GitHub are not required to use the same checker version.
2. The local stop stays: a found error, or a check that cannot be completed, stops the push.

## Alternatives & Rationale

| Option | Why rejected |
|---|---|
| Keep the call and close each found case | Each pass found another case of the same defect, and the cost exceeds what the goal allows. |
| Drop the Mac hook and check on GitHub only | GitHub checks after the push, so broken code leaves the Mac, against the goal. |
| Require a fetch before each push | It is the network step that this decision removes, made by the Owner by hand. |

## Consequences

- While the local copy of the default branch is behind, the Mac judges with an older checker than GitHub, on each push, until a fetch. This is wider than the one exception to R-04 that goal version 1.0.2 states.
- A local copy that is behind no longer stops the push. This departs from the exception to R-07 of goal version 1.0.2, which stops such a push as not checked. The goal text is not yet changed: `SPEC.md`, "Open Questions".
- A push needs no answer from the remote for the check to run.
- GitHub gives no protection of the default branch by itself: the Mac hook is the only step that stops a push.

## Confirmation & Revisit

At `ab4c9ce`, `python3 -B tests/codecheck/acceptance.py R-05` exits 0; its sub-check `local` shows that a remote that does not answer is never called and that a newer remote head is not asked for.

Revisit when a stale local copy lets broken code out.

## Source

The Owner's message of 2026-12-18 in the project thread that approved the reduction (the repository does not hold it: not verified here). Earlier external reviews of the implementation are files of the Owner outside the repository.
